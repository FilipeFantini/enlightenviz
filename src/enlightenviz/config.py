"""enlightenviz.toml: what to publish, and where dbt left its files."""

import re
import tomllib
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path, PurePosixPath
from typing import Any

from enlightenviz.errors import BuildError

SHOWABLE = ("emails", "paths", "sql")


@dataclass(frozen=True)
class Board:
    name: str
    # `light`, and those of `dark`, `phone` and `phone-dark` that it has.
    drawings: Mapping[str, Path]


@dataclass(frozen=True)
class Project:
    id: str
    title: str
    question: str
    paths: tuple[PurePosixPath, ...]
    boards: tuple[Board, ...]


@dataclass(frozen=True)
class Site:
    output: Path
    login: bool
    projects: tuple[Project, ...]
    # What is left out unless it is asked for, of SHOWABLE.
    show: frozenset[str]


@dataclass(frozen=True)
class Config:
    title: str
    target: Path
    run_results: Path | None
    sites: tuple[Site, ...]


class _Table:
    """One TOML table. It checks each key's type, and refuses a key nobody read."""

    def __init__(self, where: str, values: Mapping[str, Any]) -> None:
        self.where = where
        self._values = dict(values)

    def text(self, key: str, default: str | None = None) -> str:
        value = self._values.pop(key, default)
        if not isinstance(value, str) or not value.strip():
            raise BuildError(self.where, f"`{key}` must be a text", f'write {key} = "..."')
        return value

    def optional_text(self, key: str) -> str | None:
        return self.text(key) if key in self._values else None

    def yes_or_no(self, key: str) -> bool:
        value = self._values.pop(key, None)
        if not isinstance(value, bool):
            raise BuildError(self.where, f"`{key}` must be true or false", f"write {key} = true")
        return value

    def texts(self, key: str) -> tuple[str, ...]:
        value = self._values.pop(key, None)
        if not isinstance(value, list) or not value or not all(isinstance(v, str) for v in value):
            raise BuildError(
                self.where, f"`{key}` must be a list of texts", f'write {key} = ["..."]'
            )
        return tuple(value)

    def optional_texts(self, key: str) -> tuple[str, ...]:
        return self.texts(key) if key in self._values else ()

    def texts_or(self, key: str, word: str) -> tuple[str, ...] | str:
        """Read a list of texts, or the one word that may take its place."""
        return self.text(key) if self._values.get(key) == word else self.texts(key)

    def tables(self, key: str, *, required: bool) -> list["_Table"]:
        value = self._values.pop(key, [])
        if not isinstance(value, list) or not all(isinstance(v, dict) for v in value):
            raise BuildError(self.where, f"`{key}` must be a table", f"write [[{key}]]")
        if required and not value:
            raise BuildError(self.where, f"there is no `{key}`", f"add a [[{key}]]")
        return [_Table(f"{self.where}: {key} {n}", v) for n, v in enumerate(value, 1)]

    def done(self) -> None:
        if self._values:
            unknown = ", ".join(f"`{key}`" for key in sorted(self._values))
            raise BuildError(self.where, f"unknown key {unknown}", "remove it, or check its name")


def load(path: Path) -> Config:
    try:
        values = tomllib.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        raise BuildError(
            str(path), "the file does not exist", "create it, or name another with --config"
        ) from None
    except (tomllib.TOMLDecodeError, UnicodeDecodeError) as error:
        raise BuildError(str(path), f"not valid TOML: {error}", "correct that line") from None

    root = path.parent
    top = _Table(str(path), values)
    title = top.text("title", "EnlightenViz")
    target = root / top.text("target", "target")
    run_results = top.optional_text("run_results")
    projects = [_project(table, root) for table in top.tables("project", required=True)]
    _refuse_repeated(str(path), "project id", [project.id for project in projects])
    boards = [board.name for project in projects for board in project.boards]
    _refuse_repeated(str(path), "board", boards)
    by_id = {project.id: project for project in projects}
    sites = [_site(table, root, by_id) for table in top.tables("site", required=True)]
    _refuse_nested(str(path), [site.output for site in sites])
    top.done()
    return Config(title, target, root / run_results if run_results else None, tuple(sites))


def _project(table: _Table, root: Path) -> Project:
    project_id = table.text("id")
    if not re.fullmatch(r"[a-z0-9]+(-[a-z0-9]+)*", project_id):
        raise BuildError(
            table.where, f"the id `{project_id}` is used in addresses", "use a-z, 0-9 and hyphens"
        )
    project = Project(
        id=project_id,
        title=table.text("title"),
        question=table.text("question"),
        paths=tuple(PurePosixPath(path) for path in table.texts("paths")),
        boards=tuple(_board(board, root) for board in table.tables("board", required=False)),
    )
    table.done()
    return project


def _board(table: _Table, root: Path) -> Board:
    name, drawings = table.text("name"), {"light": root / table.text("drawing")}
    for key in ("dark", "phone", "phone_dark"):
        if path := table.optional_text(key):
            drawings[key.replace("_", "-")] = root / path
    if "phone-dark" in drawings and "phone" not in drawings:
        raise BuildError(table.where, "there is a `phone_dark` and no `phone`", "add `phone`")
    table.done()
    return Board(name, drawings)


def _site(table: _Table, root: Path, projects: Mapping[str, Project]) -> Site:
    output, login = root / table.text("output"), table.yes_or_no("login")
    chosen = table.texts_or("projects", "all")
    if isinstance(chosen, str):
        if not login:
            raise BuildError(
                table.where,
                "a site without a login cannot take `all`: a project added later would be public",
                f"name the ones to publish, among: {', '.join(projects)}",
            )
        chosen = tuple(projects)
    _refuse_repeated(table.where, "project", list(chosen))
    for project_id in chosen:
        if project_id not in projects:
            raise BuildError(
                table.where,
                f"there is no project `{project_id}`",
                f"use one of: {', '.join(projects)}",
            )
    show = table.optional_texts("show")
    for name in show:
        if name not in SHOWABLE:
            raise BuildError(
                table.where, f"`show` cannot have `{name}`", f"use any of: {', '.join(SHOWABLE)}"
            )
    table.done()
    chosen_projects = tuple(projects[project_id] for project_id in chosen)
    return Site(output, login, chosen_projects, frozenset(show))


def _refuse_repeated(where: str, what: str, names: list[str]) -> None:
    for name in names:
        if names.count(name) > 1:
            raise BuildError(where, f"the {what} `{name}` appears twice", "keep one")


def _refuse_nested(where: str, outputs: list[Path]) -> None:
    """Building one site must not delete, or publish, another."""
    resolved = [output.resolve() for output in outputs]
    for n, one in enumerate(resolved):
        for other in resolved[n + 1 :]:
            if one.is_relative_to(other) or other.is_relative_to(one):
                raise BuildError(
                    where,
                    f"the outputs `{one}` and `{other}` share a directory",
                    "give each site its own",
                )

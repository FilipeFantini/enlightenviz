"""The pages of each site, and the files they are made of."""

import json
import re
import shutil
import tempfile
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import datetime
from importlib.resources import as_file, files
from pathlib import Path

from jinja2 import Environment, PackageLoader, StrictUndefined
from markupsafe import Markup, escape

from enlightenviz import board, check, data, health, lineage, scope
from enlightenviz.config import Board, Config, Project, Site
from enlightenviz.dbt import Dbt
from enlightenviz.errors import BuildError
from enlightenviz.health import Health
from enlightenviz.scope import View

# Marks a directory as ours, so that a build never deletes anything else.
_MARK = ".enlightenviz"


@dataclass(frozen=True)
class Written:
    output: Path
    login: bool
    boards: int
    tables: int
    left_out: tuple[str, ...]


def build(config: Config, dbt: Dbt, health: Health) -> list[Written]:
    return [_write(config, site, dbt, health) for site in config.sites]


def _write(config: Config, site: Site, dbt: Dbt, health: Health) -> Written:
    output = site.output
    if output.exists() and not (output / _MARK).is_file() and any(output.iterdir()):
        raise BuildError(
            str(output),
            "the directory has files that EnlightenViz did not write, and a build replaces it",
            "choose another `output`, or empty it yourself",
        )
    view = scope.view(site, dbt, health)
    output.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=output.parent, prefix=".enlightenviz-") as temporary:
        # The new site takes the old one's place only when it is whole.
        new = Path(temporary) / "site"
        _pages(config, view, dbt, new)
        new.chmod(0o755)
        if output.exists():
            output.rename(Path(temporary) / "old")
        new.rename(output)
    return Written(output, site.login, len(view.exposures), len(view.tables), view.left_out)


def _pages(config: Config, view: View, dbt: Dbt, new: Path) -> None:
    with as_file(files("enlightenviz") / "static") as static:
        shutil.copytree(static, new)
    (new / _MARK).write_text("Built by EnlightenViz, which replaces this directory.\n")
    templates = Environment(
        loader=PackageLoader("enlightenviz"),
        autoescape=True,
        undefined=StrictUndefined,
        trim_blocks=True,
        lstrip_blocks=True,
    )
    templates.filters |= {"prose": prose, "moment": _moment, "summary": health.summary}
    templates.globals |= {
        "site_title": config.title,
        "view": view,
        "has_catalog": dbt.has_catalog,
        "generator": Markup(check.generator(login=view.login)),  # noqa: S704
        "generated_at": dbt.generated_at[:16].replace("T", " "),
    }

    page = _Page(templates, new, check.declared(login=view.login))
    page.same("index.html", data.index(view, config.title, dbt))
    page("portal.html", "index.html")
    page("tables.html", "tables.html")
    page("health.html", "health.html")
    names = {i: item.name for i, item in view.tables.items()}
    names |= {exposure.id: exposure.title for exposure in view.exposures.values()}
    boards = {exposure.id for exposure in view.exposures.values()}
    kinds = {i: table.kind for i, table in view.tables.items()} | dict.fromkeys(boards, "board")
    for table in view.tables.values():
        drawing = lineage.draw(table.id, view.parents, view.children, names, boards)
        projects = [p for p in view.projects if table.id in view.tables_of[p.id]]
        page(
            "table.html",
            view.pages[table.id],
            data.table(view, table),
            table=table,
            drawing=drawing,
            projects=projects,
            names=names,
            kinds=kinds,
        )
    page("search.html", "search.html", entries=_entries(view, kinds))
    if view.metrics:
        page("metrics.html", "metrics.html")
        _metrics(view, names, kinds, page)
    for project in view.projects:
        for chosen in project.boards:
            _board(chosen, project, view, new, page)


@dataclass(frozen=True)
class _Page:
    templates: Environment
    site: Path
    generator: str

    def __call__(
        self, template: str, address: str, same: data.Json | None = None, **values: object
    ) -> None:
        """Write a page, and the `same` as JSON. What the lists show is in the index."""
        path = self.site / address
        path.parent.mkdir(exist_ok=True)
        html = self.templates.get_template(template).render(
            root="../" * address.count("/"),
            data=data.address(address if same else "index.html"),
            **values,
        )
        path.write_text(html, encoding="utf-8")
        if same:
            self.same(address, same)

    def same(self, address: str, same: data.Json) -> None:
        text = json.dumps({"generator": self.generator, **same}, ensure_ascii=False, indent=1)
        # The same to who reads JSON, and no markup to a browser that takes the file for a page.
        text = text.replace("<", "\\u003c")
        (self.site / data.address(address)).write_text(f"{text}\n", encoding="utf-8")


@dataclass(frozen=True)
class _Entry:
    """What the search knows about a page."""

    name: str
    kind: str
    page: str
    description: str
    columns: tuple[str, ...] = ()


def _entries(view: View, kinds: Mapping[str, str]) -> list[_Entry]:
    entries = [
        _Entry(
            table.name,
            kinds[i],
            view.pages[i],
            table.description,
            tuple(column.name for column in table.columns),
        )
        for i, table in view.tables.items()
    ]
    entries += [
        _Entry(found.title, "board", view.pages[found.id], found.description)
        for found in view.exposures.values()
    ]
    entries += [
        # By either of its names.
        _Entry(f"{m.title} ({m.name})", "metric", view.pages[i], m.description)
        for i, m in view.metrics.items()
    ]
    return sorted(entries, key=lambda entry: (entry.name.lower(), entry.page))


def _metrics(view: View, names: Mapping[str, str], kinds: Mapping[str, str], page: "_Page") -> None:
    """Draw each metric at the end of the path of its tables."""
    names = {**names, **{metric.id: metric.title for metric in view.metrics.values()}}
    kinds = {**kinds, **dict.fromkeys(view.metrics, "metric")}
    parents = {i: list(found) for i, found in view.parents.items()}
    children = {i: list(found) for i, found in view.children.items()}
    for metric in view.metrics.values():
        parents[metric.id] = [i for i in (*metric.inputs, *metric.tables) if i in names]
        for parent in parents[metric.id]:
            children.setdefault(parent, []).append(metric.id)
    for metric in view.metrics.values():
        page(
            "metric.html",
            view.pages[metric.id],
            data.metric(view, metric),
            metric=metric,
            drawing=lineage.draw(metric.id, parents, children, names, ()),
            projects=[p for p in view.projects if metric.id in view.metrics_of[p.id]],
            names=names,
            kinds=kinds,
        )


def _board(chosen: Board, project: Project, view: View, new: Path, page: "_Page") -> None:
    exposure = view.exposures[chosen.name]
    address = view.pages[exposure.id]
    slug = Path(address).stem
    (new / "drawings").mkdir(exist_ok=True)
    variants = {"light": chosen.drawing, "dark": chosen.dark, "phone": chosen.phone}
    frames = {name: board.read(path) for name, path in variants.items() if path}
    for name, drawing in frames.items():
        (new / "drawings" / f"{slug}.{name}.html").write_text(
            board.isolated(drawing, f"../{address}", check.generator(login=view.login)),
            encoding="utf-8",
        )
    (new / "boards").mkdir(exist_ok=True)
    (new / "boards" / f"{slug}.css").write_text(_frame_css(frames), encoding="utf-8")
    boards = {e.address: Path(view.pages[e.id]).name for e in view.exposures.values() if e.address}
    page(
        "board.html",
        address,
        data.board(view, exposure, frames["light"].drawn_at),
        boards=boards,
        exposure=exposure,
        project=project,
        frames=frames,
        slug=slug,
    )


def _frame_css(frames: Mapping[str, board.Drawing]) -> str:
    """Fit each frame to its drawing, which scales as a picture does: its proportion is enough."""
    light = frames["light"]
    rules = [f":root{{--page:{max(light.width, 1012):g}px}}"]
    rules += [
        f".board .{name}{{aspect-ratio:{d.width:g}/{d.height:g};max-width:{d.width:g}px}}"
        for name, d in frames.items()
    ]
    # Under this width its text is too small to read, so it scrolls sideways instead.
    wide = ".board .light,.board .dark"
    rules.append(f"{wide}{{min-width:{min(light.width, 720):g}px}}")
    if "dark" in frames:
        show_dark = ".board .light{display:none}.board .dark{display:block}"
        rules.append(f"@media(prefers-color-scheme:dark){{{show_dark}}}")
    small = f"{wide}{{min-width:{light.width:g}px}}"
    if "phone" in frames:
        small = f"{wide}{{display:none}}.board .phone{{display:block}}"
    rules.append(f"@media(max-width:600px){{{small}}}")
    return "\n".join(rules) + "\n"


def prose(text: str) -> Markup:
    """A description of dbt's: paragraphs and `code`. All the rest is shown as it was written."""
    paragraphs = re.split(r"\n\s*\n", text.strip()) if text.strip() else []
    return Markup("").join(Markup("<p>{}</p>").format(_code(p)) for p in paragraphs)


def _moment(time: datetime) -> Markup:
    return Markup("<time>{}</time>").format(f"{time:%Y-%m-%d %H:%M} UTC")


def _code(text: str) -> Markup:
    # Every second part is what was between two backticks.
    return Markup("").join(
        Markup("<code>{}</code>").format(part) if n % 2 else escape(part)
        for n, part in enumerate(re.split(r"`([^`]+)`", text))
    )

"""The pages: what each site may show, and the files it is made of."""

import re
import shutil
import tempfile
from collections import defaultdict
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from importlib.resources import as_file, files
from pathlib import Path

from jinja2 import Environment, PackageLoader, StrictUndefined
from markupsafe import Markup, escape

from enlightenviz import board, lineage
from enlightenviz.config import Board, Config, Project, Site
from enlightenviz.dbt import Dbt, Exposure, Table
from enlightenviz.errors import BuildError

# Marks a directory as ours, so that a build never deletes anything else.
_MARK = ".enlightenviz"


@dataclass(frozen=True)
class Written:
    output: Path
    boards: int
    tables: int
    left_out: tuple[str, ...]


@dataclass(frozen=True)
class _View:
    """What one site shows. Pages are written from this alone, never from all that dbt has."""

    projects: tuple[Project, ...]
    tables: Mapping[str, Table]
    # Table ids by project id.
    tables_of: Mapping[str, tuple[str, ...]]
    exposures: Mapping[str, Exposure]
    parents: Mapping[str, tuple[str, ...]]
    children: Mapping[str, tuple[str, ...]]
    # How many tables each table or board reads that this site does not show.
    unseen: Mapping[str, int]
    # The address of each page from the root of the site, by table or exposure id.
    pages: Mapping[str, str]
    # Boards that read its tables and are not in it: for who builds, never for a page.
    left_out: tuple[str, ...]


def build(config: Config, dbt: Dbt) -> list[Written]:
    return [_write(config, site, dbt) for site in config.sites]


def _view(site: Site, dbt: Dbt) -> _View:
    tables_of = {project.id: _tables_of(project, dbt) for project in site.projects}
    shown = {table_id for ids in tables_of.values() for table_id in ids}
    tables = {i: table for i, table in dbt.tables.items() if i in shown}
    exposures = {b.name: _exposure(b, dbt) for project in site.projects for b in project.boards}

    reads = {table.id: table.parents for table in tables.values()}
    reads |= {exposure.id: exposure.parents for exposure in exposures.values()}
    parents = {i: tuple(p for p in found if p in shown) for i, found in reads.items()}
    children: dict[str, list[str]] = defaultdict(list)
    for item, found in parents.items():
        for parent in found:
            children[parent].append(item)
    unseen = {i: sum(p in dbt.tables and p not in shown for p in reads[i]) for i in reads}
    files_of = {
        "tables": {table.id: table.name for table in tables.values()},
        "boards": {exposure.id: exposure.name for exposure in exposures.values()},
    }
    used = {variant for p in site.projects for b in p.boards for variant in _stems(b)}
    left_out = [
        exposure.name
        for exposure in dbt.exposures.values()
        if exposure.name not in exposures
        and exposure.name not in used
        and shown.intersection(exposure.parents)
    ]
    return _View(
        projects=site.projects,
        tables=tables,
        tables_of=tables_of,
        exposures=exposures,
        parents=parents,
        children={i: tuple(found) for i, found in children.items()},
        unseen=unseen,
        pages={i: page for d, names in files_of.items() for i, page in _addresses(d, names)},
        left_out=tuple(sorted(left_out)),
    )


def _stems(chosen: Board) -> list[str]:
    return [path.stem for path in (chosen.dark, chosen.phone) if path]


def _tables_of(project: Project, dbt: Dbt) -> tuple[str, ...]:
    """The tables and sources declared under the project's paths, and the sources they read."""
    found: dict[str, None] = {}
    for path in project.paths:
        inside = [t for t in dbt.tables.values() if t.path and t.path.is_relative_to(path)]
        if not inside:
            raise BuildError(
                f"project {project.id}",
                f"there is no table under `{path}`",
                "write the path from the root of the dbt project, such as models/marts",
            )
        found |= dict.fromkeys(table.id for table in inside)
    for table_id in tuple(found):
        parents = dbt.tables[table_id].parents
        found |= dict.fromkeys(
            p for p in parents if p in dbt.tables and dbt.tables[p].kind == "source"
        )
    return tuple(sorted(found, key=lambda i: dbt.tables[i].name))


def _exposure(chosen: Board, dbt: Dbt) -> Exposure:
    if chosen.name not in dbt.exposures:
        raise BuildError(
            f"board {chosen.name}",
            "dbt has no exposure with this name",
            "run `dct exposures` and then `dbt docs generate`",
        )
    return dbt.exposures[chosen.name]


def _addresses(directory: str, names: Mapping[str, str]) -> Iterable[tuple[str, str]]:
    taken: dict[str, str] = {}
    for item, name in names.items():
        slug = re.sub(r"[^\w.-]", "-", name, flags=re.ASCII)
        # Some file systems take Orders and orders for the same file.
        if slug.lower() in taken:
            raise BuildError(
                directory,
                f"`{name}` and `{taken[slug.lower()]}` would be the same page",
                "rename one, or leave one out of the site",
            )
        taken[slug.lower()] = name
        yield item, f"{directory}/{slug}.html"


def _write(config: Config, site: Site, dbt: Dbt) -> Written:
    output = site.output
    if output.exists() and not (output / _MARK).is_file() and any(output.iterdir()):
        raise BuildError(
            str(output),
            "the directory has files that EnlightenViz did not write, and a build replaces it",
            "choose another `output`, or empty it yourself",
        )
    view = _view(site, dbt)
    output.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=output.parent, prefix=".enlightenviz-") as temporary:
        # The new site takes the old one's place only when it is whole.
        new = Path(temporary) / "site"
        _pages(config, view, dbt, new)
        new.chmod(0o755)
        if output.exists():
            output.rename(Path(temporary) / "old")
        new.rename(output)
    return Written(output, len(view.exposures), len(view.tables), view.left_out)


def _pages(config: Config, view: _View, dbt: Dbt, new: Path) -> None:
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
    templates.filters["prose"] = prose
    templates.globals |= {
        "site_title": config.title,
        "view": view,
        "has_catalog": dbt.has_catalog,
        "generated_at": dbt.generated_at[:16].replace("T", " "),
    }

    page = _Page(templates, new)
    page("portal.html", "index.html")
    page("tables.html", "tables.html")
    names = {i: item.name for i, item in view.tables.items()}
    names |= {exposure.id: exposure.title for exposure in view.exposures.values()}
    boards = {exposure.id for exposure in view.exposures.values()}
    for table in view.tables.values():
        drawing = lineage.draw(table.id, view.parents, view.children, names, boards)
        projects = [p for p in view.projects if table.id in view.tables_of[p.id]]
        page(
            "table.html",
            view.pages[table.id],
            table=table,
            drawing=drawing,
            projects=projects,
            names=names,
        )
    for project in view.projects:
        for chosen in project.boards:
            _board(chosen, project, view, new, page)


@dataclass(frozen=True)
class _Page:
    templates: Environment
    site: Path

    def __call__(self, template: str, address: str, **values: object) -> None:
        path = self.site / address
        path.parent.mkdir(exist_ok=True)
        root = "../" * address.count("/")
        html = self.templates.get_template(template).render(root=root, **values)
        path.write_text(html, encoding="utf-8")


def _board(chosen: Board, project: Project, view: _View, new: Path, page: "_Page") -> None:
    exposure = view.exposures[chosen.name]
    address = view.pages[exposure.id]
    slug = Path(address).stem
    (new / "drawings").mkdir(exist_ok=True)
    variants = {"light": chosen.drawing, "dark": chosen.dark, "phone": chosen.phone}
    frames = {name: board.read(path) for name, path in variants.items() if path}
    for name, drawing in frames.items():
        (new / "drawings" / f"{slug}.{name}.html").write_text(
            board.isolated(drawing, f"../{address}"), encoding="utf-8"
        )
    (new / "boards").mkdir(exist_ok=True)
    (new / "boards" / f"{slug}.css").write_text(_frame_css(frames), encoding="utf-8")
    page("board.html", address, exposure=exposure, project=project, frames=frames, slug=slug)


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


def _code(text: str) -> Markup:
    # Every second part is what was between two backticks.
    return Markup("").join(
        Markup("<code>{}</code>").format(part) if n % 2 else escape(part)
        for n, part in enumerate(re.split(r"`([^`]+)`", text))
    )

"""What one site may show. A page is written from this alone, never from all that dbt has."""

import re
from collections import Counter, defaultdict
from collections.abc import Iterable, Mapping
from dataclasses import dataclass, replace

from enlightenviz import health
from enlightenviz.config import Board, Project, Site
from enlightenviz.dbt import Check, Dbt, Exposure, Owner, Table
from enlightenviz.errors import BuildError
from enlightenviz.health import Health
from enlightenviz.metrics import Metric


@dataclass(frozen=True)
class Problem:
    state: str
    what: str
    # The ids of the tables where it is.
    tables: tuple[str, ...]


@dataclass(frozen=True)
class ProjectHealth:
    headline: str
    state: str
    # What was looked at, and how many are in each state.
    parts: Mapping[str, Counter[str]]
    problems: tuple[Problem, ...]


@dataclass(frozen=True)
class View:
    login: bool
    show: frozenset[str]
    projects: tuple[Project, ...]
    tables: Mapping[str, Table]
    # Table ids by project id.
    tables_of: Mapping[str, tuple[str, ...]]
    exposures: Mapping[str, Exposure]
    parents: Mapping[str, tuple[str, ...]]
    children: Mapping[str, tuple[str, ...]]
    # How many tables each table or board reads that this site does not show.
    unseen: Mapping[str, int]
    # By the id of each table, board and metric: its name in dbt, and the address of its page
    # from the root of the site.
    names: Mapping[str, str]
    pages: Mapping[str, str]
    metrics: Mapping[str, Metric]
    # Metric ids by project id, and by the id of each table behind them.
    metrics_of: Mapping[str, tuple[str, ...]]
    metrics_on: Mapping[str, tuple[str, ...]]
    unseen_metrics: int
    # By table id. A test that also reads a table out of the site is only counted.
    checks: Mapping[str, tuple[Check, ...]]
    unseen_checks: int
    # Holds the results of these tables and tests, and no others.
    health: Health
    # By project id. Empty when dbt left no results.
    health_of: Mapping[str, ProjectHealth]
    # Boards that read its tables and are not in it: for who builds, never for a page.
    left_out: tuple[str, ...]

    def hides_sql(self, table: Table) -> bool:
        """Say whether the site asked for the SQL, and this one names something not shown."""
        return "sql" in self.show and not table.sql and table.kind not in {"source", "seed"}


def view(site: Site, dbt: Dbt, everything: Health) -> View:
    tables_of = {project.id: _tables_of(project, dbt) for project in site.projects}
    shown = {table_id for ids in tables_of.values() for table_id in ids}
    tables = {i: _allowed(t, site, shown) for i, t in dbt.tables.items() if i in shown}
    exposures = {
        b.name: _exposure(b, site, dbt) for project in site.projects for b in project.boards
    }

    reads = {table.id: table.parents for table in tables.values()}
    reads |= {exposure.id: exposure.parents for exposure in exposures.values()}
    parents = {i: tuple(p for p in found if p in shown) for i, found in reads.items()}
    children: dict[str, list[str]] = defaultdict(list)
    for item, found in parents.items():
        for parent in found:
            children[parent].append(item)
    unseen = {i: sum(p in dbt.tables and p not in shown for p in reads[i]) for i in reads}
    metrics = _metrics(site, dbt, shown)
    files_of = {
        "tables": {table.id: table.name for table in tables.values()},
        "boards": {exposure.id: exposure.name for exposure in exposures.values()},
        "metrics": {metric.id: metric.name for metric in metrics.values()},
    }
    used = {variant for p in site.projects for b in p.boards for variant in _stems(b)}
    left_out = [
        exposure.name
        for exposure in dbt.exposures.values()
        if exposure.name not in exposures
        and exposure.name not in used
        and shown.intersection(exposure.parents)
    ]
    checks, unseen_checks = _checks(dbt, shown)
    ids = shown | {check.id for found in checks.values() for check in found}
    seen = replace(
        everything,
        results={i: result for i, result in everything.results.items() if i in ids},
        freshness={i: found for i, found in everything.freshness.items() if i in ids},
    )
    health_of = {}
    if seen.results or seen.freshness:
        health_of = {p: _project_health(found, checks, seen) for p, found in tables_of.items()}
    return View(
        login=site.login,
        show=site.show,
        projects=site.projects,
        tables=tables,
        tables_of=tables_of,
        exposures=exposures,
        parents=parents,
        children={i: tuple(found) for i, found in children.items()},
        unseen=unseen,
        names={i: name for names in files_of.values() for i, name in names.items()},
        pages={i: page for d, names in files_of.items() for i, page in _addresses(d, names)},
        metrics=metrics,
        metrics_of={
            p: _named(metrics, (m for m in metrics.values() if m.every_table.intersection(found)))
            for p, found in tables_of.items()
        },
        metrics_on={
            i: _named(metrics, (m for m in metrics.values() if i in m.every_table)) for i in shown
        },
        unseen_metrics=sum(
            metric.id not in metrics and bool(metric.every_table & shown)
            for metric in dbt.metrics.values()
        ),
        checks=checks,
        unseen_checks=unseen_checks,
        health=seen,
        health_of=health_of,
        left_out=tuple(sorted(left_out)),
    )


def _checks(dbt: Dbt, shown: set[str]) -> tuple[dict[str, tuple[Check, ...]], int]:
    found: dict[str, list[Check]] = defaultdict(list)
    unseen = 0
    for check in dbt.checks:
        if check.on in shown:
            found[str(check.on)].append(check)
        elif check.on is None and check.tables and shown.issuperset(check.tables):
            for table_id in check.tables:
                found[table_id].append(check)
        elif shown.intersection(check.tables):
            unseen += 1
    return {i: tuple(sorted(c, key=lambda c: (c.name, c.id))) for i, c in found.items()}, unseen


def _project_health(
    tables: Iterable[str], checks: Mapping[str, tuple[Check, ...]], seen: Health
) -> ProjectHealth:
    problems: list[Problem] = []
    states: dict[str, list[str]] = {"Tables": [], "Tests": [], "Sources": []}
    asked: dict[str, tuple[Check, list[str]]] = {}
    for table_id in tables:
        if built := seen.results.get(table_id):
            states["Tables"].append(built.state)
            problems.append(Problem(built.state, "dbt did not build it", (table_id,)))
        if fresh := seen.freshness.get(table_id):
            states["Sources"].append(fresh.state)
            what = "dbt could not read its age"
            if fresh.newest:
                what = f"its newest row was {fresh.age} old, over the limit set in dbt"
            problems.append(Problem(fresh.state, what, (table_id,)))
        for check in checks.get(table_id, ()):
            asked.setdefault(check.id, (check, []))[1].append(table_id)
    for check, where in asked.values() if seen.results else ():
        result = seen.results.get(check.id)
        state = result.state if result else health.NOT_RUN
        states["Tests"].append(state)
        rows = (
            f": {result.rows} row{'s' if result.rows > 1 else ''}" if result and result.rows else ""
        )
        on = f" on {check.column}" if check.column else ""
        problems.append(Problem(state, f"{check.name}{on}{rows}", tuple(where)))
    every = [state for found in states.values() for state in found]
    bad = [p for p in problems if p.state in {health.FAILED, health.WARNING}]
    if bad:
        headline = health.summary(Counter(p.state for p in bad))
    else:
        headline = "nothing failed" if health.OK in every else "nothing ran"
    return ProjectHealth(
        headline=headline,
        state=health.worst(every),
        parts={name: Counter(found) for name, found in states.items() if found},
        problems=tuple(sorted(bad, key=lambda p: p.state != health.FAILED)),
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


def _metrics(site: Site, dbt: Dbt, shown: set[str]) -> dict[str, Metric]:
    """Keep the metrics whose tables are all in the site. A metric needs no line of its own."""
    known = frozenset().union(*(dbt.entities.get(table_id, frozenset()) for table_id in shown))
    return {
        metric.id: replace(
            metric,
            # A filter may name the key of a table that is not shown.
            definition=metric.definition if "sql" in site.show and metric.entities <= known else "",
        )
        for metric in dbt.metrics.values()
        if metric.every_table and metric.every_table <= shown
    }


def _named(metrics: Mapping[str, Metric], chosen: Iterable[Metric]) -> tuple[str, ...]:
    return tuple(sorted((metric.id for metric in chosen), key=lambda i: metrics[i].title.lower()))


def _allowed(table: Table, site: Site, shown: set[str]) -> Table:
    """Leave out what the site did not ask for, and any SQL that names what it does not show."""
    named = shown.issuperset(table.parents)
    return replace(
        table,
        path=table.path if "paths" in site.show else None,
        owner=_without_email(table.owner, site),
        sql=table.sql if "sql" in site.show and named else "",
    )


def _without_email(owner: Owner | None, site: Site) -> Owner | None:
    if owner is None or "emails" in site.show:
        return owner
    return Owner(owner.name, "") if owner.name else None


def _exposure(chosen: Board, site: Site, dbt: Dbt) -> Exposure:
    if chosen.name not in dbt.exposures:
        raise BuildError(
            f"board {chosen.name}",
            "dbt has no exposure with this name",
            "run `dct exposures` and then `dbt docs generate`",
        )
    exposure = dbt.exposures[chosen.name]
    return replace(exposure, owner=_without_email(exposure.owner, site))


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

"""The site as JSON: for each page, a file with what the page shows, for whoever is not a person.

It is made from the same `View` as the pages, so it can show nothing that they do not. An
address is always from the root of the site.
"""

from collections.abc import Iterable
from datetime import datetime
from typing import Any

from enlightenviz.config import Project
from enlightenviz.dbt import Check, Dbt, Exposure, Owner, Table
from enlightenviz.health import NOT_RUN, Freshness, Result
from enlightenviz.metrics import Metric
from enlightenviz.scope import View

Json = dict[str, Any]


def address(page: str) -> str:
    return page.removesuffix(".html") + ".json"


def index(view: View, title: str, dbt: Dbt) -> Json:
    return {
        "title": title,
        "generated_at": dbt.generated_at,
        "has_catalog": dbt.has_catalog,
        "projects": [_project(view, project) for project in view.projects],
        "health": {
            "command": view.health.command or None,
            "ran_at": _time(view.health.ran_at),
            "sources_checked_at": _time(view.health.checked_at),
            "missing": view.health.missing or None,
            "tests_left_out": view.unseen_checks,
        },
        "metrics_left_out": view.unseen_metrics,
    }


def table(view: View, one: Table) -> Json:
    health = view.health
    return {
        "name": one.name,
        "kind": one.kind,
        "description": one.description,
        "owner": _owner(one.owner),
        "path": str(one.path) if one.path else None,
        "sql": one.sql or None,
        "sql_left_out": view.hides_sql(one),
        "columns": [
            {
                "name": column.name,
                "type": column.type,
                "description": column.description,
                "tests": list(column.tests),
            }
            for column in one.columns
        ],
        "reads": _links(view, view.parents[one.id]),
        "reads_left_out": view.unseen[one.id],
        "read_by": _links(view, view.children.get(one.id, ())),
        "metrics": _links(view, view.metrics_on[one.id]),
        "health": {
            "built": _state(health.results.get(one.id)),
            "source": _freshness(health.freshness.get(one.id)),
            "tests": [_check(view, check) for check in view.checks.get(one.id, ())],
        },
    }


def metric(view: View, one: Metric) -> Json:
    return {
        "name": one.name,
        "title": one.title,
        "type": one.type,
        "description": one.description,
        "definition": one.definition or None,
        "metrics": _links(view, (i for i in one.inputs if i in view.metrics)),
        "tables": _links(view, one.tables),
        "every_table": _links(view, sorted(one.every_table)),
    }


def board(view: View, one: Exposure, drawn_at: datetime) -> Json:
    return {
        "name": one.name,
        "title": one.title,
        "description": one.description,
        "owner": _owner(one.owner),
        "drawn_at": _time(drawn_at),
        "reads": _links(view, view.parents[one.id]),
        "reads_left_out": view.unseen[one.id],
    }


def _project(view: View, project: Project) -> Json:
    found = view.health_of.get(project.id)
    return {
        "id": project.id,
        "title": project.title,
        "question": project.question,
        "boards": _links(view, (view.exposures[chosen.name].id for chosen in project.boards)),
        "tables": _links(view, view.tables_of[project.id]),
        "metrics": _links(view, view.metrics_of[project.id]),
        "health": found
        and {
            "state": found.state,
            "counts": {name.lower(): counted for name, counted in found.parts.items()},
            "problems": [
                {
                    "state": problem.state,
                    "what": problem.what,
                    "tables": _links(view, problem.tables),
                }
                for problem in found.problems
            ],
        },
    }


def _links(view: View, ids: Iterable[str]) -> list[Json]:
    return [{"name": view.names[i], "data": address(view.pages[i])} for i in ids]


def _check(view: View, check: Check) -> Json:
    result = view.health.results.get(check.id)
    return {
        "name": check.name,
        "column": check.column,
        "state": result.state if result else NOT_RUN,
        "rows": result.rows if result else None,
    }


def _state(result: Result | None) -> str | None:
    return result.state if result else None


def _freshness(found: Freshness | None) -> Json | None:
    if found is None:
        return None
    return {"state": found.state, "newest": _time(found.newest), "age": found.age or None}


def _owner(owner: Owner | None) -> Json | None:
    if owner is None:
        return None
    return {"name": owner.name or None, "email": owner.email or None}


def _time(time: datetime | None) -> str | None:
    return time.isoformat() if time else None

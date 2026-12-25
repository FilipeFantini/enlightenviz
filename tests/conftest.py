"""A small dbt project, written the way dbt 1.12 and dbt Charts 1.0.0 write theirs."""

import json
import sys
from pathlib import Path
from typing import Any

import pytest

from enlightenviz import cli

BOARD = """
<!DOCTYPE html>
<html lang="en">
<head>
<title>{title}</title></head><body>
<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 9 9" width="9" height="9"></svg>
<svg width="{width}" height="{height}" viewBox="0 0 {width} {height}"
 data-rendered-at="2026-12-25T15:00:40Z" data-x="a > b"><text>{title}</text></svg>
</body></html>
"""

CONFIG = """
[[project]]
id = "finance"
title = "Finance"
question = "How much?"
paths = ["models/finance"]

[[project.board]]
name = "revenue"
drawing = "renders/revenue.html"
dark = "renders/revenue_dark.html"

[[project]]
id = "people"
title = "Payroll"
question = "Who earns what?"
paths = ["models/people"]

[[project.board]]
name = "salaries"
drawing = "renders/salaries.html"

[[site]]
output = "dist/public"
login = false
projects = ["finance"]

[[site]]
output = "dist/internal"
login = true
projects = "all"
"""


class DbtProject:
    """Files on disk that a test can change before it builds."""

    def __init__(self, root: Path) -> None:
        self.root = root
        self.config = root / "enlightenviz.toml"
        self.config.write_text(CONFIG)
        self.manifest: dict[str, Any] = {
            "metadata": {
                "dbt_schema_version": "https://schemas.getdbt.com/dbt/manifest/v12.json",
                "generated_at": "2026-12-25T14:59:45.131214Z",
                "project_name": "shop",
            },
            "nodes": {},
            "sources": {},
            "exposures": {},
            "unit_tests": {},
            "groups": {},
            "metrics": {},
            "semantic_models": {},
        }
        self.results: dict[str, Any] | None = {
            "metadata": {
                "dbt_schema_version": "https://schemas.getdbt.com/dbt/run-results/v6.json",
                "generated_at": "2026-12-25T18:15:32.629086Z",
            },
            "args": {"which": "build"},
            "results": [],
        }
        self.freshness: dict[str, Any] | None = None
        self.catalog: dict[str, Any] | None = {
            "metadata": {"dbt_schema_version": "https://schemas.getdbt.com/dbt/catalog/v1.json"},
            "nodes": {},
            "sources": {},
        }
        self.source("erp", "invoices")
        self.source("hr", "contracts")
        self.model("stg_invoices", "finance", ["source.shop.erp.invoices"])
        self.model("fct_revenue", "finance", ["model.shop.stg_invoices", "model.shop.dim_employee"])
        self.model("dim_employee", "people", ["source.shop.hr.contracts"])
        self.exposure("revenue", ["model.shop.fct_revenue", "model.shop.dim_employee"])
        self.exposure("salaries", ["model.shop.dim_employee"])
        for name in ("revenue", "revenue_dark", "salaries"):
            self.board(name)

    def model(
        self, name: str, directory: str, parents: list[str], *, package: str = "shop"
    ) -> dict[str, Any]:
        node = {
            "unique_id": f"model.{package}.{name}",
            "name": name,
            "resource_type": "model",
            "package_name": package,
            "original_file_path": f"models/{directory}/{name}.sql",
            "config": {"materialized": "table", "meta": {}},
            "group": None,
            "raw_code": "select 1\n" + "\n".join(f"-- {parent}" for parent in parents),
            "description": f"About {name}.",
            "columns": {},
            "depends_on": {"macros": [], "nodes": parents},
        }
        self.manifest["nodes"][node["unique_id"]] = node
        return node

    def source(self, source: str, name: str, *, file: str = "models/sources.yml") -> None:
        unique_id = f"source.shop.{source}.{name}"
        self.manifest["sources"][unique_id] = {
            "unique_id": unique_id,
            "source_name": source,
            "name": name,
            "resource_type": "source",
            "package_name": "shop",
            "original_file_path": file,
            "config": {"meta": {}},
            "description": "",
            "columns": {},
        }

    def exposure(self, name: str, parents: list[str], *, board: str | None = None) -> None:
        meta = {"dbt_charts": {"board": board or f"charts/{name}.yml", "queries": {}}}
        self.manifest["exposures"][f"exposure.shop.{name}"] = {
            "unique_id": f"exposure.shop.{name}",
            "name": name,
            "label": name.title(),
            "owner": {"name": "Finance", "email": None},
            "description": "",
            "depends_on": {"macros": [], "nodes": parents},
            "config": {"enabled": True, "tags": [], "meta": meta},
        }

    def check(
        self,
        name: str,
        tables: list[str],
        *,
        on: str | None = None,
        column: str | None = None,
        full_name: str = "",
    ) -> str:
        """Add a test. Generic if `on` a table; otherwise a query, which has no `attached_node`."""
        unique_id = f"test.shop.{full_name or name}"
        node: dict[str, Any] = {
            "unique_id": unique_id,
            "name": full_name or name,
            "resource_type": "test",
            "depends_on": {"macros": [], "nodes": tables},
        }
        if on:
            node |= {"attached_node": on, "column_name": column, "test_metadata": {"name": name}}
        self.manifest["nodes"][unique_id] = node
        return unique_id

    def result(self, unique_id: str, status: str, failures: int | None = None) -> None:
        assert self.results is not None
        self.results["results"].append(
            {"unique_id": unique_id, "status": status, "failures": failures, "message": "SECRET"}
        )

    def fresh(self, *results: dict[str, Any]) -> None:
        self.freshness = {
            "metadata": {
                "dbt_schema_version": "https://schemas.getdbt.com/dbt/sources/v3.json",
                "generated_at": "2026-12-25T18:15:36Z",
            },
            "results": list(results),
        }

    def board(self, name: str, *, width: float = 1012, height: float = 1032.5) -> Path:
        path = self.root / "renders" / f"{name}.html"
        path.parent.mkdir(exist_ok=True)
        path.write_text(BOARD.format(title=name.title(), width=width, height=height))
        return path

    def write(self) -> None:
        target = self.root / "target"
        target.mkdir(exist_ok=True)
        (target / "manifest.json").write_text(json.dumps(self.manifest))
        for name, content in {
            "catalog": self.catalog,
            "run_results": self.results,
            "sources": self.freshness,
        }.items():
            if content is not None:
                (target / f"{name}.json").write_text(json.dumps(content))


def run(project: DbtProject, monkeypatch: pytest.MonkeyPatch) -> int:
    project.write()
    monkeypatch.setattr(sys, "argv", ["enlightenviz", "build", "--config", str(project.config)])
    return cli.main()


@pytest.fixture
def project(tmp_path: Path) -> DbtProject:
    return DbtProject(tmp_path)

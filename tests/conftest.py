"""A small dbt project, written the way dbt 1.12 and dbt Charts 1.0.0 write theirs."""

import json
from pathlib import Path
from typing import Any

import pytest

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
projects = ["finance"]

[[site]]
output = "dist/internal"
projects = ["finance", "people"]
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
        }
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
            "config": {"materialized": "table"},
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
            "description": "",
            "columns": {},
        }

    def exposure(self, name: str, parents: list[str]) -> None:
        self.manifest["exposures"][f"exposure.shop.{name}"] = {
            "unique_id": f"exposure.shop.{name}",
            "name": name,
            "label": name.title(),
            "description": "",
            "depends_on": {"macros": [], "nodes": parents},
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
        if self.catalog is not None:
            (target / "catalog.json").write_text(json.dumps(self.catalog))


@pytest.fixture
def project(tmp_path: Path) -> DbtProject:
    return DbtProject(tmp_path)

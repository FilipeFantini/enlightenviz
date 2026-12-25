import json
import re
import sys
from pathlib import Path
from typing import Any

import pytest
from conftest import DbtProject, run

from enlightenviz import cli

PUBLIC = "dist/public"
REVENUE = "model.shop.fct_revenue"


def read(path: Path) -> dict[str, Any]:
    found: dict[str, Any] = json.loads(path.read_text())
    return found


def test_each_page_names_the_file_with_its_data(
    project: DbtProject, monkeypatch: pytest.MonkeyPatch
) -> None:
    assert run(project, monkeypatch) == 0
    for site in ("public", "internal"):
        root = project.root / "dist" / site
        reached = set()
        for page in root.rglob("*.html"):
            if page.parent.name == "drawings":
                continue
            named = re.findall(
                r'<link rel="alternate" href="([^"]+)" type="application/json">', page.read_text()
            )
            assert len(named) == 1
            reached.add((page.parent / named[0]).resolve())
        assert reached == {path.resolve() for path in root.rglob("*.json")}


def test_the_index_leads_to_everything_in_the_site(
    project: DbtProject, monkeypatch: pytest.MonkeyPatch
) -> None:
    assert run(project, monkeypatch) == 0
    root = project.root / "dist/internal"
    index = read(root / "index.json")
    listed = {
        link["data"]
        for found in index["projects"]
        for link in found["boards"] + found["tables"] + found["metrics"]
    }
    files = {str(path.relative_to(root)) for path in root.rglob("*.json")}
    assert listed == files - {"index.json"}
    assert index["generator"] == "EnlightenViz, login=true"


def test_a_table_has_in_its_data_what_its_page_shows(
    project: DbtProject, monkeypatch: pytest.MonkeyPatch
) -> None:
    project.manifest["nodes"][REVENUE]["columns"] = {
        "amount": {"name": "amount", "description": "In euros.", "data_type": "numeric"}
    }
    failed = project.check("not_null", [REVENUE], on=REVENUE, column="amount")
    project.check("unique", [REVENUE], on=REVENUE, column="amount")
    project.result(REVENUE, "success")
    project.result(failed, "fail", 3)
    assert run(project, monkeypatch) == 0
    assert read(project.root / PUBLIC / "tables/fct_revenue.json") == {
        "generator": "EnlightenViz, login=false",
        "name": "fct_revenue",
        "kind": "table",
        "description": "About fct_revenue.",
        "owner": None,
        "path": None,
        "sql": None,
        "sql_left_out": False,
        "columns": [
            {
                "name": "amount",
                "type": "numeric",
                "description": "In euros.",
                "tests": ["not_null", "unique"],
            }
        ],
        "reads": [{"name": "stg_invoices", "data": "tables/stg_invoices.json"}],
        "reads_left_out": 1,
        "read_by": [{"name": "revenue", "data": "boards/revenue.json"}],
        "metrics": [],
        "health": {
            "built": "ok",
            "source": None,
            "tests": [
                {"name": "not_null", "column": "amount", "state": "failed", "rows": 3},
                {"name": "unique", "column": "amount", "state": "not run", "rows": None},
            ],
        },
    }
    finance = read(project.root / PUBLIC / "index.json")["projects"][0]
    assert finance["health"] == {
        "state": "failed",
        "counts": {"tables": {"ok": 1}, "tests": {"failed": 1, "not run": 1}},
        "problems": [
            {
                "state": "failed",
                "what": "not_null on amount: 3 rows",
                "tables": [{"name": "fct_revenue", "data": "tables/fct_revenue.json"}],
            }
        ],
    }


def test_sql_that_is_left_out_is_said_to_be(
    project: DbtProject, monkeypatch: pytest.MonkeyPatch
) -> None:
    text = project.config.read_text()
    project.config.write_text(text.replace("login = false", 'login = false\nshow = ["sql"]'))
    assert run(project, monkeypatch) == 0
    tables = project.root / PUBLIC / "tables"
    # It reads a table of another project.
    assert read(tables / "fct_revenue.json")["sql_left_out"] is True
    assert read(tables / "fct_revenue.json")["sql"] is None
    assert read(tables / "stg_invoices.json")["sql"].startswith("select 1")
    assert read(tables / "erp.invoices.json")["sql_left_out"] is False


def test_a_build_can_answer_in_json(
    project: DbtProject, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    def build() -> tuple[int, dict[str, Any]]:
        project.write()
        given = ["enlightenviz", "build", "--json", "--config", str(project.config)]
        monkeypatch.setattr(sys, "argv", given)
        code = cli.main()
        printed = capsys.readouterr()
        assert printed.err == ""
        return code, json.loads(printed.out)

    code, said = build()
    assert code == 0
    assert said["notes"] == []
    assert said["sites"][0] == {
        "output": str(project.root / PUBLIC),
        "login": False,
        "boards": 1,
        "tables": 3,
    }

    drawing = project.root / "renders/revenue_dark.html"
    drawing.unlink()
    code, said = build()
    assert code == 1
    assert said == {
        "error": {
            "where": str(drawing),
            "problem": "the drawing does not exist",
            "fix": "draw it with `dct render --format html` (tested with dbt Charts 1.0.0)",
        }
    }

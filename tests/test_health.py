import html
import json
import re
from pathlib import Path

import pytest
from conftest import DbtProject, run

from enlightenviz import config, dbt, health, scope
from enlightenviz.errors import BuildError

FCT, STG, HIDDEN = "model.shop.fct_revenue", "model.shop.stg_invoices", "model.shop.dim_employee"
INVOICES = "source.shop.erp.invoices"


def text(project: DbtProject, page: str, site: str = "public") -> str:
    """Give the words of a page, as a reader gets them."""
    content = (project.root / "dist" / site / page).read_text().split("<main", 1)[1]
    return html.unescape(re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", content)))


def test_each_problem_is_named_with_its_table(
    project: DbtProject, monkeypatch: pytest.MonkeyPatch
) -> None:
    project.result(STG, "success")
    project.result(FCT, "error")
    project.result(project.check("unique", [FCT], on=FCT, column="id"), "fail", 3)
    project.result(project.check("open_invoices", [FCT, STG]), "warn", 1)
    project.result(project.check("not_null", [STG], on=STG, column="id"), "pass", 0)
    project.result(project.check("reconciled", [STG]), "skipped")
    project.check("added_since", [STG])
    project.fresh(
        {
            "unique_id": INVOICES,
            "status": "warn",
            "max_loaded_at": "2026-12-23T22:15:36+00:00",
            "snapshotted_at": "2026-12-25T18:15:36+00:00",
            "max_loaded_at_time_ago_in_s": 158400.0,
        }
    )
    assert run(project, monkeypatch) == 0
    page = text(project, "health.html")
    assert "Results of dbt build , 2026-12-25 18:15 UTC" in page
    assert "Tables 1 failed, 1 ok" in page
    # Five have a result, and one was added after the run.
    assert "Tests 1 failed, 1 warning, 2 not run, 1 ok" in page
    assert "Sources 1 warning" in page
    problems = page[page.index("State Where What") :]
    assert "failed fct_revenue dbt did not build it" in problems
    assert "failed fct_revenue unique on id: 3 rows" in problems
    assert "warning fct_revenue , stg_invoices open_invoices: 1 row" in problems
    assert "warning erp.invoices its newest row was 44 hours old, over the limit" in problems
    assert problems.index("unique on id") < problems.index("open_invoices")
    assert "Health : 2 failed, 2 warnings" in text(project, "index.html")
    table = text(project, "tables/fct_revenue.html")
    assert "unique on id failed , 3 rows" in table
    assert "open_invoices warning , 1 row" in table


def test_a_public_site_tells_no_name_through_its_tests(
    project: DbtProject, monkeypatch: pytest.MonkeyPatch
) -> None:
    project.result(HIDDEN, "error")
    related = project.check(
        "relationships",
        [FCT, HIDDEN],
        on=FCT,
        column="employee_id",
        full_name="relationships_fct_revenue_employee_id__ref_dim_employee_",
    )
    project.result(related, "fail", 2)
    project.result(project.check("payroll_adds_up", [FCT, HIDDEN]), "fail", 9)
    project.fresh({"unique_id": "source.shop.hr.contracts", "status": "runtime error"})
    assert run(project, monkeypatch) == 0
    for path in (project.root / "dist/public").rglob("*.html"):
        content = path.read_text()
        for secret in ("dim_employee", "payroll", "contracts", "SECRET"):
            assert secret not in content, f"{secret} is in {path.name}"
    page = text(project, "health.html")
    assert "Tests 1 failed" in page
    assert "relationships on employee_id: 2 rows" in page
    assert "1 more test also reads tables that this site does not show" in page
    internal = text(project, "health.html", "internal")
    assert "payroll_adds_up" in internal
    assert "hr.contracts dbt could not read its age" in internal


def test_what_was_only_compiled_is_not_a_result(
    project: DbtProject, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """`dbt docs generate` writes "success" for every test, and runs none."""
    project.catalog = None
    assert project.results is not None
    project.results["args"]["which"] = "generate"
    project.result(project.check("unique", [FCT], on=FCT, column="id"), "success")
    assert run(project, monkeypatch) == 0
    said = "dbt generate wrote run_results.json, and it runs no test"
    notes = capsys.readouterr().err
    assert said in notes
    assert "there is no catalog.json" in notes
    page = text(project, "health.html")
    assert said in page
    assert "ok" not in page.split()
    assert "Health :" not in text(project, "index.html")
    data = json.loads((project.root / "dist/public/index.json").read_text())["health"]
    assert (data["command"], data["ran_at"], data["missing"]) == (None, None, said)
    # The same file, chosen by name, is a mistake in the configuration.
    kept = 'run_results = "target/run_results.json"\n'
    project.config.write_text(kept + project.config.read_text())
    assert run(project, monkeypatch) == 1
    assert "right after `dbt build`" in capsys.readouterr().err


def test_a_file_that_does_not_name_its_command_is_not_a_result(
    project: DbtProject, monkeypatch: pytest.MonkeyPatch
) -> None:
    assert project.results is not None
    del project.results["args"]
    project.result(FCT, "success")
    assert run(project, monkeypatch) == 0
    assert "does not say which command wrote it" in text(project, "health.html")


def test_a_run_without_failures_says_so(
    project: DbtProject, monkeypatch: pytest.MonkeyPatch
) -> None:
    project.result(FCT, "success")
    project.manifest["unit_tests"]["unit_test.shop.fct_revenue.adds"] = {
        "unique_id": "unit_test.shop.fct_revenue.adds",
        "name": "adds",
        "depends_on": {"macros": [], "nodes": [FCT]},
    }
    project.result("unit_test.shop.fct_revenue.adds", "pass", 0)
    assert run(project, monkeypatch) == 0
    page = text(project, "health.html")
    assert "Tests 1 ok" in page
    assert "Nothing failed" in page
    assert "there is no sources.json" in page


def test_a_status_that_is_not_known_stops_the_build(project: DbtProject) -> None:
    project.result(FCT, "splendid")
    project.write()
    with pytest.raises(BuildError, match=r"fct_revenue` has the status `splendid`"):
        health.read(project.root / "target", None)


def test_a_file_that_was_chosen_must_exist(tmp_path: Path) -> None:
    with pytest.raises(BuildError, match=r"kept\.json.*there is no run_results"):
        health.read(tmp_path, tmp_path / "kept.json")


def test_the_view_of_a_site_holds_no_result_from_outside_it(project: DbtProject) -> None:
    """Not even one that no page shows today."""
    for table in (FCT, HIDDEN):
        project.result(table, "success")
    project.fresh(
        {"unique_id": INVOICES, "status": "runtime error"},
        {"unique_id": "source.shop.hr.contracts", "status": "runtime error"},
    )
    project.write()
    settings = config.load(project.config)
    found = health.read(settings.target, None)
    view = scope.view(settings.sites[0], dbt.read(settings.target), found)
    assert set(view.health.results) == {FCT}
    assert set(view.health.freshness) == {INVOICES}

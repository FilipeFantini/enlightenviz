import re
from pathlib import Path

import pytest
from conftest import DbtProject, run

from enlightenviz import site

PUBLIC, INTERNAL = "dist/public", "dist/internal"


def contents(root: Path) -> dict[str, bytes]:
    return {
        str(path.relative_to(root)): path.read_bytes() for path in root.rglob("*") if path.is_file()
    }


def test_each_table_and_board_of_a_site_has_its_page(
    project: DbtProject, monkeypatch: pytest.MonkeyPatch
) -> None:
    assert run(project, monkeypatch) == 0
    pages = {name for name in contents(project.root / INTERNAL) if name.endswith(".html")}
    assert pages == {
        "health.html",
        "index.html",
        "search.html",
        "tables.html",
        "boards/revenue.html",
        "boards/salaries.html",
        "drawings/revenue.light.html",
        "drawings/revenue.dark.html",
        "drawings/salaries.light.html",
        "tables/dim_employee.html",
        "tables/erp.invoices.html",
        "tables/fct_revenue.html",
        "tables/hr.contracts.html",
        "tables/stg_invoices.html",
    }


def test_no_file_of_a_public_site_names_what_is_outside_it(
    project: DbtProject, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    assert run(project, monkeypatch) == 0
    secrets = ("employee", "people", "payroll", "salaries", "contracts", "earns")
    internal = b"".join(contents(project.root / INTERNAL).values()).lower()
    assert all(secret.encode() in internal for secret in secrets)
    for name, content in contents(project.root / PUBLIC).items():
        for secret in secrets:
            assert secret not in name
            assert secret.encode() not in content.lower(), f"{secret} is in {name}"
    # It says that something is missing, without saying what.
    table = (project.root / PUBLIC / "tables/fct_revenue.html").read_text()
    board = (project.root / PUBLIC / "boards/revenue.html").read_text()
    assert "It also reads 1 table that this site does not show" in table
    assert "And 1 table that this site does not show" in board
    assert capsys.readouterr().err == ""


def test_a_board_left_out_is_told_to_who_builds(
    project: DbtProject, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    # revenue_dark is the same board in other colours, so it is not reported.
    for name in ("forgotten", "revenue_dark"):
        project.exposure(name, ["model.shop.fct_revenue"])
    assert run(project, monkeypatch) == 0
    notes = capsys.readouterr().err
    assert notes.count("leaves out boards that read its tables: forgotten.") == 2
    assert "revenue_dark" not in notes


def test_a_source_that_no_table_reads_has_a_page_too(
    project: DbtProject, monkeypatch: pytest.MonkeyPatch
) -> None:
    project.source("erp", "refunds", file="models/finance/sources.yml")
    assert run(project, monkeypatch) == 0
    assert (project.root / PUBLIC / "tables/erp.refunds.html").is_file()


def test_every_link_leads_to_a_page(project: DbtProject, monkeypatch: pytest.MonkeyPatch) -> None:
    assert run(project, monkeypatch) == 0
    root = project.root / INTERNAL
    links = 0
    for page in root.rglob("*.html"):
        for address in re.findall(r'(?:href|src)="([^"]+)"', page.read_text()):
            file, _, anchor = address.partition("#")
            found = (page.parent / file).resolve() if file else page
            assert found.is_file(), f"{page.name} links to {address}"
            assert not anchor or f'id="{anchor}"' in found.read_text()
            links += 1
    assert links > 50


def test_a_board_finds_only_the_boards_of_its_site(
    project: DbtProject, monkeypatch: pytest.MonkeyPatch
) -> None:
    project.exposure("salaries", ["model.shop.salaries"], board="charts/hr/salaries.yml")
    assert run(project, monkeypatch) == 0
    boards = {
        output: re.findall(
            r'data-address="([^"]*)" data-boards=\'([^\']*)\'',
            (project.root / output / "boards/revenue.html").read_text(),
        )
        for output in (PUBLIC, INTERNAL)
    }
    assert boards == {
        PUBLIC: [("revenue", '{"revenue": "revenue.html"}')],
        INTERNAL: [
            ("revenue", '{"hr/salaries": "salaries.html", "revenue": "revenue.html"}'),
        ],
    }


def test_a_board_is_framed_with_only_its_scripts_allowed(
    project: DbtProject, monkeypatch: pytest.MonkeyPatch
) -> None:
    assert run(project, monkeypatch) == 0
    page = (project.root / PUBLIC / "boards/revenue.html").read_text()
    assert re.findall(r'sandbox="([^"]*)"', page) == ["allow-scripts"] * 2
    # On the home page it is a picture: not even its scripts.
    home = (project.root / PUBLIC / "index.html").read_text()
    assert re.findall(r'sandbox="([^"]*)"', home) == [""] * 2
    css = (project.root / PUBLIC / "boards/revenue.css").read_text()
    assert ".board .light{aspect-ratio:1012/1032.5;" in css


def test_only_a_lineage_a_little_wide_shrinks_to_the_page(
    project: DbtProject, monkeypatch: pytest.MonkeyPatch
) -> None:
    before = "model.shop.fct_revenue"
    for n in range(6):
        project.model(f"a_table_with_a_long_name_{n}", "finance", [before])
        before = f"model.shop.a_table_with_a_long_name_{n}"
    project.model("alone", "finance", [])
    assert run(project, monkeypatch) == 0
    widths = {}
    for page in (project.root / PUBLIC / "tables").glob("*.html"):
        found = re.search(r'<svg( class="fit")? width="([\d.]+)"', page.read_text())
        assert found
        widths[page.stem] = (float(found[2]), bool(found[1]))
    assert all(fit == (width <= 1260) for width, fit in widths.values())
    assert {fit for _, fit in widths.values()} == {True, False}


def test_text_from_dbt_is_never_markup(
    project: DbtProject, monkeypatch: pytest.MonkeyPatch
) -> None:
    bad = "<script>x()</script>"
    ours = re.compile(rb'<script src="[./]*(board|search)\.js" defer></script>')
    node = project.manifest["nodes"]["model.shop.stg_invoices"]
    node["description"] = f"{bad} and `{bad}`\n\nsecond"
    node["columns"] = {"c": {"name": bad, "description": bad, "data_type": bad}}
    project.manifest["exposures"]["exposure.shop.revenue"]["label"] = bad
    project.config.write_text(f'title = "{bad}"\n' + project.config.read_text())
    assert run(project, monkeypatch) == 0
    for name, content in contents(project.root / PUBLIC).items():
        if not name.startswith("drawings/"):
            assert b"<script" not in ours.sub(b"", content), name
    page = (project.root / PUBLIC / "tables/stg_invoices.html").read_text()
    assert "<code>&lt;script&gt;x()&lt;/script&gt;</code></p><p>second</p>" in page


def test_the_same_files_give_the_same_site(
    project: DbtProject, monkeypatch: pytest.MonkeyPatch
) -> None:
    assert run(project, monkeypatch) == 0
    first = contents(project.root / PUBLIC)
    assert run(project, monkeypatch) == 0
    assert contents(project.root / PUBLIC) == first


def test_a_page_that_is_gone_does_not_stay(
    project: DbtProject, monkeypatch: pytest.MonkeyPatch
) -> None:
    project.model("old", "finance", [])
    assert run(project, monkeypatch) == 0
    del project.manifest["nodes"]["model.shop.old"]
    assert run(project, monkeypatch) == 0
    assert not (project.root / PUBLIC / "tables/old.html").exists()


def test_a_failed_build_leaves_the_last_site_and_nothing_else(
    project: DbtProject, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    assert run(project, monkeypatch) == 0
    before = contents(project.root / PUBLIC)
    (project.root / "renders/revenue_dark.html").unlink()
    assert run(project, monkeypatch) == 1
    assert "revenue_dark.html: the drawing does not exist" in capsys.readouterr().err
    assert contents(project.root / PUBLIC) == before
    assert sorted(path.name for path in (project.root / "dist").iterdir()) == ["internal", "public"]


def test_a_directory_that_is_not_ours_is_not_replaced(
    project: DbtProject, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    precious = project.root / PUBLIC / "thesis.txt"
    precious.parent.mkdir(parents=True)
    precious.write_text("three years")
    assert run(project, monkeypatch) == 1
    assert "did not write" in capsys.readouterr().err
    assert precious.read_text() == "three years"


@pytest.mark.parametrize(
    ("old", "new", "said"),
    [
        ("models/finance", "models/fin", "no table under `models/fin`"),
        ('name = "revenue"', 'name = "revenues"', "no exposure with this name"),
    ],
)
def test_a_name_dbt_does_not_know_is_refused(  # noqa: PLR0913, PLR0917
    project: DbtProject,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    old: str,
    new: str,
    said: str,
) -> None:
    project.config.write_text(project.config.read_text().replace(old, new))
    assert run(project, monkeypatch) == 1
    assert said in capsys.readouterr().err


def test_two_tables_do_not_share_a_page(
    project: DbtProject, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    project.model("Stg_Invoices", "finance", [])
    assert run(project, monkeypatch) == 1
    assert "would be the same page" in capsys.readouterr().err


def test_emails_paths_and_sql_are_shown_only_when_asked_for(
    project: DbtProject, monkeypatch: pytest.MonkeyPatch
) -> None:
    node = project.manifest["nodes"]["model.shop.stg_invoices"]
    node["config"]["meta"] = {"owner": {"name": "Ana", "email": "ana@x.test"}}
    exposure = project.manifest["exposures"]["exposure.shop.revenue"]
    exposure["owner"] = {"name": None, "email": "board@x.test"}
    everything = b"".join
    assert run(project, monkeypatch) == 0
    silent = everything(contents(project.root / PUBLIC).values())
    for text in (b"@x.test", b"models/finance", b"select 1"):
        assert text not in silent
    assert b"Owner: Ana" in silent

    asked = project.config.read_text().replace(
        "login = false", 'login = false\nshow = ["emails", "paths", "sql"]'
    )
    project.config.write_text(asked)
    assert run(project, monkeypatch) == 0
    table = (project.root / PUBLIC / "tables/stg_invoices.html").read_text()
    for shown in ("Ana (ana@x.test)", "models/finance/stg_invoices.sql", "select 1"):
        assert shown in table
    assert "Owner: board@x.test" in (project.root / PUBLIC / "boards/revenue.html").read_text()
    # This one reads a hidden table, and its SQL would say which.
    table = (project.root / PUBLIC / "tables/fct_revenue.html").read_text()
    assert "Left out: it names something that this site does not show" in table
    assert b"dim_employee" not in everything(contents(project.root / PUBLIC).values())


def test_each_page_says_whether_it_should_be_behind_a_login(
    project: DbtProject, monkeypatch: pytest.MonkeyPatch
) -> None:
    assert run(project, monkeypatch) == 0
    for site_of, said in ((PUBLIC, "false"), (INTERNAL, "true")):
        for page in (project.root / site_of).rglob("*.html"):
            content = page.read_text()
            assert f'content="EnlightenViz, login={said}"' in content, page
            if page.parent.name != "drawings":
                assert ("noindex" in content) == (said == "true")


def test_the_logo_is_the_approved_one() -> None:
    root = Path(__file__).parent.parent
    ours = Path(site.__file__).parent / "static/logo.svg"
    assert ours.read_bytes() == (root / "docs/identity/logo.svg").read_bytes()


def test_the_home_names_a_few_and_counts_the_rest(
    project: DbtProject, monkeypatch: pytest.MonkeyPatch
) -> None:
    for n in range(6):
        project.model(f"a{n}", "finance", [])
    assert run(project, monkeypatch) == 0
    home = (project.root / PUBLIC / "index.html").read_text()
    assert re.search(r"<p>a0, a1, a2, a3, and \d more</p>", home)


@pytest.mark.parametrize(
    ("title", "shown"),
    [("EnlightenViz", "En<b>light</b>enViz"), ("Light & data", "Light &amp; data")],
)
def test_the_light_is_lit_only_in_our_own_name(
    project: DbtProject, monkeypatch: pytest.MonkeyPatch, title: str, shown: str
) -> None:
    project.config.write_text(f'title = "{title}"\n' + project.config.read_text())
    assert run(project, monkeypatch) == 0
    assert f"<span>{shown}</span></a>" in (project.root / PUBLIC / "index.html").read_text()

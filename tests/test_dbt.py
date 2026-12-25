import pytest
from conftest import DbtProject

from enlightenviz import dbt
from enlightenviz.errors import BuildError

ORDERS = "model.shop.orders"


def add_orders(project: DbtProject) -> None:
    node = project.model("orders", "finance", [])
    node["columns"] = {
        "id": {"name": "id", "description": "The key.", "data_type": None},
        "gone": {"name": "gone", "description": "Not in the warehouse.", "data_type": "int"},
    }
    project.check("unique", [ORDERS], on=ORDERS, column="id")
    project.check("my_own", [ORDERS], on=ORDERS, column="id")
    project.check("equal_rowcount", [ORDERS], on=ORDERS)
    assert project.catalog is not None
    project.catalog["nodes"][ORDERS] = {
        "columns": {
            "AMOUNT": {"name": "AMOUNT", "type": "NUMBER", "index": 2},
            "ID": {"name": "ID", "type": "TEXT", "index": 1},
        }
    }


def test_columns_join_the_warehouse_and_the_documentation(project: DbtProject) -> None:
    add_orders(project)
    project.write()
    assert dbt.read(project.root / "target").tables[ORDERS].columns == (
        dbt.Column("ID", "TEXT", "The key.", ("my_own", "unique")),
        dbt.Column("AMOUNT", "NUMBER", "", ()),
        dbt.Column("gone", "int", "Not in the warehouse.", ()),
    )


def test_without_a_catalog_the_documented_columns_remain(project: DbtProject) -> None:
    add_orders(project)
    project.catalog = None
    project.write()
    read = dbt.read(project.root / "target")
    assert not read.has_catalog
    assert [column.name for column in read.tables[ORDERS].columns] == ["id", "gone"]


def test_a_package_has_no_path_in_this_project(project: DbtProject) -> None:
    project.model("theirs", "finance", [], package="other")
    project.write()
    assert dbt.read(project.root / "target").tables["model.other.theirs"].path is None


@pytest.mark.parametrize(
    ("group", "meta", "owner"),
    [
        ({"name": "Ana", "email": "ana@x.test"}, "Rui", dbt.Owner("Ana", "ana@x.test")),
        (
            {"name": None, "email": ["a@x.test", "b@x.test"]},
            None,
            dbt.Owner("", "a@x.test, b@x.test"),
        ),
        ({"name": None, "email": None}, "Rui", dbt.Owner("Rui", "")),
        (None, "Rui", dbt.Owner("Rui", "")),
        (None, "rui@x.test", dbt.Owner("", "rui@x.test")),
        (None, {"name": "rui@x.test"}, dbt.Owner("", "rui@x.test")),
        (None, None, None),
        (None, 7, None),
    ],
)
def test_an_owner_is_the_groups_or_the_one_in_meta(
    project: DbtProject, group: object, meta: object, owner: dbt.Owner | None
) -> None:
    node = project.model("orders", "finance", [])
    node["config"]["meta"] = {"owner": meta} if meta else {}
    if group:
        node["group"] = "sales"
        project.manifest["groups"]["group.shop.sales"] = {"name": "sales", "owner": group}
    project.write()
    assert dbt.read(project.root / "target").tables[ORDERS].owner == owner


@pytest.mark.parametrize(
    ("meta", "address"),
    [
        ({"dbt_charts": {"board": "charts/sales/revenue.v2.yml"}}, "sales/revenue.v2"),
        ({"dbt_charts": {"board": "charts/notes.md"}}, "notes"),
        ({"dbt_charts": {"board": "dbt_packages/other/charts/revenue.yml"}}, None),
        ({"dbt_charts": "written by hand"}, None),
        ({}, None),
    ],
)
def test_a_boards_address_comes_from_its_file(
    project: DbtProject, meta: dict[str, object], address: str | None
) -> None:
    project.manifest["exposures"]["exposure.shop.revenue"]["config"]["meta"] = meta
    project.write()
    assert dbt.read(project.root / "target").exposures["revenue"].address == address


def test_another_version_is_refused(project: DbtProject) -> None:
    project.manifest["metadata"]["dbt_schema_version"] = "https://schemas.getdbt.com/v13.json"
    project.write()
    with pytest.raises(BuildError, match=r"v13\.json.*only.*v12\.json"):
        dbt.read(project.root / "target")


def test_a_missing_or_broken_manifest_is_named(project: DbtProject) -> None:
    target = project.root / "target"
    with pytest.raises(BuildError, match=r"manifest\.json: the file does not exist"):
        dbt.read(target)
    target.mkdir()
    (target / "manifest.json").write_text("{")
    with pytest.raises(BuildError, match=r"manifest\.json: not valid JSON"):
        dbt.read(target)

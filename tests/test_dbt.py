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
    for name, column, metadata in (
        ("unique_id", "id", {"name": "unique"}),
        ("my_own", "id", None),
        ("whole_table", None, {"name": "equal_rowcount"}),
    ):
        project.manifest["nodes"][f"test.shop.{name}"] = {
            "name": name,
            "resource_type": "test",
            "attached_node": ORDERS,
            "column_name": column,
            "test_metadata": metadata,
        }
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

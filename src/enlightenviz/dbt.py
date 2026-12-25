"""What dbt knows: the tables, their columns and tests, and what reads them."""

import json
import re
from collections import defaultdict
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from pathlib import Path, PurePosixPath
from typing import Any

from enlightenviz import metrics
from enlightenviz.errors import BuildError
from enlightenviz.metrics import Metric

MANIFEST = "https://schemas.getdbt.com/dbt/manifest/v12.json"
CATALOG = "https://schemas.getdbt.com/dbt/catalog/v1.json"


@dataclass(frozen=True)
class Owner:
    name: str
    email: str


@dataclass(frozen=True)
class Column:
    name: str
    type: str | None
    description: str
    tests: tuple[str, ...]


@dataclass(frozen=True)
class Table:
    id: str
    name: str
    kind: str
    description: str
    columns: tuple[Column, ...]
    parents: tuple[str, ...]
    # The file that declares it in the dbt project; None if a package does.
    path: PurePosixPath | None
    owner: Owner | None
    # As it was written, with dbt's references. Empty for a source and a seed.
    sql: str


@dataclass(frozen=True)
class Check:
    """A test, of data or of code."""

    id: str
    name: str
    column: str | None
    # The table it is declared on. A test written as a query has none, and may read several.
    on: str | None
    tables: tuple[str, ...]


@dataclass(frozen=True)
class Exposure:
    id: str
    name: str
    title: str
    description: str
    parents: tuple[str, ...]
    owner: Owner | None
    # What another board of dbt Charts writes to link to it: `sales/revenue`.
    address: str | None


@dataclass(frozen=True)
class Dbt:
    tables: Mapping[str, Table]
    exposures: Mapping[str, Exposure]
    checks: tuple[Check, ...]
    metrics: Mapping[str, Metric]
    # The entities of each table: the keys that a metric's filter may name.
    entities: Mapping[str, frozenset[str]]
    generated_at: str
    has_catalog: bool


def read(target: Path) -> Dbt:
    manifest_file, catalog_file = target / "manifest.json", target / "catalog.json"
    manifest = load(manifest_file, MANIFEST)
    if manifest is None:
        raise BuildError(
            str(manifest_file),
            "the file does not exist",
            "run `dbt docs generate`, or set `target` to the directory where dbt writes",
        )
    catalog = load(catalog_file, CATALOG)
    types = {**catalog["nodes"], **catalog["sources"]} if catalog else {}
    unit_tests = manifest["unit_tests"].values()
    checks = [_check(n) for n in manifest["nodes"].values() if n["resource_type"] == "test"]
    checks += [_check(node) for node in unit_tests]
    tests = _column_tests(checks)

    groups = {group["name"]: group["owner"] for group in manifest["groups"].values()}
    tables = {}
    for node in (*manifest["nodes"].values(), *manifest["sources"].values()):
        if node["resource_type"] in ("model", "seed", "snapshot", "source"):
            table_id = node["unique_id"]
            columns = _columns(node, types.get(table_id), tests.get(table_id, {}))
            in_meta = node["config"].get("meta", {}).get("owner")
            owner = _owner(groups.get(node.get("group"))) or _owner(in_meta)
            project = manifest["metadata"]["project_name"]
            tables[table_id] = _table(node, columns, owner, project)
    declared = metrics.read(manifest)
    exposures = {
        node["name"]: Exposure(
            id=node["unique_id"],
            name=node["name"],
            title=node["label"] or node["name"],
            description=node["description"],
            parents=tuple(_through_metrics(node["depends_on"]["nodes"], declared)),
            owner=_owner(node["owner"]),
            address=_address(node["config"].get("meta", {}).get("dbt_charts")),
        )
        for node in manifest["exposures"].values()
    }
    return Dbt(
        tables=tables,
        exposures=exposures,
        checks=tuple(checks),
        metrics=declared,
        entities=metrics.entities(manifest),
        generated_at=manifest["metadata"]["generated_at"],
        has_catalog=catalog is not None,
    )


def _through_metrics(parents: Iterable[str], declared: Mapping[str, Metric]) -> Iterable[str]:
    """A board may read a metric. For the lineage, that is to read the tables behind it."""
    found: dict[str, None] = {}
    for parent in parents:
        tables = sorted(declared[parent].every_table) if parent in declared else [parent]
        found |= dict.fromkeys(tables)
    return found


def _address(declared: object) -> str | None:
    """Read the board's file, which `dct exposures` declares: `charts/sales/revenue.yml`."""
    file = declared.get("board") if isinstance(declared, dict) else None
    found = re.fullmatch(r"charts/(.+)\.(?:ya?ml|md|markdown)", str(file))
    return found[1] if found else None


def load(path: Path, version: str) -> dict[str, Any] | None:
    try:
        content = json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return None
    except ValueError as error:
        raise BuildError(str(path), f"not valid JSON: {error}", "run dbt again") from None
    found = content.get("metadata", {}).get("dbt_schema_version")
    if found != version:
        raise BuildError(
            str(path),
            f"its version is `{found}`, and only `{version}` is tested",
            "write it with dbt 1.8 or later, or open an issue asking for this version",
        )
    return dict(content)


def _check(node: Mapping[str, Any]) -> Check:
    # The name of a generic test has its arguments in it, and one may be another table's name.
    generic = node.get("test_metadata")
    return Check(
        id=node["unique_id"],
        name=generic["name"] if generic else node["name"],
        column=node.get("column_name"),
        on=node.get("attached_node"),
        tables=tuple(node["depends_on"]["nodes"]),
    )


def _column_tests(checks: Iterable[Check]) -> dict[str, dict[str, list[str]]]:
    """Test names by table and by column, in lower case: a warehouse may change the case."""
    found: dict[str, dict[str, list[str]]] = defaultdict(lambda: defaultdict(list))
    for check in checks:
        if check.on and check.column:
            found[check.on][check.column.lower()].append(check.name)
    return found


def _columns(
    node: Mapping[str, Any], cataloged: Mapping[str, Any] | None, tests: Mapping[str, list[str]]
) -> tuple[Column, ...]:
    """Join the warehouse's columns, in its order, and the documented ones it does not list."""
    documented = {column["name"].lower(): column for column in node["columns"].values()}
    real = sorted(cataloged["columns"].values(), key=lambda c: c["index"]) if cataloged else []
    names = {column["name"].lower(): column["name"] for column in real}
    names |= {key: column["name"] for key, column in documented.items() if key not in names}
    types = {column["name"].lower(): column["type"] for column in real}
    return tuple(
        Column(
            name=name,
            type=types.get(key) or documented.get(key, {}).get("data_type"),
            description=documented.get(key, {}).get("description", ""),
            tests=tuple(sorted(tests.get(key, ()))),
        )
        for key, name in names.items()
    )


def _owner(declared: object) -> Owner | None:
    """Read who answers for a table: its group's owner, or the `owner` that many write in `meta`."""
    if isinstance(declared, str):
        declared = {"email" if "@" in declared else "name": declared}
    if not isinstance(declared, dict):
        return None
    name, email = declared.get("name") or "", declared.get("email") or ""
    emails = [email] if isinstance(email, str) else email
    if "@" in name:
        name, emails = "", [name, *emails]
    email = ", ".join(address for address in emails if address)
    return Owner(name, email) if name or email else None


def _table(
    node: Mapping[str, Any], columns: tuple[Column, ...], owner: Owner | None, project: str
) -> Table:
    kind = node["resource_type"]
    is_source = kind == "source"
    ours = node["package_name"] == project
    return Table(
        id=node["unique_id"],
        name=f"{node['source_name']}.{node['name']}" if is_source else node["name"],
        kind=node["config"]["materialized"] if kind == "model" else kind,
        description=node["description"],
        columns=columns,
        parents=() if is_source else tuple(node["depends_on"].get("nodes", ())),
        path=PurePosixPath(node["original_file_path"].replace("\\", "/")) if ours else None,
        owner=owner,
        sql=node["raw_code"].strip() if kind in {"model", "snapshot"} else "",
    )

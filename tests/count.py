"""Count what dbt declares, and see that a site has all of it and nothing else.

Section 10.2 of docs/design.md. It reads dbt's files on its own, without the package: a
mistake there must not be repeated here. Run it at the root of a dbt project, after a build.
"""

import html
import json
import re
import tomllib
from collections.abc import Iterator, Mapping
from pathlib import Path
from typing import Any

KINDS = {"model", "seed", "snapshot", "source"}
COLUMN = re.compile(r'<tr><th scope="row">([^<]*)</th>')
TITLE = re.compile(r"<h1>([^<]*)</h1>")


def main() -> None:
    config = tomllib.loads(Path("enlightenviz.toml").read_text())
    target = Path(config.get("target", "target"))
    manifest = json.loads((target / "manifest.json").read_text())
    catalog = json.loads((target / "catalog.json").read_text())
    projects = {project["id"]: project for project in config["project"]}
    for site in config["site"]:
        chosen = projects if site["projects"] == "all" else site["projects"]
        paths = [path for i in chosen for path in projects[i]["paths"]]
        boards = [board["name"] for i in chosen for board in projects[i].get("board", ())]
        tables = tables_in(manifest, paths)
        metrics = metrics_in(manifest, set(tables))
        exposures = [x for x in manifest["exposures"].values() if x["name"] in boards]
        assert len(exposures) == len(boards)

        root = Path(site["output"])
        same("tables", {name(node) for node in tables.values()}, set(pages(root / "tables")))
        same("metrics", {m["label"] or m["name"] for m in metrics}, set(pages(root / "metrics")))
        columns = 0
        typed = {**catalog["nodes"], **catalog["sources"]}
        for i, node in tables.items():
            real = typed.get(i, {"columns": {}})["columns"]
            expected = {column.lower() for column in (*real, *node["columns"])}
            page = pages(root / "tables")[name(node)]
            shown = [html.unescape(column).lower() for column in COLUMN.findall(page.read_text())]
            data = json.loads(page.with_suffix(".json").read_text())["columns"]
            same(f"columns of {name(node)}", expected, set(shown))
            same(f"columns of {name(node)}, as JSON", expected, {c["name"].lower() for c in data})
            columns += len(expected)
        for exposure in exposures:
            assert (root / "boards" / f"{exposure['name']}.html").is_file(), exposure["name"]
        assert tables
        assert columns
        print(
            f"{root} has all that dbt declares in {', '.join(paths)}: tables {len(tables)}, "
            f"columns {columns}, metrics {len(metrics)}, exposures {len(exposures)}"
        )


def tables_in(manifest: Mapping[str, Any], paths: list[str]) -> dict[str, Any]:
    ours = manifest["metadata"]["project_name"]
    every = {**manifest["nodes"], **manifest["sources"]}
    found = {
        i: node
        for i, node in every.items()
        if node["resource_type"] in KINDS
        and node["package_name"] == ours
        and any(Path(node["original_file_path"]).is_relative_to(path) for path in paths)
    }
    read = {i for node in found.values() for i in node.get("depends_on", {}).get("nodes", ())}
    return found | {i: manifest["sources"][i] for i in read if i in manifest["sources"]}


def metrics_in(manifest: Mapping[str, Any], tables: set[str]) -> list[dict[str, Any]]:
    """Those whose tables are all in the site, but for the ones that dbt marks as private."""

    def behind(i: str) -> Iterator[str]:
        node = manifest["metrics"].get(i) or manifest["semantic_models"].get(i)
        if node is None:
            yield i
        else:
            for parent in node["depends_on"]["nodes"]:
                yield from behind(parent)

    return [
        metric
        for i, metric in manifest["metrics"].items()
        if tables.issuperset(behind(i)) and not metric["type_params"].get("is_private")
    ]


def name(node: Mapping[str, Any]) -> str:
    source = node.get("source_name")
    return f"{source}.{node['name']}" if source else str(node["name"])


def pages(directory: Path) -> dict[str, Path]:
    """Find each page by its title."""
    found = {}
    for path in directory.glob("*.html"):
        title = TITLE.search(path.read_text())
        assert title, path
        found[html.unescape(title[1])] = path
    return found


def same(what: str, declared: set[str], shown: set[str]) -> None:
    missing, extra = sorted(declared - shown), sorted(shown - declared)
    if missing or extra:
        raise SystemExit(f"::error::{what}: the site lacks {missing}, and has {extra} in excess")


if __name__ == "__main__":
    main()

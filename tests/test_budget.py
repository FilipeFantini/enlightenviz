import re
import subprocess
import sys
from importlib.metadata import requires

from conftest import DbtProject
from test_metrics import declare, metric

# Linux keeps the peak of a process here, from the moment it starts its program.
MEASURED = """
from pathlib import Path
from enlightenviz import cli
code = cli.main()
print(next(x for x in Path("/proc/self/status").read_text().splitlines() if "VmHWM" in x))
raise SystemExit(code)
"""


def test_two_packages_are_all_that_an_install_brings() -> None:
    """Section 8 of docs/design.md: a third is the operator's decision."""
    found: set[str] = set()
    left = ["enlightenviz"]
    while left:
        for requirement in requires(left.pop()) or []:
            name = re.split(r"[^\w.-]", requirement)[0].lower()
            if "extra ==" not in requirement and name not in found:
                found.add(name)
                left.append(name)
    assert found == {"jinja2", "markupsafe"}


def test_a_thousand_models_build_under_256_mib(project: DbtProject) -> None:
    """Section 10.6 of docs/design.md, with texts as long as those of real projects."""
    names = [f"m{number:04}" for number in range(1000)]
    for number, name in enumerate(names):
        parents = [f"model.shop.{names[number // 2]}"] if number else ["source.shop.erp.invoices"]
        node = project.model(name, "finance", parents)
        node |= {"raw_code": "select 1 " * 300, "compiled_code": "select 1 " * 600}
        columns = [f"column_{n}" for n in range(20)]
        node["columns"] = {
            c: {"name": c, "description": "What it means, in one sentence."} for c in columns
        }
        assert project.catalog is not None
        project.catalog["nodes"][node["unique_id"]] = {
            "columns": {c: {"name": c, "type": "TEXT", "index": n} for n, c in enumerate(columns)}
        }
        for column in columns[:5]:
            check = project.check(
                "not_null",
                [node["unique_id"]],
                on=node["unique_id"],
                column=column,
                full_name=f"not_null_{name}_{column}",
            )
            project.result(check, "pass", 0)
    declare(project, *(metric(f"n{n}", ["semantic_model.shop.fct_revenue"]) for n in range(100)))
    project.write()
    built = subprocess.run(  # noqa: S603
        [sys.executable, "-c", MEASURED, "build", "--config", str(project.config)],
        capture_output=True,
        text=True,
        check=True,
    )
    assert "tables 1003" in built.stdout
    peak = re.search(r"VmHWM:\s+(\d+) kB", built.stdout)
    assert peak
    assert int(peak[1]) < 256 * 1024

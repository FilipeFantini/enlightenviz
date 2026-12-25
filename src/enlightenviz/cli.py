import argparse
import sys
from pathlib import Path

from enlightenviz import config, dbt, health, site
from enlightenviz.errors import BuildError


def main() -> int:
    parser = argparse.ArgumentParser(prog="enlightenviz", description="A static website for dbt.")
    commands = parser.add_subparsers(dest="command", required=True)
    build = commands.add_parser("build", help="read dbt's files and write the site")
    build.add_argument("--config", type=Path, default=Path("enlightenviz.toml"))
    arguments = parser.parse_args()
    try:
        settings = config.load(arguments.config)
        found = health.read(settings.target, settings.run_results)
        written = site.build(settings, dbt.read(settings.target), found)
    except BuildError as error:
        print(f"error: {error}", file=sys.stderr)
        return 1
    if found.missing:
        print(f"note: the site has no test results: {found.missing}", file=sys.stderr)
    for result in written:
        print(f"{result.output}: boards {result.boards}, tables {result.tables}")
        if result.left_out:
            names = ", ".join(result.left_out)
            print(
                f"note: {result.output} leaves out boards that read its tables: {names}. "
                "A [[project.board]] publishes one",
                file=sys.stderr,
            )
    return 0

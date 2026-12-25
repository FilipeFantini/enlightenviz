import argparse
import sys
from pathlib import Path

from enlightenviz import config, dbt, site
from enlightenviz.errors import BuildError


def main() -> int:
    parser = argparse.ArgumentParser(prog="enlightenviz", description="A static website for dbt.")
    commands = parser.add_subparsers(dest="command", required=True)
    build = commands.add_parser("build", help="read dbt's files and write the site")
    build.add_argument("--config", type=Path, default=Path("enlightenviz.toml"))
    arguments = parser.parse_args()
    try:
        settings = config.load(arguments.config)
        written = site.build(settings, dbt.read(settings.target))
    except BuildError as error:
        print(f"error: {error}", file=sys.stderr)
        return 1
    for result in written:
        print(f"{result.output}: boards {result.boards}, tables {result.tables}")
        for note in result.notes:
            print(f"note: {note}", file=sys.stderr)
    return 0

import argparse
import sys
from pathlib import Path

from enlightenviz import check, config, dbt, health, site
from enlightenviz.errors import BuildError


def main() -> int:
    parser = argparse.ArgumentParser(prog="enlightenviz", description="A static website for dbt.")
    commands = parser.add_subparsers(dest="command", required=True)
    build = commands.add_parser("build", help="read dbt's files and write the sites")
    build.add_argument("--config", type=Path, default=Path("enlightenviz.toml"))
    build.set_defaults(run=_build)
    ask = commands.add_parser("check", help="see that an address does not answer without a login")
    ask.add_argument("address", help="where the site is, such as https://data.example.com")
    ask.add_argument(
        "--site", type=Path, help="the directory that was built, to ask for more of its pages"
    )
    ask.set_defaults(run=_check)
    arguments = parser.parse_args()
    try:
        return int(arguments.run(arguments))
    except BuildError as error:
        print(f"error: {error}", file=sys.stderr)
        return 1


def _build(arguments: argparse.Namespace) -> int:
    settings = config.load(arguments.config)
    known = dbt.read(settings.target)
    found = health.read(settings.target, settings.run_results)
    written = site.build(settings, known, found)
    if not known.has_catalog:
        print(
            "note: the columns have no types, because there is no catalog.json. "
            "`dbt docs generate` writes it; in dbt 2, with --write-catalog",
            file=sys.stderr,
        )
    if found.missing:
        print(f"note: the site has no test results: {found.missing}", file=sys.stderr)
    for result in written:
        login = "behind a login" if result.login else "public"
        print(f"{result.output}: {login}, boards {result.boards}, tables {result.tables}")
        if result.left_out:
            names = ", ".join(result.left_out)
            print(
                f"note: {result.output} leaves out boards that read its tables: {names}. "
                "A [[project.board]] publishes one",
                file=sys.stderr,
            )
    return 0


def _check(arguments: argparse.Namespace) -> int:
    answers = check.check(arguments.address, arguments.site)
    for answer in answers:
        print(f"{answer.state}: {answer.address} ({answer.said})")
    states = {answer.state for answer in answers}
    if check.OPEN in states:
        raise BuildError(
            arguments.address,
            "it answers without a login",
            "take the site down, and put the proxy in front of every address that reaches it",
        )
    if check.UNKNOWN in states:
        raise BuildError(
            arguments.address,
            "some pages neither opened nor asked for a login, so this proves nothing",
            "check the address, and that the site is there, and ask again",
        )
    return 0

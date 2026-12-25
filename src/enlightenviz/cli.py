import argparse
import json
import sys
from dataclasses import asdict
from pathlib import Path
from typing import Any

from enlightenviz import check, config, dbt, health, site
from enlightenviz.errors import BuildError

# What a command did. A command fills it as it goes, so that an error keeps what came before.
Outcome = dict[str, Any]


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
    for command in (build, ask):
        command.add_argument("--json", action="store_true", help="print one JSON document")
    arguments = parser.parse_args()
    outcome: Outcome = {}
    try:
        arguments.run(arguments, outcome)
    except BuildError as error:
        outcome["error"] = {"where": error.where, "problem": error.problem, "fix": error.fix}
    if arguments.json:
        print(json.dumps(outcome, ensure_ascii=False, indent=2))
    else:
        _print(outcome)
    return int("error" in outcome)


def _build(arguments: argparse.Namespace, outcome: Outcome) -> None:
    settings = config.load(arguments.config)
    known = dbt.read(settings.target)
    found = health.read(settings.target, settings.run_results)
    written = site.build(settings, known, found)
    outcome["sites"] = [
        {
            "output": str(result.output),
            "login": result.login,
            "boards": result.boards,
            "tables": result.tables,
        }
        for result in written
    ]
    notes = []
    if not known.has_catalog:
        notes.append(
            "the columns have no types, because there is no catalog.json. "
            "`dbt docs generate` writes it; in dbt 2, `dbt compile --write-catalog`"
        )
    if found.missing:
        notes.append(f"the site has no test results: {found.missing}")
    notes += [
        f"{result.output} leaves out boards that read its tables: {', '.join(result.left_out)}. "
        "A [[project.board]] publishes one"
        for result in written
        if result.left_out
    ]
    outcome["notes"] = notes


def _check(arguments: argparse.Namespace, outcome: Outcome) -> None:
    answers = check.check(arguments.address, arguments.site)
    outcome["answers"] = [asdict(answer) for answer in answers]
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


def _print(outcome: Outcome) -> None:
    for built in outcome.get("sites", ()):
        login = "behind a login" if built["login"] else "public"
        print(f"{built['output']}: {login}, boards {built['boards']}, tables {built['tables']}")
    for answer in outcome.get("answers", ()):
        print(f"{answer['state']}: {answer['address']} ({answer['said']})")
    for note in outcome.get("notes", ()):
        print(f"note: {note}", file=sys.stderr)
    if "error" in outcome:
        print(f"error: {BuildError(**outcome['error'])}", file=sys.stderr)

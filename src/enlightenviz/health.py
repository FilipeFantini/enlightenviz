"""What happened in the last run of dbt: each table, each test, and the age of each source."""

from collections import Counter
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from enlightenviz import dbt
from enlightenviz.errors import BuildError

RUN_RESULTS = "https://schemas.getdbt.com/dbt/run-results/v6.json"
SOURCES = "https://schemas.getdbt.com/dbt/sources/v3.json"

# Worst first, which is also the order in which a page lists them.
_ORDER = FAILED, WARNING, NOT_RUN, OK = "failed", "warning", "not run", "ok"

_STATES = {
    "error": FAILED,
    "fail": FAILED,
    "partial success": FAILED,
    "runtime error": FAILED,
    "warn": WARNING,
    "skipped": NOT_RUN,
    "no-op": OK,
    "pass": OK,
    "success": OK,
}

# Other commands write the same file. After `dbt docs generate` it says "success" for tests
# that were only compiled, so reading it as a result would show a health that nobody checked.
_RUNS = ("build", "retry", "run", "seed", "snapshot", "test")


@dataclass(frozen=True)
class Result:
    state: str
    # Rows that a test found wrong.
    rows: int


@dataclass(frozen=True)
class Freshness:
    state: str
    newest: datetime | None
    age: str


@dataclass(frozen=True)
class Health:
    # By table or test id.
    results: Mapping[str, Result]
    ran_at: datetime | None
    command: str
    # Why there are no results, when there are none.
    missing: str
    freshness: Mapping[str, Freshness]
    checked_at: datetime | None


def read(target: Path, chosen: Path | None) -> Health:
    """Read dbt's results from `chosen`, or from where dbt leaves them."""
    path = chosen or target / "run_results.json"
    run = dbt.load(path, RUN_RESULTS)
    command = run.get("args", {}).get("which", "") if run else ""
    missing = ""
    if run is None:
        missing = "there is no run_results.json"
    elif not command:
        missing = "run_results.json does not say which command wrote it"
    elif command not in _RUNS:
        missing = f"dbt {command} wrote run_results.json, and it runs no test"
    if chosen and missing:
        raise BuildError(
            str(path),
            f"it has no results of a run: {missing}",
            "copy the file right after `dbt build`, before another dbt command replaces it",
        )
    results = {}
    if run and not missing:
        results = {result["unique_id"]: _result(path, result) for result in run["results"]}

    sources_file = target / "sources.json"
    sources = dbt.load(sources_file, SOURCES)
    return Health(
        results=results,
        ran_at=_time(run["metadata"]["generated_at"]) if run and not missing else None,
        command=command if run and not missing else "",
        missing=missing,
        freshness={
            result["unique_id"]: _freshness(sources_file, result)
            for result in (sources["results"] if sources else ())
        },
        checked_at=_time(sources["metadata"]["generated_at"]) if sources else None,
    )


def summary(counted: Counter[str]) -> str:
    """Say how many are in each state, the worst first, such as "1 failed, 30 ok"."""
    names = {WARNING: "warnings"} if counted[WARNING] > 1 else {}
    return ", ".join(f"{counted[s]} {names.get(s, s)}" for s in _ORDER if counted[s])


def worst(states: Iterable[str]) -> str:
    return min(states, key=_ORDER.index, default=NOT_RUN)


def _result(path: Path, result: Mapping[str, Any]) -> Result:
    return Result(_state(path, result), result["failures"] or 0)


def _freshness(path: Path, result: Mapping[str, Any]) -> Freshness:
    state = _state(path, result)
    if "max_loaded_at" not in result:  # dbt could not ask the warehouse
        return Freshness(state, None, "")
    return Freshness(
        state, _time(result["max_loaded_at"]), _age(result["max_loaded_at_time_ago_in_s"])
    )


def _state(path: Path, result: Mapping[str, Any]) -> str:
    status = result["status"]
    if status not in _STATES:
        raise BuildError(
            str(path),
            f"`{result['unique_id']}` has the status `{status}`, which is not known",
            "open an issue with this status and the version of dbt",
        )
    return _STATES[status]


def _time(text: str) -> datetime:
    time = datetime.fromisoformat(text)
    return time.astimezone(UTC) if time.tzinfo else time.replace(tzinfo=UTC)


def _age(seconds: float) -> str:
    for size, name in ((86400, "day"), (3600, "hour"), (60, "minute")):
        # From two on, so that 40 hours are not said to be one day.
        if seconds >= 2 * size:
            return f"{int(seconds // size)} {name}s"
    return "a moment"

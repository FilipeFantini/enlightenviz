"""The metrics that dbt declares: what each one means, and what it is computed from."""

import re
from collections.abc import Iterator, Mapping
from dataclasses import dataclass
from typing import Any

_EXPRESSION = re.compile(r"\{\{(.*?)\}\}", re.DOTALL)
_CALL = re.compile(r"\s*(\w+)\s*\(")
_QUOTED = re.compile(r"""['"]([^'"]*)['"]""")
_GRAINS = ("second", "minute", "hour", "day", "week", "month", "quarter", "year")


@dataclass(frozen=True)
class Metric:
    id: str
    name: str
    title: str
    type: str
    description: str
    # The metrics and the tables it names itself. `every_table` has those of its metrics too.
    inputs: tuple[str, ...]
    tables: tuple[str, ...]
    every_table: frozenset[str]
    # How it is computed, close to how it was written.
    definition: str
    # The names in its filters that are not of its own columns. Each should be an entity, which
    # is a key of some table; one that is not cannot be said to be of a table that is shown.
    entities: frozenset[str]


def read(manifest: Mapping[str, Any]) -> dict[str, Metric]:
    """Read the metrics, except those that dbt marks as private: they exist to build others."""
    nodes = manifest["metrics"]
    models = manifest["semantic_models"]
    measures = {
        measure["name"]: f"{measure['agg']}({measure['expr'] or measure['name']})"
        for model in models.values()
        for measure in model["measures"] or ()
    }
    found = {}
    for metric_id, node in nodes.items():
        parameters = node["type_params"]
        if parameters.get("is_private"):
            continue
        filters = [text for part in _with_filters(node) for text in _filters(part)]
        lines = [_formula(node, measures), *(f"where {_readable(f)}" for f in _filters(node))]
        direct = list(dict.fromkeys(_direct(node, nodes, models)))
        found[metric_id] = Metric(
            id=metric_id,
            name=node["name"],
            title=node["label"] or node["name"],
            type=node["type"],
            description=node["description"] or "",
            inputs=tuple(n for n in direct if n in nodes),
            tables=tuple(n for n in direct if n not in nodes),
            every_table=frozenset(_every_table(metric_id, nodes, models)),
            definition="\n".join(lines),
            entities=frozenset(key for text in filters for key in _keys(text)),
        )
    return found


def entities(manifest: Mapping[str, Any]) -> dict[str, frozenset[str]]:
    """List the entities that dbt declares on each table."""
    return {
        table: frozenset(entity["name"] for entity in model["entities"] or ())
        | ({model["primary_entity"]} if model.get("primary_entity") else set())
        for model in manifest["semantic_models"].values()
        for table in model["depends_on"]["nodes"]
    }


def _direct(
    node: Mapping[str, Any], nodes: Mapping[str, Any], models: Mapping[str, Any]
) -> Iterator[str]:
    """Name what a metric reads. In the place of a private metric, what that one reads."""
    yield from _tables(node, models)
    for source in node["depends_on"]["nodes"]:
        if source in nodes:
            if nodes[source]["type_params"].get("is_private"):
                yield from _direct(nodes[source], nodes, models)
            else:
                yield source


def _tables(node: Mapping[str, Any], models: Mapping[str, Any]) -> Iterator[str]:
    for source in node["depends_on"]["nodes"]:
        if source in models:
            yield from models[source]["depends_on"]["nodes"]


def _every_table(
    metric_id: str, nodes: Mapping[str, Any], models: Mapping[str, Any]
) -> Iterator[str]:
    """Follow the metrics that this one is made of. dbt refuses a cycle, so it ends."""
    yield from _tables(nodes[metric_id], models)
    for source in nodes[metric_id]["depends_on"]["nodes"]:
        if source in nodes:
            yield from _every_table(source, nodes, models)


def _formula(node: Mapping[str, Any], measures: Mapping[str, str]) -> str:
    parameters = node["type_params"]
    if node["type"] == "ratio":
        return f"{_input(parameters['numerator'])} / {_input(parameters['denominator'])}"
    if node["type"] == "derived":
        notes = [_input(one) for one in parameters["metrics"] if _is_changed(one)]
        return "\n".join([parameters["expr"], *(f"with {note}" for note in notes)])
    if node["type"] == "cumulative":
        return _cumulative(parameters, measures)
    if node["type"] == "simple":
        if direct := parameters.get("metric_aggregation_params"):
            return f"{direct['agg']}({parameters['expr'] or node['name']})"
        return _measured(parameters["measure"], measures)
    # A conversion, or a type that is newer than this.
    return f"a {node['type']} metric, defined in dbt"


def _cumulative(parameters: Mapping[str, Any], measures: Mapping[str, str]) -> str:
    more = parameters.get("cumulative_type_params") or {}
    window = more.get("window") or parameters.get("window")
    grain = more.get("grain_to_date") or parameters.get("grain_to_date")
    source = more.get("metric")
    what = _input(source) if source else _measured(parameters["measure"], measures)
    if window:
        return f"{what}, added up over the last {_window(window)}"
    return f"{what}, added up since the start of {'the ' + grain if grain else 'the data'}"


def _measured(measure: Mapping[str, Any], measures: Mapping[str, str]) -> str:
    formula = measures.get(measure["name"], measure["name"])
    return " ".join([formula, *(f"where {_readable(text)}" for text in _filters(measure))])


def _input(one: Mapping[str, Any]) -> str:
    """Write a metric that another one uses, with what is changed in it there."""
    text = one["name"]
    if one.get("offset_window"):
        text += f" of {_window(one['offset_window'])} before"
    if one.get("offset_to_grain"):
        text += f" at the start of the {one['offset_to_grain']}"
    text += "".join(f" where {_readable(condition)}" for condition in _filters(one))
    return f"{one['alias']} = {text}" if one.get("alias") else text


def _is_changed(one: Mapping[str, Any]) -> bool:
    return any(one.get(key) for key in ("alias", "offset_window", "offset_to_grain", "filter"))


def _window(window: Mapping[str, Any]) -> str:
    return f"{window['count']} {window['granularity']}{'s' if window['count'] > 1 else ''}"


def _with_filters(node: Mapping[str, Any]) -> list[Mapping[str, Any]]:
    parameters = node["type_params"]
    cumulative = parameters.get("cumulative_type_params") or {}
    one = (parameters.get(key) for key in ("measure", "numerator", "denominator"))
    several = parameters.get("metrics") or ()
    return [part for part in (node, *one, *several, cumulative.get("metric")) if part]


def _filters(node: Mapping[str, Any]) -> list[str]:
    declared = node.get("filter") or {}
    return [one["where_sql_template"].strip() for one in declared.get("where_filters", ())]


def _keys(condition: str) -> Iterator[str]:
    """Name everything in a filter that could be of another table.

    `Dimension('order__customer__grade')` is a column, `grade`, reached through two entities.
    Of any call that is not known here, every name counts.
    """
    for expression in _EXPRESSION.findall(condition):
        call = _CALL.match(expression)
        names = [name for name in _QUOTED.findall(expression) if name not in _GRAINS]
        if not call or not names:
            yield expression
            continue
        first, *others = names
        parts = first.split("__")
        yield from parts[:-1] if call[1] in {"Dimension", "TimeDimension"} else parts
        yield from others


def _readable(condition: str) -> str:
    """Turn `{{ Dimension('order__is_food') }} = true` into `order__is_food = true`."""
    return _EXPRESSION.sub(
        lambda found: " by ".join(_QUOTED.findall(found[1])) or found[0], condition
    )

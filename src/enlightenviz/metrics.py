"""The metrics that dbt declares: what each one means, and what it is computed from."""

import re
from collections.abc import Iterator, Mapping
from dataclasses import dataclass
from typing import Any

_DIMENSION = re.compile(r"\{\{\s*\w+\(\s*['\"](?:(\w+?)__)?(\w+)['\"][^}]*\}\}")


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
    # The entities that its filters name, each a key of some table.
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
        found[metric_id] = Metric(
            id=metric_id,
            name=node["name"],
            title=node["label"] or node["name"],
            type=node["type"],
            description=node["description"] or "",
            inputs=tuple(n for n in node["depends_on"]["nodes"] if n in nodes),
            tables=tuple(_tables(node, models)),
            every_table=frozenset(_every_table(metric_id, nodes, models)),
            definition="\n".join(lines),
            entities=frozenset(m[1] for text in filters for m in _DIMENSION.finditer(text) if m[1]),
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


def _readable(condition: str) -> str:
    """Turn `{{ Dimension('order__is_food') }} = true` into `order__is_food = true`."""
    return _DIMENSION.sub(lambda m: "__".join(part for part in m.groups() if part), condition)

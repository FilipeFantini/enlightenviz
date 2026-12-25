from typing import Any

import pytest
from conftest import DbtProject, run

from enlightenviz import metrics

ONE: dict[str, Any] = {"name": "revenue", "filter": None}
FOOD = {"where_filters": [{"where_sql_template": "{{ Dimension('order__is_food') }} = true\n"}]}


def metric(
    name: str, parents: list[str], kind: str = "simple", **parameters: object
) -> dict[str, Any]:
    if kind == "simple" and not parameters:
        parameters = {"expr": "amount", "metric_aggregation_params": {"agg": "sum"}}
    return {
        "unique_id": f"metric.shop.{name}",
        "name": name,
        "label": name.replace("_", " ").title(),
        "type": kind,
        "description": f"About {name}.",
        "type_params": parameters,
        "filter": None,
        "depends_on": {"macros": [], "nodes": parents},
    }


def semantic_model(table: str, *entities: str) -> dict[str, Any]:
    return {
        "measures": [{"name": "total", "agg": "sum", "expr": "amount"}],
        "entities": [{"name": name} for name in entities],
        "primary_entity": None,
        "depends_on": {"macros": [], "nodes": [f"model.shop.{table}"]},
    }


def declare(project: DbtProject, *declared: dict[str, Any]) -> None:
    for table, entity in (("fct_revenue", "order"), ("dim_employee", "employee")):
        project.manifest["semantic_models"][f"semantic_model.shop.{table}"] = semantic_model(
            table, entity
        )
    for one in declared:
        project.manifest["metrics"][one["unique_id"]] = one


@pytest.mark.parametrize(
    ("kind", "parameters", "said"),
    [
        ("simple", {"expr": None, "metric_aggregation_params": {"agg": "sum"}}, "sum(tested)"),
        # The older way: the metric points to a measure of the table's semantic model.
        ("simple", {"measure": {"name": "total", "filter": None}}, "sum(amount)"),
        (
            "simple",
            {"measure": {"name": "total", "filter": FOOD}},
            "sum(amount) where order__is_food = true",
        ),
        ("ratio", {"numerator": ONE, "denominator": {"name": "orders"}}, "revenue / orders"),
        (
            "ratio",
            {"numerator": ONE | {"filter": FOOD}, "denominator": ONE},
            "revenue where order__is_food = true / revenue",
        ),
        (
            "derived",
            {
                "expr": "now - then",
                "metrics": [
                    ONE,
                    ONE | {"alias": "then", "offset_window": {"count": 2, "granularity": "month"}},
                    ONE | {"alias": "now", "offset_to_grain": "month"},
                ],
            },
            """now - then
with then = revenue of 2 months before
with now = revenue at the start of the month""",
        ),
        (
            "cumulative",
            {"cumulative_type_params": {"metric": ONE, "window": None}},
            "revenue, added up since the start of the data",
        ),
        (
            "cumulative",
            {"cumulative_type_params": {"metric": ONE, "grain_to_date": "month"}},
            "revenue, added up since the start of the month",
        ),
        (
            "cumulative",
            {"measure": {"name": "total"}, "window": {"count": 7, "granularity": "day"}},
            "sum(amount), added up over the last 7 days",
        ),
        ("conversion", {"conversion_type_params": {}}, "a conversion metric, defined in dbt"),
    ],
)
def test_a_definition_reads_as_it_was_meant(
    kind: str, parameters: dict[str, Any], said: str
) -> None:
    node = metric("tested", ["semantic_model.shop.orders"], kind, **parameters)
    manifest = {
        "metrics": {node["unique_id"]: node},
        "semantic_models": {"semantic_model.shop.orders": semantic_model("orders", "order")},
    }
    assert metrics.read(manifest)[node["unique_id"]].definition == said


@pytest.mark.parametrize(
    ("condition", "keys", "said"),
    [
        ("{{ Dimension('order__is_food') }}", {"order"}, "order__is_food"),
        ('{{ Dimension("is_food") }}', set(), "is_food"),
        ("{{Dimension('order__customer__grade')}}", {"order", "customer"}, None),
        ("{{ Entity('employee') }}", {"employee"}, "employee"),
        ("{{ Entity('order__employee') }}", {"order", "employee"}, None),
        ("{{ TimeDimension('order__day', 'month') }}", {"order"}, "order__day by month"),
        ("{{ Dimension('order__day').grain('month') }}", {"order"}, "order__day by month"),
        ("{{ Dimension('grade', entity_path=['employee']) }}", {"employee"}, None),
        ("{{ Metric('wages', group_by=['order']) }}", {"wages", "order"}, None),
        ("{{ var_of_someone }}", {" var_of_someone "}, None),
    ],
)
def test_every_name_in_a_filter_that_may_be_of_another_table_is_known(
    condition: str, keys: set[str], said: str | None
) -> None:
    node = metric("tested", ["semantic_model.shop.orders"])
    node["filter"] = {"where_filters": [{"where_sql_template": f"{condition} = 1"}]}
    manifest = {
        "metrics": {node["unique_id"]: node},
        "semantic_models": {"semantic_model.shop.orders": semantic_model("orders", "order")},
    }
    found = metrics.read(manifest)[node["unique_id"]]
    assert found.entities == keys
    if said:
        assert found.definition.endswith(f"where {said} = 1")


def test_a_metric_has_the_path_from_its_source(
    project: DbtProject, monkeypatch: pytest.MonkeyPatch
) -> None:
    declare(
        project,
        metric("revenue", ["semantic_model.shop.fct_revenue"]),
        metric("growth", ["metric.shop.revenue"], "derived", expr="revenue * 2", metrics=[ONE]),
        metric("hidden_part", ["semantic_model.shop.fct_revenue"], is_private=True),
        metric("on_hidden", ["metric.shop.hidden_part"], "derived", expr="1", metrics=[ONE]),
    )
    # A board that reads a metric reads the tables behind it.
    project.exposure("revenue", ["metric.shop.growth"])
    assert run(project, monkeypatch) == 0
    root = project.root / "dist/public"
    page = (root / "metrics/growth.html").read_text()
    for table in ("erp.invoices", "stg_invoices", "fct_revenue"):
        assert f'href="../tables/{table}.html"' in page
    assert 'href="../metrics/revenue.html"' in page
    assert "derived metric" in page
    # Nobody asked for the SQL.
    assert "revenue * 2" not in page
    table = (root / "tables/fct_revenue.html").read_text()
    assert table.index("metrics/growth.html") < table.index("metrics/revenue.html")
    assert "../boards/revenue.html" in table
    assert "3 metrics" in (root / "index.html").read_text()
    assert not (root / "metrics/hidden_part.html").exists()
    # A metric made of a private one still has its path.
    assert 'href="../tables/fct_revenue.html"' in (root / "metrics/on_hidden.html").read_text()


def test_a_public_site_has_no_metric_from_outside_it(
    project: DbtProject, monkeypatch: pytest.MonkeyPatch
) -> None:
    by_grade = metric("revenue_by_grade", ["semantic_model.shop.fct_revenue"])
    by_grade["filter"] = {
        "where_filters": [{"where_sql_template": "{{ Dimension('employee__grade') }} = 1"}]
    }
    food = metric("food", ["semantic_model.shop.fct_revenue"])
    food["filter"] = FOOD
    declare(
        project,
        by_grade,
        food,
        metric("wages", ["semantic_model.shop.dim_employee"]),
        metric("wage_share", ["metric.shop.wages", "metric.shop.food"], "ratio")
        | {"type_params": {"numerator": {"name": "wages"}, "denominator": {"name": "food"}}},
    )
    project.config.write_text(
        project.config.read_text()
        .replace("login = false", 'login = false\nshow = ["sql"]')
        .replace("login = true", 'login = true\nshow = ["sql"]')
    )
    assert run(project, monkeypatch) == 0
    public, internal = project.root / "dist/public", project.root / "dist/internal"
    for path in public.rglob("*.html"):
        content = path.read_text()
        for secret in ("wage", "employee"):
            assert secret not in content, f"{secret} is in {path}"
    assert "1 more metric also reads tables" in (public / "metrics.html").read_text()
    assert "where order__is_food = true" in (public / "metrics/food.html").read_text()
    assert "wages / food" in (internal / "metrics/wage_share.html").read_text()
    assert "employee__grade = 1" in (internal / "metrics/revenue_by_grade.html").read_text()


def test_without_metrics_there_is_no_page_for_them(
    project: DbtProject, monkeypatch: pytest.MonkeyPatch
) -> None:
    assert run(project, monkeypatch) == 0
    assert not (project.root / "dist/public/metrics.html").exists()
    assert "metrics.html" not in (project.root / "dist/public/index.html").read_text()


def test_a_site_whose_metrics_are_all_left_out_says_so(
    project: DbtProject, monkeypatch: pytest.MonkeyPatch
) -> None:
    both = ["semantic_model.shop.fct_revenue", "semantic_model.shop.dim_employee"]
    declare(project, metric("per_person", both))
    assert run(project, monkeypatch) == 0
    public = project.root / "dist/public"
    assert not (public / "metrics.html").exists()
    assert "1 metric also reads tables that this site" in (public / "index.html").read_text()

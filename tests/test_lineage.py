import random
import re
from itertools import pairwise

from enlightenviz import lineage


def draw(
    subject: str, edges: list[tuple[str, str]], boards: tuple[str, ...] = ()
) -> lineage.Drawing:
    names = {name for edge in edges for name in edge} | {subject}
    parents: dict[str, list[str]] = {name: [] for name in names}
    children: dict[str, list[str]] = {name: [] for name in names}
    for parent, child in edges:
        parents[child].append(parent)
        children[parent].append(child)
    return lineage.draw(subject, parents, children, {name: name for name in names}, boards)


def test_the_path_to_a_board_is_lit_and_the_rest_is_not() -> None:
    edges = [("raw", "stg"), ("stg", "fct"), ("fct", "agg"), ("agg", "board"), ("fct", "unused")]
    drawing = draw("fct", edges, boards=("board",))
    assert {box.id for box in drawing.boxes if box.lit} == {"raw", "stg", "fct", "agg", "board"}
    assert [line.lit for line in drawing.lines] == [False, True, True, True, True]


def test_only_what_is_on_a_path_through_the_table_is_drawn() -> None:
    drawing = draw("b", [("a", "b"), ("a", "sibling"), ("b", "c"), ("a", "c"), ("other", "c")])
    assert {box.id for box in drawing.boxes} == {"a", "b", "c"}
    assert len(drawing.lines) == 2


def test_a_far_edge_goes_around_the_boxes_between() -> None:
    drawing = draw("a", [("a", "b"), ("b", "c"), ("a", "c")])
    boxes = {box.id: box for box in drawing.boxes}
    assert boxes["a"].x < boxes["b"].x < boxes["c"].x
    crossing = next(line.path for line in drawing.lines if "H" in line.path)
    height = float(re.findall(r" ([\d.]+)H", crossing)[0])
    assert not boxes["b"].y <= height <= boxes["b"].y + 44


def test_a_table_alone_is_a_drawing_too() -> None:
    drawing = draw("a", [])
    assert [box.id for box in drawing.boxes] == ["a"]
    assert drawing.hidden == 0


def test_a_long_history_is_cut_and_counted() -> None:
    chain = [f"t{n:03}" for n in range(100)]
    drawing = draw("t050", list(pairwise(chain)))
    assert len(drawing.boxes) <= lineage.MAX_BOXES
    assert len(drawing.boxes) + drawing.hidden == 100
    assert {"t049", "t051"} <= {box.id for box in drawing.boxes}


def test_the_nearest_tables_are_drawn_however_many() -> None:
    drawing = draw("hub", [("hub", f"t{n}") for n in range(100)])
    assert len(drawing.boxes) == 101


def test_a_large_random_project_keeps_the_rules() -> None:
    chance = random.Random(7)  # noqa: S311
    names = [f"t{n:02}" for n in range(60)]
    edges = [(a, b) for n, a in enumerate(names) for b in names[n + 1 :] if chance.random() < 0.05]
    for subject in names:
        drawing = draw(subject, edges)
        boxes = drawing.boxes
        for one in boxes:
            assert 0 <= one.x <= one.x + one.width <= drawing.width
            assert 0 <= one.y <= one.y + 44 <= drawing.height
            assert not [b for b in boxes if b is not one and b.x == one.x and abs(b.y - one.y) < 44]
        for line in drawing.lines:
            numbers = [float(x) for x in re.findall(r"[MCH ]([\d.]+)", line.path)]
            assert numbers[0] < numbers[-2]


def test_the_same_project_gives_the_same_drawing() -> None:
    edges = [("a", "c"), ("b", "c"), ("c", "d"), ("c", "e"), ("a", "b")]
    assert draw("c", edges) == draw("c", edges[::-1])


def test_a_name_in_capitals_gets_a_wider_box() -> None:
    small, large = (
        draw(name, []).boxes[0].width for name in ("customer_accounts", "CUSTOMER_ACCOUNTS")
    )
    assert large > small

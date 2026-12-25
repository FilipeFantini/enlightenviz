"""The path a number takes through one table, laid out as a drawing.

Every table is a box in a column: the subject in the middle, what it reads to the left,
what reads it to the right. A box stands as many columns away as the longest path between
the two, so every arrow goes from left to right.
"""

from collections.abc import Collection, Iterable, Mapping
from dataclasses import dataclass, field
from itertools import pairwise
from statistics import mean

Graph = Mapping[str, Collection[str]]

MAX_BOXES = 40
_BOX_HEIGHT, _ROW_GAP, _COLUMN_GAP, _MARGIN = 44, 18, 36, 12
_PADDING, _MIN_WIDTH, _MAX_LETTERS = 24, 96, 32


@dataclass(frozen=True)
class Box:
    id: str
    x: float
    y: float
    width: float
    label: str
    lit: bool


@dataclass(frozen=True)
class Line:
    path: str
    lit: bool


@dataclass(frozen=True)
class Drawing:
    width: float
    height: float
    boxes: tuple[Box, ...]
    lines: tuple[Line, ...]
    # Tables on the path, too far away to be drawn.
    hidden: int


@dataclass
class _Spot:
    """A box, or a point where a line crosses a column on its way to a farther one."""

    column: int
    box: str | None
    before: list["_Spot"] = field(default_factory=list)
    after: list["_Spot"] = field(default_factory=list)
    row: float = 0
    x: float = 0
    y: float = 0
    width: float = 0

    @property
    def height(self) -> int:
        return _BOX_HEIGHT if self.box else 0


def draw(
    subject: str,
    parents: Graph,
    children: Graph,
    labels: Mapping[str, str],
    boards: Collection[str],
) -> Drawing:
    """Draw the tables on a path through `subject`. The path that reaches a board is lit."""
    up, down = _distances(subject, parents), _distances(subject, children)
    everything = len(up) + len(down) + 1
    reach = max([1, *up.values(), *down.values()])
    while reach > 1 and _within(up, reach) + _within(down, reach) >= MAX_BOXES:
        reach -= 1
    before = {node for node, distance in up.items() if distance <= reach}
    after = {node for node, distance in down.items() if distance <= reach}

    columns = {subject: 0}
    columns |= {node: -n for node, n in _longest(subject, parents, before).items()}
    columns |= _longest(subject, children, after)
    edges = [
        (node, child)
        for group in (before | {subject}, after | {subject})
        for node in sorted(group)
        for child in sorted(children.get(node, ()))
        if child in group and node != child
    ]
    lit = before | {subject} | _leading_to(boards, after, parents)

    spots = {node: _Spot(column, node) for node, column in sorted(columns.items())}
    routes = [(_route(spots[node], spots[child]), {node, child} <= lit) for node, child in edges]
    layout = _arrange([*spots.values(), *(spot for route, _ in routes for spot in route[1:-1])])
    width, height = _place(layout, labels)
    return Drawing(
        width=width,
        height=height,
        boxes=tuple(
            Box(node, spot.x, spot.y, spot.width, shorten(labels[node]), node in lit)
            for node, spot in spots.items()
        ),
        # The lit lines last, so that they stay on top.
        lines=tuple(
            sorted((Line(_curve(route), on) for route, on in routes), key=lambda line: line.lit)
        ),
        hidden=everything - len(columns),
    )


def shorten(label: str) -> str:
    return label if len(label) <= _MAX_LETTERS else label[: _MAX_LETTERS - 1] + "…"


def _distances(subject: str, following: Graph) -> dict[str, int]:
    """The fewest steps from the subject to each table that `following` leads to."""
    found: dict[str, int] = {}
    edge, distance = {subject}, 0
    while edge:
        distance += 1
        edge = {n for node in edge for n in following.get(node, ())} - found.keys() - {subject}
        found |= dict.fromkeys(edge, distance)
    return found


def _within(distances: Mapping[str, int], reach: int) -> int:
    return sum(distance <= reach for distance in distances.values())


def _longest(subject: str, following: Graph, nodes: Collection[str]) -> dict[str, int]:
    """The most steps from the subject to each of `nodes`. dbt refuses a cycle, so it ends."""
    longest: dict[str, int] = {}
    edge, distance = {subject}, 0
    while edge:
        distance += 1
        edge = {n for node in edge for n in following.get(node, ()) if n in nodes}
        longest |= dict.fromkeys(edge, distance)
    return longest


def _leading_to(boards: Collection[str], after: Collection[str], parents: Graph) -> set[str]:
    found: set[str] = set()
    edge = {board for board in boards if board in after}
    while edge:
        found |= edge
        edge = {n for node in edge for n in parents.get(node, ()) if n in after} - found
    return found


def _route(start: _Spot, end: _Spot) -> list[_Spot]:
    middle = [_Spot(column, None) for column in range(start.column + 1, end.column)]
    route = [start, *middle, end]
    for one, other in pairwise(route):
        one.after.append(other)
        other.before.append(one)
    return route


def _arrange(spots: Iterable[_Spot]) -> list[list[_Spot]]:
    """Order each column by the mean position of its neighbours, which undoes most crossings."""
    columns: dict[int, list[_Spot]] = {}
    for spot in spots:
        columns.setdefault(spot.column, []).append(spot)
    layout = [columns[column] for column in sorted(columns)]
    for column in layout:
        _number(column)
    for _ in range(4):
        for column in layout[1:]:
            column.sort(key=lambda spot: mean(s.row for s in spot.before) if spot.before else 0)
            _number(column)
        for column in reversed(layout[:-1]):
            column.sort(key=lambda spot: mean(s.row for s in spot.after) if spot.after else 0)
            _number(column)
    return layout


def _number(column: list[_Spot]) -> None:
    """Number the rows around zero, so that columns of different heights compare."""
    for n, spot in enumerate(column):
        spot.row = n - (len(column) - 1) / 2


def _place(layout: list[list[_Spot]], labels: Mapping[str, str]) -> tuple[float, float]:
    heights = [sum(s.height for s in column) + _ROW_GAP * (len(column) - 1) for column in layout]
    x: float = _MARGIN
    for column, height in zip(layout, heights, strict=True):
        texts = [_text_width(shorten(labels[spot.box])) for spot in column if spot.box]
        width = max(_MIN_WIDTH, round(max(texts, default=0) + _PADDING))
        y = _MARGIN + (max(heights) - height) / 2
        for spot in column:
            spot.x, spot.y, spot.width = x, y, width
            y += spot.height + _ROW_GAP
        x += width + _COLUMN_GAP
    return x - _COLUMN_GAP + _MARGIN, max(heights) + 2 * _MARGIN


def _text_width(text: str) -> float:
    """Guess the width in pixels. Measured in San Francisco at 13 px, bold: wider than most."""
    return sum(10 if letter.isupper() or letter in "mw" else 7.2 for letter in text)


def _curve(route: list[_Spot]) -> str:
    parts: list[str] = []
    for one, other in pairwise(route):
        x1, y1 = one.x + one.width, one.y + one.height / 2
        x2, y2 = other.x, other.y + other.height / 2
        middle = (x1 + x2) / 2
        if not parts:
            parts.append(f"M{x1:g} {y1:g}")
        elif one.box is None:
            parts.append(f"H{x1:g}")
        parts.append(f"C{middle:g} {y1:g} {middle:g} {y2:g} {x2:g} {y2:g}")
    return "".join(parts)

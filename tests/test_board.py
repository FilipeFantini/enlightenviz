import pytest
from conftest import DbtProject

from enlightenviz import board
from enlightenviz.errors import BuildError


def test_the_size_is_the_drawings_and_not_an_icons(project: DbtProject) -> None:
    drawing = board.read(project.board("revenue", width=390, height=1148.55))
    assert (drawing.width, drawing.height) == (390, 1148.55)
    assert drawing.drawn_at.isoformat() == "2026-12-25T15:00:40+00:00"


def test_the_policy_and_the_guard_come_before_everything(project: DbtProject) -> None:
    drawing = board.read(project.board("revenue"))
    isolated = board.isolated(drawing, "../boards/revenue.html", "<meta>")
    head = isolated.split("<head>", 1)[1]
    assert head.startswith('<meta charset="utf-8"><meta http-equiv="Content-Security-Policy"')
    assert head.index("stop();location.replace") < head.index("<title>")
    # Browsers look for the encoding in the first 1024 bytes only.
    assert isolated.index("charset") < 1024
    added = head[: head.index("\n<title>")]
    assert isolated.replace(added, "") == drawing.html


@pytest.mark.parametrize(
    ("old", "new", "said"),
    [
        ("<head>", "<script>first()</script><head>", "does not start as"),
        ("<head>", '<head data-x="1">', "does not start as"),
        ('height="1032.5"', "", "does not declare"),
        ('width="1012"', 'width="100%"', "does not declare"),
        ("data-rendered-at", "data-other", "does not declare"),
    ],
)
def test_an_unknown_drawing_is_refused(project: DbtProject, old: str, new: str, said: str) -> None:
    path = project.board("revenue")
    text = path.read_text()
    assert old in text
    path.write_text(text.replace(old, new))
    with pytest.raises(BuildError, match=said):
        board.read(path)

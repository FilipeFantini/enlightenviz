"""A board drawn by dbt Charts: its size, its age, and the file that is safe to publish."""

import re
from dataclasses import dataclass
from datetime import datetime
from html.parser import HTMLParser
from pathlib import Path

from enlightenviz.errors import BuildError

# Matched to the letter, so that nothing can run before what we add after it.
_START = re.compile(r'\s*<!doctype html>\s*<html(?: lang="[\w-]*")?>\s*<head>', re.IGNORECASE)

# The board may run its own scripts and nothing else: load nothing, send nothing.
_POLICY = (
    "default-src 'none'; script-src 'unsafe-inline'; style-src 'unsafe-inline'; "
    "img-src data:; font-src data:; base-uri 'none'; form-action 'none'"
)

# The frame may not open a window, so a link asks our page, where static/board.js opens it. It
# also keeps a click from taking the frame itself elsewhere, which would leave an error in the
# board's place.
_LINKS = (
    '<script>addEventListener("click",(event)=>{const a=event.target.closest("a");'
    'const link=a&&(a.getAttribute("href")||a.getAttribute("xlink:href"));'
    'if(link&&!link.startsWith("#")){event.preventDefault();parent.postMessage({link},"*")}'
    "},true)</script>"
)


@dataclass(frozen=True)
class Drawing:
    width: float
    height: float
    drawn_at: datetime
    html: str


def read(path: Path) -> Drawing:
    fix = "draw it with `dct render --format html` (tested with dbt Charts 1.0.0)"
    try:
        html = path.read_text(encoding="utf-8")
    except FileNotFoundError:
        raise BuildError(str(path), "the drawing does not exist", fix) from None
    if not _START.match(html):
        raise BuildError(str(path), "it does not start as a page of dbt Charts does", fix)
    parser = _FindDrawing()
    parser.feed(html)
    try:
        width, height = float(parser.found["width"]), float(parser.found["height"])
        drawn_at = datetime.fromisoformat(parser.found["data-rendered-at"])
    except (KeyError, ValueError):
        raise BuildError(
            str(path), "it does not declare its width, height and `data-rendered-at`", fix
        ) from None
    return Drawing(width, height, drawn_at, html)


def isolated(drawing: Drawing, page: str, generator: str) -> str:
    """Add the policy, and a guard for when the file is opened by its own address.

    The frame's sandbox holds only inside the frame. Opened alone, the file would run as
    part of our site, so the guard stops the browser before it reads any further and goes
    to `page`, where the board is framed.
    """
    start = _START.match(drawing.html)
    if start is None:
        raise AssertionError("read() accepted a drawing with another start")
    added = (
        f'<meta charset="utf-8"><meta http-equiv="Content-Security-Policy" content="{_POLICY}">'
        f'<script>if(self===top){{stop();location.replace("{page}")}}</script>'
        f"{_LINKS}{generator}"
    )
    return drawing.html[: start.end()] + added + drawing.html[start.end() :]


class _FindDrawing(HTMLParser):
    def __init__(self) -> None:
        super().__init__()
        self.found: dict[str, str] = {}

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag == "svg" and not self.found and any(name == "data-rendered-at" for name, _ in attrs):
            self.found = {name: value or "" for name, value in attrs}

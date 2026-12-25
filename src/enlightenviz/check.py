"""Ask an address for the site as a stranger would, and see whether it answers.

The files do not protect themselves: a login is a proxy in front of them, and a host often
gives a second address that the proxy does not cover. The one thing that proves a login works
is a request without one, being refused.
"""

import re
from collections.abc import Iterable
from dataclasses import dataclass
from http.client import HTTPException
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.parse import quote, urlsplit
from urllib.request import Request, urlopen

from enlightenviz.errors import BuildError

OPEN, REFUSED, PUBLIC, UNKNOWN = "open", "refused", "public", "unknown"

# At the root of every site.
_ROOT = ("", "index.html", "index.json", "tables.html", "health.html", "search.html")
_DECLARED = re.compile(
    rb'(?:<meta name="generator" content=|"generator": )"EnlightenViz, login=(true|false)"'
)
_HEAD_BYTES = 65536
_SECONDS = 15


@dataclass(frozen=True)
class Answer:
    address: str
    state: str
    said: str


def declared(*, login: bool) -> str:
    """Name in each file what the site was declared to be, so that this can tell."""
    return f"EnlightenViz, login={'true' if login else 'false'}"


def generator(*, login: bool) -> str:
    return f'<meta name="generator" content="{declared(login=login)}">'


def check(address: str, site: Path | None) -> list[Answer]:
    """Ask for the files at the root, and one of each kind in each directory of `site`, if given."""
    if urlsplit(address).scheme not in {"http", "https"} or not urlsplit(address).netloc:
        raise BuildError(address, "it is not a web address", "write it from https:// on")
    pages = [*_ROOT, *(_one_of_each(site) if site else ())]
    return [_ask(f"{address.rstrip('/')}/{quote(page)}") for page in pages]


def _one_of_each(site: Path) -> Iterable[str]:
    """A proxy may cover the root and forget what is under it."""
    if not (site / "index.html").is_file():
        raise BuildError(str(site), "there is no site in it", "run `enlightenviz build` first")
    for directory in sorted(path for path in site.iterdir() if path.is_dir()):
        for kind in ("*.html", "*.json"):
            if page := min(directory.glob(kind), default=None):
                yield f"{directory.name}/{page.name}"


def _ask(address: str) -> Answer:
    # No cookie and no credential. Some hosts refuse a program that says it is Python, which
    # would look like a login.
    headers = {"User-Agent": "Mozilla/5.0 (compatible; enlightenviz check)"}
    try:
        with urlopen(Request(address, headers=headers), timeout=_SECONDS) as answer:  # noqa: S310
            return _read(address, answer.url, answer.read(_HEAD_BYTES))
    except HTTPError as error:
        return _refusal(address, error.code, by_a_filter="cf-mitigated" in error.headers)
    except (URLError, HTTPException, OSError) as error:
        return Answer(address, UNKNOWN, f"no answer: {error}")


def _read(address: str, final: str, content: bytes) -> Answer:
    found = _DECLARED.search(content)
    if found:
        if found[1] == b"true":
            return Answer(address, OPEN, "anyone can read it, and it was built with login = true")
        return Answer(address, PUBLIC, "anyone can read it, as login = false says")
    if final != address:
        return Answer(address, REFUSED, f"sent to {_without_query(final)}")
    return Answer(address, UNKNOWN, "it answered with a page that is not of this site")


def _refusal(address: str, code: int, *, by_a_filter: bool) -> Answer:
    if by_a_filter:  # Cloudflare names it in a header
        return Answer(address, UNKNOWN, f"{code}, from a filter against robots and not a login")
    if code in {401, 403}:
        return Answer(address, REFUSED, str(code))
    return Answer(address, UNKNOWN, f"{code}, which says nothing about a login")


def _without_query(address: str) -> str:
    """Leave out what a login page carries in its address, which may be a token."""
    return address.split("?", 1)[0].split("#", 1)[0]

from pathlib import Path

import pytest

from enlightenviz import config
from enlightenviz.errors import BuildError

PROJECT = """
[[project]]
id = "a"
title = "A"
question = "?"
paths = ["models"]
"""
BOARD = """
[[project.board]]
name = "b"
drawing = "b.html"
"""
SITE = """
[[site]]
output = "dist"
login = false
projects = ["a"]
"""


def load(tmp_path: Path, text: str) -> config.Config:
    path = tmp_path / "enlightenviz.toml"
    path.write_text(text)
    return config.load(path)


def test_paths_start_at_the_file(tmp_path: Path) -> None:
    loaded = load(tmp_path, PROJECT + SITE)
    assert loaded.target == tmp_path / "target"
    assert loaded.run_results is None
    chosen = load(tmp_path, 'run_results = "kept.json"' + PROJECT + SITE)
    assert chosen.run_results == tmp_path / "kept.json"
    assert loaded.sites[0].output == tmp_path / "dist"


@pytest.mark.parametrize(
    ("text", "said"),
    [
        ("title = ", "not valid TOML"),
        (SITE, "there is no `project`"),
        (PROJECT, "there is no `site`"),
        ("colour = 1\n" + PROJECT + SITE, "unknown key `colour`"),
        (PROJECT + "colour = 1\n" + SITE, "unknown key `colour`"),
        (PROJECT + SITE + "colour = 1\n", "unknown key `colour`"),
        (PROJECT + SITE.replace("login = false", ""), "`login` must be true or false"),
        (PROJECT + SITE.replace('["a"]', '"all"'), "a project added later would be public"),
        (PROJECT + SITE + 'show = ["sql", "data"]\n', "`show` cannot have `data`"),
        (PROJECT + SITE.replace('["a"]', '"a"'), "`projects` must be a list"),
        ("title = 1\n" + PROJECT + SITE, "`title` must be a text"),
        (PROJECT.replace('"a"', '"A b"') + SITE, "used in addresses"),
        (PROJECT.replace('["models"]', '"models"') + SITE, "`paths` must be a list"),
        (PROJECT + PROJECT + SITE, "`a` appears twice"),
        (PROJECT + SITE.replace('"a"', '"b"'), "no project `b`"),
        (PROJECT + BOARD + 'phone_dark = "x.html"\n' + SITE, "a `phone_dark` and no `phone`"),
        (PROJECT + SITE + SITE, "share a directory"),
        (PROJECT + SITE + SITE.replace("dist", "dist/inner"), "share a directory"),
    ],
)
def test_a_wrong_file_is_refused_and_the_reason_named(tmp_path: Path, text: str, said: str) -> None:
    with pytest.raises(BuildError, match=r"Fix: ") as error:
        load(tmp_path, text)
    assert said in str(error.value)


def test_a_missing_file_is_named(tmp_path: Path) -> None:
    with pytest.raises(BuildError, match=r"nothing\.toml: the file does not exist"):
        config.load(tmp_path / "nothing.toml")

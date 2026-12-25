import re
from importlib.metadata import requires


def test_two_packages_are_all_that_an_install_brings() -> None:
    """Section 8 of docs/design.md: a third is the operator's decision."""
    found: set[str] = set()
    left = ["enlightenviz"]
    while left:
        for requirement in requires(left.pop()) or []:
            name = re.split(r"[^\w.-]", requirement)[0].lower()
            if "extra ==" not in requirement and name not in found:
                found.add(name)
                left.append(name)
    assert found == {"jinja2", "markupsafe"}

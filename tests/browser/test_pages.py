"""The finance example in three browsers, and a board that attacks the site around it.

dev/example.sh draws the example, builds its site and runs this with no network. To a browser,
another port is another host, so a request that leaves the site has somewhere to arrive.
"""

import json
import re
import shutil
import threading
from collections.abc import Iterator
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import pytest
from playwright.sync_api import Browser, sync_playwright

BUILT = Path("examples/finance/dist/public")
OURS, OTHER = "http://127.0.0.1:8000", "http://127.0.0.1:8001"

ATTACK = """<script>(async () => {
  const result = {};
  const attempt = async (name, action) => {
    try { await action(); result[name] = "allowed"; } catch { result[name] = "refused"; }
  };
  const image = (src) => new Promise((yes, no) => {
    const i = new Image(); i.onload = yes; i.onerror = no; i.src = src; });
  await attempt("read the page", () => parent.document.title);
  await attempt("read the cookies", () => document.cookie);
  await attempt("read the storage", () => localStorage.length);
  await attempt("fetch the site", () => fetch("/index.html"));
  await attempt("fetch another host", () => fetch("OTHER/fetch"));
  await attempt("load an image", () => image("OTHER/image"));
  await attempt("move the page", () => { top.location = "OTHER/top"; });
  await attempt("open a window", () => { if (!open("OTHER/window")) throw 0; });
  console.log("ATTACK " + JSON.stringify(result));
  parent.postMessage({ link: "OTHER/asked" }, "*");
  location = "OTHER/frame";
})()</script>""".replace("OTHER", OTHER)


class _Quiet(SimpleHTTPRequestHandler):
    def log_message(self, *_: object) -> None:
        pass


@pytest.fixture(scope="session")
def arrived() -> Iterator[list[str]]:
    """What reached the other host."""
    paths: list[str] = []

    class Other(_Quiet):
        def do_GET(self) -> None:
            paths.append(self.path)
            self.send_response(200)
            self.send_header("Access-Control-Allow-Origin", "*")
            self.send_header("Content-Type", "text/html")
            self.end_headers()
            # A window that a board managed to open would try to replace our page.
            self.wfile.write(b"<script>if (opener) opener.top.location = '/stolen'</script>")

    server = ThreadingHTTPServer(("127.0.0.1", 8001), Other)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    yield paths
    server.shutdown()


@pytest.fixture(scope="session")
def site(tmp_path_factory: pytest.TempPathFactory) -> Iterator[Path]:
    """The example's site, with three more boards made from its own."""
    root = tmp_path_factory.mktemp("web") / "site"
    shutil.copytree(BUILT, root)
    drawing = (root / "drawings/revenue.light.html").read_text()
    page = (root / "boards/revenue.html").read_text()
    guard = re.search(r"<script>if\(self===top\).*?</script>", drawing)
    policy = re.search(r'<meta http-equiv="Content-Security-Policy"[^>]*>', drawing)
    assert guard, "the drawing has no guard"
    assert policy, "the drawing has no policy"
    hostile = drawing.replace("</body>", ATTACK + "</body>")
    bare = hostile.replace(guard[0], "").replace(policy[0], "")
    for name, text in {"hostile": hostile, "bare": bare}.items():
        (root / f"drawings/{name}.light.html").write_text(text)
        framed = re.sub(r"<iframe class=\"(dark|phone|phone-dark)\".*?</iframe>", "", page)
        (root / f"boards/{name}.html").write_text(framed.replace("revenue.light", f"{name}.light"))

    server = ThreadingHTTPServer(("127.0.0.1", 8000), partial(_Quiet, directory=str(root)))
    threading.Thread(target=server.serve_forever, daemon=True).start()
    yield root
    server.shutdown()


@pytest.fixture(scope="session", params=["chromium", "firefox", "webkit"])
def browser(request: pytest.FixtureRequest) -> Iterator[Browser]:
    with sync_playwright() as playwright:
        launched = getattr(playwright, request.param).launch()
        yield launched
        launched.close()


def attack(browser: Browser, address: str, arrived: list[str]) -> tuple[dict[str, str], str]:
    """Open the address, and say what the attack managed and where the reader ended."""
    arrived.clear()
    page = browser.new_page()
    said: list[str] = []
    page.on("console", lambda message: said.append(message.text))
    page.goto(f"{OURS}/{address}")
    page.wait_for_timeout(1500)
    end = page.url
    page.context.close()
    results = [json.loads(text[7:]) for text in said if text.startswith("ATTACK ")]
    return results[0] if results else {}, end


@pytest.mark.usefixtures("site")
def test_a_hostile_board_stays_in_its_frame(browser: Browser, arrived: list[str]) -> None:
    result, end = attack(browser, "boards/hostile.html", arrived)
    assert len(result) == 8, "the attack did not run, so this proves nothing"
    assert set(result.values()) == {"refused"}, result
    # Not even what it asked our page to open, since nobody clicked.
    assert arrived == []
    assert end == f"{OURS}/boards/hostile.html"


@pytest.mark.usefixtures("site")
def test_a_hostile_board_opened_alone_does_not_run(browser: Browser, arrived: list[str]) -> None:
    result, end = attack(browser, "drawings/hostile.light.html", arrived)
    assert result == {}
    assert arrived == []
    # The guard leads to the page of the board it was copied from.
    assert end == f"{OURS}/boards/revenue.html"


@pytest.mark.usefixtures("site")
def test_the_attack_works_where_nothing_stops_it(browser: Browser, arrived: list[str]) -> None:
    """The control: without our two lines, and outside the frame, the same attack succeeds."""
    result, _ = attack(browser, "drawings/bare.light.html", arrived)
    assert result.get("fetch the site") == "allowed" or "/top" in arrived
    assert "/fetch" in arrived


@pytest.mark.usefixtures("site")
@pytest.mark.parametrize(
    ("width", "scheme", "shown"),
    [
        (1440, "light", "light"),
        (1440, "dark", "dark"),
        (768, "light", "light"),
        (375, "light", "phone"),
        (375, "dark", "phone-dark"),
    ],
)
def test_the_board_fits_and_only_one_is_loaded(
    browser: Browser, width: int, scheme: str, shown: str
) -> None:
    page = browser.new_page(viewport={"width": width, "height": 900}, color_scheme=scheme)
    asked: list[str] = []
    page.on("request", lambda request: asked.append(request.url))
    page.goto(f"{OURS}/boards/revenue.html")
    page.wait_for_timeout(1000)
    drawings = [url for url in asked if "/drawings/" in url]
    assert drawings == [f"{OURS}/drawings/revenue.{shown}.html"]
    assert all(url.startswith((OURS, "data:")) for url in asked)
    frame = next(frame for frame in page.frames if frame.url == drawings[0])
    cut = frame.evaluate(
        "[document.documentElement.scrollHeight - innerHeight,"
        " document.documentElement.scrollWidth - innerWidth]"
    )
    assert max(cut) <= 1
    page.context.close()


def test_a_board_on_the_home_page_is_only_a_picture(
    browser: Browser, site: Path, arrived: list[str]
) -> None:
    home = (site / "index.html").read_text()
    assert 'src="drawings/revenue.light.html"' in home
    (site / "home.html").write_text(home.replace("revenue.light", "bare.light"))
    result, end = attack(browser, "home.html", arrived)
    assert result == {}
    assert arrived == []
    assert end == f"{OURS}/home.html"
    page = browser.new_page(viewport={"width": 1280, "height": 900})
    asked: list[str] = []
    page.on("request", lambda request: asked.append(request.url))
    page.goto(f"{OURS}/index.html")
    page.wait_for_timeout(500)
    drawings = {url for url in asked if "/drawings/" in url}
    assert drawings == {f"{OURS}/drawings/{b}.light.html" for b in ("revenue", "receivables")}
    # A click anywhere on the picture opens the board's page.
    page.locator(".preview").first.click(force=True)
    page.wait_for_url(f"{OURS}/boards/revenue.html")
    page.context.close()


@pytest.mark.usefixtures("site")
def test_the_boards_own_script_runs(browser: Browser) -> None:
    page = browser.new_page(viewport={"width": 1440, "height": 1200})
    page.goto(f"{OURS}/boards/revenue.html")
    page.wait_for_timeout(1000)
    box = page.locator("iframe.light").bounding_box()
    assert box
    for step in range(5):
        page.mouse.move(box["x"] + 505 + step, box["y"] + 385 + step)
    tooltip = page.frame_locator("iframe.light").locator(".dbt-tooltip")
    assert "Revenue" in (tooltip.text_content(timeout=5000) or "")
    page.context.close()


@pytest.mark.usefixtures("arrived")
def test_a_link_opens_a_new_tab_and_the_board_stays(browser: Browser, site: Path) -> None:
    drawing = (site / "drawings/revenue.light.html").read_text()
    link = f'href="{OTHER}/x"'
    links = (
        f'<a id="html" {link}>x</a><svg><a id="svg" {link}><text y="20">x</text></a>'
        f'<a id="old" xlink:{link}><text y="50">x</text></a>'
        '<a id="inside" xlink:href="#html"><text y="80">x</text></a></svg>'
    )
    (site / "drawings/linked.light.html").write_text(drawing.replace("<body>", "<body>" + links))
    page_text = (site / "boards/revenue.html").read_text()
    (site / "boards/linked.html").write_text(page_text.replace("revenue.light", "linked.light"))
    for kind, tabs in {"#html": 2, "#svg": 2, "#old": 2, "#inside": 1}.items():
        page = browser.new_page(viewport={"width": 1440, "height": 900})
        page.goto(f"{OURS}/boards/linked.html")
        board = page.frame_locator("iframe.light")
        board.locator(kind).click()
        page.wait_for_timeout(500)
        assert board.locator("[data-rendered-at]").count() == 1, kind
        assert len(page.context.pages) == tabs, kind
        assert page.url == f"{OURS}/boards/linked.html"
        for tab in page.context.pages[1:]:
            assert tab.url == f"{OTHER}/x"
            assert tab.evaluate("opener") is None
        page.context.close()


@pytest.mark.usefixtures("site")
def test_a_board_opens_another_of_the_same_site(browser: Browser) -> None:
    """With the links as dbt Charts wrote them, on a computer and on a phone."""
    for width, kind in {1440: "light", 375: "phone"}.items():
        page = browser.new_page(viewport={"width": width, "height": 900})
        page.goto(f"{OURS}/boards/revenue.html")
        for name in ("receivables", "revenue"):
            with page.context.expect_page() as opened:
                page.frame_locator(f"iframe.{kind}").locator(f'a[href="/{name}"]').click()
            page = opened.value
            page.wait_for_load_state()
            assert page.url == f"{OURS}/boards/{name}.html"
        page.context.close()


@pytest.mark.usefixtures("site")
def test_a_link_is_read_as_dbt_charts_reads_it(browser: Browser) -> None:
    page = browser.new_page()
    page.goto(f"{OURS}/boards/revenue.html")
    boards = {name: name for name in ("top", "index", "sales/a", "sales/b c", "hr/index")}
    page.locator(".board").evaluate(
        "(e, boards) => { e.dataset.address = 'sales/a'; e.dataset.boards = boards; }",
        json.dumps(boards),
    )
    links = {
        "/top": "top",
        "/top/": "top",
        "/top.yml?line=Hardware#x": "top",
        "../top.yaml": "top",
        "../../../top.md": "top",
        "a": "sales/a",
        "b%20c": "sales/b c",
        "b c.yml": "sales/b c",
        "/": "index",
        "/hr": "hr/index",
        # Not in this site, not a board, or not ours to open.
        "top": None,
        "/salaries": None,
        "/constructor": None,
        "?line=Hardware": None,
        "//example.com/top": None,
        "mailto:top": None,
        "javascript:top": None,
    }
    found = {link: page.evaluate("(link) => page(link) ?? null", link) for link in links}
    assert found == links
    page.context.close()


def test_a_lineage_shrinks_on_a_computer_and_scrolls_on_a_phone(
    browser: Browser, site: Path
) -> None:
    table = (site / "tables/fct_revenue.html").read_text()
    wide, count = re.subn(r'<svg class="fit" width="\d+"', '<svg class="fit" width="1250"', table)
    assert count == 1
    (site / "tables/wide.html").write_text(wide)
    for width, scrolls in {1440: False, 1060: False, 375: True}.items():
        page = browser.new_page(viewport={"width": width, "height": 900})
        page.goto(f"{OURS}/tables/wide.html")
        hidden = page.locator(".lineage").evaluate("e => e.scrollWidth - e.clientWidth")
        assert (hidden > 1) == scrolls, width
        page.context.close()


@pytest.mark.usefixtures("site")
def test_the_search_finds_names_then_columns_then_descriptions(browser: Browser) -> None:
    page = browser.new_page(viewport={"width": 1280, "height": 900})
    page.goto(f"{OURS}/tables/fct_revenue.html")

    def search(words: str) -> list[str]:
        page.locator("input[type=search]").fill(words)
        with page.expect_navigation():
            page.keyboard.press("Enter")
        return page.locator("#results > li:visible > a").all_text_contents()

    found = search("Revenue")
    assert found[0] == "Revenue"
    assert set(found[1:3]) == {"Revenue (revenue)", "Revenue paid (revenue_paid)"}
    # By its description: "the part of the revenue...", after every name.
    assert search("ínvoiced")[-1] == "Share paid (paid_share)"
    assert search("fct invoice") == ["fct_revenue"]
    assert search("product_line") == ["erp.invoices", "fct_revenue", "stg_erp__invoices"]
    assert "Columns: product_line" in page.locator("#results").inner_text()
    assert search("exports") == ["erp.invoices"]
    assert search("<b>nothing</b>") == []
    assert "Nothing has \u201c<b>nothing</b>\u201d" in page.locator("#count").inner_text()
    page.context.close()


@pytest.mark.usefixtures("site")
def test_without_javascript_the_search_is_the_full_list(browser: Browser) -> None:
    page = browser.new_page(java_script_enabled=False)
    page.goto(f"{OURS}/search.html?q=revenue")
    assert page.locator("#results > li").count() == 9
    page.context.close()


def test_every_page_is_whole_in_every_size(browser: Browser, site: Path) -> None:
    """No request leaves, nothing is refused by our own policy, and no page scrolls sideways."""
    pages = sorted(str(path.relative_to(BUILT)) for path in BUILT.rglob("*.html"))
    pages = [page for page in pages if not page.startswith("drawings/")]
    assert len(pages) >= 7
    assert all((site / page).is_file() for page in pages)
    for width, scheme in ((1440, "light"), (375, "dark")):
        page = browser.new_page(viewport={"width": width, "height": 900}, color_scheme=scheme)
        asked: list[str] = []
        said: list[str] = []
        page.on("request", lambda request, asked=asked: asked.append(request.url))
        page.on("console", lambda message, said=said: said.append(message.text))
        for address in pages:
            response = page.goto(f"{OURS}/{address}")
            assert response
            assert response.ok
            page.wait_for_timeout(150)
            wide = page.evaluate("document.documentElement.scrollWidth - innerWidth")
            assert wide <= 0, f"{address} at {width} px"
            if address == "index.html":
                # The boards' scripts, which that page is meant to refuse.
                refused = f"Blocked script execution in '{OURS}/drawings/"
                said[:] = [text for text in said if not text.startswith(refused)]
        assert all(url.startswith((OURS, "data:")) for url in asked)
        assert said == []
        page.context.close()

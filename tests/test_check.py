import json
import sys
import threading
from collections.abc import Callable, Iterator
from functools import partial
from http.server import BaseHTTPRequestHandler, SimpleHTTPRequestHandler, ThreadingHTTPServer

import pytest
from conftest import DbtProject, run

from enlightenviz import cli

Given = tuple[int, dict[str, str], bytes]
Serve = Callable[[Callable[..., BaseHTTPRequestHandler]], str]


@pytest.fixture
def serve() -> Iterator[Serve]:
    servers: list[ThreadingHTTPServer] = []

    def start(handler: Callable[..., BaseHTTPRequestHandler]) -> str:
        server = ThreadingHTTPServer(("127.0.0.1", 0), handler)
        threading.Thread(target=server.serve_forever, args=(0.01,), daemon=True).start()
        servers.append(server)
        return f"http://127.0.0.1:{server.server_port}"

    yield start
    for server in servers:
        server.shutdown()
        server.server_close()


def answers(give: Callable[[str], Given]) -> type[BaseHTTPRequestHandler]:
    class Handler(BaseHTTPRequestHandler):
        def do_GET(self) -> None:
            code, headers, body = give(self.path)
            self.send_response(code)
            for name, value in headers.items():
                self.send_header(name, value)
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, *_: object) -> None:
            pass

    return Handler


def files(project: DbtProject, site: str) -> Callable[..., BaseHTTPRequestHandler]:
    class Quiet(SimpleHTTPRequestHandler):
        def log_message(self, *_: object) -> None:
            pass

    return partial(Quiet, directory=str(project.root / "dist" / site))


def ask(monkeypatch: pytest.MonkeyPatch, *arguments: str) -> int:
    monkeypatch.setattr(sys, "argv", ["enlightenviz", "check", *arguments])
    return cli.main()


def test_an_internal_site_that_answers_fails(
    project: DbtProject,
    serve: Serve,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    assert run(project, monkeypatch) == 0
    assert ask(monkeypatch, serve(files(project, "internal"))) == 1
    assert "it answers without a login" in capsys.readouterr().err


def test_a_public_site_that_answers_is_as_declared(
    project: DbtProject, serve: Serve, monkeypatch: pytest.MonkeyPatch
) -> None:
    assert run(project, monkeypatch) == 0
    site = str(project.root / "dist/public")
    assert ask(monkeypatch, serve(files(project, "public")), "--site", site) == 0


@pytest.mark.parametrize("code", [401, 403])
def test_a_refusal_passes(serve: Serve, monkeypatch: pytest.MonkeyPatch, code: int) -> None:
    assert ask(monkeypatch, serve(answers(lambda _: (code, {}, b"Who are you?")))) == 0


def test_a_page_to_sign_in_passes_and_its_token_is_not_printed(
    serve: Serve, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    login = serve(answers(lambda _: (200, {}, b"<h1>Sign in</h1>")))
    site = serve(answers(lambda _: (302, {"Location": f"{login}/in?state=TOKEN"}, b"")))
    assert ask(monkeypatch, site) == 0
    said = capsys.readouterr().out
    assert f"sent to {login}/in)" in said
    assert "TOKEN" not in said


def test_a_redirect_to_the_same_site_is_not_a_login(
    project: DbtProject, serve: Serve, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Such as from the bare domain to www, where the pages are open."""
    assert run(project, monkeypatch) == 0
    real = serve(files(project, "internal"))
    moved = serve(answers(lambda path: (301, {"Location": real + path}, b"")))
    assert ask(monkeypatch, moved) == 1


def test_a_proxy_that_forgets_a_directory_is_found(
    project: DbtProject,
    serve: Serve,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    assert run(project, monkeypatch) == 0
    site = project.root / "dist/internal"

    def give(path: str) -> Given:
        if path.startswith("/drawings/"):
            return 200, {}, (site / path[1:]).read_bytes()
        return 401, {}, b""

    address = serve(answers(give))
    assert ask(monkeypatch, address) == 0
    assert ask(monkeypatch, address, "--site", str(site)) == 1
    assert "open: " + address + "/drawings/revenue.dark.html" in capsys.readouterr().out


@pytest.mark.parametrize(
    ("answer", "said"),
    [
        ((200, {}, b"another site"), "not of this site"),
        ((404, {}, b""), "says nothing about a login"),
        ((500, {}, b""), "says nothing about a login"),
        ((403, {"cf-mitigated": "challenge"}, b""), "a filter against robots"),
    ],
)
def test_what_proves_nothing_does_not_pass(
    serve: Serve,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    answer: Given,
    said: str,
) -> None:
    assert ask(monkeypatch, serve(answers(lambda _: answer))) == 1
    printed = capsys.readouterr()
    assert said in printed.out
    assert "proves nothing" in printed.err


def test_an_address_that_does_not_answer_does_not_pass(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    assert ask(monkeypatch, "http://127.0.0.1:1") == 1
    assert "no answer" in capsys.readouterr().out
    assert ask(monkeypatch, "data.example.com") == 1
    assert "not a web address" in capsys.readouterr().err


def test_a_check_can_answer_in_json_and_finds_data_that_is_open(
    project: DbtProject,
    serve: Serve,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """A proxy may cover the pages and forget the files with their data."""
    assert run(project, monkeypatch) == 0
    capsys.readouterr()
    site = project.root / "dist/internal"

    def give(path: str) -> Given:
        if path.endswith(".json"):
            return 200, {}, (site / path[1:]).read_bytes()
        return 401, {}, b""

    address = serve(answers(give))
    assert ask(monkeypatch, address, "--site", str(site), "--json") == 1
    said = json.loads(capsys.readouterr().out)
    assert said["error"]["problem"] == "it answers without a login"
    assert [a["address"] for a in said["answers"] if a["state"] == "open"] == [
        f"{address}/{name}"
        for name in ("index.json", "boards/revenue.json", "tables/dim_employee.json")
    ]

"""Controllo degli aggiornamenti: server HTTP finto su 127.0.0.1, mai la rete vera."""

from __future__ import annotations

import contextlib
import json
import socket
import threading
import time
from collections.abc import Iterator
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any

import pytest

from lettore import updates
from lettore.updates import Asset, UpdateInfo, check_for_update, parse_version

RELEASE: dict[str, Any] = {
    "tag_name": "v1.4.0",
    "html_url": "https://example.test/releases/v1.4.0",
    "assets": [
        {
            "name": "Bardloop-1.4.0-mac.zip",
            "browser_download_url": "https://example.test/dl/mac.zip",
            "size": 1234,
        },
        {
            "name": "Bardloop-1.4.0-Setup.exe",
            "browser_download_url": "https://example.test/dl/Setup.exe",
            "size": 5678,
        },
    ],
}


class FakeGitHub:
    """Risponde a ogni GET con lo stato e il corpo scelti dal test."""

    def __init__(self) -> None:
        self.status = 200
        self.body: bytes = json.dumps(RELEASE).encode()
        self.delay_s = 0.0
        self.requests: list[dict[str, str]] = []
        fake = self

        class Handler(BaseHTTPRequestHandler):
            def do_GET(self) -> None:  # noqa: N802 - nome fisso di http.server
                fake.requests.append(dict(self.headers))
                time.sleep(fake.delay_s)
                self.send_response(fake.status)
                self.send_header("Content-Length", str(len(fake.body)))
                self.end_headers()
                with contextlib.suppress(OSError):  # il client può aver già rinunciato (timeout)
                    self.wfile.write(fake.body)

            def log_message(self, *args: object) -> None:
                pass

        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.server.daemon_threads = True
        self.url = f"http://127.0.0.1:{self.server.server_port}/releases/latest"
        self.thread = threading.Thread(
            target=self.server.serve_forever, kwargs={"poll_interval": 0.01}, daemon=True
        )
        self.thread.start()

    def set_release(self, **changes: Any) -> None:
        self.body = json.dumps({**RELEASE, **changes}).encode()

    def close(self) -> None:
        self.server.shutdown()
        self.server.server_close()


@pytest.fixture
def github() -> Iterator[FakeGitHub]:
    fake = FakeGitHub()
    yield fake
    fake.close()


def unused_url() -> str:
    """Un indirizzo locale dove nessuno ascolta: la connessione viene rifiutata."""
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
    return f"http://127.0.0.1:{port}/releases/latest"


# --- confronto di versioni ----------------------------------------------------------------


@pytest.mark.parametrize(
    ("text", "expected"),
    [("1.2.3", (1, 2, 3)), ("v1.2.3", (1, 2, 3)), ("V0.10.0", (0, 10, 0)), (" 2.0.1 ", (2, 0, 1))],
)
def test_parse_version_valid_text_returns_numbers(text: str, expected: tuple[int, ...]) -> None:
    assert parse_version(text) == expected


@pytest.mark.parametrize(
    "text", ["", "v", "1.2", "1.2.3.4", "abc", "1.2.x", "1.2.3-beta", "nightly"]
)
def test_parse_version_not_semantic_returns_none(text: str) -> None:
    assert parse_version(text) is None


def test_parse_version_compares_numbers_not_text() -> None:
    assert parse_version("1.10.0") > parse_version("1.9.0")  # type: ignore[operator]


# --- controllo con il server finto --------------------------------------------------------


def test_check_for_update_newer_release_is_available(github: FakeGitHub) -> None:
    info = check_for_update("1.3.9", url=github.url)

    assert info == UpdateInfo(
        available=True,
        version="1.4.0",
        page_url="https://example.test/releases/v1.4.0",
        assets=(
            Asset("Bardloop-1.4.0-mac.zip", "https://example.test/dl/mac.zip", 1234),
            Asset("Bardloop-1.4.0-Setup.exe", "https://example.test/dl/Setup.exe", 5678),
        ),
    )


def test_check_for_update_same_version_is_not_available(github: FakeGitHub) -> None:
    info = check_for_update("1.4.0", url=github.url)

    assert not info.available
    assert info.version == "1.4.0"


def test_check_for_update_older_release_is_not_available(github: FakeGitHub) -> None:
    assert not check_for_update("2.0.0", url=github.url).available


def test_check_for_update_tag_without_v_is_understood(github: FakeGitHub) -> None:
    github.set_release(tag_name="1.4.0")

    info = check_for_update("1.0.0", url=github.url)

    assert info.available
    assert info.version == "1.4.0"


def test_check_for_update_sends_user_agent_and_accept(github: FakeGitHub) -> None:
    check_for_update("1.0.0", url=github.url)

    headers = {k.lower(): v for k, v in github.requests[0].items()}
    assert headers["user-agent"].startswith("Bardloop/")
    assert "json" in headers["accept"]


def test_check_for_update_skips_malformed_assets(github: FakeGitHub) -> None:
    github.set_release(
        assets=[
            "non un oggetto",
            {"name": "senza-url.zip", "size": 1},
            {"name": "ok.zip", "browser_download_url": "https://example.test/ok.zip", "size": 7},
            {"name": "senza-peso.zip", "browser_download_url": "https://example.test/s.zip"},
        ]
    )

    info = check_for_update("1.0.0", url=github.url)

    assert info.available
    assert info.assets == (
        Asset("ok.zip", "https://example.test/ok.zip", 7),
        Asset("senza-peso.zip", "https://example.test/s.zip", 0),
    )


def test_check_for_update_release_without_assets_is_still_available(github: FakeGitHub) -> None:
    github.set_release(assets=None)

    info = check_for_update("1.0.0", url=github.url)

    assert info.available
    assert info.assets == ()


# --- niente aggiornamento, niente eccezioni -----------------------------------------------


def test_check_for_update_no_release_yet_404_is_silent(
    github: FakeGitHub, caplog: pytest.LogCaptureFixture
) -> None:
    github.status = 404
    github.body = b'{"message": "Not Found"}'

    with caplog.at_level("INFO", logger=updates.logger.name):
        info = check_for_update("1.0.0", url=github.url)

    assert info == updates.NO_UPDATE
    assert [r.levelname for r in caplog.records] == ["INFO"]


@pytest.mark.parametrize("status", [403, 500, 503])
def test_check_for_update_http_error_is_silent(github: FakeGitHub, status: int) -> None:
    github.status = status

    assert not check_for_update("1.0.0", url=github.url).available


@pytest.mark.parametrize(
    "body",
    [b"<html>non json</html>", b"", b'{"tag_name": "v9.0.0"', b"[1, 2, 3]", b"null"],
)
def test_check_for_update_broken_json_is_silent(
    github: FakeGitHub, body: bytes, caplog: pytest.LogCaptureFixture
) -> None:
    github.body = body

    with caplog.at_level("INFO", logger=updates.logger.name):
        info = check_for_update("1.0.0", url=github.url)

    assert info == updates.NO_UPDATE
    assert [r.levelname for r in caplog.records] == ["INFO"]


@pytest.mark.parametrize("missing", ["tag_name", "html_url"])
def test_check_for_update_missing_field_is_silent(github: FakeGitHub, missing: str) -> None:
    release = {k: v for k, v in RELEASE.items() if k != missing}
    github.body = json.dumps(release).encode()

    assert not check_for_update("1.0.0", url=github.url).available


@pytest.mark.parametrize("tag", ["nightly", "v1.2", 7, None, ""])
def test_check_for_update_unreadable_tag_is_silent(github: FakeGitHub, tag: object) -> None:
    github.set_release(tag_name=tag)

    assert not check_for_update("1.0.0", url=github.url).available


def test_check_for_update_unreadable_current_version_is_silent(github: FakeGitHub) -> None:
    assert not check_for_update("sviluppo", url=github.url).available


def test_check_for_update_no_network_is_silent(caplog: pytest.LogCaptureFixture) -> None:
    with caplog.at_level("INFO", logger=updates.logger.name):
        info = check_for_update("1.0.0", url=unused_url())

    assert info == updates.NO_UPDATE
    assert [r.levelname for r in caplog.records] == ["INFO"]


def test_check_for_update_slow_server_times_out_silently(github: FakeGitHub) -> None:
    github.delay_s = 1.0
    started = time.monotonic()

    info = check_for_update("1.0.0", url=github.url, timeout_s=0.2)

    assert not info.available
    assert time.monotonic() - started < 0.9


def test_check_for_update_default_url_is_the_github_release_api(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.delenv("LETTORE_AGGIORNAMENTI_URL", raising=False)
    seen: list[tuple[str, float]] = []

    def fake_urlopen(request: Any, timeout: float) -> Any:
        seen.append((request.full_url, timeout))
        raise OSError("rete assente")

    monkeypatch.setattr(updates, "urlopen", fake_urlopen)

    assert not check_for_update("1.0.0").available

    url, timeout = seen[0]
    assert url == "https://api.github.com/repos/DanieleAngioni97/bardloop/releases/latest"
    assert timeout <= 5


def test_check_for_update_env_url_replaces_the_github_one(
    github: FakeGitHub, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("LETTORE_AGGIORNAMENTI_URL", github.url)

    info = check_for_update("1.3.9")

    assert info.available
    assert info.version == "1.4.0"
    assert len(github.requests) == 1


def test_check_for_update_explicit_url_wins_over_the_env_one(
    github: FakeGitHub, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("LETTORE_AGGIORNAMENTI_URL", unused_url())

    assert check_for_update("1.3.9", url=github.url).available

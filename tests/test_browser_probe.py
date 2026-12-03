"""`_probe`: chiede all'app in corso se è Bardloop in modalità browser, sempre senza proxy."""

from __future__ import annotations

import http.server
import threading
import urllib.request
from collections.abc import Iterator

import pytest

from lettore.browser_app import _probe


class Handler(http.server.BaseHTTPRequestHandler):
    body = b'{"browser": true}'

    def do_GET(self) -> None:
        self.send_response(200)
        self.send_header("Content-Length", str(len(self.body)))
        self.end_headers()
        self.wfile.write(self.body)

    def log_message(self, format: str, *args: object) -> None:
        return None


@pytest.fixture
def server_port() -> Iterator[int]:
    server = http.server.HTTPServer(("127.0.0.1", 0), Handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    yield server.server_address[1]
    server.shutdown()
    server.server_close()
    thread.join()


def test_probe_recognises_the_running_app(server_port: int) -> None:
    assert _probe(server_port)


def test_probe_ignores_the_proxy_of_the_environment(
    server_port: int, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Con un proxy nell'ambiente `urlopen` gli girerebbe la richiesta: l'app è in locale."""
    for name in ("http_proxy", "HTTP_PROXY", "no_proxy", "NO_PROXY"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("http_proxy", "http://127.0.0.1:1")  # nessuno ascolta qui
    # su Linux (senza no_proxy) l'indirizzo locale non è escluso; sul Mac sì, dalle impostazioni
    monkeypatch.setattr(urllib.request, "proxy_bypass", lambda host: False)
    monkeypatch.setattr(urllib.request, "_opener", None)  # `urlopen` rilegge l'ambiente

    assert _probe(server_port)

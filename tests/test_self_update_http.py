"""Il download con l'opener vero (urlopen) contro un server HTTP locale su 127.0.0.1."""

from __future__ import annotations

import threading
from collections.abc import Iterator
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import pytest

from lettore import self_update
from lettore.updates import Asset, UpdateInfo
from tests.test_self_update import WINDOWS
from tests.test_self_update_install import DIGEST, PAYLOAD, WIN_PKG, FakePopen


class Release:
    def __init__(self) -> None:
        self.user_agents: list[str] = []
        bodies = {
            f"/{WIN_PKG}": PAYLOAD,
            f"/{WIN_PKG}.sha256": f"{DIGEST}  {WIN_PKG}\n".encode(),
        }
        release = self

        class Handler(BaseHTTPRequestHandler):
            def do_GET(self) -> None:  # noqa: N802 - nome fisso di http.server
                release.user_agents.append(self.headers.get("User-Agent", ""))
                body = bodies[self.path]
                self.send_response(200)
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

            def log_message(self, *args: object) -> None:
                pass

        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()
        base = f"http://127.0.0.1:{self.server.server_port}"
        self.info = UpdateInfo(
            True,
            "9.9.9",
            f"{base}/pagina",
            (
                Asset(WIN_PKG, f"{base}/{WIN_PKG}", 0),
                Asset(f"{WIN_PKG}.sha256", f"{base}/{WIN_PKG}.sha256", 0),
            ),
        )

    def close(self) -> None:
        self.server.shutdown()
        self.server.server_close()


@pytest.fixture
def release() -> Iterator[Release]:
    fake = Release()
    yield fake
    fake.close()


def test_update_downloads_with_the_real_opener_from_a_local_server(
    release: Release, tmp_path: Path
) -> None:
    order: list[str] = []
    updater = self_update.Updater(
        WINDOWS,
        popen=FakePopen(order),
        work_dir_factory=lambda: tmp_path,
        quit_app=lambda: order.append("quit"),
        sleep=lambda _: None,  # niente attese vere nei test
    )

    updater.start(release.info)
    assert updater.wait(10)

    status = updater.status()
    assert status.phase == "riavvio", status
    assert status.total == len(PAYLOAD)  # dall'intestazione Content-Length
    assert (tmp_path / WIN_PKG).read_bytes() == PAYLOAD
    assert release.user_agents
    assert all(agent.startswith("Bardloop/") for agent in release.user_agents)
    assert order == ["popen", "quit"]

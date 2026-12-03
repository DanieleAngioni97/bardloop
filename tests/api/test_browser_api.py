"""Gli endpoint della modalità browser: /api/app, il battito e «Esci»."""

from __future__ import annotations

from collections.abc import Callable, Iterator
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from starlette.websockets import WebSocketDisconnect

from lettore.api.app import create_app
from lettore.api.browser_session import TOKEN_HEADER, BrowserSession
from lettore.config import Paths
from lettore.engine.protocol import Event
from tests.api.conftest import FakeEngine

TOKEN = "segreto-di-prova"


class Quit:
    def __init__(self) -> None:
        self.calls = 0

    def __call__(self) -> None:
        self.calls += 1


@pytest.fixture
def quit_calls() -> Quit:
    return Quit()


def build(paths: Paths, tmp_path: Path, session: BrowserSession | None) -> TestClient:
    def factory(on_event: Callable[[Event], None]) -> FakeEngine:
        return FakeEngine(on_event)

    app = create_app(
        frontend_dir=tmp_path / "niente",
        paths=paths,
        engine_factory=factory,
        preferences_file=tmp_path / "interfaccia.json",
        output_probe=None,
        update_check=None,
        browser_session=session,
    )
    return TestClient(app)


@pytest.fixture
def client(paths: Paths, tmp_path: Path, quit_calls: Quit) -> Iterator[TestClient]:
    with build(paths, tmp_path, BrowserSession(TOKEN, quit_calls)) as c:
        yield c


@pytest.fixture
def plain_client(paths: Paths, tmp_path: Path) -> Iterator[TestClient]:
    with build(paths, tmp_path, None) as c:
        yield c


def test_app_endpoint_reports_browser_mode(client: TestClient) -> None:
    assert client.get("/api/app").json() == {"browser": True}


def test_app_endpoint_reports_no_browser_mode_in_the_desktop_window(
    plain_client: TestClient,
) -> None:
    assert plain_client.get("/api/app").json() == {"browser": False}


def test_app_endpoint_never_hands_out_the_token(client: TestClient) -> None:
    assert TOKEN not in client.get("/api/app").text


def test_quit_with_the_right_token_asks_the_app_to_close(
    client: TestClient, quit_calls: Quit
) -> None:
    response = client.post("/api/app/esci", headers={TOKEN_HEADER: TOKEN})

    assert response.status_code == 200
    assert quit_calls.calls == 1


@pytest.mark.parametrize("headers", [{}, {TOKEN_HEADER: "sbagliato"}, {TOKEN_HEADER: ""}])
def test_quit_without_the_right_token_is_refused(
    client: TestClient, quit_calls: Quit, headers: dict[str, str]
) -> None:
    response = client.post("/api/app/esci", headers=headers)

    assert response.status_code == 403
    assert quit_calls.calls == 0


@pytest.mark.parametrize("endpoint", ["/api/app/esci", "/api/app/battito"])
def test_a_non_ascii_token_is_refused_with_403_not_500(
    client: TestClient, quit_calls: Quit, endpoint: str
) -> None:
    response = client.post(endpoint, headers={TOKEN_HEADER: "segrèto".encode("latin-1")})

    assert response.status_code == 403
    assert quit_calls.calls == 0


def test_quit_in_the_desktop_window_does_not_exist(plain_client: TestClient) -> None:
    assert plain_client.post("/api/app/esci", headers={TOKEN_HEADER: TOKEN}).status_code == 404
    assert plain_client.post("/api/app/battito", headers={TOKEN_HEADER: TOKEN}).status_code == 404


def test_beat_with_the_right_token_starts_the_presence_check(paths: Paths, tmp_path: Path) -> None:
    now = [0.0]
    session = BrowserSession(TOKEN, lambda: None, clock=lambda: now[0], timeout_s=60.0)
    with build(paths, tmp_path, session) as c:
        assert c.post("/api/app/battito", headers={TOKEN_HEADER: TOKEN}).status_code == 200
        now[0] = 61.0
        assert session.expired()


def test_beat_with_a_wrong_token_changes_nothing(paths: Paths, tmp_path: Path) -> None:
    now = [0.0]
    session = BrowserSession(TOKEN, lambda: None, clock=lambda: now[0], timeout_s=60.0)
    with build(paths, tmp_path, session) as c:
        assert c.post("/api/app/battito", headers={TOKEN_HEADER: "no"}).status_code == 403
        now[0] = 1000.0
        assert not session.expired()  # nessuna pagina si è collegata davvero


PORT = 8123  # il server «gira» sulla porta dell'indirizzo del WebSocket
WS_URL = f"ws://127.0.0.1:{PORT}/ws"


@pytest.mark.parametrize(
    "origin", [f"http://127.0.0.1:{PORT}", f"http://localhost:{PORT}", f"http://localhost:{PORT}/"]
)
def test_websocket_accepts_the_page_served_by_the_app_itself(
    paths: Paths, tmp_path: Path, origin: str
) -> None:
    with (
        build(paths, tmp_path, BrowserSession(TOKEN, lambda: None)) as c,
        c.websocket_connect(WS_URL, headers={"origin": origin}) as ws,
    ):
        assert "trasporto" in ws.receive_json()


@pytest.mark.parametrize(
    "origin",
    [
        "https://sito-di-altri.example",
        f"http://127.0.0.1:{PORT + 1}",  # un'altra app locale
        f"https://127.0.0.1:{PORT}",
        f"http://127.0.0.1.sito-di-altri.example:{PORT}",
        "null",
        None,
    ],
)
def test_websocket_in_the_browser_mode_refuses_other_origins(
    paths: Paths, tmp_path: Path, origin: str | None
) -> None:
    """Una pagina di un altro sito può aprire un WebSocket verso 127.0.0.1:porta: no."""
    session = BrowserSession(TOKEN, lambda: None)
    headers = {"origin": origin} if origin is not None else {}
    with (
        build(paths, tmp_path, session) as c,
        pytest.raises(WebSocketDisconnect),
        c.websocket_connect(WS_URL, headers=headers),
    ):
        pass
    assert not session.expired()  # e non conta come pagina presente


def test_websocket_in_the_desktop_window_does_not_check_the_origin(
    paths: Paths, tmp_path: Path
) -> None:
    """La finestra pywebview manda un'origine sua: in modalità finestra non si controlla."""
    with build(paths, tmp_path, None) as c:
        with c.websocket_connect("/ws", headers={"origin": "app://qualcosa"}) as ws:
            assert "trasporto" in ws.receive_json()
        with c.websocket_connect("/ws") as ws:
            assert "trasporto" in ws.receive_json()


def test_websocket_counts_as_presence_while_open(paths: Paths, tmp_path: Path) -> None:
    now = [0.0]
    session = BrowserSession(TOKEN, lambda: None, clock=lambda: now[0], timeout_s=60.0)
    with build(paths, tmp_path, session) as c:
        with c.websocket_connect(WS_URL, headers={"origin": f"http://127.0.0.1:{PORT}"}) as ws:
            ws.receive_json()
            now[0] = 1000.0
            assert not session.expired()
        # chiusa la scheda, parte il conto alla rovescia
        now[0] = 1000.0 + 61.0
        assert session.expired()

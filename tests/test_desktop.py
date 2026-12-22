"""L'app desktop: server in un thread, finestra davanti, e alla chiusura tutto si ferma.

La finestra vera (pywebview) non si apre nei test: al suo posto c'è una funzione che fa quello
che farebbe l'utente, cioè apre la pagina e poi chiude.
"""

from __future__ import annotations

import asyncio
import json
import socket
import time
import urllib.request
from collections.abc import AsyncIterator, Callable
from contextlib import asynccontextmanager
from pathlib import Path

import pytest
from fastapi import FastAPI

from lettore import desktop
from lettore.checks import Check
from lettore.desktop import DesktopApi, ServerThread, close_guard, run_desktop
from lettore.engine.process import free_port

ALL_OK = [Check("Pd", True, "/bin/pd"), Check("Interfaccia", True, "dist")]


@pytest.fixture(autouse=True)
def _no_system_media_controls(monkeypatch: pytest.MonkeyPatch) -> None:
    """Mai i tasti multimediali veri in un test: chi li prova passa i suoi."""
    monkeypatch.setattr(desktop, "start_media_controls", lambda service: None)


def recording_app(events: list[str]) -> FastAPI:
    @asynccontextmanager
    async def lifespan(_: FastAPI) -> AsyncIterator[None]:
        events.append("avvio")
        yield
        events.append("chiusura")  # qui il vero servizio ferma Pd

    app = FastAPI(lifespan=lifespan)

    @app.get("/api/salute")
    def health() -> dict[str, bool]:
        return {"ok": True}

    return app


def nobody_listens(port: int) -> bool:
    with socket.socket() as probe:
        return probe.connect_ex(("127.0.0.1", port)) != 0


def get_json(url: str) -> object:
    with urllib.request.urlopen(url, timeout=5) as response:
        return json.loads(response.read())


def test_server_thread_serves_then_shuts_down_cleanly() -> None:
    events: list[str] = []
    port = free_port()
    server = ServerThread(recording_app(events), port)

    server.start()
    assert get_json(f"http://127.0.0.1:{port}/api/salute") == {"ok": True}
    server.stop()

    assert events == ["avvio", "chiusura"]
    assert nobody_listens(port)


def hanging_request(port: int) -> socket.socket:
    """Una richiesta che il server non chiude mai, come la connessione rimasta aperta del log."""
    conn = socket.create_connection(("127.0.0.1", port))
    conn.sendall(b"GET /api/appesa HTTP/1.1\r\nHost: x\r\n\r\n")
    return conn


def app_with_hanging_request(events: list[str], stuck_shutdown: bool = False) -> FastAPI:
    @asynccontextmanager
    async def lifespan(_: FastAPI) -> AsyncIterator[None]:
        events.append("avvio")
        yield
        if stuck_shutdown:
            await asyncio.Event().wait()
        events.append("chiusura")

    app = FastAPI(lifespan=lifespan)

    @app.get("/api/appesa")
    async def hanging() -> None:
        events.append("richiesta")
        await asyncio.Event().wait()

    return app


def test_hanging_connection_does_not_skip_the_shutdown_that_stops_pd(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(desktop, "STOP_TIMEOUT_S", 4.0)
    events: list[str] = []
    port = free_port()
    server = ServerThread(app_with_hanging_request(events), port)
    server.start()
    conn = hanging_request(port)
    try:
        while "richiesta" not in events:
            time.sleep(0.02)
        server.stop()
    finally:
        conn.close()

    assert events[-1] == "chiusura"


def test_stuck_shutdown_still_stops_pd(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(desktop, "STOP_TIMEOUT_S", 3.0)
    stopped: list[str] = []
    port = free_port()
    server = ServerThread(
        app_with_hanging_request([], stuck_shutdown=True),
        port,
        on_stuck=lambda: stopped.append("Pd"),
    )
    server.start()

    server.stop()

    assert stopped == ["Pd"]


def test_second_stop_after_a_stuck_one_returns_at_once(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(desktop, "STOP_TIMEOUT_S", 1.0)
    stopped: list[str] = []
    server = ServerThread(
        app_with_hanging_request([], stuck_shutdown=True),
        free_port(),
        on_stuck=lambda: stopped.append("Pd"),
    )
    server.start()
    server.stop()  # alla chiusura della finestra

    started = time.monotonic()
    server.stop()  # e di nuovo nel `finally`

    assert time.monotonic() - started < 0.2 and stopped == ["Pd"]


def test_window_shows_the_app_and_closing_it_stops_the_server() -> None:
    events: list[str] = []
    seen: list[object] = []

    def user_opens_and_closes(url: str, api: DesktopApi, on_closing: Callable[[], None]) -> None:
        seen.append(get_json(url + "/api/salute"))

    code = run_desktop(
        show=user_opens_and_closes,
        app_factory=lambda: recording_app(events),
        checks=lambda: ALL_OK,
    )

    assert code == 0
    assert seen == [{"ok": True}]
    assert events == ["avvio", "chiusura"]


def test_server_stops_even_if_the_window_crashes() -> None:
    events: list[str] = []

    def crash(url: str, api: DesktopApi, on_closing: Callable[[], None]) -> None:
        raise RuntimeError("la finestra è caduta")

    with pytest.raises(RuntimeError):
        run_desktop(show=crash, app_factory=lambda: recording_app(events), checks=lambda: ALL_OK)

    assert events == ["avvio", "chiusura"]


def test_blocking_problems_are_shown_instead_of_the_app() -> None:
    shown: list[str] = []
    broken = [Check("Interfaccia", False, "interfaccia non compilata", "npm run build")]

    code = run_desktop(
        show=lambda url, api, on_closing: pytest.fail("l'app non doveva aprirsi"),
        show_problems=shown.append,
        app_factory=lambda: pytest.fail("il server non doveva partire"),
        checks=lambda: broken,
    )

    assert code == 2
    assert "interfaccia non compilata" in shown[0] and "npm run build" in shown[0]


def test_choosing_a_folder_saves_it_in_the_settings(tmp_path: Path) -> None:
    settings = tmp_path / "config" / "impostazioni.json"
    settings.parent.mkdir()
    settings.write_text(json.dumps({"libreria": "/musica"}))
    api = DesktopApi(settings, choose_folder=lambda: "/Users/io/repo")

    chosen = api.scegli_cartella("cartella_dati")

    assert chosen == "/Users/io/repo"
    assert json.loads(settings.read_text()) == {
        "libreria": "/musica",
        "cartella_dati": "/Users/io/repo",
    }


def test_cancelling_the_folder_dialog_changes_nothing(tmp_path: Path) -> None:
    settings = tmp_path / "impostazioni.json"
    api = DesktopApi(settings, choose_folder=lambda: None)

    assert api.scegli_cartella("libreria") is None
    assert not settings.exists()


def test_only_known_settings_can_be_changed(tmp_path: Path) -> None:
    api = DesktopApi(tmp_path / "impostazioni.json", choose_folder=lambda: "/x")

    with pytest.raises(ValueError):
        api.scegli_cartella("altro")


def test_cli_app_opens_the_desktop_app(monkeypatch: pytest.MonkeyPatch) -> None:
    from lettore import __main__ as cli

    monkeypatch.setattr(cli, "run_app", lambda: 7)

    assert cli.main(["app"]) == 7


def test_installed_app_writes_its_log_to_a_file(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    import logging

    from lettore import desktop

    def fake_run() -> int:
        logging.getLogger("lettore.prova").warning("messaggio di prova")
        return 0

    monkeypatch.setattr(desktop, "run_app", fake_run)
    root = logging.getLogger()
    before = list(root.handlers)
    try:
        assert desktop.main(log_dir=tmp_path) == 0
    finally:
        for handler in root.handlers[len(before) :]:
            handler.close()
        root.handlers = before

    assert "messaggio di prova" in (tmp_path / "lettore.log").read_text()


def test_quitting_with_cmd_q_stops_the_server_before_the_process_exits() -> None:
    """Con Cmd+Q macOS chiude il processo senza tornare in Python: il `finally` non gira.
    Server e Pd vanno fermati nell'evento `closing`, che pywebview chiama prima di uscire."""
    events: list[str] = []
    at_exit: list[list[str]] = []

    def quit_with_cmd_q(url: str, api: DesktopApi, on_closing: Callable[[], None]) -> None:
        on_closing()
        at_exit.append(list(events))  # qui il processo morirebbe

    run_desktop(
        show=quit_with_cmd_q, app_factory=lambda: recording_app(events), checks=lambda: ALL_OK
    )

    assert at_exit == [["avvio", "chiusura"]]


def test_closing_with_unsaved_changes_asks_and_staying_keeps_the_server() -> None:
    api = DesktopApi()
    api.segna_modifiche(True)
    stopped: list[bool] = []
    questions: list[bool] = []

    def user_stays() -> bool:
        questions.append(True)
        return False

    close = close_guard(api, user_stays, lambda: stopped.append(True))

    assert close() is False
    assert questions == [True]
    assert stopped == []


def test_closing_with_unsaved_changes_and_confirming_stops_the_server() -> None:
    api = DesktopApi()
    api.segna_modifiche(True)
    stopped: list[bool] = []

    close = close_guard(api, lambda: True, lambda: stopped.append(True))

    assert close() is True
    assert stopped == [True]


def test_closing_without_unsaved_changes_asks_nothing() -> None:
    api = DesktopApi()
    api.segna_modifiche(True)
    api.segna_modifiche(False)
    stopped: list[bool] = []

    def never_asked() -> bool:
        raise AssertionError("nessuna domanda senza modifiche")

    assert close_guard(api, never_asked, lambda: stopped.append(True))() is True
    assert stopped == [True]


def test_server_thread_writes_its_port_where_the_package_check_asks(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """scripts/prova_pacchetto.py trova così il server, senza lsof/netstat (sul Mac di GitHub
    lsof non vedeva le porte)."""
    port_file = tmp_path / "porta.txt"
    monkeypatch.setenv("BARDLOOP_PORT_FILE", str(port_file))
    port = free_port()
    server = ServerThread(recording_app([]), port)

    server.start()
    try:
        assert port_file.read_text() == str(port)
    finally:
        server.stop()


def test_the_updater_quit_callback_closes_the_window() -> None:
    """Dopo aver lanciato l'installer l'updater chiama `quit_app`: deve chiudere la finestra."""
    from lettore.self_update import Environment, Updater

    events: list[str] = []
    app = recording_app(events)
    app.state.updater = Updater(Environment("Windows", "AMD64", True, Path("Bardloop.exe"), 1))
    assert app.state.updater.quit_app is None

    def window_with_an_update(url: str, api: DesktopApi, on_closing: Callable[[], None]) -> None:
        api._close_window = lambda: events.append("finestra chiusa")  # lo fa `show_window`
        app.state.updater.quit_app()
        events.append("fine")

    run_desktop(show=window_with_an_update, app_factory=lambda: app, checks=lambda: ALL_OK)

    assert events == ["avvio", "finestra chiusa", "fine", "chiusura"]


def test_run_desktop_without_an_updater_still_works() -> None:
    events: list[str] = []

    def window(url: str, api: DesktopApi, on_closing: Callable[[], None]) -> None:
        events.append("finestra")

    run_desktop(show=window, app_factory=lambda: recording_app(events), checks=lambda: ALL_OK)

    assert events == ["avvio", "finestra", "chiusura"]


def test_window_closer_stops_the_server_and_pd_before_destroying_the_window() -> None:
    order: list[str] = []

    closer = desktop.window_closer(
        lambda: order.append("server e Pd"), lambda: order.append("finestra")
    )
    closer()

    assert order == ["server e Pd", "finestra"]


def test_quit_before_the_window_exists_does_nothing_and_does_not_raise() -> None:
    DesktopApi()._quit()


def test_run_desktop_gives_the_window_the_background_of_the_saved_theme() -> None:
    from types import SimpleNamespace

    from lettore.domain.defaults import Defaults

    app = recording_app([])
    app.state.service = SimpleNamespace(defaults=Defaults(tema="neon"))
    seen: list[str] = []

    def window(url: str, api: DesktopApi, on_closing: Callable[[], None]) -> None:
        seen.append(api.background)

    run_desktop(show=window, app_factory=lambda: app, checks=lambda: ALL_OK)

    assert seen == ["#0a0b1a"]


def test_run_desktop_without_a_service_uses_the_base_theme_background() -> None:
    seen: list[str] = []

    def window(url: str, api: DesktopApi, on_closing: Callable[[], None]) -> None:
        seen.append(api.background)

    run_desktop(show=window, app_factory=lambda: recording_app([]), checks=lambda: ALL_OK)

    assert seen == ["#12131f"]


def test_show_window_opens_the_native_window_with_the_theme_background(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Prima del primo disegno la finestra nativa mostra questo colore, non il bianco di default."""
    import sys
    from types import SimpleNamespace

    created: list[dict[str, object]] = []

    class Handlers:
        def __iadd__(self, handler: object) -> Handlers:
            return self

    fake = SimpleNamespace(
        create_window=lambda *args, **kwargs: (
            created.append(kwargs)
            or SimpleNamespace(events=SimpleNamespace(closing=Handlers()), destroy=lambda: None)
        ),
        start=lambda **kwargs: None,
    )
    monkeypatch.setitem(sys.modules, "webview", fake)
    api = DesktopApi(background="#0a0b1a")

    desktop.show_window("http://127.0.0.1:1", api, lambda: None)

    assert created[0]["background_color"] == "#0a0b1a"


class FakeMediaSession:
    def __init__(self, events: list[str]) -> None:
        self.events = events

    def stop(self) -> None:
        if "controlli fermati" not in self.events:  # come la vera: si può chiamare due volte
            self.events.append("controlli fermati")


def app_with_a_service(events: list[str]) -> FastAPI:
    from types import SimpleNamespace

    from lettore.domain.defaults import Defaults

    app = recording_app(events)
    app.state.service = SimpleNamespace(defaults=Defaults())
    return app


def test_run_desktop_starts_the_media_controls_with_the_service_and_stops_them_last() -> None:
    events: list[str] = []
    app = app_with_a_service(events)

    def start(service: object) -> FakeMediaSession:
        assert service is app.state.service
        events.append("controlli avviati")
        return FakeMediaSession(events)

    def window(url: str, api: DesktopApi, on_closing: Callable[[], None]) -> None:
        events.append("finestra")

    run_desktop(show=window, app_factory=lambda: app, checks=lambda: ALL_OK, media_controls=start)

    assert events == ["avvio", "controlli avviati", "finestra", "controlli fermati", "chiusura"]


def test_closing_the_window_stops_the_media_controls_before_the_server() -> None:
    events: list[str] = []
    app = app_with_a_service(events)

    def window(url: str, api: DesktopApi, on_closing: Callable[[], None]) -> None:
        on_closing()  # Cmd+Q: `closing` scatta, poi il processo muore
        events.append("uscita")

    run_desktop(
        show=window,
        app_factory=lambda: app,
        checks=lambda: ALL_OK,
        media_controls=lambda service: FakeMediaSession(events),
    )

    assert events == ["avvio", "controlli fermati", "chiusura", "uscita"]


def test_run_desktop_goes_on_when_the_media_controls_are_unavailable() -> None:
    events: list[str] = []

    code = run_desktop(
        show=lambda url, api, on_closing: events.append("finestra"),
        app_factory=lambda: app_with_a_service(events),
        checks=lambda: ALL_OK,
        media_controls=lambda service: None,
    )

    assert code == 0
    assert events == ["avvio", "finestra", "chiusura"]


def test_run_desktop_without_a_service_does_not_start_media_controls() -> None:
    run_desktop(
        show=lambda url, api, on_closing: None,
        app_factory=lambda: recording_app([]),
        checks=lambda: ALL_OK,
        media_controls=lambda service: pytest.fail("senza servizio non c'è un lettore"),
    )

"""L'app su Linux: l'interfaccia si apre nel browser, e si esce senza lasciare Pd acceso.

Nessun browser vero: `open_url` è una funzione di prova che fa quello che farebbe la pagina
(battito, «Esci»). Nessuna attesa vera: l'orologio del battito è finto.
"""

from __future__ import annotations

import inspect
import json
import sys
import types
import urllib.error
import urllib.parse
import urllib.request
from collections.abc import AsyncIterator, Callable
from contextlib import asynccontextmanager
from pathlib import Path

import pytest
from fastapi import FastAPI

from lettore import browser_app, desktop
from lettore.api.browser_session import TOKEN_HEADER, BrowserSession
from lettore.browser_app import reopen_running, run_browser, uses_browser
from lettore.browser_launch import open_in_browser
from lettore.checks import Check
from lettore.engine.process import free_port
from lettore.single_instance import InstanceLock

ALL_OK = [Check("Pd", True, "/bin/pd"), Check("Interfaccia", True, "dist")]


def recording_app(events: list[str], session: BrowserSession) -> FastAPI:
    """Un'app finta con gli endpoint della modalità browser (quelli veri: tests/api)."""

    @asynccontextmanager
    async def lifespan(_: FastAPI) -> AsyncIterator[None]:
        events.append("avvio")
        yield
        events.append("chiusura")  # qui il vero servizio ferma Pd

    app = FastAPI(lifespan=lifespan)

    @app.post("/api/app/battito")
    def beat() -> dict[str, bool]:
        session.beat()
        return {"ok": True}

    @app.post("/api/app/esci")
    def quit_app() -> dict[str, bool]:
        session.on_quit()
        return {"ok": True}

    @app.get("/api/app")
    def mode() -> dict[str, bool]:
        return {"browser": True}

    return app


def post(url: str, token: str, path: str) -> None:
    request = urllib.request.Request(
        url.split("/?")[0] + path, method="POST", headers={TOKEN_HEADER: token}
    )
    urllib.request.urlopen(request, timeout=5).read()


def token_of(url: str) -> str:
    return urllib.parse.parse_qs(urllib.parse.urlparse(url).query)["t"][0]


class Browser:
    """Il browser di prova: registra gli indirizzi aperti e lascia al test cosa fare dopo."""

    def __init__(self, on_open: Callable[[str], None] | None = None) -> None:
        self.opened: list[str] = []
        self.on_open = on_open

    def __call__(self, url: str) -> bool:
        self.opened.append(url)
        if self.on_open:
            self.on_open(url)
        return True


@pytest.fixture(autouse=True)
def no_pywebview(monkeypatch: pytest.MonkeyPatch) -> None:
    """Su Linux pywebview non deve servire: se qualcuno lo importa, l'import fallisce."""
    monkeypatch.setitem(sys.modules, "webview", None)


@pytest.fixture
def instance_file(tmp_path: Path) -> Path:
    return tmp_path / "stato" / "istanza.json"


def run(
    browser: Browser,
    instance_file: Path,
    events: list[str] | None = None,
    **extra: object,
) -> int:
    events = [] if events is None else events
    return run_browser(
        open_url=browser,
        app_factory=lambda session: recording_app(events, session),
        checks=lambda: ALL_OK,
        instance_file=instance_file,
        **extra,  # type: ignore[arg-type]
    )


@pytest.mark.parametrize(
    ("platform", "expected"),
    [("linux", True), ("linux2", True), ("darwin", False), ("win32", False)],
)
def test_only_linux_uses_the_browser(platform: str, expected: bool) -> None:
    assert uses_browser(platform) is expected


def test_opens_the_page_on_localhost_with_a_token_and_quits_cleanly_from_the_button(
    instance_file: Path,
) -> None:
    events: list[str] = []
    browser = Browser(lambda url: post(url, token_of(url), "/api/app/esci"))

    code = run(browser, instance_file, events)

    assert code == 0
    [url] = browser.opened
    assert url.startswith("http://127.0.0.1:")
    assert len(token_of(url)) >= 32
    assert events == ["avvio", "chiusura"]  # il servizio si è chiuso, e con lui Pd


def test_each_start_gets_a_different_token(instance_file: Path) -> None:
    urls: list[str] = []
    for _ in range(2):
        browser = Browser(lambda url: post(url, token_of(url), "/api/app/esci"))
        run(browser, instance_file)
        urls += browser.opened

    assert token_of(urls[0]) != token_of(urls[1])


def test_the_server_is_gone_after_quitting(instance_file: Path) -> None:
    browser = Browser(lambda url: post(url, token_of(url), "/api/app/esci"))
    run(browser, instance_file)

    with pytest.raises(urllib.error.URLError):
        urllib.request.urlopen(browser.opened[0].split("/?")[0] + "/api/app", timeout=2)


def test_the_page_that_stops_beating_closes_the_app(instance_file: Path) -> None:
    now = [0.0]
    events: list[str] = []

    def page_opens_beats_once_then_disappears(url: str) -> None:
        post(url, token_of(url), "/api/app/battito")
        now[0] = 61.0  # un minuto senza battiti: la scheda è stata chiusa

    browser = Browser(page_opens_beats_once_then_disappears)

    code = run(
        browser,
        instance_file,
        events,
        clock=lambda: now[0],
        timeout_s=60.0,
        watch_interval_s=0.01,
    )

    assert code == 0
    assert events == ["avvio", "chiusura"]


def test_the_app_does_not_close_while_no_page_has_connected_yet(instance_file: Path) -> None:
    """Il browser può metterci: il tempo passa, ma finché nessuno si collega l'app resta."""
    now = [0.0]
    events: list[str] = []

    def slow_browser_then_user_quits(url: str) -> None:
        now[0] = 10_000.0  # ore, senza nessun battito
        assert "chiusura" not in events
        post(url, token_of(url), "/api/app/esci")

    run(
        Browser(slow_browser_then_user_quits),
        instance_file,
        events,
        clock=lambda: now[0],
        watch_interval_s=0.01,
    )

    assert events == ["avvio", "chiusura"]


def test_instance_file_exists_while_running_and_is_removed_at_exit(instance_file: Path) -> None:
    seen: list[dict[str, object]] = []

    def page(url: str) -> None:
        seen.append(json.loads(instance_file.read_text()))
        post(url, token_of(url), "/api/app/esci")

    browser = Browser(page)
    run(browser, instance_file)

    [content] = seen
    assert content["token"] == token_of(browser.opened[0])
    assert f":{content['port']}/" in browser.opened[0]
    assert not instance_file.exists()


@pytest.mark.skipif(sys.platform == "win32", reason="su Windows i permessi 0o600 non esistono")
def test_instance_file_is_private_to_the_user(instance_file: Path) -> None:
    modes: list[int] = []

    def page(url: str) -> None:
        modes.append(instance_file.stat().st_mode & 0o777)
        post(url, token_of(url), "/api/app/esci")

    run(Browser(page), instance_file)

    assert modes == [0o600]


class FakeTime:
    """Orologio e sonno finti: dormire fa solo avanzare il tempo, e può far succedere qualcosa."""

    def __init__(self, on_sleep: Callable[[int], None] | None = None) -> None:
        self.now = 0.0
        self.sleeps = 0
        self.on_sleep = on_sleep

    def clock(self) -> float:
        return self.now

    def sleep(self, seconds: float) -> None:
        self.now += seconds
        self.sleeps += 1
        if self.on_sleep:
            self.on_sleep(self.sleeps)


def write_instance(instance_file: Path, port: int = 5555, token: str = "t0k") -> None:
    instance_file.parent.mkdir(parents=True, exist_ok=True)
    instance_file.write_text(json.dumps({"port": port, "token": token, "pid": 1}))


def test_second_instance_reopens_the_page_of_the_running_app(instance_file: Path) -> None:
    write_instance(instance_file)
    browser = Browser()

    code = reopen_running(
        open_url=browser, instance_file=instance_file, probe=lambda port: port == 5555
    )

    assert code == 0
    assert browser.opened == ["http://127.0.0.1:5555/?t=t0k"]
    assert instance_file.exists()  # il file è della prima istanza


def test_second_instance_waits_for_a_first_instance_that_is_still_starting(
    instance_file: Path,
) -> None:
    """Il lock c'è già, il file con porta e token arriva un attimo dopo."""
    browser = Browser()
    time_ = FakeTime(lambda n: write_instance(instance_file) if n == 3 else None)

    code = reopen_running(
        open_url=browser,
        instance_file=instance_file,
        probe=lambda port: True,
        sleep=time_.sleep,
        clock=time_.clock,
    )

    assert code == 0
    assert time_.sleeps == 3
    assert browser.opened == ["http://127.0.0.1:5555/?t=t0k"]


def test_second_instance_gives_up_when_the_first_never_answers(
    instance_file: Path, caplog: pytest.LogCaptureFixture
) -> None:
    write_instance(instance_file)  # file di un'esecuzione morta: la porta non risponde
    browser = Browser()
    time_ = FakeTime()

    with caplog.at_level("ERROR"):
        code = reopen_running(
            open_url=browser,
            instance_file=instance_file,
            probe=lambda port: False,
            wait_s=2.0,
            sleep=time_.sleep,
            clock=time_.clock,
        )

    assert code == 1
    assert browser.opened == []
    assert "già in esecuzione" in caplog.text


def test_stale_instance_file_does_not_block_a_new_start(instance_file: Path) -> None:
    """Il processo precedente è morto senza ripulire: il lock è libero e il file si riscrive."""
    write_instance(instance_file, port=free_port(), token="vecchio")
    events: list[str] = []
    browser = Browser(lambda url: post(url, token_of(url), "/api/app/esci"))

    code = run(browser, instance_file, events)

    assert code == 0
    assert events == ["avvio", "chiusura"]
    assert token_of(browser.opened[0]) != "vecchio"


def test_unreadable_instance_file_does_not_block_a_new_start(instance_file: Path) -> None:
    instance_file.parent.mkdir(parents=True)
    instance_file.write_text("{non json")
    browser = Browser(lambda url: post(url, token_of(url), "/api/app/esci"))

    assert run(browser, instance_file) == 0


def test_blocking_problems_open_a_page_instead_of_starting_the_server(
    instance_file: Path,
) -> None:
    shown: list[str] = []
    browser = Browser()
    broken = [Check("Interfaccia", False, "interfaccia non compilata", "npm run build")]

    code = run_browser(
        open_url=browser,
        app_factory=lambda session: pytest.fail("il server non doveva partire"),
        checks=lambda: broken,
        show_problems=shown.append,
        instance_file=instance_file,
    )

    assert code == 2
    assert "interfaccia non compilata" in shown[0] and "npm run build" in shown[0]
    assert browser.opened == []


def test_server_stops_even_if_opening_the_browser_crashes(instance_file: Path) -> None:
    events: list[str] = []

    def crash(url: str) -> None:
        raise RuntimeError("il browser è caduto")

    with pytest.raises(RuntimeError):
        run(Browser(crash), instance_file, events)

    assert events == ["avvio", "chiusura"]
    assert not instance_file.exists()


def test_no_browser_available_is_logged_with_the_address(
    instance_file: Path, caplog: pytest.LogCaptureFixture
) -> None:
    """In un terminale senza browser `webbrowser.open` dice False: l'indirizzo resta nel log."""

    def no_browser(url: str) -> bool:
        post(url, token_of(url), "/api/app/esci")
        return False

    with caplog.at_level("WARNING"):
        run_browser(
            open_url=no_browser,
            app_factory=lambda session: recording_app([], session),
            checks=lambda: ALL_OK,
            instance_file=instance_file,
        )

    assert "http://127.0.0.1:" in caplog.text


def test_the_browser_is_opened_through_the_clean_launcher_by_default() -> None:
    """`xdg-open` con l'ambiente ripulito (AppImage), e il no-browser per le prove in CI."""
    for function in (run_browser, reopen_running):
        assert inspect.signature(function).parameters["open_url"].default is open_in_browser


def test_problems_are_shown_through_a_local_http_page_not_a_file(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Firefox in uno snap non legge `file://` nelle cartelle nascoste della home."""
    shown: list[str] = []
    monkeypatch.setattr(browser_app, "serve_page", shown.append)

    browser_app._show_problems_in_browser("<p>problemi</p>")

    assert shown == ["<p>problemi</p>"]


def pretend_platform(monkeypatch: pytest.MonkeyPatch, platform: str) -> None:
    """Finge un sistema; su «Windows» il lock usa un `msvcrt` finto che concede sempre."""
    if platform != "win32" and sys.platform == "win32":
        pytest.skip("il lock di Linux e macOS usa fcntl, che su Windows non c'è")
    monkeypatch.setattr(sys, "platform", platform)
    if platform == "win32":
        fake = types.SimpleNamespace(LK_NBLCK=2, LK_UNLCK=0, locking=lambda fd, mode, n: None)
        monkeypatch.setitem(sys.modules, "msvcrt", fake)


def test_app_command_on_linux_runs_the_browser_version(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    pretend_platform(monkeypatch, "linux")
    monkeypatch.setattr(browser_app, "run_browser", lambda: 3)
    monkeypatch.setattr(desktop, "run_desktop", lambda: pytest.fail("niente finestra su Linux"))

    assert desktop.run_app() == 3


@pytest.mark.parametrize("platform", ["darwin", "win32"])
def test_app_command_on_mac_and_windows_keeps_the_window(
    monkeypatch: pytest.MonkeyPatch, platform: str
) -> None:
    pretend_platform(monkeypatch, platform)
    monkeypatch.setattr(browser_app, "run_browser", lambda: pytest.fail("niente browser"))
    monkeypatch.setattr(desktop, "run_desktop", lambda: 4)

    assert desktop.run_app() == 4


@pytest.mark.parametrize("platform", ["linux", "darwin"])
def test_app_holds_the_single_instance_lock_for_its_whole_life(
    monkeypatch: pytest.MonkeyPatch, instance_lock_file: Path, platform: str
) -> None:
    pretend_platform(monkeypatch, platform)
    during: list[bool] = []

    def running() -> int:
        during.append(InstanceLock(instance_lock_file).acquire())  # una seconda istanza
        return 0

    monkeypatch.setattr(browser_app, "run_browser", running)
    monkeypatch.setattr(desktop, "run_desktop", running)

    desktop.run_app()

    assert during == [False]
    again = InstanceLock(instance_lock_file)
    assert again.acquire()  # alla chiusura il lock si libera
    again.release()


def test_lock_is_released_even_if_the_app_crashes(
    monkeypatch: pytest.MonkeyPatch, instance_lock_file: Path
) -> None:
    pretend_platform(monkeypatch, "darwin")

    def crash() -> int:
        raise RuntimeError("errore")

    monkeypatch.setattr(desktop, "run_desktop", crash)

    with pytest.raises(RuntimeError):
        desktop.run_app()

    assert InstanceLock(instance_lock_file).acquire()


def test_second_instance_in_the_browser_mode_reopens_the_tab_and_starts_nothing(
    monkeypatch: pytest.MonkeyPatch, instance_lock_file: Path
) -> None:
    pretend_platform(monkeypatch, "linux")
    first = InstanceLock(instance_lock_file)
    assert first.acquire()
    monkeypatch.setattr(browser_app, "reopen_running", lambda: 0)
    monkeypatch.setattr(browser_app, "run_browser", lambda: pytest.fail("secondo server"))

    assert desktop.run_app() == 0


@pytest.mark.parametrize("platform", ["darwin", "win32"])
def test_second_instance_with_a_window_starts_nothing_and_says_so_in_the_log(
    monkeypatch: pytest.MonkeyPatch,
    instance_lock_file: Path,
    caplog: pytest.LogCaptureFixture,
    platform: str,
) -> None:
    """Un secondo Pd ucciderebbe il primo (stop_orphan): la seconda finestra non parte."""
    pretend_platform(monkeypatch, platform)
    monkeypatch.setattr(desktop, "run_desktop", lambda: pytest.fail("secondo Pd"))
    # il lock lo tiene un altro processo: qui lo si fa tenere a un'altra istanza della classe
    monkeypatch.setattr(desktop.InstanceLock, "acquire", lambda self: False)

    with caplog.at_level("WARNING"):
        code = desktop.run_app()

    assert code == 0
    assert "già in esecuzione" in caplog.text

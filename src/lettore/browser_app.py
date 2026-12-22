"""L'app su Linux: il server gira in locale e l'interfaccia si apre nel browser predefinito.

Perché non una finestra: pywebview su Linux vuole GTK e WebKit di sistema, fragili da impacchettare.
Il browser c'è sempre. Il prezzo: nessuna finestra da chiudere, quindi l'uscita è esplicita:
il pulsante «Esci» dell'interfaccia, oppure la pagina che sparisce per più di un minuto
(vedi `lettore.api.browser_session`). In tutti i casi si chiude il server, e la sua chiusura
ferma Pd. pywebview qui non si importa mai.

Istanza unica: la garantisce il lock di `lettore.single_instance`, preso in `desktop.run_app`.
Un file nella cartella di stato dell'utente dice porta e token dell'app in corso: una seconda
apertura (`reopen_running`) riapre solo la scheda su quel server.
"""

from __future__ import annotations

import json
import logging
import os
import secrets
import signal
import sys
import threading
import time
import urllib.error
import urllib.request
from collections.abc import Callable
from pathlib import Path
from types import FrameType

import platformdirs
from fastapi import FastAPI

from lettore.api.browser_session import (
    HEARTBEAT_TIMEOUT_S,
    WATCH_INTERVAL_S,
    BrowserSession,
    watch,
)
from lettore.browser_launch import open_in_browser, serve_page
from lettore.checks import Check, blocked
from lettore.config import DATA_NAME
from lettore.desktop import HOST, ServerThread, _checks, problems_page
from lettore.engine.process import free_port

logger = logging.getLogger(__name__)

INSTANCE_FILE = Path(platformdirs.user_state_dir(DATA_NAME, appauthor=False)) / "istanza.json"
PROBE_TIMEOUT_S = 1.0
REOPEN_WAIT_S = 10.0  # la prima istanza può essere ancora in avvio: il file arriva dopo il lock
REOPEN_POLL_S = 0.2
TOKEN_BYTES = 24  # 192 bit, 32 caratteri nell'URL


def uses_browser(platform: str | None = None) -> bool:
    """Vero dove l'interfaccia si apre nel browser invece che in una finestra pywebview."""
    return (platform or sys.platform).startswith("linux")


def _url(port: int, token: str) -> str:
    return f"http://{HOST}:{port}/?t={token}"


def _probe(port: int) -> bool:
    """Vero se su quella porta risponde un'app Bardloop in modalità browser."""
    # l'app è in locale: un proxy dell'ambiente (http_proxy) non deve starci in mezzo
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    try:
        with opener.open(f"http://{HOST}:{port}/api/app", timeout=PROBE_TIMEOUT_S) as response:
            return bool(json.loads(response.read()).get("browser"))
    except (OSError, ValueError, AttributeError):
        return False


def _read_instance(instance_file: Path) -> tuple[int, str] | None:
    try:
        data = json.loads(instance_file.read_text())
        port, token = data["port"], data["token"]
    except (OSError, ValueError, KeyError, TypeError):
        return None
    if not isinstance(port, int) or not isinstance(token, str):
        return None
    return port, token


def _write_instance(instance_file: Path, port: int, token: str) -> None:
    instance_file.parent.mkdir(parents=True, exist_ok=True)
    # il token è un segreto: il file lo legge solo l'utente
    fd = os.open(instance_file, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w") as file:
        json.dump({"port": port, "token": token, "pid": os.getpid()}, file)


def _remove_instance(instance_file: Path, token: str) -> None:
    """Toglie il file solo se è di questa istanza."""
    current = _read_instance(instance_file)
    if current is not None and current[1] == token:
        instance_file.unlink(missing_ok=True)


def reopen_running(
    open_url: Callable[[str], object] = open_in_browser,
    instance_file: Path = INSTANCE_FILE,
    probe: Callable[[int], bool] = _probe,
    wait_s: float = REOPEN_WAIT_S,
    sleep: Callable[[float], None] = time.sleep,
    clock: Callable[[], float] = time.monotonic,
) -> int:
    """Seconda apertura: l'istanza unica c'è già (ha il lock), si riapre solo la sua scheda.

    La prima può essere ancora in avvio (il lock arriva prima del server): se ne aspetta il file.
    """
    deadline = clock() + wait_s
    while True:
        running = _read_instance(instance_file)
        if running is not None and probe(running[0]):
            logger.info("l'app è già aperta sulla porta %s: riapro la scheda", running[0])
            open_url(_url(*running))
            return 0
        if clock() >= deadline:
            break
        sleep(REOPEN_POLL_S)
    logger.error("l'app è già in esecuzione ma non risponde: niente da riaprire")
    return 1


def _create_app(session: BrowserSession) -> FastAPI:
    from lettore.api.app import create_app

    return create_app(browser_session=session)


def _show_problems_in_browser(page: str) -> None:
    serve_page(page)  # via HTTP su 127.0.0.1: un file in ~/.cache Firefox (snap) non lo legge


def _stop_on_signals(done: threading.Event) -> Callable[[], None]:
    """SIGTERM (chiusura dal sistema) e Ctrl+C chiudono con ordine, Pd compreso.

    Dà indietro la funzione che rimette i gestori di prima. Fuori dal thread principale
    Python non permette di installarli: allora non si fa nulla."""
    if threading.current_thread() is not threading.main_thread():
        return lambda: None

    def handler(signum: int, frame: FrameType | None) -> None:
        logger.info("segnale %s: chiudo l'app", signum)
        done.set()

    previous = {s: signal.signal(s, handler) for s in (signal.SIGTERM, signal.SIGINT)}

    def restore() -> None:
        for s, old in previous.items():
            signal.signal(s, old)

    return restore


def run_browser(
    open_url: Callable[[str], object] = open_in_browser,
    app_factory: Callable[[BrowserSession], FastAPI] = _create_app,
    checks: Callable[[], list[Check]] = _checks,
    show_problems: Callable[[str], None] = _show_problems_in_browser,
    instance_file: Path = INSTANCE_FILE,
    clock: Callable[[], float] = time.monotonic,
    timeout_s: float = HEARTBEAT_TIMEOUT_S,
    watch_interval_s: float = WATCH_INTERVAL_S,
) -> int:
    """Chi la chiama ha già il lock dell'istanza unica (`desktop.run_app`): ogni file
    `istanza.json` trovato qui è di un'esecuzione morta, e si riscrive."""
    results = checks()
    for check in results:
        if not check.ok:
            logger.warning("%s: %s. %s", check.name, check.detail, check.fix)
    if blocked(results):
        show_problems(problems_page(results))
        return 2

    done = threading.Event()
    token = secrets.token_urlsafe(TOKEN_BYTES)
    session = BrowserSession(token, on_quit=done.set, clock=clock, timeout_s=timeout_s)
    server = ServerThread(app_factory(session), free_port())
    server.start()
    restore_signals = _stop_on_signals(done)
    try:
        _write_instance(instance_file, server.port, token)
        threading.Thread(
            target=watch, args=(session, done, watch_interval_s), name="presenza", daemon=True
        ).start()
        url = _url(server.port, token)
        if not open_url(url):
            logger.warning("nessun browser trovato: apri a mano %s", url)
        done.wait()  # «Esci», pagina sparita o segnale del sistema
    finally:
        restore_signals()
        server.stop()
        _remove_instance(instance_file, token)
    return 0

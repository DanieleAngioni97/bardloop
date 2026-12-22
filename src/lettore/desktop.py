"""L'app desktop: il server gira in un thread, la finestra nativa (pywebview) lo mostra.

Il thread principale appartiene alla finestra, come chiede macOS. Quando la finestra si chiude,
anche per un errore, il server si ferma, e la sua chiusura ferma Pd.
"""

from __future__ import annotations

import html
import json
import logging
import logging.handlers
import os
import threading
import time
from collections.abc import Callable
from pathlib import Path
from typing import Any

import platformdirs
import uvicorn
from fastapi import FastAPI

from lettore.checks import Check, blocked, run_checks
from lettore.config import APP_NAME, DATA_NAME, SETTINGS_FILE, Paths
from lettore.domain.defaults import THEME_BACKGROUNDS, window_background
from lettore.engine.process import (
    DEFAULT_PATCH,
    DEFAULT_PID_FILE,
    EngineConfig,
    free_port,
    stop_orphan,
)
from lettore.media_controls import start_media_controls
from lettore.single_instance import InstanceLock

logger = logging.getLogger(__name__)

HOST = "127.0.0.1"
LOG_DIR = Path(platformdirs.user_log_dir(DATA_NAME, appauthor=False))  # ~/Library/Logs/…
LOG_BYTES, LOG_BACKUPS = 1_000_000, 3
SETTING_KEYS = {"libreria", "cartella_dati"}
START_TIMEOUT_S = (
    30.0  # più dell'attesa di Pd (client.connect, 20 s): un computer lento non fallisce
)
STOP_TIMEOUT_S = 10.0
PORT_FILE_VAR = "BARDLOOP_PORT_FILE"  # dove scrivere la porta del server (prove dei pacchetti)
# oltre questo tempo uvicorn chiude le connessioni ancora aperte e ferma comunque il servizio
GRACEFUL_SHUTDOWN_S = 2.0
ITALIAN_MENUS = {
    "global.quitConfirmation": "Vuoi davvero uscire?",
    "global.quit": "Esci",
    "global.cancel": "Annulla",
    "cocoa.menu.about": "Informazioni su",
    "cocoa.menu.services": "Servizi",
    "cocoa.menu.view": "Vista",
    "cocoa.menu.edit": "Modifica",
    "cocoa.menu.hide": "Nascondi",
    "cocoa.menu.hideOthers": "Nascondi altre",
    "cocoa.menu.showAll": "Mostra tutte",
    "cocoa.menu.quit": "Esci da",
    "cocoa.menu.fullscreen": "Entra in modalità a tutto schermo",
    "cocoa.menu.cut": "Taglia",
    "cocoa.menu.copy": "Copia",
    "cocoa.menu.paste": "Incolla",
    "cocoa.menu.selectAll": "Seleziona tutto",
}


def _stop_engine() -> None:
    """Rete di sicurezza: la chiusura del servizio non è arrivata, Pd non deve restare acceso."""
    stop_orphan(DEFAULT_PID_FILE, DEFAULT_PATCH)


class ServerThread:
    """uvicorn in un thread secondario: parte, aspetta di essere pronto, si ferma con ordine."""

    def __init__(
        self, app: FastAPI, port: int, on_stuck: Callable[[], None] = _stop_engine
    ) -> None:
        self.port = port
        config = uvicorn.Config(
            app,
            host=HOST,
            port=port,
            log_config=None,
            timeout_graceful_shutdown=GRACEFUL_SHUTDOWN_S,
        )
        self._server = uvicorn.Server(config)
        self._on_stuck = on_stuck
        self._stopped = False
        self._thread = threading.Thread(target=self._server.run, name="server", daemon=True)

    def start(self) -> None:
        self._thread.start()
        deadline = time.monotonic() + START_TIMEOUT_S
        while not self._server.started:
            if not self._thread.is_alive() or time.monotonic() > deadline:
                raise RuntimeError(f"il server non è partito sulla porta {self.port}")
            time.sleep(0.02)
        # per scripts/prova_pacchetto.py: dove ascolta il server, senza lsof o netstat
        if port_file := os.environ.get(PORT_FILE_VAR):
            Path(port_file).write_text(str(self.port), encoding="utf-8")

    def stop(self) -> None:
        """Si può chiamare più volte: alla chiusura della finestra e poi nel `finally`."""
        if self._stopped:
            return  # un server appeso farebbe aspettare di nuovo, sul thread della finestra
        self._stopped = True
        self._server.should_exit = True
        self._thread.join(STOP_TIMEOUT_S)
        if self._thread.is_alive():
            logger.error("il server non si è fermato entro %s s: chiudo Pd dal PID", STOP_TIMEOUT_S)
            self._on_stuck()


class DesktopApi:
    """Funzioni che l'interfaccia chiama da JavaScript (window.pywebview.api).

    pywebview espone a JavaScript solo i metodi pubblici: gli attributi restano privati.
    """

    def __init__(
        self,
        settings_file: Path = SETTINGS_FILE,
        choose_folder: Callable[[], str | None] | None = None,
        background: str = THEME_BACKGROUNDS["base"],
    ) -> None:
        self._background = background
        self._settings_file = settings_file
        self._choose_folder = choose_folder
        self._unsaved = False
        self._close_window: Callable[[], None] | None = None  # lo imposta `show_window`

    def _quit(self) -> None:
        """Chiude la finestra come la chiusura normale. Non è per JavaScript (privato): la
        chiama l'aggiornamento automatico dopo aver lanciato l'installer."""
        if self._close_window is None:
            logger.warning("chiusura chiesta prima che la finestra esista: ignorata")
            return
        self._close_window()

    @property
    def background(self) -> str:
        """Il fondo del tema scelto: la finestra nativa lo mostra prima che la pagina si disegni."""
        return self._background

    @property
    def unsaved(self) -> bool:
        return self._unsaved

    def segna_modifiche(self, sporco: bool) -> None:
        """L'editor della scheda dice se ha modifiche non salvate: chiudendo si chiede conferma."""
        self._unsaved = bool(sporco)

    def scegli_cartella(self, key: str) -> str | None:
        """Apre il selettore di cartelle e salva la scelta; vale dal prossimo avvio."""
        if key not in SETTING_KEYS:
            raise ValueError(f"impostazione sconosciuta: {key}")
        if self._choose_folder is None:
            return None
        chosen = self._choose_folder()
        if chosen is None:
            return None
        settings: dict[str, str] = {}
        if self._settings_file.exists():
            settings = json.loads(self._settings_file.read_text())
        settings[key] = chosen
        self._settings_file.parent.mkdir(parents=True, exist_ok=True)
        self._settings_file.write_text(json.dumps(settings, ensure_ascii=False, indent=2) + "\n")
        logger.info("impostazione %s = %s", key, chosen)
        return chosen


UNSAVED_QUESTION = "La scheda ha modifiche non salvate. Chiudere senza salvarle?"


def close_guard(
    api: DesktopApi, confirm: Callable[[], bool], on_closing: Callable[[], None]
) -> Callable[[], bool]:
    """Il gestore di `closing`: con modifiche non salvate chiede prima; False lascia aperto."""

    def closing() -> bool:
        if api.unsaved and not confirm():
            return False
        on_closing()
        return True

    return closing


def problems_page(checks: list[Check]) -> str:
    items = "".join(
        f"<li><b>{html.escape(c.name)}</b>: {html.escape(c.detail)}"
        f"<br><small>{html.escape(c.fix)}</small></li>"
        for c in checks
        if not c.ok
    )
    return (
        "<!doctype html><meta charset='utf-8'>"
        "<body style='font-family:-apple-system,sans-serif;background:#0f1020;color:#e6e6f0;"
        "padding:2rem;line-height:1.5'>"
        f"<h2>{APP_NAME} non può partire</h2><ul>{items}</ul></body>"
    )


def show_window(
    url: str, api: DesktopApi, on_closing: Callable[[], None]
) -> None:  # pragma: no cover - finestra vera
    import webview

    window = webview.create_window(
        APP_NAME,
        url,
        js_api=api,
        width=1280,
        height=820,
        min_size=(900, 600),
        background_color=api.background,
    )
    # Con Cmd+Q macOS esce senza tornare da webview.start: si chiude tutto qui, prima.
    window.events.closing += close_guard(
        api, lambda: window.create_confirmation_dialog(APP_NAME, UNSAVED_QUESTION), on_closing
    )

    def choose_folder() -> str | None:
        chosen = window.create_file_dialog(webview.FileDialog.FOLDER)
        return str(chosen[0]) if chosen else None

    api._choose_folder = choose_folder
    api._close_window = window_closer(on_closing, window.destroy)
    webview.start(localization=ITALIAN_MENUS)


def window_closer(
    on_closing: Callable[[], None], destroy: Callable[[], None]
) -> Callable[[], None]:
    """Chiusura da codice (non dall'utente): ferma server e Pd come farebbe `closing`, poi chiude
    la finestra. `destroy` da solo non li fermerebbe: su Mac `closing` non scatta."""

    def close() -> None:
        on_closing()
        destroy()

    return close


def show_problems_window(page: str) -> None:  # pragma: no cover - finestra vera
    import webview

    webview.create_window(APP_NAME, html=page, width=720, height=480)
    webview.start(localization=ITALIAN_MENUS)


def _checks() -> list[Check]:
    from lettore.api.app import DEFAULT_FRONTEND_DIR

    return run_checks(Paths.from_env(), EngineConfig.from_env(), DEFAULT_FRONTEND_DIR, 0)


def _create_app() -> FastAPI:
    from lettore.api.app import create_app

    return create_app()


def run_desktop(
    show: Callable[[str, DesktopApi, Callable[[], None]], None] = show_window,
    show_problems: Callable[[str], None] = show_problems_window,
    app_factory: Callable[[], FastAPI] = _create_app,
    checks: Callable[[], list[Check]] = _checks,
    media_controls: Callable[[Any], Any] | None = None,
) -> int:
    results = checks()
    for check in results:
        if not check.ok:
            logger.warning("%s: %s. %s", check.name, check.detail, check.fix)
    if blocked(results):
        show_problems(problems_page(results))
        return 2
    app = app_factory()
    api = DesktopApi()
    service = getattr(app.state, "service", None)
    if service is not None:
        api._background = window_background(service.defaults)
    if (updater := getattr(app.state, "updater", None)) is not None:
        updater.quit_app = api._quit  # dopo l'installer, l'app si chiude da sola
    server = ServerThread(app, free_port())
    server.start()
    # sul thread principale: su macOS i tasti multimediali si registrano lì. Non fallisce mai.
    media = (media_controls or start_media_controls)(service) if service is not None else None

    def shutdown() -> None:
        if media is not None:
            media.stop()  # prima del server: niente tasti che comandano un lettore che si spegne
        server.stop()

    try:
        show(f"http://{HOST}:{server.port}", api, shutdown)
    finally:
        shutdown()
    return 0


def run_app() -> int:
    """Su Linux l'interfaccia si apre nel browser; su Mac e Windows, nella finestra nativa.

    Un'istanza sola, in ogni modalità: il lock si prende prima di tutto e dura quanto l'app.
    Una seconda istanza avvierebbe un secondo Pd, e `stop_orphan` ucciderebbe quello della prima.
    """
    from lettore import browser_app

    lock = InstanceLock()
    if not lock.acquire():
        if browser_app.uses_browser():
            return browser_app.reopen_running()  # riapre la scheda dell'app in corso
        logger.warning("%s è già in esecuzione: questa seconda apertura si chiude", APP_NAME)
        return 0
    try:
        if browser_app.uses_browser():
            return browser_app.run_browser()
        return run_desktop()
    finally:
        lock.release()


def main(log_dir: Path = LOG_DIR) -> int:
    """Punto d'ingresso dell'app installata: senza terminale, i messaggi vanno in un file."""
    log_dir.mkdir(parents=True, exist_ok=True)
    handler = logging.handlers.RotatingFileHandler(
        log_dir / "lettore.log", maxBytes=LOG_BYTES, backupCount=LOG_BACKUPS, encoding="utf-8"
    )
    handler.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(name)s: %(message)s"))
    root = logging.getLogger()
    root.addHandler(handler)
    root.setLevel(logging.INFO)
    try:
        return run_app()
    except Exception:
        logger.exception("l'app si è chiusa per un errore")
        raise

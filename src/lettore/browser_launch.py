"""Aprire il browser dall'app impacchettata (AppImage, PyInstaller), e la pagina dei problemi.

Il browser è un programma di sistema: se eredita l'ambiente dell'app (librerie dell'AppImage in
`LD_LIBRARY_PATH`, `PYTHONHOME`, …) può non partire o rompersi. Qui si lancia `xdg-open` con un
ambiente ripulito. Gli script di prova senza display (CI) spengono l'apertura con
`BARDLOOP_NO_BROWSER=1`: l'indirizzo resta solo nel log.
"""

from __future__ import annotations

import http.server
import logging
import os
import shutil
import subprocess
import sys
import threading
import webbrowser
from collections.abc import Callable, Mapping
from typing import Any
from urllib.parse import urlsplit

from lettore.desktop import HOST

logger = logging.getLogger(__name__)

NO_BROWSER_VAR = "BARDLOOP_NO_BROWSER"
TRUE_VALUES = ("1", "true", "yes", "on")
# xdg-open ancora in corso dopo tanto sta lanciando il browser: si lascia fare
XDG_OPEN_WAIT_S = 2.0
PAGE_WAIT_S = 60.0  # quanto aspettare che il browser legga la pagina dei problemi

# messi dall'AppImage (runtime e AppRun): al browser non servono, e Python di sistema li soffre
BUNDLE_VARS = ("APPDIR", "APPIMAGE", "ARGV0", "PYTHONHOME", "PYTHONPATH")
# elenchi di cartelle dove l'AppImage o PyInstaller aggiungono le proprie in testa
SEARCH_PATH_VARS = ("LD_LIBRARY_PATH", "PATH", "XDG_DATA_DIRS")


def _no_browser(env: Mapping[str, str]) -> bool:
    return env.get(NO_BROWSER_VAR, "").strip().lower() in TRUE_VALUES


def _under(entry: str, folders: tuple[str, ...]) -> bool:
    return any(entry == f or entry.startswith(f.rstrip("/") + "/") for f in folders)


def clean_env(
    env: Mapping[str, str],
    frozen: bool | None = None,
    bundle_dirs: tuple[str, ...] | None = None,
) -> dict[str, str]:
    """Una copia dell'ambiente senza ciò che appartiene al pacchetto dell'app.

    Fuori da un AppImage o da un'app PyInstaller è la stessa copia. Su PyInstaller, il bootloader
    salva in `LD_LIBRARY_PATH_ORIG` il valore di prima (se non c'era, `LD_LIBRARY_PATH` è solo suo).
    """
    cleaned = dict(env)
    if frozen is None:
        frozen = bool(getattr(sys, "frozen", False))
    if not (frozen or "APPDIR" in env or "APPIMAGE" in env):
        return cleaned
    if bundle_dirs is None:
        candidates = (env.get("APPDIR"), getattr(sys, "_MEIPASS", None))
        bundle_dirs = tuple(d for d in candidates if d)
    original = cleaned.pop("LD_LIBRARY_PATH_ORIG", None)
    if original is not None:
        cleaned["LD_LIBRARY_PATH"] = original
    for name in SEARCH_PATH_VARS:
        if name in cleaned:
            kept = [e for e in cleaned[name].split(os.pathsep) if e and not _under(e, bundle_dirs)]
            if kept:
                cleaned[name] = os.pathsep.join(kept)
            else:
                del cleaned[name]
    for name in BUNDLE_VARS:
        cleaned.pop(name, None)
    return cleaned


def open_in_browser(
    url: str,
    env: Mapping[str, str] | None = None,
    which: Callable[[str], str | None] = shutil.which,
    popen: Callable[..., Any] = subprocess.Popen,
    fallback: Callable[[str], bool] = webbrowser.open,
) -> bool:
    """Apre `url` nel browser predefinito. Falso se non si è riusciti ad aprirlo.

    `BARDLOOP_NO_BROWSER=1`: non apre niente, scrive l'indirizzo nel log (prove in CI, senza
    display). Altrimenti `xdg-open` con l'ambiente ripulito dalle variabili dell'AppImage; se
    manca o fallisce, `webbrowser.open` (che l'ambiente ripulito non ce l'ha).
    """
    env = os.environ if env is None else env
    if _no_browser(env):
        logger.info("%s: non apro il browser, l'indirizzo è %s", NO_BROWSER_VAR, url)
        return True
    xdg_open = which("xdg-open")
    if xdg_open:
        try:
            process = popen(
                [xdg_open, url],
                env=clean_env(env),
                stdin=subprocess.DEVNULL,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                start_new_session=True,  # il browser non deve morire con l'app
            )
            try:
                code = process.wait(timeout=XDG_OPEN_WAIT_S)
            except subprocess.TimeoutExpired:
                return True
            if code == 0:
                return True
            logger.warning("xdg-open è uscito con codice %s: provo webbrowser", code)
        except OSError as exc:
            logger.warning("xdg-open non è partito (%s): provo webbrowser", exc)
    return fallback(url)


def serve_page(
    page: str, open_url: Callable[[str], object] = open_in_browser, wait_s: float = PAGE_WAIT_S
) -> None:
    """Mostra una pagina HTML nel browser servendola una volta su 127.0.0.1.

    Non un file `file://`: i browser impacchettati (Firefox snap) non leggono le cartelle
    nascoste della home. Il piccolo server vive il tempo di una lettura, o `wait_s`.
    """
    if _no_browser(os.environ):
        logger.info(
            "%s: la pagina dei problemi non si mostra (vedi i messaggi nel log)", NO_BROWSER_VAR
        )
        return
    body = page.encode("utf-8")
    served = threading.Event()

    class Handler(http.server.BaseHTTPRequestHandler):
        def do_GET(self) -> None:
            if urlsplit(self.path).path != "/":
                self.send_error(404)  # l'icona e simili
                return
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(body)
            served.set()

        def log_message(self, format: str, *args: object) -> None:
            return None

    server = http.server.ThreadingHTTPServer((HOST, 0), Handler)
    thread = threading.Thread(target=server.serve_forever, name="problemi", daemon=True)
    thread.start()
    try:
        url = f"http://{HOST}:{server.server_address[1]}/"
        if not open_url(url):
            logger.warning("nessun browser trovato: apri a mano %s", url)
        if not served.wait(wait_s):
            logger.warning("la pagina dei problemi non è stata letta: chiudo")
    finally:
        server.shutdown()
        server.server_close()
        thread.join()

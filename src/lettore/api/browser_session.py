"""Modalità browser (Linux): l'interfaccia sta in una scheda del browser, non in una finestra.

Senza finestra, nessuno dice al server quando smettere. Questa sessione tiene il conto: la pagina
manda un battito ogni pochi secondi, il WebSocket aperto vale come presenza, e se la pagina
sparisce (scheda chiusa, browser chiuso) per più di `HEARTBEAT_TIMEOUT_S` l'app si chiude da sola,
Pd compreso.
"""

from __future__ import annotations

import hmac
import logging
import threading
import time
from collections.abc import Callable
from typing import Protocol
from urllib.parse import urlsplit

logger = logging.getLogger(__name__)

# la pagina batte ogni 5 s (frontend); senza battiti né WebSocket per tanto, l'app si chiude
HEARTBEAT_TIMEOUT_S = 60.0
WATCH_INTERVAL_S = 5.0
TOKEN_HEADER = "X-Bardloop-Token"


LOCAL_HOSTS = ("127.0.0.1", "localhost")


def origin_is_local(origin: str | None, port: int | None) -> bool:
    """Vero se `Origin` è la pagina di questa stessa app: `http://127.0.0.1:<porta>` o `localhost`.

    Il browser manda sempre `Origin` nell'apertura di un WebSocket: senza, o diversa, è un altro
    sito (o un programma che non è il browser).
    """
    if not origin or port is None:
        return False
    try:
        parsed = urlsplit(origin)
        return (
            parsed.scheme == "http"
            and parsed.hostname in LOCAL_HOSTS
            and parsed.port == port
            and parsed.path in ("", "/")
        )
    except ValueError:  # porta non numerica
        return False


class BrowserSession:
    """Presenza della pagina. Prima del primo collegamento non scade mai (il browser è lento)."""

    def __init__(
        self,
        token: str,
        on_quit: Callable[[], None],
        clock: Callable[[], float] = time.monotonic,
        timeout_s: float = HEARTBEAT_TIMEOUT_S,
        is_playing: Callable[[], bool] | None = None,
    ) -> None:
        self.token = token
        self.on_quit = on_quit
        self.is_playing = is_playing
        self._clock = clock
        self._timeout_s = timeout_s
        self._lock = threading.Lock()
        self._last_seen: float | None = None  # None finché nessuna pagina si è collegata
        self._websockets = 0

    def accepts(self, token: str | None) -> bool:
        """Confronto a tempo costante: il token protegge «Esci» da pagine di altri siti."""
        # su bytes: con str non ASCII `compare_digest` solleva TypeError (e l'API risponde 500)
        return bool(token) and hmac.compare_digest((token or "").encode(), self.token.encode())

    def beat(self) -> None:
        with self._lock:
            self._last_seen = self._clock()

    def websocket_opened(self) -> None:
        with self._lock:
            self._websockets += 1
            self._last_seen = self._clock()

    def websocket_closed(self) -> None:
        with self._lock:
            self._websockets = max(0, self._websockets - 1)
            self._last_seen = self._clock()

    def _engine_is_playing(self) -> bool:
        if self.is_playing is None:
            return False
        try:
            return self.is_playing()
        except Exception:  # un controllo rotto non deve tenere aperta l'app per sempre
            logger.exception("stato del lettore illeggibile: lo conto come fermo")
            return False

    def expired(self) -> bool:
        """Mentre il motore suona la pagina non scade: i browser scartano le schede in background
        e senza questo l'app si chiuderebbe a metà partita. Il conto riparte quando la musica si
        ferma (ogni controllo durante la musica vale come un battito)."""
        playing = self._engine_is_playing()
        with self._lock:
            if self._last_seen is None or self._websockets > 0:
                return False
            if playing:
                self._last_seen = self._clock()
                return False
            return self._clock() - self._last_seen > self._timeout_s


class Done(Protocol):
    """Quello che serve di `threading.Event` (nei test c'è un orologio finto al suo posto)."""

    def wait(self, timeout: float) -> bool: ...
    def set(self) -> None: ...


def watch(session: BrowserSession, done: Done, interval_s: float = WATCH_INTERVAL_S) -> None:
    """Gira in un thread: controlla la presenza ogni `interval_s` e chiude l'app se è sparita."""
    while not done.wait(interval_s):
        if session.expired():
            logger.info("nessuna pagina collegata da oltre %s s: chiudo l'app", HEARTBEAT_TIMEOUT_S)
            done.set()
            return

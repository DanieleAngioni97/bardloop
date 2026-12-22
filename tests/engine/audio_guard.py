"""Il guardiano delle prove con audio vero (macOS): un thread legge ogni `interval` s la memoria di
`coreaudiod` e ferma la prova se cresce oltre `max_growth_bytes` o se la prova dura più di
`max_seconds`. Fermare vuol dire chiamare `on_trip` (chi usa il guardiano uccide i suoi Pd) e, in
uscita dal blocco `with`, sollevare `AudioGuardTripped`.

Perché: il 2026-12-05, durante una prova in BlackHole, `coreaudiod` è arrivato a 11,5 GB, macOS ha
finito la memoria e il watchdog ha riavviato il Mac. Vedi `docs/pure-data.md`.
"""

from __future__ import annotations

import logging
import subprocess
import threading
import time
from collections.abc import Callable
from types import TracebackType

logger = logging.getLogger(__name__)

DEFAULT_MAX_GROWTH_BYTES = 1024**3  # 1 GB: il blocco è arrivato oltre 11 GB


class AudioGuardTripped(RuntimeError):
    """Il guardiano ha fermato la prova: memoria di `coreaudiod` o tempo oltre il limite."""


def parse_rss_bytes(ps_output: str) -> int | None:
    """La memoria residente da `ps -o rss=` (in KB), in byte; None se il processo non c'è."""
    text = ps_output.strip()
    return int(text) * 1024 if text.isdigit() else None


def coreaudiod_rss() -> int | None:
    """La memoria residente di `coreaudiod` adesso, in byte; None se non si legge."""
    try:
        pgrep = subprocess.run(
            ["pgrep", "-x", "coreaudiod"], capture_output=True, text=True, check=False
        )
        pid = pgrep.stdout.split()[0] if pgrep.stdout.split() else None
        if pid is None:
            return None
        ps = subprocess.run(
            ["ps", "-o", "rss=", "-p", pid], capture_output=True, text=True, check=False
        )
    except OSError as error:
        logger.warning("memoria di coreaudiod non leggibile: %s", error)
        return None
    return parse_rss_bytes(ps.stdout)


class AudioGuard:
    def __init__(
        self,
        *,
        max_seconds: float,
        on_trip: Callable[[], None],
        max_growth_bytes: int = DEFAULT_MAX_GROWTH_BYTES,
        read_rss: Callable[[], int | None] = coreaudiod_rss,
        interval: float = 1.0,
    ) -> None:
        self.max_seconds = max_seconds
        self.max_growth_bytes = max_growth_bytes
        self.peak_growth_bytes = 0
        self.reason: str | None = None
        self._on_trip = on_trip
        self._read_rss = read_rss
        self._interval = interval
        self._stop = threading.Event()
        self._thread = threading.Thread(target=self._watch, daemon=True)
        self._baseline: int | None = None

    def __enter__(self) -> AudioGuard:
        self._baseline = self._read_rss()
        if self._baseline is None:
            logger.warning("coreaudiod non trovato: il guardiano controlla solo il tempo")
        self._started = time.monotonic()
        self._thread.start()
        return self

    def __exit__(
        self,
        kind: type[BaseException] | None,
        error: BaseException | None,
        traceback: TracebackType | None,
    ) -> None:
        self._stop.set()
        self._thread.join(timeout=5)
        if self.reason is not None:
            raise AudioGuardTripped(self.reason) from error

    def _watch(self) -> None:
        while not self._stop.wait(self._interval):
            rss = self._read_rss()
            if rss is not None and self._baseline is not None:
                self.peak_growth_bytes = max(self.peak_growth_bytes, rss - self._baseline)
                if rss - self._baseline > self.max_growth_bytes:
                    self._trip(
                        f"coreaudiod è cresciuto di {(rss - self._baseline) / 2**20:.0f} MB "
                        f"(limite {self.max_growth_bytes / 2**20:.0f} MB): prova fermata"
                    )
                    return
            if time.monotonic() - self._started > self.max_seconds:
                self._trip(f"tempo massimo della prova superato ({self.max_seconds:.0f} s)")
                return

    def _trip(self, reason: str) -> None:
        self.reason = reason
        logger.error("guardiano audio: %s", reason)
        self._on_trip()

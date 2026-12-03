"""Istanza unica: lock esclusivo su `istanza.lock`, preso all'avvio e tenuto finché l'app vive.

Senza, una seconda apertura avvierebbe un secondo Pd, e `stop_orphan` ucciderebbe quello della
prima. Il sistema operativo rilascia il lock anche se il processo muore male (nessun file vecchio
da ripulire): `fcntl.flock` su Linux e macOS, `msvcrt.locking` su Windows.
"""

from __future__ import annotations

import logging
import os
import sys
from pathlib import Path

import platformdirs

from lettore.config import DATA_NAME

logger = logging.getLogger(__name__)

LOCK_FILE = Path(platformdirs.user_state_dir(DATA_NAME, appauthor=False)) / "istanza.lock"


def _try_lock(fd: int) -> bool:
    """Lock esclusivo senza attesa: falso se lo tiene già un altro processo."""
    if sys.platform == "win32":
        import msvcrt

        try:
            os.lseek(fd, 0, os.SEEK_SET)  # msvcrt blocca dalla posizione corrente
            msvcrt.locking(fd, msvcrt.LK_NBLCK, 1)  # type: ignore[attr-defined]
        except OSError:
            return False
        return True
    import fcntl

    try:
        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError:
        return False
    return True


def _unlock(fd: int) -> None:
    if sys.platform == "win32":
        import msvcrt

        os.lseek(fd, 0, os.SEEK_SET)
        msvcrt.locking(fd, msvcrt.LK_UNLCK, 1)  # type: ignore[attr-defined]
        return
    import fcntl

    fcntl.flock(fd, fcntl.LOCK_UN)


class InstanceLock:
    def __init__(self, path: Path | None = None) -> None:
        self.path = LOCK_FILE if path is None else path
        self._fd: int | None = None

    def acquire(self) -> bool:
        """Vero se questa è l'unica istanza. Il lock dura finché non si chiama `release`
        o il processo finisce."""
        if self._fd is not None:
            return True
        self.path.parent.mkdir(parents=True, exist_ok=True)
        fd = os.open(self.path, os.O_RDWR | os.O_CREAT, 0o600)
        if not _try_lock(fd):
            os.close(fd)
            return False
        self._fd = fd
        return True

    def release(self) -> None:
        if self._fd is None:
            return
        fd, self._fd = self._fd, None
        try:
            _unlock(fd)
        except OSError:
            logger.warning("lock dell'istanza non rilasciato: lo farà la chiusura del processo")
        finally:
            os.close(fd)

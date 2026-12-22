"""Priorità più bassa per il thread che converte un brano in anticipo, solo su Windows.

Su Windows un decodificatore lento e un thread di conversione alla pari con quello del brano
scelto si contendono la CPU: la conversione in sottofondo non deve rubarla a chi suona.
ctypes, senza dipendenze; altrove non fa niente.
"""

from __future__ import annotations

import ctypes
import logging
import sys
from collections.abc import Iterator
from contextlib import contextmanager
from typing import Any

logger = logging.getLogger(__name__)

THREAD_PRIORITY_BELOW_NORMAL = -1
THREAD_PRIORITY_ERROR_RETURN = 0x7FFFFFFF  # GetThreadPriority, in caso di errore


def _kernel32() -> Any:
    """kernel32 con i prototipi delle tre funzioni; solleva OSError fuori da Windows."""
    win_dll = getattr(ctypes, "WinDLL", None)
    if win_dll is None:
        raise OSError("kernel32 c'è solo su Windows")
    kernel32 = win_dll("kernel32", use_last_error=True)
    kernel32.GetCurrentThread.argtypes = []
    kernel32.GetCurrentThread.restype = ctypes.c_void_p
    kernel32.GetThreadPriority.argtypes = [ctypes.c_void_p]
    kernel32.GetThreadPriority.restype = ctypes.c_int
    kernel32.SetThreadPriority.argtypes = [ctypes.c_void_p, ctypes.c_int]
    kernel32.SetThreadPriority.restype = ctypes.c_int
    return kernel32


@contextmanager
def lowered_thread_priority(kernel32: Any | None = None) -> Iterator[None]:
    """Il thread corrente gira con priorità `BELOW_NORMAL` dentro il blocco, poi com'era.

    Un errore di Windows o l'assenza di kernel32 non fermano la conversione: gira alla pari.
    `kernel32` si passa solo nei test."""
    if sys.platform != "win32":
        yield
        return
    try:
        api = kernel32 if kernel32 is not None else _kernel32()
        thread = api.GetCurrentThread()
        before = api.GetThreadPriority(thread)
        lowered = (
            before != THREAD_PRIORITY_ERROR_RETURN
            and api.SetThreadPriority(thread, THREAD_PRIORITY_BELOW_NORMAL) != 0
        )
    except OSError as error:
        logger.warning("priorità del thread di conversione non cambiata: %s", error)
        lowered = False
    if not lowered:
        yield
        return
    try:
        yield
    finally:
        api.SetThreadPriority(thread, before)

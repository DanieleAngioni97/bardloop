"""Chi è il processo con quel PID, su Windows: l'eseguibile e l'ora di partenza, con kernel32.

Serve a `stop_orphan`: il PID salvato da un'esecuzione finita male potrebbe essere stato riusato
da un altro programma. PowerShell (`Get-CimInstance`) leggerebbe anche la riga di comando, ma
costa secondi all'avvio e non gira in Constrained Language Mode; `wmic` non c'è più nelle
installazioni nuove. Il percorso dell'eseguibile e l'ora di partenza (più recente del file con
il PID = PID riusato) bastano. ctypes, senza dipendenze.
"""

from __future__ import annotations

import ctypes
import logging
from dataclasses import dataclass
from typing import Any

logger = logging.getLogger(__name__)

PROCESS_QUERY_LIMITED_INFORMATION = 0x1000  # basta per i processi di altri utenti, non admin
STILL_ACTIVE = 259  # codice di uscita di un processo che non è finito
FILETIME_UNIX_EPOCH = 116444736000000000  # 1601-01-01 → 1970-01-01, in unità da 100 ns
MAX_PATH_CHARS = 32768  # il massimo di un percorso lungo di Windows


@dataclass(frozen=True)
class ProcessInfo:
    image: str  # il percorso dell'eseguibile
    started: float  # quando è partito, in secondi Unix


def _kernel32() -> Any:
    """kernel32 con i prototipi delle cinque funzioni; solleva OSError fuori da Windows."""
    win_dll = getattr(ctypes, "WinDLL", None)
    if win_dll is None:
        raise OSError("kernel32 c'è solo su Windows")
    kernel32 = win_dll("kernel32", use_last_error=True)
    handle = ctypes.c_void_p
    dword_p = ctypes.POINTER(ctypes.c_uint32)
    filetime_p = ctypes.POINTER(ctypes.c_uint64)
    kernel32.OpenProcess.argtypes = [ctypes.c_uint32, ctypes.c_int, ctypes.c_uint32]
    kernel32.OpenProcess.restype = handle
    kernel32.GetExitCodeProcess.argtypes = [handle, dword_p]
    kernel32.GetExitCodeProcess.restype = ctypes.c_int
    kernel32.QueryFullProcessImageNameW.argtypes = [
        handle,
        ctypes.c_uint32,
        ctypes.c_wchar_p,
        dword_p,
    ]
    kernel32.QueryFullProcessImageNameW.restype = ctypes.c_int
    kernel32.GetProcessTimes.argtypes = [handle, filetime_p, filetime_p, filetime_p, filetime_p]
    kernel32.GetProcessTimes.restype = ctypes.c_int
    kernel32.CloseHandle.argtypes = [handle]
    kernel32.CloseHandle.restype = ctypes.c_int
    return kernel32


def process_info(pid: int) -> ProcessInfo | None:
    """L'eseguibile e l'ora di partenza del processo vivo `pid`; None se non esiste, è finito o
    non si riesce a leggere (permessi, fuori da Windows)."""
    try:
        kernel32 = _kernel32()
        process = kernel32.OpenProcess(PROCESS_QUERY_LIMITED_INFORMATION, 0, int(pid))
        if not process:
            return None
        try:
            code = ctypes.c_uint32(0)
            if not kernel32.GetExitCodeProcess(process, ctypes.byref(code)):
                return None
            if code.value != STILL_ACTIVE:
                return None  # finito, ma qualcuno tiene ancora aperto un handle
            image = ctypes.create_unicode_buffer(MAX_PATH_CHARS)
            size = ctypes.c_uint32(MAX_PATH_CHARS)
            if not kernel32.QueryFullProcessImageNameW(process, 0, image, ctypes.byref(size)):
                return None
            created, exited, kernel, user = (ctypes.c_uint64() for _ in range(4))
            if not kernel32.GetProcessTimes(
                process,
                ctypes.byref(created),
                ctypes.byref(exited),
                ctypes.byref(kernel),
                ctypes.byref(user),
            ):
                return None
            started = (created.value - FILETIME_UNIX_EPOCH) / 10_000_000
            return ProcessInfo(image=image.value, started=started)
        finally:
            kernel32.CloseHandle(process)
    except OSError as error:
        logger.warning("processo %s non leggibile: %s", pid, error)
        return None

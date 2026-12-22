"""Un percorso ASCII per la patch di Pd su Windows.

`pd.exe` e `pd.com` sono compilati con MinGW e leggono `main(argc, argv)`: gli argomenti arrivano
nella code page ANSI del sistema, ma Pd li tratta come UTF-8 (`s_path.c`, `sys_open`). Con un
profilo utente accentato (`C:\\Users\\Zoë\\AppData\\…`, dove vive l'app installata) la «ë» è il byte
0xEB, che non è UTF-8 valido: la patch non si apre e il motore non parte. Fuori da Windows e con
un percorso ASCII non si cambia niente.

Prima scelta, il nome breve 8.3 (`GetShortPathNameW`): nessuna copia. Windows però può non averlo
(8.3 disattivato sul volume, comune sui dischi nuovi o non di sistema): allora si copiano le patch
in una cartella ASCII sotto `%PROGRAMDATA%` (di norma `C:\\ProgramData`). Non `%LOCALAPPDATA%` né
`%TEMP%`: stanno nel profilo dell'utente, accentato come il resto.
"""

from __future__ import annotations

import ctypes
import hashlib
import logging
import os
import shutil
import sys
from pathlib import Path

logger = logging.getLogger(__name__)

COPY_FOLDER = "Bardloop-motore"


class AsciiPathUnavailable(OSError):
    """La patch ha un percorso non ASCII e non c'è una cartella ASCII dove copiarla."""


def short_path(path: str) -> str | None:
    """Il nome breve 8.3 di `path` (un file o una cartella che esiste); None se Windows non lo
    dà o fuori da Windows. Se il volume non ha nomi brevi Windows ridà il percorso lungo."""
    win_dll = getattr(ctypes, "WinDLL", None)
    if win_dll is None:
        return None
    kernel32 = win_dll("kernel32", use_last_error=True)
    kernel32.GetShortPathNameW.argtypes = [ctypes.c_wchar_p, ctypes.c_wchar_p, ctypes.c_uint32]
    kernel32.GetShortPathNameW.restype = ctypes.c_uint32
    size = kernel32.GetShortPathNameW(path, None, 0)  # con buffer nullo: la misura, con il NUL
    if size == 0:
        return None
    buffer = ctypes.create_unicode_buffer(size)
    written = kernel32.GetShortPathNameW(path, buffer, size)
    if written == 0 or written >= size:
        return None
    return buffer.value


def _copy_to_ascii_folder(patch: Path) -> Path:
    """Copia le patch (`*.pd`) della cartella di `patch` in una cartella ASCII di ProgramData e
    ritorna la copia di `patch`. Una cartella per ogni cartella d'origine: l'origine sta nel
    profilo di un utente, e ProgramData non è di nessuno (la cartella creata da un utente non
    la scrive un altro). Si ricopia a ogni avvio: l'app aggiornata porta patch nuove."""
    # le variabili d'ambiente di Windows sono già Unicode: `os.environ` le legge intere
    base = os.environ.get("PROGRAMDATA", "")
    if not base or not base.isascii():
        raise AsciiPathUnavailable(
            f"Il percorso di {patch} ha caratteri non ASCII, che Pd non apre, e non trovo una "
            f"cartella ASCII dove copiare le patch (PROGRAMDATA={base or 'non impostata'})."
        )
    token = hashlib.sha1(str(patch.parent).encode("utf-8"), usedforsecurity=False).hexdigest()[:8]
    target = Path(base) / f"{COPY_FOLDER}-{token}"
    target.mkdir(parents=True, exist_ok=True)
    for source in patch.parent.glob("*.pd"):
        shutil.copyfile(source, target / source.name)
    logger.info("patch di Pd copiate in %s (il percorso originale non è ASCII)", target)
    return target / patch.name


def ascii_patch(patch: Path) -> Path:
    """La patch da dare a Pd: `patch` com'è se il percorso è ASCII o non siamo su Windows,
    altrimenti il suo nome breve 8.3 o, se non c'è, una sua copia in una cartella ASCII."""
    if sys.platform != "win32" or str(patch).isascii():
        return patch
    short = short_path(str(patch))
    if short and short.isascii() and Path(short).is_file():
        return Path(short)
    return _copy_to_ascii_folder(patch)

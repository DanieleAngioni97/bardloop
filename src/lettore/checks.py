"""Controllo all'avvio: Pd, conversione audio, interfaccia compilata, cartelle e porta web.

Ogni voce dice cosa non va e come rimediare, in italiano; la usano `lettore controlla`, l'avvio
del server e la finestra dell'app.
"""

from __future__ import annotations

import csv
import os
import re
import shutil
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path

from lettore.config import Paths
from lettore.engine.process import (
    EngineConfig,
    EngineNotFound,
    no_console,
    pd_install_hint,
    port_is_free,
)
from lettore.library.decode import ConversionError, default_decoder

BLOCKING = {"Interfaccia", "Porta"}  # senza queste il server non serve a niente
_WINDOWS_CONSOLE_ENCODING = "oem"  # la code page dei programmi a console di Windows


@dataclass(frozen=True)
class Check:
    name: str
    ok: bool
    detail: str
    fix: str = ""


def _windows_port_owner(port: int) -> str | None:
    """Su Windows con `netstat -ano` e `tasklist`, due programmi sempre presenti. Si riconosce
    l'ascolto dall'indirizzo esterno `…:0`, non dalla parola «LISTENING»: Windows la traduce.
    Niente `-p TCP`: mostrerebbe solo IPv4, e un server che ascolta su `[::1]` sfuggirebbe.
    L'uscita è nella code page OEM della console (cp850, cp437…), non in UTF-8 né ANSI."""
    try:
        listing = subprocess.run(
            ["netstat", "-ano"],
            capture_output=True,
            encoding=_WINDOWS_CONSOLE_ENCODING,
            errors="replace",
            check=False,
            **no_console(),
        ).stdout
    except OSError:
        return None
    pid = None
    for line in listing.splitlines():
        parts = line.split()
        if len(parts) >= 5 and parts[0] == "TCP" and parts[-1].isdigit():
            local, foreign = parts[1].rpartition(":")[2], parts[2].rpartition(":")[2]
            if local == str(port) and foreign == "0":
                pid = parts[-1]
                break
    if pid is None:
        return None
    name = "?"
    try:
        tasks = subprocess.run(
            ["tasklist", "/FI", f"PID eq {pid}", "/FO", "CSV", "/NH"],
            capture_output=True,
            encoding=_WINDOWS_CONSOLE_ENCODING,
            errors="replace",
            check=False,
            **no_console(),
        ).stdout
    except OSError:
        tasks = ""
    for row in csv.reader(tasks.splitlines()):
        if len(row) > 1 and row[1] == pid:
            name = row[0]
    return f"{name} (PID {pid})"


def _lsof_port_owner(port: int) -> str | None:
    result = subprocess.run(
        ["lsof", "-nP", f"-iTCP:{port}", "-sTCP:LISTEN", "-Fpc"],
        capture_output=True,
        text=True,
        check=False,
    )
    fields = {line[0]: line[1:] for line in result.stdout.splitlines() if line}
    if "p" not in fields:
        return None
    return f"{fields.get('c', '?')} (PID {fields['p']})"


def _ss_port_owner(port: int) -> str | None:
    """Su Linux senza `lsof` (non c'è di serie) con `ss -ltnp`, di iproute2. Senza i permessi per
    vedere il processo (è di un altro utente) `ss` non scrive la colonna `users:` e non si sa."""
    result = subprocess.run(["ss", "-ltnp"], capture_output=True, text=True, check=False)
    for line in result.stdout.splitlines():
        parts = line.split()
        if len(parts) < 5 or parts[3].rpartition(":")[2] != str(port):
            continue
        process = re.search(r'users:\(\("([^"]*)",pid=(\d+)', line)
        if process:
            return f"{process.group(1)} (PID {process.group(2)})"
    return None


def port_owner(port: int) -> str | None:
    """Chi ascolta sulla porta, come "nome (PID n)"; None se non si sa. Su macOS e Linux con
    `lsof`, se c'è, altrimenti (Linux) con `ss`; senza nessuno dei due non si sa."""
    if sys.platform == "win32":
        return _windows_port_owner(port)
    try:
        if shutil.which("lsof"):
            return _lsof_port_owner(port)
        if shutil.which("ss"):
            return _ss_port_owner(port)
    except OSError:
        pass
    return None


def _writable(folder: Path) -> bool:
    existing = folder
    while not existing.exists() and existing != existing.parent:
        existing = existing.parent
    return os.access(existing, os.W_OK)


def _check_pd(engine: EngineConfig) -> Check:
    try:
        pd = engine.resolve_pd()
    except EngineNotFound as error:
        return Check("Pd", False, str(error), pd_install_hint())
    return Check("Pd", True, str(pd))


def _check_decoder() -> Check:
    try:
        decoder = default_decoder()
    except ConversionError as error:
        return Check(
            "Conversione audio",
            False,
            str(error),
            "reinstalla l'app: il decodificatore audio non si carica",
        )
    return Check("Conversione audio", True, type(decoder).__name__)


def _check_interface(frontend_dir: Path) -> Check:
    if (frontend_dir / "index.html").is_file():
        return Check("Interfaccia", True, str(frontend_dir))
    return Check(
        "Interfaccia",
        False,
        f"interfaccia non compilata ({frontend_dir})",
        "compila l'interfaccia: npm run build --prefix frontend",
    )


def _check_library(paths: Paths) -> Check:
    if paths.library.is_dir():
        return Check("Libreria", True, str(paths.library))
    return Check(
        "Libreria",
        False,
        f"la cartella della musica non esiste: {paths.library}",
        "scegli la cartella della musica nelle impostazioni (o con LETTORE_LIBRERIA)",
    )


def _check_data(paths: Paths) -> Check:
    folder = paths.sheets.parent
    if _writable(folder):
        return Check("Dati", True, str(folder))
    return Check(
        "Dati",
        False,
        f"non posso scrivere nella cartella dei dati: {folder}",
        "scegli un'altra cartella dei dati nelle impostazioni (o con LETTORE_DATI)",
    )


def _check_port(port: int) -> Check:
    if port == 0 or port_is_free(port):
        return Check("Porta", True, f"{port or 'scelta dal sistema'}")
    owner = port_owner(port) or "un processo sconosciuto"
    return Check(
        "Porta",
        False,
        f"la porta {port} è occupata da {owner}",
        "forse l'app è già aperta: chiudi quel processo e riprova",
    )


def run_checks(
    paths: Paths, engine: EngineConfig, frontend_dir: Path, web_port: int
) -> list[Check]:
    return [
        _check_pd(engine),
        _check_decoder(),
        _check_interface(frontend_dir),
        _check_library(paths),
        _check_data(paths),
        _check_port(web_port),
    ]


def blocked(checks: list[Check]) -> bool:
    return any(not check.ok and check.name in BLOCKING for check in checks)

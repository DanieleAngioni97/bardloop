"""Controllo all'avvio: Pd, conversione audio, interfaccia compilata, cartelle e porta web.

Ogni voce dice cosa non va e come rimediare, in italiano; la usano `lettore controlla`, l'avvio
del server e la finestra dell'app.
"""

from __future__ import annotations

import os
import subprocess
from dataclasses import dataclass
from pathlib import Path

from lettore.config import Paths
from lettore.engine.process import EngineConfig, EngineNotFound, port_is_free
from lettore.library.decode import ConversionError, default_decoder

BLOCKING = {"Interfaccia", "Porta"}  # senza queste il server non serve a niente


@dataclass(frozen=True)
class Check:
    name: str
    ok: bool
    detail: str
    fix: str = ""


def port_owner(port: int) -> str | None:
    """Chi ascolta sulla porta, come "nome (PID n)"; None se non si sa (macOS e Linux)."""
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


def _writable(folder: Path) -> bool:
    existing = folder
    while not existing.exists() and existing != existing.parent:
        existing = existing.parent
    return os.access(existing, os.W_OK)


def _check_pd(engine: EngineConfig) -> Check:
    try:
        pd = engine.resolve_pd()
    except EngineNotFound as error:
        return Check("Pd", False, str(error), "installa Pd vanilla: brew install --cask pd")
    return Check("Pd", True, str(pd))


def _check_decoder() -> Check:
    try:
        decoder = default_decoder()
    except ConversionError as error:
        return Check("Conversione audio", False, str(error), "serve afconvert (macOS)")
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

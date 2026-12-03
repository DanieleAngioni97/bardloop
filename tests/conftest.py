"""Regole comuni a tutti i test."""

from __future__ import annotations

from pathlib import Path

import pytest

from lettore import desktop
from lettore.engine import process


@pytest.fixture(autouse=True)
def _temporary_engine_pid_file(
    tmp_path_factory: pytest.TempPathFactory, monkeypatch: pytest.MonkeyPatch
) -> Path:
    """Il file del PID del motore in una cartella del test: con quello vero, un test che avvia
    Pd chiuderebbe il motore del lettore acceso sul computer (stop_orphan)."""
    pid_file = tmp_path_factory.mktemp("motore") / "motore.pid"
    monkeypatch.setattr(process, "DEFAULT_PID_FILE", pid_file)
    monkeypatch.setattr(desktop, "DEFAULT_PID_FILE", pid_file)
    return pid_file

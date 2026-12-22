"""m1.21.3: l'avvio non aspetta la scansione (macOS può tenerla ferma col dialogo dei permessi)."""

from __future__ import annotations

import threading
import time
from pathlib import Path

import pytest

from lettore.api import service as service_module
from lettore.config import Paths
from lettore.domain.track import Track
from tests.api.conftest import WITH_SHEET, make_harness


def test_server_answers_while_scan_is_blocked_then_library_appears(
    paths: Paths, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    release = threading.Event()
    real_scan = service_module.scan_library

    def slow_scan(library: Path) -> list[Track]:
        release.wait(timeout=10)
        return real_scan(library)

    monkeypatch.setattr(service_module, "scan_library", slow_scan)
    harness = make_harness(paths, tmp_path, wait_library=False)
    api = next(harness)
    try:
        state = api.state()
        assert state["libreria_pronta"] is False and state["motore"]["stato"] == "attivo"
        assert api.client.get("/api/brani").json() == []

        release.set()
        api.wait(lambda s: s["libreria_pronta"])
        assert WITH_SHEET in [t["id"] for t in api.client.get("/api/brani").json()]
    finally:
        release.set()
        next(harness, None)


def test_closing_while_scan_is_blocked_is_quick(
    paths: Paths, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    release = threading.Event()

    def blocked_scan(library: Path) -> list[Track]:
        release.wait(timeout=8)  # il dialogo dei permessi di macOS, senza nessuno che risponda
        return []

    monkeypatch.setattr(service_module, "scan_library", blocked_scan)
    harness = make_harness(paths, tmp_path, wait_library=False)
    next(harness)
    started = time.monotonic()
    try:
        next(harness, None)
        assert time.monotonic() - started < 3
    finally:
        release.set()


def test_failed_scan_still_marks_library_ready(
    paths: Paths, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    def failing_scan(library: Path) -> list[Track]:
        raise PermissionError(f"accesso negato a {library}")

    monkeypatch.setattr(service_module, "scan_library", failing_scan)

    harness = make_harness(paths, tmp_path)
    api = next(harness)
    try:
        assert api.state()["libreria_pronta"] and api.client.get("/api/brani").json() == []
    finally:
        next(harness, None)


def test_unexpected_scan_error_is_logged_and_library_still_ready(
    paths: Paths, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    def broken_scan(library: Path) -> list[Track]:
        raise ValueError("indice dei brani rovinato")

    monkeypatch.setattr(service_module, "scan_library", broken_scan)
    harness = make_harness(paths, tmp_path)
    api = next(harness)
    try:
        assert api.state()["libreria_pronta"]
        assert "indice dei brani rovinato" in caplog.text
    finally:
        next(harness, None)

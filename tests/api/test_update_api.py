"""GET /api/aggiornamento: il controllo parte in background all'avvio, mai sulla rete vera."""

from __future__ import annotations

import json
import threading
import time
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from lettore import self_update, updates
from lettore.api.app import create_app
from lettore.config import Paths
from lettore.self_update import Updater
from lettore.updates import Asset, UpdateInfo
from tests.api.conftest import FakeEngine, Harness, make_harness

NEWER = UpdateInfo(
    available=True,
    version="9.9.9",
    page_url="https://example.test/releases/v9.9.9",
    assets=(Asset("Bardloop-9.9.9-mac.zip", "https://example.test/mac.zip", 1234),),
)


def wait_checked(api: Harness, timeout_s: float = 5.0) -> dict[str, Any]:
    deadline = time.monotonic() + timeout_s
    while True:
        body = api.client.get("/api/aggiornamento").json()
        if body["controllato"]:
            return body
        assert time.monotonic() < deadline, "controllo mai terminato"
        time.sleep(0.01)


def test_update_endpoint_check_off_reports_not_checked(api: Harness) -> None:
    assert api.client.get("/api/aggiornamento").json() == {"controllato": False}


def test_update_endpoint_newer_release_reports_it(paths: Paths, tmp_path: Path) -> None:
    for api in make_harness(paths, tmp_path, update_check=lambda: NEWER):
        body = wait_checked(api)

        assert body == {
            "controllato": True,
            "disponibile": True,
            "versione": "9.9.9",
            "url_pagina": "https://example.test/releases/v9.9.9",
            "asset": [
                {
                    "nome": "Bardloop-9.9.9-mac.zip",
                    "url": "https://example.test/mac.zip",
                    "dimensione": 1234,
                }
            ],
            # nei test l'app non è impacchettata: niente aggiornamento automatico
            "installabile": False,
            "motivo": "Aggiornamento automatico solo dall'app installata.",
            "non_riuscito": False,
        }


def test_update_endpoint_no_update_reports_checked_but_not_available(
    paths: Paths, tmp_path: Path
) -> None:
    for api in make_harness(paths, tmp_path, update_check=lambda: updates.NO_UPDATE):
        body = wait_checked(api)

        assert body["disponibile"] is False
        assert body["asset"] == []


def test_update_check_slow_does_not_block_startup(paths: Paths, tmp_path: Path) -> None:
    release = threading.Event()

    def slow_check() -> UpdateInfo:
        release.wait(5)
        return NEWER

    try:
        for api in make_harness(paths, tmp_path, update_check=slow_check):
            # l'app è già pronta (libreria scansionata) mentre il controllo è ancora in corso
            assert api.client.get("/api/aggiornamento").json() == {"controllato": False}
            release.set()
            assert wait_checked(api)["disponibile"] is True
    finally:
        release.set()


def test_update_check_crash_leaves_app_working(paths: Paths, tmp_path: Path) -> None:
    called = threading.Event()

    def broken_check() -> UpdateInfo:
        called.set()
        raise RuntimeError("guasto imprevisto")

    for api in make_harness(paths, tmp_path, update_check=broken_check):
        assert called.wait(5)

        assert api.client.get("/api/salute").json() == {"stato": "ok"}
        assert api.client.get("/api/aggiornamento").json() == {"controllato": False}


def test_update_env_off_never_checks(
    monkeypatch: pytest.MonkeyPatch, paths: Paths, tmp_path: Path
) -> None:
    calls: list[int] = []
    monkeypatch.setattr("lettore.api.app.check_for_update", lambda: calls.append(1))
    monkeypatch.setenv("LETTORE_AGGIORNAMENTI", "0")

    with TestClient(create_app(frontend_dir=tmp_path / "niente", paths=paths)) as client:
        assert client.get("/api/aggiornamento").json() == {"controllato": False}

    assert calls == []


def test_update_env_default_checks_in_background(
    monkeypatch: pytest.MonkeyPatch, paths: Paths, tmp_path: Path
) -> None:
    called = threading.Event()

    def fake_check() -> UpdateInfo:
        called.set()
        return NEWER

    monkeypatch.setattr("lettore.api.app.check_for_update", fake_check)
    monkeypatch.delenv("LETTORE_AGGIORNAMENTI", raising=False)
    monkeypatch.setenv("LETTORE_MOTORE_SENZA_AUDIO", "1")

    app = create_app(frontend_dir=tmp_path / "niente", paths=paths, engine_factory=FakeEngine)
    with TestClient(app):
        assert called.wait(5)


PAGE = "https://example.test/releases/v9.9.9"


def failed_update_marker(tmp_path: Path, *, expected: str = "9.9.9") -> Updater:
    marker = tmp_path / "stato" / "aggiornamento-in-corso.json"
    marker.parent.mkdir()
    marker.write_text(
        json.dumps(
            {
                "from_version": "0.4.0",
                "expected_version": expected,
                "log_file": str(tmp_path / "aggiornamento.log"),
                "page_url": PAGE,
                "created": datetime.now(UTC).isoformat(),
            }
        ),
        encoding="utf-8",
    )
    return Updater(marker_file=marker)


def test_update_endpoint_failed_update_reports_it_instead_of_the_new_version(
    paths: Paths, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(self_update, "VERSION", "0.4.0")
    updater = failed_update_marker(tmp_path)
    marker = tmp_path / "stato" / "aggiornamento-in-corso.json"

    for api in make_harness(paths, tmp_path, update_check=lambda: NEWER, updater=updater):
        body = api.client.get("/api/aggiornamento").json()

        assert body["non_riuscito"] is True
        assert body["disponibile"] is False  # niente «nuova versione» con installazione automatica
        assert body["installabile"] is False
        assert body["versione"] == "9.9.9"
        assert body["url_pagina"] == PAGE
        assert body["motivo"] == (
            "L'aggiornamento a 9.9.9 non è riuscito: chiudi Bardloop e installa a mano "
            "dalla pagina della release."
        )
        assert not marker.exists()
        assert api.client.post("/api/aggiornamento/installa").status_code == 409


def test_update_endpoint_failed_update_is_reported_even_with_the_check_off(
    paths: Paths, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(self_update, "VERSION", "0.4.0")
    updater = failed_update_marker(tmp_path)

    for api in make_harness(paths, tmp_path, updater=updater):
        assert api.client.get("/api/aggiornamento").json()["non_riuscito"] is True


def test_update_endpoint_updated_app_says_nothing_about_the_old_marker(
    paths: Paths, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(self_update, "VERSION", "9.9.9")
    updater = failed_update_marker(tmp_path)
    marker = tmp_path / "stato" / "aggiornamento-in-corso.json"

    for api in make_harness(
        paths, tmp_path, update_check=lambda: updates.NO_UPDATE, updater=updater
    ):
        body = wait_checked(api)

        assert body["non_riuscito"] is False
        assert body["disponibile"] is False
        assert not marker.exists()

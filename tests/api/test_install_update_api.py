"""POST /api/aggiornamento/installa e GET /api/aggiornamento/stato: il contratto con l'interfaccia.

L'installazione vera è finta: opener, Popen e chiusura dell'app sono quelli di `Rig`.
"""

from __future__ import annotations

import threading
import time
from pathlib import Path
from typing import Any
from urllib.error import URLError

from lettore import self_update
from lettore.config import Paths
from lettore.updates import NO_UPDATE, UpdateInfo
from tests.api.conftest import Harness, make_harness
from tests.api.test_update_api import wait_checked
from tests.test_self_update import MAC, WINDOWS
from tests.test_self_update_install import MAC_PKG, PAYLOAD, WIN_PKG, Rig, make_info, make_rig

IDLE = {"fase": "fermo", "scaricati": 0, "totale": 0, "messaggio": ""}


def with_update(paths: Paths, tmp_path: Path, rig: Rig, info: UpdateInfo) -> Any:
    return make_harness(paths, tmp_path, update_check=lambda: info, updater=rig.updater)


def wait_phase(api: Harness, phase: str, timeout_s: float = 5.0) -> dict[str, Any]:
    deadline = time.monotonic() + timeout_s
    while True:
        status: dict[str, Any] = api.client.get("/api/aggiornamento/stato").json()
        if status["fase"] == phase:
            return status
        assert time.monotonic() < deadline, f"fase {phase} non raggiunta: {status}"
        time.sleep(0.01)


def test_update_state_without_installation_is_idle(api: Harness) -> None:
    assert api.client.get("/api/aggiornamento/stato").json() == IDLE


def test_update_endpoint_tells_when_the_update_is_installable(paths: Paths, tmp_path: Path) -> None:
    rig = make_rig(tmp_path, WINDOWS, WIN_PKG)

    for api in with_update(paths, tmp_path, rig, make_info(WIN_PKG)):
        body = wait_checked(api)

        assert body["installabile"] is True
        assert body["motivo"] == ""


def test_update_endpoint_tells_why_it_is_not_installable(paths: Paths, tmp_path: Path) -> None:
    dev = self_update.Environment("Darwin", "arm64", False, MAC.executable, 1)
    rig = make_rig(tmp_path, dev, MAC_PKG)

    for api in with_update(paths, tmp_path, rig, make_info(MAC_PKG)):
        body = wait_checked(api)

        assert body["disponibile"] is True
        assert body["installabile"] is False
        assert body["motivo"] == "Aggiornamento automatico solo dall'app installata."


def test_install_without_a_checked_update_is_a_conflict(paths: Paths, tmp_path: Path) -> None:
    rig = make_rig(tmp_path, WINDOWS, WIN_PKG)

    for api in make_harness(paths, tmp_path, updater=rig.updater):  # controllo spento
        reply = api.client.post("/api/aggiornamento/installa")

        assert reply.status_code == 409
        assert rig.popen.calls == []


def test_install_with_no_newer_release_is_a_conflict(paths: Paths, tmp_path: Path) -> None:
    rig = make_rig(tmp_path, WINDOWS, WIN_PKG)

    for api in with_update(paths, tmp_path, rig, NO_UPDATE):
        wait_checked(api)

        assert api.client.post("/api/aggiornamento/installa").status_code == 409


def test_install_when_not_installable_is_a_conflict_with_the_reason(
    paths: Paths, tmp_path: Path
) -> None:
    dev = self_update.Environment("Windows", "AMD64", False, WINDOWS.executable, 1)
    rig = make_rig(tmp_path, dev, WIN_PKG)

    for api in with_update(paths, tmp_path, rig, make_info(WIN_PKG)):
        wait_checked(api)

        reply = api.client.post("/api/aggiornamento/installa")

        assert reply.status_code == 409
        assert reply.json()["detail"] == "Aggiornamento automatico solo dall'app installata."
        assert rig.opener.requested == []


def test_install_starts_downloads_and_asks_the_app_to_quit(paths: Paths, tmp_path: Path) -> None:
    rig = make_rig(tmp_path, WINDOWS, WIN_PKG)

    for api in with_update(paths, tmp_path, rig, make_info(WIN_PKG)):
        wait_checked(api)

        reply = api.client.post("/api/aggiornamento/installa")

        assert reply.status_code == 200
        assert set(reply.json()) == {"fase", "scaricati", "totale", "messaggio"}
        status = wait_phase(api, "riavvio")
        assert status == {
            "fase": "riavvio",
            "scaricati": len(PAYLOAD),
            "totale": len(PAYLOAD),
            "messaggio": "",
        }
        assert rig.order == ["popen", "attesa 1.5", "quit"]


def test_install_failure_shows_up_in_the_state_with_a_message(paths: Paths, tmp_path: Path) -> None:
    rig = make_rig(tmp_path, WINDOWS, WIN_PKG, digest="0" * 64)

    for api in with_update(paths, tmp_path, rig, make_info(WIN_PKG)):
        wait_checked(api)
        assert api.client.post("/api/aggiornamento/installa").status_code == 200

        status = wait_phase(api, "errore")

        assert "impronta" in status["messaggio"]
        assert rig.order == []


def test_install_while_another_is_running_is_a_conflict(paths: Paths, tmp_path: Path) -> None:
    rig = make_rig(tmp_path, WINDOWS, WIN_PKG)
    gate = threading.Event()
    rig.opener.gate = gate

    try:
        for api in with_update(paths, tmp_path, rig, make_info(WIN_PKG)):
            wait_checked(api)
            assert api.client.post("/api/aggiornamento/installa").status_code == 200
            assert rig.opener.first_chunk_read.wait(5)

            assert wait_phase(api, "scarica")["scaricati"] > 0
            second = api.client.post("/api/aggiornamento/installa")

            assert second.status_code == 409
            gate.set()
            wait_phase(api, "riavvio")
    finally:
        gate.set()


def test_install_can_be_retried_after_a_failure(paths: Paths, tmp_path: Path) -> None:
    rig = make_rig(tmp_path, WINDOWS, WIN_PKG)
    rig.opener.error = URLError("rete assente")

    for api in with_update(paths, tmp_path, rig, make_info(WIN_PKG)):
        wait_checked(api)
        api.client.post("/api/aggiornamento/installa")
        wait_phase(api, "errore")

        rig.opener.error = None
        assert api.client.post("/api/aggiornamento/installa").status_code == 200

        wait_phase(api, "riavvio")

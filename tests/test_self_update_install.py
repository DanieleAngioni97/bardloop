"""Aggiornamento automatico: download, verifica SHA-256, comando d'installazione, stato.

Mai la rete vera né installer veri: opener, Popen e chiusura dell'app sono finti.
"""

from __future__ import annotations

import hashlib
import io
import json
import sys
import threading
from dataclasses import dataclass
from pathlib import Path
from typing import Any
from urllib.error import URLError
from urllib.request import Request

import pytest

from lettore import self_update, updates
from lettore.self_update import Environment
from lettore.updates import Asset, UpdateInfo
from tests.test_self_update import FULL, MAC, WIN_EXE, WINDOWS

PAYLOAD = b"contenuto-del-pacchetto" * 1000
DIGEST = hashlib.sha256(PAYLOAD).hexdigest()
WIN_PKG = self_update.WINDOWS_PACKAGE
MAC_PKG = self_update.MAC_PACKAGE


class Reply(io.BytesIO):
    """Una risposta HTTP minima: si legge a pezzi, ha le intestazioni, si usa con `with`."""

    def __init__(self, body: bytes) -> None:
        super().__init__(body)
        self.headers = {"Content-Length": str(len(body))}


class GatedReply(Reply):
    """Serve il primo pezzo, poi aspetta il via del test: il download resta a metà."""

    def __init__(self, body: bytes, gate: threading.Event, first: threading.Event) -> None:
        super().__init__(body)
        self._gate, self._first, self._served = gate, first, False

    def read(self, size: int | None = -1) -> bytes:
        if self._served:
            self._first.set()
            assert self._gate.wait(5)
        self._served = True
        return super().read(1000)


class FakeOpener:
    """Serve i corpi scelti dal test per URL; registra le richieste. Mai la rete."""

    def __init__(self, bodies: dict[str, bytes]) -> None:
        self.bodies = bodies
        self.requested: list[str] = []
        self.error: Exception | None = None
        self.gate: threading.Event | None = None  # se c'è, il pacchetto si ferma a metà
        self.first_chunk_read = threading.Event()

    def __call__(self, request: Request, timeout: float) -> Reply:
        self.requested.append(request.full_url)
        if self.error is not None:
            raise self.error
        body = self.bodies[request.full_url]
        if self.gate is not None and not request.full_url.endswith(".sha256"):
            return GatedReply(body, self.gate, self.first_chunk_read)
        return Reply(body)


class FakePopen:
    def __init__(self, order: list[str]) -> None:
        self.calls: list[tuple[list[str], dict[str, Any]]] = []
        self.order = order
        self.error: OSError | None = None
        self.watch: Path | None = None  # un file da guardare al momento del lancio
        self.watched_existed: bool | None = None

    def __call__(self, command: list[str], **kwargs: Any) -> object:
        if self.watch is not None:
            self.watched_existed = self.watch.exists()
        if self.error is not None:
            raise self.error
        self.calls.append((command, kwargs))
        self.order.append("popen")
        return object()


def url_of(name: str) -> str:
    return f"https://example.test/dl/{name}"


def make_info(package: str, *, size: int | None = None, url: str | None = None) -> UpdateInfo:
    assets = (
        Asset(package, url or url_of(package), len(PAYLOAD) if size is None else size),
        Asset(f"{package}.sha256", url_of(f"{package}.sha256"), 90),
    )
    return UpdateInfo(True, "9.9.9", "https://example.test/r", assets)


@dataclass
class Rig:
    updater: self_update.Updater
    opener: FakeOpener
    popen: FakePopen
    work: Path
    log: Path
    marker: Path
    order: list[str]


def make_rig(tmp_path: Path, env: Environment, package: str, digest: str = DIGEST) -> Rig:
    order: list[str] = []
    opener = FakeOpener(
        {
            url_of(package): PAYLOAD,
            url_of(f"{package}.sha256"): f"{digest}  {package}\n".encode(),
        }
    )
    popen = FakePopen(order)
    work = tmp_path / "lavoro"
    log = tmp_path / "log" / "aggiornamento.log"
    marker = tmp_path / "log" / "aggiornamento-in-corso.json"

    def work_dir() -> Path:
        work.mkdir()
        return work

    updater = self_update.Updater(
        env,
        opener=opener,
        popen=popen,
        work_dir_factory=work_dir,
        log_file=log,
        marker_file=marker,
        quit_app=lambda: order.append("quit"),
        is_writable=lambda _: True,
        sleep=lambda seconds: order.append(f"attesa {seconds}"),
    )
    popen.watch = marker
    return Rig(updater, opener, popen, work, log, marker, order)


@pytest.fixture
def windows(tmp_path: Path) -> Rig:
    return make_rig(tmp_path, WINDOWS, WIN_PKG)


@pytest.fixture
def mac(tmp_path: Path) -> Rig:
    return make_rig(tmp_path, MAC, MAC_PKG)


def run_to_end(rig: Rig, info: UpdateInfo) -> self_update.UpdateStatus:
    rig.updater.start(info)
    assert rig.updater.wait(5)
    return rig.updater.status()


def test_status_before_any_update_is_idle() -> None:
    assert self_update.Updater(WINDOWS).status() == self_update.UpdateStatus("fermo", 0, 0, "")


def test_windows_update_downloads_verifies_runs_setup_and_quits(windows: Rig) -> None:
    status = run_to_end(windows, make_info(WIN_PKG))

    setup = windows.work / WIN_PKG
    assert setup.read_bytes() == PAYLOAD
    assert [c for c, _ in windows.popen.calls] == [
        [
            str(setup),
            "/VERYSILENT",
            "/SUPPRESSMSGBOXES",
            "/NORESTART",
            "/CLOSEAPPLICATIONS",
            "/FORCECLOSEAPPLICATIONS",  # pd.exe, figlio dell'app, non deve far fallire il Setup
            f"/LOG={windows.log}",  # il Setup scrive qui: se fallisce, si capisce perché
            "/RELAUNCH",
        ]
    ]
    # prima l'installer, poi una pausa perché l'interfaccia veda «riavvio», poi l'app si chiude
    assert windows.order == ["popen", "attesa 1.5", "quit"]
    assert status == self_update.UpdateStatus("riavvio", len(PAYLOAD), len(PAYLOAD), "")
    assert list(windows.work.glob("*.part")) == []


def test_windows_setup_is_detached_from_the_app(windows: Rig) -> None:
    run_to_end(windows, make_info(WIN_PKG))

    kwargs = windows.popen.calls[0][1]
    assert kwargs["creationflags"] == 0x00000008 | 0x00000200  # DETACHED_PROCESS | NEW_GROUP
    assert kwargs["close_fds"] is True


def test_windows_update_creates_the_log_folder_before_setup(windows: Rig) -> None:
    run_to_end(windows, make_info(WIN_PKG))

    assert windows.log.parent.is_dir()  # senza cartella, Inno annulla con un errore


def test_windows_update_writes_the_marker_before_launching_setup(windows: Rig) -> None:
    run_to_end(windows, make_info(WIN_PKG))

    assert windows.popen.watched_existed is True
    marker = json.loads(windows.marker.read_text(encoding="utf-8"))
    assert marker["from_version"] == self_update.VERSION
    assert marker["expected_version"] == "9.9.9"
    assert marker["log_file"] == str(windows.log)
    assert marker["page_url"] == "https://example.test/r"
    assert marker["created"]  # data ISO, per scartare i marcatori vecchi


def test_mac_update_writes_the_marker_too(mac: Rig) -> None:
    run_to_end(mac, make_info(MAC_PKG))

    assert mac.popen.watched_existed is True
    assert json.loads(mac.marker.read_text(encoding="utf-8"))["expected_version"] == "9.9.9"


def test_update_when_the_installer_cannot_start_leaves_no_marker(windows: Rig) -> None:
    windows.popen.error = OSError("file bloccato dall'antivirus")

    run_to_end(windows, make_info(WIN_PKG))

    assert not windows.marker.exists()  # l'aggiornamento non è partito: niente falso «non riuscito»


def test_update_that_stops_before_the_installer_leaves_no_marker(tmp_path: Path) -> None:
    rig = make_rig(tmp_path, WINDOWS, WIN_PKG, digest="0" * 64)

    run_to_end(rig, make_info(WIN_PKG))

    assert not rig.marker.exists()


def test_mac_update_runs_the_helper_script_in_its_own_session_and_quits(mac: Rig) -> None:
    status = run_to_end(mac, make_info(MAC_PKG))

    dmg = mac.work / MAC_PKG
    script = mac.work / "aggiorna.sh"
    command, kwargs = mac.popen.calls[0]
    assert command == [
        "/bin/sh",
        str(script),
        "4242",
        str(dmg),
        str(Path("/Applications/Bardloop.app")),  # con «\» quando la prova gira su Windows
        str(mac.log),
    ]
    assert kwargs["start_new_session"] is True
    assert dmg.read_bytes() == PAYLOAD
    if sys.platform != "win32":  # Windows non ha il permesso di esecuzione sui file
        assert script.stat().st_mode & 0o100
    assert mac.order == ["popen", "attesa 1.5", "quit"]
    assert status.phase == "riavvio"


def test_update_with_a_wrong_checksum_is_refused_and_nothing_runs(tmp_path: Path) -> None:
    rig = make_rig(tmp_path, WINDOWS, WIN_PKG, digest="0" * 64)

    status = run_to_end(rig, make_info(WIN_PKG))

    assert status.phase == "errore"
    assert "impronta" in status.message
    assert rig.popen.calls == []
    assert rig.order == []  # l'app non si chiude
    assert not rig.work.exists()  # né il file né la cartella restano


def test_update_checksum_in_uppercase_is_accepted(windows: Rig) -> None:
    windows.opener.bodies[url_of(WIN_PKG + ".sha256")] = (DIGEST.upper() + "  x\n").encode()

    assert run_to_end(windows, make_info(WIN_PKG)).phase == "riavvio"


@pytest.mark.parametrize("garbage", [b"", b"non un hash", b"abc123  file", b"\xff\xfe"])
def test_update_with_an_unreadable_checksum_file_is_refused(windows: Rig, garbage: bytes) -> None:
    windows.opener.bodies[url_of(WIN_PKG + ".sha256")] = garbage

    status = run_to_end(windows, make_info(WIN_PKG))

    assert status.phase == "errore"
    assert windows.popen.calls == []


def test_update_download_failure_reports_the_error_in_italian(windows: Rig) -> None:
    windows.opener.error = URLError("rete assente")

    status = run_to_end(windows, make_info(WIN_PKG))

    assert status.phase == "errore"
    assert "scaricare" in status.message
    assert windows.popen.calls == [] and windows.order == []


def test_update_when_the_installer_cannot_start_reports_the_error_and_keeps_the_app(
    windows: Rig,
) -> None:
    windows.popen.error = OSError("file bloccato dall'antivirus")

    status = run_to_end(windows, make_info(WIN_PKG))

    assert status.phase == "errore"
    assert "avviare" in status.message
    assert windows.order == []  # l'app resta aperta


@pytest.mark.parametrize("url", ["http://example.test/x.exe", "file:///etc/passwd", "ftp://a/b"])
def test_update_refuses_non_https_urls_except_loopback(windows: Rig, url: str) -> None:
    status = run_to_end(windows, make_info(WIN_PKG, url=url))

    assert status.phase == "errore"
    assert url not in windows.opener.requested  # il pacchetto non si scarica nemmeno


def test_update_accepts_a_loopback_http_url_for_the_local_test_server(windows: Rig) -> None:
    local = "http://127.0.0.1:8765/" + WIN_PKG
    windows.opener.bodies[local] = PAYLOAD

    assert run_to_end(windows, make_info(WIN_PKG, url=local)).phase == "riavvio"


def test_update_status_reports_the_download_progress(windows: Rig) -> None:
    gate = threading.Event()
    windows.opener.gate = gate
    try:
        windows.updater.start(make_info(WIN_PKG))
        assert windows.opener.first_chunk_read.wait(5)

        status = windows.updater.status()

        assert status.phase == "scarica"
        assert 0 < status.downloaded < len(PAYLOAD)
        assert status.total == len(PAYLOAD)
    finally:
        gate.set()
    assert windows.updater.wait(5)


def test_update_total_comes_from_content_length_when_the_asset_has_no_size(windows: Rig) -> None:
    assert run_to_end(windows, make_info(WIN_PKG, size=0)).total == len(PAYLOAD)


def test_update_cannot_start_twice_at_once(windows: Rig) -> None:
    gate = threading.Event()
    windows.opener.gate = gate
    try:
        windows.updater.start(make_info(WIN_PKG))
        assert windows.opener.first_chunk_read.wait(5)

        with pytest.raises(self_update.UpdateRefused, match="già in corso"):
            windows.updater.start(make_info(WIN_PKG))
    finally:
        gate.set()
    assert windows.updater.wait(5)


def test_update_can_be_retried_after_an_error(windows: Rig) -> None:
    windows.opener.error = URLError("rete assente")
    assert run_to_end(windows, make_info(WIN_PKG)).phase == "errore"

    windows.opener.error = None
    status = run_to_end(windows, make_info(WIN_PKG))

    assert status.phase == "riavvio"
    assert status.message == ""


def test_update_not_available_is_refused(windows: Rig) -> None:
    with pytest.raises(self_update.UpdateRefused, match="nessun aggiornamento"):
        windows.updater.start(updates.NO_UPDATE)


def test_update_not_installable_is_refused_with_the_reason(tmp_path: Path) -> None:
    dev = Environment("Windows", "AMD64", False, WIN_EXE, 1)
    rig = make_rig(tmp_path, dev, WIN_PKG)

    with pytest.raises(self_update.UpdateRefused, match="solo dall'app installata"):
        rig.updater.start(make_info(WIN_PKG))
    assert rig.opener.requested == []


def test_updater_installability_uses_its_environment_and_writability(tmp_path: Path) -> None:
    rig = make_rig(tmp_path, MAC, MAC_PKG)

    assert rig.updater.installability(FULL) == ""
    assert "pacchetto" in rig.updater.installability(())


def test_update_shows_the_restart_phase_before_the_app_quits(tmp_path: Path) -> None:
    """L'interfaccia legge lo stato ogni 500 ms: `riavvio` resta visibile prima della chiusura."""
    rig = make_rig(tmp_path, WINDOWS, WIN_PKG)
    phases: list[str] = []
    rig.updater._sleep = lambda seconds: phases.append(f"{rig.updater.status().phase} {seconds}")

    run_to_end(rig, make_info(WIN_PKG))

    assert phases == ["riavvio 1.5"]  # durante l'attesa lo stato è già `riavvio`, per almeno 1,5 s


def test_update_error_does_not_wait_nor_quit(tmp_path: Path) -> None:
    rig = make_rig(tmp_path, WINDOWS, WIN_PKG, digest="0" * 64)

    run_to_end(rig, make_info(WIN_PKG))

    assert rig.order == []

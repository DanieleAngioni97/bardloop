"""Avvio pulito: un Pd rimasto acceso da un'esecuzione precedente si chiude, la porta si sceglie
da sola. Pd è finto (uno script che dorme), quindi niente audio."""

from __future__ import annotations

import asyncio
import subprocess
import sys
from collections.abc import Iterator
from pathlib import Path

import pytest

from lettore.config import CACHE_DIR
from lettore.engine import process as process_module
from lettore.engine.process import EngineConfig, EngineProcess, list_devices

SHELL_SCRIPTS = pytest.mark.skipif(
    sys.platform == "win32", reason="il Pd finto è uno script di shell (#!/bin/sh)"
)

# risponde subito a -listdev, altrimenti resta acceso come il motore
FAKE_PD = '#!/bin/sh\ncase "$*" in *-listdev*) exit 0 ;; esac\nsleep 30\n'


@pytest.fixture(autouse=True)
def no_output_to_pick(monkeypatch: pytest.MonkeyPatch) -> None:
    """Il Pd finto non elenca uscite: qui non se ne sceglie nessuna (la scelta è in
    `test_output_choice.py`), come dove il sistema non ne nomina una."""
    monkeypatch.setattr(process_module, "default_output_name", lambda: None)


@pytest.fixture
def fake_pd(tmp_path: Path) -> Path:
    fake = tmp_path / "pd"
    fake.write_text(FAKE_PD)
    fake.chmod(0o755)
    return fake


@pytest.fixture
def patch(tmp_path: Path) -> Path:
    path = tmp_path / "motore.pd"
    path.write_text("#N canvas 0 0 100 100 10;\n")
    return path


@pytest.fixture
def spawned() -> Iterator[list[subprocess.Popen[bytes]]]:
    procs: list[subprocess.Popen[bytes]] = []
    yield procs
    for proc in procs:
        proc.kill()
        proc.wait()


def start_and_stop(config: EngineConfig) -> EngineProcess:
    process = EngineProcess(config)

    async def scenario() -> None:
        await process.start()
        await process.stop()

    asyncio.run(scenario())
    return process


def exited(proc: subprocess.Popen[bytes], timeout: float = 5.0) -> bool:
    try:
        proc.wait(timeout)
    except subprocess.TimeoutExpired:
        return False
    return True


@SHELL_SCRIPTS
def test_orphan_engine_from_previous_run_is_stopped(
    tmp_path: Path, fake_pd: Path, patch: Path, spawned: list[subprocess.Popen[bytes]]
) -> None:
    orphan = subprocess.Popen([str(fake_pd), "-nogui", str(patch)])
    spawned.append(orphan)
    pid_file = tmp_path / "motore.pid"
    pid_file.write_text(str(orphan.pid))

    start_and_stop(EngineConfig(pd_path=fake_pd, patch=patch, pid_file=pid_file))

    assert exited(orphan)


@SHELL_SCRIPTS
def test_unrelated_process_in_pid_file_is_left_alone(
    tmp_path: Path, fake_pd: Path, patch: Path, spawned: list[subprocess.Popen[bytes]]
) -> None:
    other = subprocess.Popen(["sleep", "300"])  # più lungo di qualunque prova lenta in CI
    spawned.append(other)
    pid_file = tmp_path / "motore.pid"
    pid_file.write_text(str(other.pid))

    start_and_stop(EngineConfig(pd_path=fake_pd, patch=patch, pid_file=pid_file))

    assert other.poll() is None


@SHELL_SCRIPTS
def test_pid_file_tracks_the_running_engine(tmp_path: Path, fake_pd: Path, patch: Path) -> None:
    pid_file = tmp_path / "motore.pid"
    pid_file.write_text("999999999")  # processo che non esiste più
    process = EngineProcess(EngineConfig(pd_path=fake_pd, patch=patch, pid_file=pid_file))
    seen: list[str] = []

    async def scenario() -> None:
        await process.start()
        seen.append(pid_file.read_text())
        seen.append(str(process.pid))
        await process.stop()

    asyncio.run(scenario())

    assert seen[0] == seen[1]
    assert not pid_file.exists()


@SHELL_SCRIPTS
def test_port_zero_picks_a_free_port(fake_pd: Path, patch: Path) -> None:
    process = EngineProcess(EngineConfig(pd_path=fake_pd, patch=patch, port=0))
    ports: list[int] = []

    async def scenario() -> None:
        await process.start()
        ports.append(process.port)
        await process.stop()

    asyncio.run(scenario())

    assert ports[0] > 0


def test_engine_port_is_automatic_unless_set(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("LETTORE_MOTORE_PORTA", raising=False)

    assert EngineConfig.from_env().port == 0


def test_pid_file_lives_in_the_user_cache(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.undo()  # il file vero, solo da leggere: qui nessun Pd parte
    pid_file = EngineConfig.from_env({}).pid_file

    assert pid_file is not None and pid_file.parent == CACHE_DIR


@SHELL_SCRIPTS
def test_pd_inside_the_app_comes_first(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    bundled = tmp_path / "pd" / "bin" / "pd"
    bundled.parent.mkdir(parents=True)
    bundled.write_text(FAKE_PD)
    monkeypatch.setattr(process_module, "resources_dir", lambda: tmp_path)
    monkeypatch.delenv("PD_BIN", raising=False)

    assert process_module.find_pd() == bundled


@SHELL_SCRIPTS
def test_list_devices_of_a_stuck_pd_gives_up(tmp_path: Path) -> None:
    stuck = tmp_path / "pd-bloccato"
    stuck.write_text("#!/bin/sh\nsleep 30\n")
    stuck.chmod(0o755)

    assert list_devices(stuck, timeout=0.2) == ""


def test_tests_never_use_the_real_engine_pid_file() -> None:
    """Con il file vero, `stop_orphan` chiuderebbe il Pd del lettore acceso (server di sviluppo
    o app installata) appena un test avvia il motore: nei test il file è sempre provvisorio."""
    from lettore import desktop

    real = CACHE_DIR / "motore.pid"
    assert real != EngineConfig.from_env().pid_file
    assert real != desktop.DEFAULT_PID_FILE

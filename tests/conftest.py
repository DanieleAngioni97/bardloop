"""Regole comuni a tutti i test."""

from __future__ import annotations

from pathlib import Path

import pytest

from lettore import desktop, self_update, single_instance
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


@pytest.fixture(autouse=True)
def instance_lock_file(
    tmp_path_factory: pytest.TempPathFactory, monkeypatch: pytest.MonkeyPatch
) -> Path:
    """Il lock dell'istanza unica in una cartella del test: con quello vero, un test di `run_app`
    fallirebbe (o si fingerebbe una seconda istanza) con l'app aperta sul computer."""
    lock_file = tmp_path_factory.mktemp("istanza") / "istanza.lock"
    monkeypatch.setattr(single_instance, "LOCK_FILE", lock_file)
    return lock_file


@pytest.fixture(autouse=True)
def update_marker_file(
    tmp_path_factory: pytest.TempPathFactory, monkeypatch: pytest.MonkeyPatch
) -> Path:
    """Il marcatore dell'aggiornamento in corso in una cartella del test: con quello vero, un
    test leggerebbe (e cancellerebbe) quello di un aggiornamento vero dell'app sul computer."""
    marker = tmp_path_factory.mktemp("aggiornamento") / "aggiornamento-in-corso.json"
    monkeypatch.setattr(self_update, "MARKER_FILE", marker)
    return marker


# I file più lenti (Pd vero, analisi dei brani, API che analizzano): `make test-rapido` li salta
# durante lo sviluppo; la suite completa (`make test`) resta obbligatoria prima di ogni merge.
SLOW_FILES = {
    "tests/analysis/test_analysis.py",
    "tests/analysis/test_cli.py",
    "tests/analysis/test_tempo_map.py",
    "tests/api/test_api.py",
    "tests/api/test_api_real_engine.py",
    "tests/engine/test_blackhole_rate.py",
    "tests/engine/test_director_with_engine.py",
    "tests/engine/test_pd_windows_real.py",
}


def pytest_configure(config: pytest.Config) -> None:
    config.addinivalue_line("markers", "slow: test lento, escluso da make test-rapido")
    config.addinivalue_line(
        "markers",
        "serie: misura tempi reali o cambia il dispositivo audio: "
        "da solo, dopo la parte in parallelo",
    )
    for system, description in (
        ("mac", "macOS"),
        ("windows", "Windows"),
        ("linux", "Linux"),
    ):
        config.addinivalue_line("markers", f"{system}: test che ha senso solo su {description}")


def pytest_collection_modifyitems(items: list[pytest.Item]) -> None:
    for item in items:
        if item.nodeid.split("::")[0] in SLOW_FILES:
            item.add_marker(pytest.mark.slow)

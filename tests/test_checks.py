"""Il controllo all'avvio dice cosa manca, in italiano, e come rimediare."""

from __future__ import annotations

import os
import socket
from pathlib import Path

import pytest

from lettore import __main__ as cli
from lettore.checks import Check, run_checks
from lettore.config import Paths
from lettore.engine.process import EngineConfig, free_port


@pytest.fixture
def setup(tmp_path: Path) -> tuple[Paths, EngineConfig, Path]:
    library, data, frontend = tmp_path / "musica", tmp_path / "dati", tmp_path / "dist"
    library.mkdir()
    frontend.mkdir()
    (frontend / "index.html").write_text("<html></html>")
    pd = tmp_path / "pd"
    pd.write_text("#!/bin/sh\n")
    pd.chmod(0o755)
    paths = Paths(library, data / "schede", data / "playlist", data / "registro" / "r.jsonl", data)
    return paths, EngineConfig(pd_path=pd), frontend


def by_name(checks: list[Check]) -> dict[str, Check]:
    return {check.name: check for check in checks}


def test_everything_in_place_passes(setup: tuple[Paths, EngineConfig, Path]) -> None:
    paths, engine, frontend = setup

    checks = run_checks(paths, engine, frontend, free_port())

    assert all(check.ok for check in checks), [c for c in checks if not c.ok]


def test_missing_pd_says_how_to_install_it(
    setup: tuple[Paths, EngineConfig, Path], tmp_path: Path
) -> None:
    paths, _, frontend = setup

    check = by_name(run_checks(paths, EngineConfig(pd_path=tmp_path / "no"), frontend, 0))["Pd"]

    assert not check.ok and "brew install --cask pd" in check.fix


def test_missing_interface_build_says_how_to_build_it(
    setup: tuple[Paths, EngineConfig, Path], tmp_path: Path
) -> None:
    paths, engine, _ = setup

    check = by_name(run_checks(paths, engine, tmp_path / "manca", 0))["Interfaccia"]

    assert not check.ok and "npm run build" in check.fix


def test_missing_library_folder_is_reported(
    setup: tuple[Paths, EngineConfig, Path], tmp_path: Path
) -> None:
    paths, engine, frontend = setup
    moved = Paths(tmp_path / "manca", paths.sheets, paths.playlists, paths.change_log, paths.cache)

    check = by_name(run_checks(moved, engine, frontend, 0))["Libreria"]

    assert not check.ok and str(tmp_path / "manca") in check.detail


def test_busy_web_port_names_who_holds_it(setup: tuple[Paths, EngineConfig, Path]) -> None:
    paths, engine, frontend = setup
    with socket.socket() as busy:
        busy.bind(("127.0.0.1", 0))
        busy.listen()
        port = busy.getsockname()[1]

        check = by_name(run_checks(paths, engine, frontend, port))["Porta"]

    assert not check.ok
    assert str(port) in check.detail and f"PID {os.getpid()}" in check.detail


FAILING = [
    Check("Pd", True, "/bin/pd"),
    Check("Libreria", False, "la cartella della musica non esiste", "scegli la cartella"),
]


def test_cli_controlla_prints_each_check_and_fails_if_any_fails(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setattr(cli, "run_checks", lambda *args: FAILING)

    assert cli.main(["controlla"]) == 1
    out = capsys.readouterr().out
    assert "ok" in out and "Pd" in out
    assert "la cartella della musica non esiste" in out and "scegli la cartella" in out


def test_server_does_not_start_when_the_port_is_busy(monkeypatch: pytest.MonkeyPatch) -> None:
    busy = [Check("Porta", False, "la porta 8766 è occupata da Python (PID 1)", "chiudilo")]
    monkeypatch.setattr(cli, "run_checks", lambda *args: busy)
    monkeypatch.setattr(cli.uvicorn, "run", lambda *a, **k: pytest.fail("non doveva partire"))

    assert cli.main([]) == 2


def test_server_starts_with_a_warning_when_only_the_library_is_missing(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    started: list[bool] = []
    monkeypatch.setattr(cli, "run_checks", lambda *args: FAILING)
    monkeypatch.setattr(cli, "create_app", lambda: None)
    monkeypatch.setattr(cli.uvicorn, "run", lambda *a, **k: started.append(True))

    assert cli.main([]) == 0
    assert started

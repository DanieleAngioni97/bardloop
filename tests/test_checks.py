"""Il controllo all'avvio dice cosa manca, in italiano, e come rimediare."""

from __future__ import annotations

import os
import socket
import subprocess
import sys
from pathlib import Path

import pytest

from lettore import __main__ as cli
from lettore import checks
from lettore.checks import Check, port_owner, run_checks
from lettore.config import Paths
from lettore.engine.process import EngineConfig, free_port
from lettore.library.decode import ConversionError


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
    setup: tuple[Paths, EngineConfig, Path], tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    paths, _, frontend = setup
    monkeypatch.setattr(sys, "platform", "darwin")  # il consiglio dipende dal sistema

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


def windows_run(netstat: str, tasklist: str, calls: list[list[str]]):  # noqa: ANN201
    """Un `subprocess.run` che risponde come netstat e tasklist di Windows."""

    def run(line: list[str], **kwargs: object) -> subprocess.CompletedProcess[str]:
        calls.append(line)
        out = {"netstat": netstat, "tasklist": tasklist}.get(line[0], "")
        return subprocess.CompletedProcess(line, 0, stdout=out, stderr="")

    return run


# Windows in italiano: lo stato è tradotto («IN ASCOLTO»), per questo si legge l'indirizzo esterno
NETSTAT = """
Connessioni attive

  Proto  Indirizzo locale         Indirizzo esterno       Stato           PID
  TCP    0.0.0.0:135            0.0.0.0:0              IN ASCOLTO      1000
  TCP    127.0.0.1:18766        0.0.0.0:0              IN ASCOLTO      5555
  TCP    127.0.0.1:50000        127.0.0.1:8766         STABILITA       9999
  TCP    127.0.0.1:8766         0.0.0.0:0              IN ASCOLTO      4321
  TCP    [::]:8766              [::]:0                 IN ASCOLTO      4321
"""
TASKLIST = '"python.exe","4321","Console","1","52.100 K"\r\n'


def test_port_owner_on_windows_reads_netstat_and_tasklist(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    calls: list[list[str]] = []
    monkeypatch.setattr(sys, "platform", "win32")
    monkeypatch.setattr(subprocess, "run", windows_run(NETSTAT, TASKLIST, calls))

    assert port_owner(8766) == "python.exe (PID 4321)"
    assert [line[0] for line in calls] == ["netstat", "tasklist"]
    assert "lsof" not in {line[0] for line in calls}


# Windows in inglese, come lo stampa `netstat -ano` senza filtri: l'ascolto su IPv6 ha la stessa
# sigla «TCP» di IPv4 (con `-p TCP` si vedrebbe solo IPv4), e ci sono anche le righe UDP
NETSTAT_IPV6_ONLY = """
Active Connections

  Proto  Local Address          Foreign Address        State           PID
  TCP    0.0.0.0:135            0.0.0.0:0              LISTENING       1000
  TCP    [::]:445               [::]:0                 LISTENING       4
  TCP    [::1]:8766             [::]:0                 LISTENING       4321
  TCP    [::1]:49670            [::1]:49671            ESTABLISHED     7777
  UDP    0.0.0.0:5353           *:*                                    2212
  UDP    [::]:8766              *:*                                    8888
"""


def test_port_owner_on_windows_finds_a_listener_that_is_only_on_ipv6(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(sys, "platform", "win32")
    monkeypatch.setattr(subprocess, "run", windows_run(NETSTAT_IPV6_ONLY, TASKLIST, []))

    assert port_owner(8766) == "python.exe (PID 4321)"  # non il PID 8888, che è UDP


def test_port_owner_on_windows_asks_netstat_for_all_protocols_and_decodes_the_oem_code_page(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """`-p TCP` mostra solo IPv4. netstat e tasklist scrivono nella code page OEM della console
    (cp850 in Italia), non in quella ANSI né in UTF-8: i nomi con accenti si rovinerebbero."""
    seen: list[tuple[list[str], dict[str, object]]] = []

    def run(line: list[str], **kwargs: object) -> subprocess.CompletedProcess[str]:
        seen.append((line, kwargs))
        out = {"netstat": NETSTAT, "tasklist": TASKLIST}.get(line[0], "")
        return subprocess.CompletedProcess(line, 0, stdout=out, stderr="")

    monkeypatch.setattr(sys, "platform", "win32")
    monkeypatch.setattr(subprocess, "run", run)

    port_owner(8766)

    assert seen[0][0] == ["netstat", "-ano"]
    assert all(kwargs["encoding"] == "oem" and kwargs["errors"] == "replace" for _, kwargs in seen)
    assert all(not kwargs.get("text") for _, kwargs in seen)


def test_port_owner_on_windows_ignores_a_longer_port_and_connections(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(sys, "platform", "win32")
    monkeypatch.setattr(subprocess, "run", windows_run(NETSTAT, TASKLIST, []))

    assert port_owner(766) is None  # 18766 e 8766 non sono 766
    assert port_owner(50000) is None  # una connessione, non un ascolto


def test_port_owner_on_windows_without_the_name_still_gives_the_pid(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(sys, "platform", "win32")
    no_task = "INFO: nessuna attività in esecuzione corrisponde ai criteri.\r\n"
    monkeypatch.setattr(subprocess, "run", windows_run(NETSTAT, no_task, []))

    assert port_owner(8766) == "? (PID 4321)"


def test_port_owner_on_windows_when_netstat_is_missing_is_none(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(sys, "platform", "win32")

    def missing(line: list[str], **kwargs: object) -> subprocess.CompletedProcess[str]:
        raise FileNotFoundError(line[0])

    monkeypatch.setattr(subprocess, "run", missing)

    assert port_owner(8766) is None


def test_missing_pd_on_windows_does_not_say_brew(
    setup: tuple[Paths, EngineConfig, Path], tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    paths, _, frontend = setup
    monkeypatch.setattr(sys, "platform", "win32")
    # `shutil.which` con la piattaforma finta cercherebbe le API di Windows
    monkeypatch.setattr(checks, "default_decoder", lambda: object())

    check = by_name(run_checks(paths, EngineConfig(pd_path=tmp_path / "no"), frontend, 0))["Pd"]

    assert not check.ok
    assert "brew" not in check.fix and "brew" not in check.detail and "PD_BIN" in check.fix


@pytest.mark.parametrize("platform", ["win32", "linux", "darwin"])
def test_missing_decoder_advice_names_no_system_tool(
    setup: tuple[Paths, EngineConfig, Path],
    monkeypatch: pytest.MonkeyPatch,
    platform: str,
) -> None:
    paths, engine, frontend = setup
    monkeypatch.setattr(sys, "platform", platform)

    def unavailable() -> None:
        raise ConversionError("nessun decodificatore audio disponibile su questo sistema")

    monkeypatch.setattr(checks, "default_decoder", unavailable)

    check = by_name(run_checks(paths, engine, frontend, 0))["Conversione audio"]

    assert not check.ok
    assert "reinstalla" in check.fix and "afconvert" not in check.fix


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

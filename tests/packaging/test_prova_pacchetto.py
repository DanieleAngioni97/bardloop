# ruff: noqa: E501  (tabelle di /proc e righe di comando vere, lunghe di natura)
from __future__ import annotations

import json
import os
import stat
import sys
import textwrap
from pathlib import Path

import pytest

from scripts import prova_pacchetto
from scripts.prova_pacchetto import (
    Process,
    descendants,
    is_bundled_pd,
    package_environment,
    parse_cim_json,
    parse_lsof_ports,
    parse_netstat,
    parse_proc_net_tcp,
    parse_ps,
    resolve_executable,
    run_check,
    snapshot_problems,
)

PS_OUTPUT = """\
    1     0 /sbin/launchd
 4711     1 /Applications/Bardloop.app/Contents/MacOS/Bardloop
 4712  4711 /Applications/Bardloop.app/Contents/Frameworks/pd/bin/pd -nogui -noadc -noaudio
 4800     1 /usr/bin/python3 altro.py --con "argomenti"
"""


def test_parse_ps_reads_pid_parent_and_the_whole_command() -> None:
    processes = parse_ps(PS_OUTPUT)

    assert processes[1] == Process(4711, 1, "/Applications/Bardloop.app/Contents/MacOS/Bardloop")
    assert processes[3].command == '/usr/bin/python3 altro.py --con "argomenti"'


def test_descendants_include_the_root_and_every_child_level() -> None:
    processes = [Process(1, 0, "a"), Process(2, 1, "b"), Process(3, 2, "c"), Process(4, 0, "d")]

    assert descendants(processes, 1) == {1, 2, 3}
    assert descendants(processes, 4) == {4}


def test_parse_cim_json_accepts_a_list_and_a_single_object() -> None:
    one = {
        "ProcessId": 5,
        "ParentProcessId": 1,
        "CommandLine": "C:\\a.exe -x",
        "ExecutablePath": None,
    }
    other = {
        "ProcessId": 6,
        "ParentProcessId": 5,
        "CommandLine": None,
        "ExecutablePath": "C:\\b.exe",
    }

    assert parse_cim_json(json.dumps([one, other])) == [
        Process(5, 1, "C:\\a.exe -x"),
        Process(6, 5, "C:\\b.exe"),
    ]
    assert parse_cim_json(json.dumps(one)) == [Process(5, 1, "C:\\a.exe -x")]
    assert parse_cim_json("") == []


def test_parse_lsof_ports_keeps_only_listening_sockets_on_loopback() -> None:
    output = "p4711\nf12\nn127.0.0.1:50123\nn[::1]:50123\nn*:8766\nn127.0.0.1:50124\n"

    assert parse_lsof_ports(output) == [50123, 50124]


def test_parse_proc_net_tcp_maps_inodes_of_listening_sockets_to_ports() -> None:
    table = textwrap.dedent(
        """\
          sl  local_address rem_address   st tx_queue rx_queue tr tm->when retrnsmt   uid  timeout inode
           0: 0100007F:C3B7 00000000:0000 0A 00000000:00000000 00:00000000 00000000  1000        0 12345 1 0 100 0
           1: 0100007F:C3B8 0100007F:9999 01 00000000:00000000 00:00000000 00000000  1000        0 23456 1 0 100 0
        """
    )

    assert parse_proc_net_tcp(table) == {12345: 0xC3B7}


def test_parse_netstat_keeps_listening_ports_of_the_given_processes() -> None:
    output = textwrap.dedent(
        """\
          Proto  Local Address          Foreign Address        State           PID
          TCP    127.0.0.1:50123        0.0.0.0:0              LISTENING       4711
          TCP    127.0.0.1:50124        127.0.0.1:50999        ESTABLISHED     4711
          TCP    0.0.0.0:135            0.0.0.0:0              LISTENING       999
        """
    )

    assert parse_netstat(output, {4711, 4712}) == [50123]


@pytest.mark.parametrize(
    "command",
    [
        "/Applications/Bardloop.app/Contents/Frameworks/pd/bin/pd -nogui -noaudio",
        "C:\\Users\\Mario Rossi\\AppData\\Local\\Programs\\Bardloop\\_internal\\pd\\bin\\pd.exe -nogui",
        "C:\\Users\\Mario Rossi\\AppData\\Local\\Programs\\Bardloop\\_internal\\pd\\bin\\pd.com -nogui",
        "/tmp/.mount_x/usr/lib/bardloop/_internal/pd/bin/pd",
    ],
)
def test_is_bundled_pd_recognises_the_pd_shipped_inside_the_package(command: str) -> None:
    assert is_bundled_pd(command)


@pytest.mark.parametrize(
    "command",
    [
        "/Applications/Pd-0.56-5.app/Contents/Resources/bin/pd -nogui",
        "/usr/bin/pd -nogui",
        "/Applications/Bardloop.app/Contents/MacOS/Bardloop",
    ],
)
def test_is_bundled_pd_rejects_a_pd_from_the_system(command: str) -> None:
    assert not is_bundled_pd(command)


def test_resolve_executable_looks_inside_a_mac_app(tmp_path: Path) -> None:
    exe = tmp_path / "Bardloop.app" / "Contents" / "MacOS" / "Bardloop"
    exe.parent.mkdir(parents=True)
    exe.write_text("")

    assert resolve_executable(tmp_path / "Bardloop.app") == exe


def test_resolve_executable_takes_a_plain_file_as_it_is(tmp_path: Path) -> None:
    exe = tmp_path / "Bardloop"
    exe.write_text("")

    assert resolve_executable(exe) == exe


def test_resolve_executable_rejects_a_missing_path(tmp_path: Path) -> None:
    with pytest.raises(FileNotFoundError):
        resolve_executable(tmp_path / "manca")


GOOD_SNAPSHOT = {"motore": {"stato": "attivo", "messaggio": None}, "libreria_pronta": True}


def test_snapshot_problems_is_empty_for_an_active_engine() -> None:
    assert snapshot_problems(GOOD_SNAPSHOT) == []


def test_snapshot_problems_explains_an_engine_in_error() -> None:
    snapshot = {"motore": {"stato": "errore", "messaggio": "Pd non trovato"}}

    assert snapshot_problems(snapshot) == ["motore in stato «errore»: Pd non trovato"]


def test_snapshot_problems_reports_a_stopped_engine() -> None:
    assert snapshot_problems({"motore": {"stato": "spento", "messaggio": None}})


# --- la prova intera, su un finto pacchetto ----------------------------------------------

FAKE_APP = '''\
#!{python}
"""Finto pacchetto: un server con le stesse risposte e un «Pd» figlio nel posto giusto."""
import json, os, subprocess, sys, time
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

mode = os.environ.get("FINTO_MODO", "ok")
if mode == "esce":
    sys.exit(3)
pd = Path(__file__).parent / "pd" / "bin" / "pd"
if mode != "senza-pd":
    subprocess.Popen([str(pd), "-c", "import time; time.sleep(120)"])
state = "errore" if mode == "motore-errore" else "attivo"


class Handler(BaseHTTPRequestHandler):
    def do_GET(self):
        routes = {{
            "/api/lettore": ("application/json", json.dumps(
                {{"motore": {{"stato": state, "messaggio": "Pd non trovato"}}, "libreria_pronta": True,
                  "senza_audio": os.environ.get("LETTORE_MOTORE_SENZA_AUDIO"),
                  "pd_bin": os.environ.get("PD_BIN")}})),
            "/api/versione": ("application/json", json.dumps({{"versione": "9.9.9"}})),
            "/": ("text/html", "<!doctype html><div id=root></div>"),
        }}
        kind, body = routes.get(self.path, ("text/plain", "no"))
        self.send_response(200 if self.path in routes else 404)
        self.send_header("Content-Type", kind)
        self.end_headers()
        self.wfile.write(body.encode())

    def log_message(self, *args):
        pass


class Server(HTTPServer):
    def server_bind(self):
        # come HTTPServer, ma senza socket.getfqdn(): sul Mac di GitHub la ricerca DNS
        # inversa di 127.0.0.1 blocca l'avvio per più di 20 s
        import socketserver
        socketserver.TCPServer.server_bind(self)
        self.server_name, self.server_port = "127.0.0.1", self.server_address[1]


server = Server(("127.0.0.1", 0), Handler)
if port_file := os.environ.get("BARDLOOP_PORT_FILE"):
    Path(port_file).write_text(str(server.server_port))
server.serve_forever()
'''


@pytest.fixture
def fake_package(tmp_path: Path) -> Path:
    package = tmp_path / "pacchetto"
    (package / "pd" / "bin").mkdir(parents=True)
    (package / "pd" / "bin" / "pd").symlink_to(sys.executable)
    exe = package / "Bardloop"
    exe.write_text(FAKE_APP.format(python=sys.executable))
    exe.chmod(exe.stat().st_mode | stat.S_IXUSR)
    return exe


def leftovers(package: Path) -> list[Process]:
    from scripts.prova_pacchetto import list_processes

    return [p for p in list_processes() if str(package.parent) in p.command]


pytestmark_unix = pytest.mark.skipif(
    sys.platform == "win32", reason="il finto pacchetto è un script"
)


def outcome(results, name: str):
    return next(r for r in results if r.name == name)


@pytestmark_unix
def test_run_check_passes_on_a_package_with_an_active_engine_and_its_own_pd(
    fake_package: Path,
) -> None:
    results = run_check(fake_package, expected_version="9.9.9", timeout_s=20)

    assert all(r.ok for r in results), results
    assert {r.name for r in results} >= {"server", "motore", "Pd del pacchetto", "versione"}
    assert leftovers(fake_package) == []


@pytestmark_unix
def test_run_check_starts_the_package_without_audio_and_without_a_pd_override(
    fake_package: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("PD_BIN", "/usr/bin/un-altro-pd")
    seen: dict[str, object] = {}
    from scripts import prova_pacchetto

    original = prova_pacchetto.fetch_json

    def spy(url: str):
        data = original(url)
        if isinstance(data, dict) and "senza_audio" in data:
            seen.update(data)
        return data

    monkeypatch.setattr(prova_pacchetto, "fetch_json", spy)

    run_check(fake_package, expected_version=None, timeout_s=20)

    assert seen["senza_audio"] == "1"
    assert seen["pd_bin"] is None


@pytestmark_unix
def test_run_check_fails_when_the_package_exits_at_once(fake_package: Path) -> None:
    results = run_check(
        fake_package,
        expected_version=None,
        timeout_s=20,
        environ={**os.environ, "FINTO_MODO": "esce"},
    )

    server = outcome(results, "server")
    assert not server.ok
    assert "codice 3" in server.detail


@pytestmark_unix
def test_run_check_fails_when_the_engine_is_in_error(fake_package: Path) -> None:
    results = run_check(
        fake_package,
        expected_version=None,
        timeout_s=20,
        environ={**os.environ, "FINTO_MODO": "motore-errore"},
    )

    assert not outcome(results, "motore").ok
    assert "Pd non trovato" in outcome(results, "motore").detail
    assert leftovers(fake_package) == []


@pytestmark_unix
def test_run_check_fails_when_the_package_runs_no_pd_of_its_own(fake_package: Path) -> None:
    results = run_check(
        fake_package,
        expected_version=None,
        timeout_s=20,
        environ={**os.environ, "FINTO_MODO": "senza-pd"},
    )

    assert not outcome(results, "Pd del pacchetto").ok


@pytestmark_unix
def test_run_check_fails_on_a_wrong_version(fake_package: Path) -> None:
    results = run_check(fake_package, expected_version="0.1.0", timeout_s=20)

    assert not outcome(results, "versione").ok
    assert "9.9.9" in outcome(results, "versione").detail


def test_package_environment_runs_without_audio_in_a_scratch_folder(tmp_path: Path) -> None:
    env = package_environment({"PD_BIN": "/altro/pd", "HOME": "/casa"}, tmp_path, "darwin")

    assert "PD_BIN" not in env
    assert env["HOME"] == "/casa"
    assert env["LETTORE_MOTORE_SENZA_AUDIO"] == "1"
    assert env["LETTORE_LIBRERIA"] == str(tmp_path / "musica")
    assert env["LETTORE_DATI"] == str(tmp_path / "dati")
    assert "XDG_STATE_HOME" not in env


def test_package_environment_on_linux_opens_no_browser_and_keeps_the_user_instance_apart(
    tmp_path: Path,
) -> None:
    env = package_environment({}, tmp_path, "linux")

    # `true URL` è un «browser» che non fa niente: webbrowser.open riesce e non apre nulla
    assert env["BROWSER"] == "true"
    # il file dell'istanza unica: un Bardloop già aperto dall'utente non deve rubare la prova
    assert env["XDG_STATE_HOME"] == str(tmp_path / "stato")


@pytest.mark.skipif(sys.platform != "darwin", reason="Cmd+Q esiste solo su Mac")
def test_run_check_falls_back_to_terminating_when_the_app_cannot_be_asked_to_quit(
    fake_package: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from scripts import prova_pacchetto

    inside = tmp_path / "Bardloop.app" / "Contents" / "MacOS"
    inside.mkdir(parents=True)
    moved = inside / "Bardloop"
    fake_package.rename(moved)
    (inside / "pd").symlink_to(tmp_path / "pacchetto" / "pd")
    asked: list[Path] = []
    monkeypatch.setattr(prova_pacchetto, "ask_app_to_quit", lambda app: asked.append(app) or False)
    monkeypatch.setattr(prova_pacchetto, "CLOSE_WAIT_S", 3.0)

    results = run_check(moved, expected_version=None, timeout_s=20)

    assert asked == [tmp_path / "Bardloop.app"]
    assert outcome(results, "chiusura").ok
    assert leftovers(moved) == []


def test_resolve_executable_returns_an_absolute_path(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # osascript chiude l'app solo con il percorso assoluto
    exe = tmp_path / "dist" / "Bardloop.app" / "Contents" / "MacOS" / "Bardloop"
    exe.parent.mkdir(parents=True)
    exe.write_text("")
    monkeypatch.chdir(tmp_path)

    resolved = resolve_executable(Path("dist/Bardloop.app"))

    assert resolved.is_absolute()
    assert resolved == exe.resolve()


@pytestmark_unix
def test_run_check_finds_the_server_from_the_port_file_when_lsof_sees_nothing(
    fake_package: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Sul Mac di GitHub lsof non vedeva le porte del pacchetto: la porta arriva dal file."""
    monkeypatch.setattr(prova_pacchetto, "listening_ports", lambda pids: [])

    results = run_check(fake_package, expected_version="9.9.9", timeout_s=20)

    assert outcome(results, "server").ok, results

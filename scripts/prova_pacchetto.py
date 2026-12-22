"""Prova di avvio di un pacchetto, uguale su Mac, Windows e Linux (la usa anche la CI).

Uso: `uv run python scripts/prova_pacchetto.py PACCHETTO [--versione 0.1.0] [--attesa 90]`
dove PACCHETTO è `Bardloop.app`, `Bardloop.exe` (installato o in `dist/Bardloop`) o l'eseguibile
di Linux (anche un `.AppImage`).

Avvia il pacchetto come lo avvia l'utente ma senza audio (`LETTORE_MOTORE_SENZA_AUDIO=1`), con
libreria e dati in una cartella temporanea (non tocca quelli dell'utente), e controlla:
il server risponde su `/api/lettore`, il motore è attivo, il Pd in esecuzione è quello dentro il
pacchetto, l'interfaccia viene servita, la versione è quella attesa. Poi lo chiude e si
assicura che non resti nessun processo.

Il pacchetto sceglie da solo la porta: si trova guardando le porte in ascolto di lui e dei suoi
figli (`lsof` su Mac, `/proc` su Linux, `netstat` su Windows).
"""

from __future__ import annotations

import argparse
import http.client
import json
import logging
import os
import re
import subprocess
import sys
import tempfile
import time
import urllib.request
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

logger = logging.getLogger("prova_pacchetto")

POLL_S = 0.5
CLOSE_WAIT_S = 20.0
SETTLE_S = 6.0  # Pd si ferma poco dopo l'app
HTTP_TIMEOUT_S = 3.0
BUNDLED_PD = re.compile(r"[/\\]pd[/\\]bin[/\\]pd(?:\.(?:exe|com))?(?=\s|\"|$)")
LISTEN_STATE = "0A"  # LISTEN in /proc/net/tcp


@dataclass(frozen=True)
class Process:
    pid: int
    ppid: int
    command: str


@dataclass(frozen=True)
class Result:
    name: str
    ok: bool
    detail: str


# --- lettura dei processi e delle porte, per sistema -------------------------------------


def parse_ps(output: str) -> list[Process]:
    """L'uscita di `ps -axo pid=,ppid=,command=`."""
    found = []
    for line in output.splitlines():
        if match := re.match(r"\s*(\d+)\s+(\d+)\s+(.*\S)", line):
            found.append(Process(int(match[1]), int(match[2]), match[3]))
    return found


def parse_cim_json(text: str) -> list[Process]:
    """L'uscita JSON di `Get-CimInstance Win32_Process` (un oggetto solo o una lista)."""
    if not text.strip():
        return []
    data = json.loads(text)
    items = data if isinstance(data, list) else [data]
    return [
        Process(
            int(item["ProcessId"]),
            int(item["ParentProcessId"]),
            item.get("CommandLine") or item.get("ExecutablePath") or "",
        )
        for item in items
    ]


def list_processes() -> list[Process]:
    if sys.platform == "win32":
        script = (
            "Get-CimInstance Win32_Process | "
            "Select-Object ProcessId,ParentProcessId,CommandLine,ExecutablePath | "
            "ConvertTo-Json -Compress"
        )
        output = subprocess.run(
            ["powershell", "-NoProfile", "-Command", script],
            capture_output=True,
            text=True,
            check=True,
        ).stdout
        return parse_cim_json(output)
    output = subprocess.run(
        ["ps", "-axo", "pid=,ppid=,command="], capture_output=True, text=True, check=True
    ).stdout
    return parse_ps(output)


def descendants(processes: list[Process], root: int) -> set[int]:
    """Il processo `root` e tutti i suoi figli, nipoti, ecc."""
    found = {root}
    grew = True
    while grew:
        grew = False
        for process in processes:
            if process.ppid in found and process.pid not in found:
                found.add(process.pid)
                grew = True
    return found


def parse_lsof_ports(output: str) -> list[int]:
    """Le porte TCP in ascolto su 127.0.0.1 da `lsof -Fn`."""
    return [
        int(m[1]) for line in output.splitlines() if (m := re.match(r"n127\.0\.0\.1:(\d+)$", line))
    ]


def parse_proc_net_tcp(table: str) -> dict[int, int]:
    """Da /proc/net/tcp: inode del socket in ascolto -> porta."""
    ports = {}
    for line in table.splitlines()[1:]:
        fields = line.split()
        if len(fields) > 9 and fields[3] == LISTEN_STATE:
            ports[int(fields[9])] = int(fields[1].rsplit(":", 1)[1], 16)
    return ports


def parse_netstat(output: str, pids: set[int]) -> list[int]:
    """Da `netstat -ano -p TCP`: porte in ascolto dei processi dati."""
    ports = []
    for line in output.splitlines():
        fields = line.split()
        listening = len(fields) >= 5 and fields[0] == "TCP" and fields[3] == "LISTENING"
        if listening and fields[4].isdigit() and int(fields[4]) in pids:
            ports.append(int(fields[1].rsplit(":", 1)[1]))
    return ports


def listening_ports(pids: set[int]) -> list[int]:
    if sys.platform == "win32":
        output = subprocess.run(
            ["netstat", "-ano", "-p", "TCP"], capture_output=True, text=True, check=True
        ).stdout
        return parse_netstat(output, pids)
    if sys.platform == "darwin":
        output = subprocess.run(
            [
                "lsof",
                "-a",
                "-p",
                ",".join(map(str, sorted(pids))),
                "-iTCP",
                "-sTCP:LISTEN",
                "-nP",
                "-Fn",
            ],
            capture_output=True,
            text=True,
        ).stdout
        return parse_lsof_ports(output)
    inodes = set()
    for pid in pids:
        for fd in Path(f"/proc/{pid}/fd").glob("*"):
            try:
                target = os.readlink(fd)
            except OSError:
                continue
            if match := re.fullmatch(r"socket:\[(\d+)\]", target):
                inodes.add(int(match[1]))
    table = {}
    for name in ("tcp", "tcp6"):
        table |= parse_proc_net_tcp(Path(f"/proc/net/{name}").read_text())
    return [port for inode, port in table.items() if inode in inodes]


def is_bundled_pd(command: str) -> bool:
    """Vero se il comando è il Pd dentro il pacchetto (`…/pd/bin/pd`), non uno di sistema."""
    return bool(BUNDLED_PD.search(command))


def resolve_executable(path: Path) -> Path:
    """Da `Bardloop.app` all'eseguibile dentro; un file si usa com'è. Sempre percorso assoluto."""
    path = path.resolve()
    if path.suffix == ".app" and path.is_dir():
        inside = path / "Contents" / "MacOS" / path.stem
        if not inside.is_file():
            raise FileNotFoundError(f"{inside} non esiste")
        return inside
    if not path.is_file():
        raise FileNotFoundError(f"{path} non esiste")
    return path


# --- controlli ---------------------------------------------------------------------------


def snapshot_problems(snapshot: Mapping[str, object]) -> list[str]:
    """Perché lo stato del lettore non va bene (lista vuota se il motore è attivo)."""
    engine = snapshot.get("motore")
    if not isinstance(engine, dict):
        return ["la risposta non contiene lo stato del motore"]
    if engine.get("stato") == "attivo":
        return []
    message = engine.get("messaggio")
    return [f"motore in stato «{engine.get('stato')}»" + (f": {message}" if message else "")]


def fetch_text(url: str) -> tuple[str, str]:
    """(tipo di contenuto, corpo) di una risposta HTTP."""
    with urllib.request.urlopen(url, timeout=HTTP_TIMEOUT_S) as response:  # noqa: S310
        return response.headers.get("Content-Type", ""), response.read().decode("utf-8", "replace")


def fetch_json(url: str) -> object:
    return json.loads(fetch_text(url)[1])


def announced_port(port_file: Path | None) -> list[int]:
    """La porta scritta dal server nel file di `BARDLOOP_PORT_FILE`, se c'è già."""
    try:
        return [int(port_file.read_text(encoding="utf-8").strip())] if port_file else []
    except (OSError, ValueError):
        return []


def find_server(pids: set[int], port_file: Path | None = None) -> tuple[str, dict] | None:
    """L'indirizzo del server dell'app (non quello di Pd) e il suo stato, se già risponde.
    Prima la porta annunciata dal server, poi quelle in ascolto dei suoi processi."""
    for port in announced_port(port_file) or listening_ports(pids):
        base = f"http://127.0.0.1:{port}"
        try:
            snapshot = fetch_json(f"{base}/api/lettore")
        except (OSError, ValueError, http.client.HTTPException):
            continue
        if isinstance(snapshot, dict) and "motore" in snapshot:
            return base, snapshot
    return None


def tail(path: Path, lines: int = 25) -> str:
    try:
        return "\n".join(path.read_text(errors="replace").splitlines()[-lines:])
    except OSError:
        return "(nessun file)"


def kill_tree(pid: int, force: bool) -> None:
    if sys.platform == "win32":
        command = ["taskkill", "/PID", str(pid), "/T"] + (["/F"] if force else [])
        subprocess.run(command, capture_output=True, check=False)
        return
    import contextlib
    import signal

    with contextlib.suppress(ProcessLookupError):
        os.kill(pid, signal.SIGKILL if force else signal.SIGTERM)


def ask_app_to_quit(app: Path) -> bool:
    """Su Mac chiede all'app di uscire come Cmd+Q (ferma anche Pd). Falso se non ci riesce:
    su un computer senza permesso per gli Apple Events la richiesta viene rifiutata."""
    done = subprocess.run(
        ["osascript", "-e", f'quit app "{app}"'], check=False, capture_output=True, timeout=30
    )
    return done.returncode == 0


def close_package(process: subprocess.Popen[bytes], executable: Path) -> Result:
    """Chiude il pacchetto e poi ogni processo rimasto: la prova non lascia avanzi.

    Prima con garbo (Cmd+Q su Mac, SIGTERM su Linux, richiesta di chiusura su Windows), poi
    con la forza.
    """
    tree = descendants(list_processes(), process.pid)
    app = next((p for p in executable.parents if p.suffix == ".app"), None)
    if not (sys.platform == "darwin" and app is not None and ask_app_to_quit(app)):
        # SIGTERM a tutto l'albero: con l'AppImage il processo che si avvia è il lanciatore
        for pid in sorted(tree):
            kill_tree(pid, force=False)
    try:
        process.wait(CLOSE_WAIT_S)
    except subprocess.TimeoutExpired:
        kill_tree(process.pid, force=True)
        process.wait(CLOSE_WAIT_S)
    # Pd si ferma poco dopo l'app: gli si lascia il tempo prima di dire che è rimasto acceso
    stop_deadline = time.monotonic() + SETTLE_S
    while True:
        alive = {p.pid: p for p in list_processes()}
        left = [alive[pid] for pid in tree if pid in alive and pid != process.pid]
        if not left or time.monotonic() > stop_deadline:
            break
        time.sleep(POLL_S)
    for process_left in left:
        kill_tree(process_left.pid, force=True)
    if left:
        names = ", ".join(Path(p.command.split()[0]).name for p in left)
        return Result(
            "chiusura", True, f"avviso: dopo la chiusura restavano {names}, chiusi dalla prova"
        )
    return Result("chiusura", True, "nessun processo rimasto")


PORT_FILE_NAME = "porta.txt"


def package_environment(base: Mapping[str, str], work: Path, system: str) -> dict[str, str]:
    """L'ambiente con cui si avvia il pacchetto: senza audio e con cartelle di prova."""
    env = dict(base)
    env.pop("PD_BIN", None)  # deve partire il Pd del pacchetto, non uno scelto da fuori
    env |= {
        "LETTORE_MOTORE_SENZA_AUDIO": "1",
        "LETTORE_LIBRERIA": str(work / "musica"),
        "LETTORE_DATI": str(work / "dati"),
        # il server scrive qui la sua porta (lettore.desktop.ServerThread): lsof sul Mac di GitHub
        # non vedeva le porte del pacchetto
        "BARDLOOP_PORT_FILE": str(work / PORT_FILE_NAME),
        "BARDLOOP_NO_BROWSER": "1",
    }
    if system.startswith("linux"):
        # su Linux l'app apre il browser (`true URL` non apre niente) e tiene il file
        # dell'istanza unica nella cartella di stato: quello di un Bardloop già aperto non vale
        env["BROWSER"] = "true"
        env["XDG_STATE_HOME"] = str(work / "stato")
    return env


def run_check(
    executable: Path,
    *,
    expected_version: str | None,
    timeout_s: float,
    environ: Mapping[str, str] | None = None,
) -> list[Result]:
    """Avvia il pacchetto senza audio, esegue i controlli, lo chiude. Restituisce gli esiti."""
    results: list[Result] = []
    with tempfile.TemporaryDirectory(prefix="prova-pacchetto-") as folder:
        work = Path(folder)
        env = package_environment(os.environ if environ is None else environ, work, sys.platform)
        (work / "musica").mkdir()
        output = work / "uscita.txt"
        with output.open("wb") as log:
            process = subprocess.Popen(
                [str(executable)],
                env=env,
                stdout=log,
                stderr=subprocess.STDOUT,
                stdin=subprocess.DEVNULL,
            )
        try:
            results += _check_running(process, output, expected_version, timeout_s)
        finally:
            results.append(close_package(process, executable))
    return results


def _check_running(
    process: subprocess.Popen[bytes], output: Path, expected_version: str | None, timeout_s: float
) -> list[Result]:
    deadline = time.monotonic() + timeout_s
    server = None
    pids: set[int] = {process.pid}
    while time.monotonic() < deadline:
        if process.poll() is not None:
            return [
                Result(
                    "server",
                    False,
                    f"il pacchetto si è chiuso con codice {process.returncode} "
                    "prima di rispondere\n"
                    f"{tail(output)}",
                )
            ]
        pids = descendants(list_processes(), process.pid)
        server = find_server(pids, output.parent / PORT_FILE_NAME)
        if server:
            break
        time.sleep(POLL_S)
    if not server:
        # cosa si vedeva all'ultimo giro: serve a capire un fallimento su un runner di GitHub
        ports = listening_ports(pids)
        return [
            Result(
                "server",
                False,
                f"nessuna risposta su /api/lettore entro {timeout_s:.0f} s "
                f"(processi {sorted(pids)}, porte in ascolto {ports})\n{tail(output)}",
            )
        ]
    base, snapshot = server
    results = [Result("server", True, f"risponde su {base}")]

    # il motore parte poco dopo il server, e la libreria si scansiona in background
    problems = snapshot_problems(snapshot)
    while time.monotonic() < deadline and (problems or not snapshot.get("libreria_pronta")):
        if "«errore»" in " ".join(problems):
            break
        time.sleep(POLL_S)
        try:
            snapshot = fetch_json(f"{base}/api/lettore")  # type: ignore[assignment]
        except (OSError, ValueError, http.client.HTTPException):
            continue
        problems = snapshot_problems(snapshot)
    results.append(Result("motore", not problems, "; ".join(problems) or "attivo, senza audio"))
    ready = bool(snapshot.get("libreria_pronta"))
    results.append(Result("libreria", ready, "pronta" if ready else "la scansione non è finita"))

    processes = list_processes()
    tree = descendants(processes, process.pid)
    bundled = [p for p in processes if p.pid in tree and is_bundled_pd(p.command)]
    results.append(
        Result(
            "Pd del pacchetto",
            bool(bundled),
            bundled[0].command.split(" -")[0]
            if bundled
            else "nessun Pd dentro il pacchetto in esecuzione",
        )
    )

    try:
        kind, body = fetch_text(f"{base}/")
        page_ok = "text/html" in kind and "<div" in body.lower()
        results.append(
            Result(
                "interfaccia", page_ok, f"/ risponde {kind}" if page_ok else "la pagina non è HTML"
            )
        )
    except OSError as error:
        results.append(Result("interfaccia", False, str(error)))

    if expected_version:
        try:
            found = fetch_json(f"{base}/api/versione")
            version = found.get("versione") if isinstance(found, dict) else None
        except (OSError, ValueError, http.client.HTTPException) as error:
            version = f"errore: {error}"
        results.append(
            Result(
                "versione", version == expected_version, f"{version} (attesa {expected_version})"
            )
        )
    return results


def main(argv: list[str] | None = None) -> int:
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    from lettore.config import DATA_NAME
    from lettore.version import VERSION

    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("pacchetto", type=Path, help="Bardloop.app, Bardloop.exe o l'eseguibile")
    parser.add_argument(
        "--versione", default=VERSION, help="versione attesa (default: pyproject.toml)"
    )
    parser.add_argument("--attesa", type=float, default=90.0, help="secondi di attesa per l'avvio")
    args = parser.parse_args(argv)
    executable = resolve_executable(args.pacchetto)
    logger.info("provo %s senza audio", executable)
    results = run_check(executable, expected_version=args.versione, timeout_s=args.attesa)
    for result in results:
        logger.info("%-4s %s: %s", "ok" if result.ok else "NO", result.name, result.detail)
    failed = [r for r in results if not r.ok]
    if failed:
        import platformdirs

        log = Path(platformdirs.user_log_dir(DATA_NAME, appauthor=False)) / "lettore.log"
        logger.error("registro dell'app (%s):\n%s", log, tail(log, 40))
        return 1
    logger.info("pacchetto a posto")
    return 0


if __name__ == "__main__":
    sys.exit(main())

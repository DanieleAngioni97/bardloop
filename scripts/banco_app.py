"""Banco dell'app: memoria e CPU del processo Python di Bardloop (servizio, regia, prefetch) e Pd.

Uso, sempre sotto un tetto di CPU e memoria (macchina condivisa):
    OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1 systemd-run --user --scope \\
        -p CPUQuota=50% -p MemoryMax=2G -- \\
        uv run python scripts/banco_app.py [--libreria CARTELLA] [--brani 4] [--riposo 20]
            [--tenuta 20] [--riposo-finale 20] [--durata-max 12] [--intervallo 0.5]

Avvia l'app come `make dev-api`: server ASGI con `create_app` in fabbrica, nessun browser né
finestra (`lettore` da solo rifiuta di partire senza `frontend/dist`, che qui non serve). Libreria
di prova e dati NUOVI sotto `~/.cache/bardloop-bench/dati-app`, mai quelli dell'utente: anche
`XDG_CACHE_HOME` e `XDG_CONFIG_HOME` puntano lì, così WAV convertiti, file pid di Pd e
impostazioni restano nella prova. Pd gira con `LETTORE_MOTORE_SENZA_AUDIO=1` (`-noaudio`): nessun
suono, e prima di suonare lo script controlla la riga di comando di Pd. Un'app alla volta, su una
porta libera.

Ogni 0,5 s legge da `/proc` RSS e CPU del processo Python, di Pd e degli altri figli (separati).
Fasi: `avvio` (fino a `libreria_pronta`), `riposo`, un `brano-N` per ciascuno dei brani più
lunghi (entro `--durata-max` minuti: Pd tiene il brano intero in memoria, vedi
docs/efficienza.md) messi in coda e suonati in sequenza con `successivo`, dove per ogni brano si
chiedono le forme d'onda come l'editor delle schede (100 e 1000 punti al secondo), e
`riposo-finale` (dopo `stop`).

Stampa per fase picco e media di RSS e CPU, il tempo della prima scansione e le conversioni (dal
log dell'app); salva `campioni.csv`, `fasi.csv`, `conversioni.csv` e `app.log` in
`.claude/tmp/banco-app/`. La cache dei WAV si svuota a ogni prova, così le conversioni si vedono
tutte. L'app e Pd si chiudono sempre (errore, SIGINT, SIGTERM). Solo Linux (usa `/proc`).
"""

from __future__ import annotations

import argparse
import contextlib
import csv
import json
import os
import re
import shutil
import signal
import socket
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.request
from collections.abc import Callable, Mapping, Sequence
from dataclasses import astuple, dataclass, field, fields
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from scripts.banco_motore import (  # noqa: E402
    NotEnoughRam,
    exit_on_signals,
    parse_proc_status,
    require_free_ram,
)

BENCH_DIR = Path.home() / ".cache" / "bardloop-bench"
LIBRARY_DIR = BENCH_DIR / "libreria"
DATA_DIR = BENCH_DIR / "dati-app"
DEFAULT_OUT = ROOT / ".claude" / "tmp" / "banco-app"
HOST = "127.0.0.1"
INTERVAL_S = 0.5
DEFAULT_TRACKS = 4
DEFAULT_MAX_MINUTES = 12.0
DEFAULT_REST_S = 20.0
DEFAULT_HOLD_S = 20.0
MIN_AVAILABLE_MB = 3072
SERVER_TIMEOUT_S = 120.0
READY_TIMEOUT_S = 900.0
ENGINE_TIMEOUT_S = 90.0
PLAY_TIMEOUT_S = 900.0  # un brano da 12 minuti con la CPU a metà: decine di secondi di conversione
STOP_TIMEOUT_S = 25.0
WAVEFORM_POINTS = (100, 1000)  # come l'editor delle schede (`api.formaOnda`)
PREFETCH_AHEAD = 2  # `PREFETCH_AHEAD` di api/service.py: i brani dopo quello corrente
DATA_NAME = "Lettore Adattivo"

# il server come `make dev-api` (uvicorn, `create_app` in fabbrica), con i log dell'app su stderr:
# `created` per mettere ogni riga sulla stessa scala dei campioni
LAUNCHER = """\
import logging, sys
import uvicorn
from lettore.api.app import create_app
logging.basicConfig(level=logging.INFO, format="%(created).3f %(levelname)s %(name)s: %(message)s")
logging.getLogger("banco").info("pronto a partire")
uvicorn.run(create_app, factory=True, host="127.0.0.1", port=int(sys.argv[1]), log_level="warning")
"""


class BenchError(RuntimeError):
    """La prova non può proseguire (guardia, app non partita, timeout)."""


# ---------------------------------------------------------------- /proc


@dataclass(frozen=True)
class ProcStat:
    pid: int
    comm: str
    ppid: int
    ticks: int  # utime + stime, in tick di clock


@dataclass(frozen=True)
class Usage:
    rss_kb: int
    ticks: int
    pids: int


def parse_stat(text: str) -> ProcStat:
    """`/proc/<pid>/stat`: il nome sta tra parentesi e può contenere spazi e parentesi."""
    head, _, rest = text.rpartition(")")
    pid, _, comm = head.partition(" (")
    fields_ = rest.split()
    return ProcStat(int(pid), comm, int(fields_[1]), int(fields_[11]) + int(fields_[12]))


def _descendants(parents: Mapping[int, int], root_pid: int) -> set[int]:
    children: dict[int, list[int]] = {}
    for pid, ppid in parents.items():
        children.setdefault(ppid, []).append(pid)
    found: set[int] = set()
    todo = list(children.get(root_pid, ()))
    while todo:
        pid = todo.pop()
        if pid not in found:
            found.add(pid)
            todo.extend(children.get(pid, ()))
    return found


def _read_stats(proc_root: Path) -> dict[int, ProcStat]:
    stats: dict[int, ProcStat] = {}
    try:
        entries = list(proc_root.iterdir())
    except OSError:
        return stats
    for entry in entries:
        if not entry.name.isdigit():
            continue
        try:
            stat = parse_stat((entry / "stat").read_text())
        except (OSError, ValueError, IndexError):
            continue  # il processo è finito mentre si leggeva
        stats[stat.pid] = stat
    return stats


def read_tree(proc_root: Path, root_pid: int) -> dict[str, Usage]:
    """RSS, tick di CPU e processi di `python` (la radice), `pd` e `altri` (i discendenti)."""
    stats = _read_stats(proc_root)
    members = {root_pid} | _descendants({p: s.ppid for p, s in stats.items()}, root_pid)
    totals = {"python": [0, 0, 0], "pd": [0, 0, 0], "altri": [0, 0, 0]}
    for pid in members:
        stat = stats.get(pid)
        if stat is None:
            continue
        try:
            rss_kb = parse_proc_status((proc_root / str(pid) / "status").read_text()).rss_kb
        except (OSError, ValueError):
            continue
        group = "python" if pid == root_pid else "pd" if stat.comm == "pd" else "altri"
        total = totals[group]
        total[0] += rss_kb
        total[1] += stat.ticks
        total[2] += 1
    return {group: Usage(*values) for group, values in totals.items()}


def pd_cmdlines(proc_root: Path, root_pid: int) -> list[bytes]:
    """Le righe di comando (separate da NUL) dei Pd figli dell'app."""
    stats = _read_stats(proc_root)
    pids = _descendants({p: s.ppid for p, s in stats.items()}, root_pid)
    lines = []
    for pid in sorted(pids):
        if stats[pid].comm != "pd":
            continue
        try:
            lines.append((proc_root / str(pid) / "cmdline").read_bytes())
        except OSError:
            continue
    return lines


def pd_is_silent(cmdline: bytes) -> bool:
    """Pd avviato con `-noaudio`: non apre nessuna uscita audio."""
    return b"-noaudio" in cmdline.split(b"\0")


def cpu_percent(delta_ticks: int, elapsed_s: float, clk_tck: int) -> float:
    """CPU in percentuale di un core (200 = due core pieni)."""
    if elapsed_s <= 0 or delta_ticks <= 0:
        return 0.0
    return 100.0 * delta_ticks / clk_tck / elapsed_s


# ---------------------------------------------------------------- campionamento


@dataclass(frozen=True)
class Sample:
    t: float
    phase: str
    py_rss_kb: int
    pd_rss_kb: int
    other_rss_kb: int
    py_cpu: float
    pd_cpu: float
    other_cpu: float


class Sampler:
    """Legge `/proc` a intervalli e accumula i campioni, ognuno con la fase in corso."""

    def __init__(
        self,
        root_pid: int,
        proc_root: Path = Path("/proc"),
        clk_tck: int | None = None,
        clock: Callable[[], float] = time.time,
    ) -> None:
        self.root_pid = root_pid
        self.proc_root = proc_root
        self.clk_tck = clk_tck or os.sysconf("SC_CLK_TCK")
        self._clock = clock
        self.phase = "avvio"
        self.samples: list[Sample] = []
        self._previous: tuple[float, dict[str, Usage]] | None = None
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None

    def step(self) -> Sample | None:
        """Un campione; il primo giro (senza precedente per la CPU) non ne dà."""
        now, tree = self._clock(), read_tree(self.proc_root, self.root_pid)
        previous, self._previous = self._previous, (now, tree)
        if previous is None:
            return None
        before_t, before = previous
        elapsed = now - before_t

        def cpu(group: str) -> float:
            return cpu_percent(tree[group].ticks - before[group].ticks, elapsed, self.clk_tck)

        sample = Sample(
            t=now,
            phase=self.phase,
            py_rss_kb=tree["python"].rss_kb,
            pd_rss_kb=tree["pd"].rss_kb,
            other_rss_kb=tree["altri"].rss_kb,
            py_cpu=cpu("python"),
            pd_cpu=cpu("pd"),
            other_cpu=cpu("altri"),
        )
        self.samples.append(sample)
        return sample

    def start(self, interval_s: float) -> None:
        def loop() -> None:
            next_at = time.monotonic()
            while not self._stop.is_set():
                self.step()
                next_at += interval_s
                self._stop.wait(max(0.0, next_at - time.monotonic()))

        self._thread = threading.Thread(target=loop, name="campionatore", daemon=True)
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()
        if self._thread is not None:
            self._thread.join(timeout=5)


# ---------------------------------------------------------------- aggregazione


@dataclass(frozen=True)
class PhaseStats:
    phase: str
    samples: int
    duration_s: float
    py_rss_peak_mb: float
    py_rss_mean_mb: float
    pd_rss_peak_mb: float
    pd_rss_mean_mb: float
    other_rss_peak_mb: float
    py_cpu_mean: float
    py_cpu_peak: float
    pd_cpu_mean: float
    pd_cpu_peak: float
    other_cpu_mean: float


def _mean(values: Sequence[float]) -> float:
    return sum(values) / len(values) if values else 0.0


def summarize(samples: Sequence[Sample], interval_s: float) -> list[PhaseStats]:
    """Picco e media per fase, nell'ordine in cui le fasi compaiono."""
    by_phase: dict[str, list[Sample]] = {}
    for sample in samples:
        by_phase.setdefault(sample.phase, []).append(sample)
    stats = []
    for phase, items in by_phase.items():
        py_mb = [s.py_rss_kb / 1024 for s in items]
        pd_mb = [s.pd_rss_kb / 1024 for s in items]
        stats.append(
            PhaseStats(
                phase=phase,
                samples=len(items),
                duration_s=max(s.t for s in items) - min(s.t for s in items) + interval_s,
                py_rss_peak_mb=max(py_mb),
                py_rss_mean_mb=_mean(py_mb),
                pd_rss_peak_mb=max(pd_mb),
                pd_rss_mean_mb=_mean(pd_mb),
                other_rss_peak_mb=max(s.other_rss_kb / 1024 for s in items),
                py_cpu_mean=_mean([s.py_cpu for s in items]),
                py_cpu_peak=max(s.py_cpu for s in items),
                pd_cpu_mean=_mean([s.pd_cpu for s in items]),
                pd_cpu_peak=max(s.pd_cpu for s in items),
                other_cpu_mean=_mean([s.other_cpu for s in items]),
            )
        )
    return stats


def phase_windows(samples: Sequence[Sample]) -> list[tuple[str, float, float]]:
    """Per ogni fase, primo e ultimo istante dei suoi campioni."""
    windows: dict[str, list[float]] = {}
    for sample in samples:
        low_high = windows.setdefault(sample.phase, [sample.t, sample.t])
        low_high[0], low_high[1] = min(low_high[0], sample.t), max(low_high[1], sample.t)
    return [(phase, low, high) for phase, (low, high) in windows.items()]


def assign_phase(windows: Sequence[tuple[str, float, float]], t: float) -> str:
    """La fase che contiene `t`; tra due fasi la successiva; dopo l'ultima l'ultima."""
    for phase, low, high in windows:
        if low <= t <= high:
            return phase
    for phase, low, _ in windows:
        if low > t:
            return phase
    return windows[-1][0] if windows else ""


def format_table(stats: Sequence[PhaseStats]) -> str:
    header = (
        f"{'fase':<14} {'durata s':>8} {'Py MB picco':>11} {'Py MB med':>9} {'Pd MB picco':>11} "
        f"{'Pd MB med':>9} {'Py CPU% med':>11} {'Py CPU% max':>11} {'Pd CPU% med':>11}"
    )
    lines = [header]
    for s in stats:
        lines.append(
            f"{s.phase:<14} {s.duration_s:>8.1f} {s.py_rss_peak_mb:>11.0f} "
            f"{s.py_rss_mean_mb:>9.0f} "
            f"{s.pd_rss_peak_mb:>11.0f} {s.pd_rss_mean_mb:>9.0f} {s.py_cpu_mean:>11.1f} "
            f"{s.py_cpu_peak:>11.1f} {s.pd_cpu_mean:>11.1f}"
        )
    return "\n".join(lines)


def write_samples_csv(samples: Sequence[Sample], target: Path) -> None:
    target.parent.mkdir(parents=True, exist_ok=True)
    start = samples[0].t if samples else 0.0
    with target.open("w", newline="") as handle:
        writer = csv.writer(handle)
        writer.writerow(
            [
                "t_s",
                "fase",
                "py_rss_mb",
                "pd_rss_mb",
                "altri_rss_mb",
                "py_cpu",
                "pd_cpu",
                "altri_cpu",
            ]
        )
        for s in samples:
            writer.writerow(
                [
                    round(s.t - start, 3),
                    s.phase,
                    round(s.py_rss_kb / 1024, 1),
                    round(s.pd_rss_kb / 1024, 1),
                    round(s.other_rss_kb / 1024, 1),
                    round(s.py_cpu, 1),
                    round(s.pd_cpu, 1),
                    round(s.other_cpu, 1),
                ]
            )


def write_phases_csv(stats: Sequence[PhaseStats], target: Path) -> None:
    target.parent.mkdir(parents=True, exist_ok=True)
    with target.open("w", newline="") as handle:
        writer = csv.writer(handle)
        writer.writerow([f.name for f in fields(PhaseStats)])
        for s in stats:
            writer.writerow([round(v, 2) if isinstance(v, float) else v for v in astuple(s)])


# ---------------------------------------------------------------- log dell'app


@dataclass(frozen=True)
class Conversion:
    t: float
    label: str  # il percorso del brano nella libreria
    seconds: float


@dataclass
class AppLog:
    start_t: float | None = None
    scan_done_t: float | None = None
    scan_tracks: int | None = None
    conversions: list[Conversion] = field(default_factory=list)


_CONVERTED = re.compile(
    r"^(\d+\.\d+) INFO lettore\.library\.cache: convertito (.+) → \S+ in ([\d.]+) s"
)
_SCANNED = re.compile(r"^(\d+\.\d+) INFO lettore\.api\.service: libreria: (\d+) brani")
_STARTED = re.compile(r"^(\d+\.\d+) INFO banco: pronto a partire")


def parse_log(text: str) -> AppLog:
    log = AppLog()
    for line in text.splitlines():
        if found := _STARTED.match(line):
            log.start_t = float(found[1])
        elif found := _SCANNED.match(line):
            log.scan_done_t, log.scan_tracks = float(found[1]), int(found[2])
        elif found := _CONVERTED.match(line):
            log.conversions.append(Conversion(float(found[1]), found[2], float(found[3])))
    return log


# ---------------------------------------------------------------- ambiente e comando


def build_env(base: Mapping[str, str], library: Path, data: Path) -> dict[str, str]:
    """L'ambiente dell'app: libreria e dati di prova, niente audio, niente cartelle dell'utente.

    `XDG_CACHE_HOME` e `XDG_CONFIG_HOME` spostano la cache dei WAV, il file pid di Pd e le
    impostazioni (`platformdirs`); il valore di `LETTORE_MOTORE_PORTA` di chi lancia non conta."""
    env = dict(base)
    env.update(
        LETTORE_LIBRERIA=str(library),
        LETTORE_DATI=str(data),
        LETTORE_MOTORE_SENZA_AUDIO="1",
        LETTORE_MOTORE_PORTA="0",
        LETTORE_AGGIORNAMENTI="0",
        XDG_CACHE_HOME=str(data / "xdg-cache"),
        XDG_CONFIG_HOME=str(data / "xdg-config"),
    )
    env.setdefault("OMP_NUM_THREADS", "1")
    env.setdefault("OPENBLAS_NUM_THREADS", "1")
    return env


def cache_dir(data: Path) -> Path:
    """Dove l'app tiene i WAV con `build_env` (`platformdirs.user_cache_dir`)."""
    return data / "xdg-cache" / DATA_NAME


def launch_command(port: int) -> list[str]:
    return [sys.executable, "-c", LAUNCHER, str(port)]


def free_port() -> int:
    with socket.socket() as sock:
        sock.bind((HOST, 0))
        return int(sock.getsockname()[1])


def pick_long_tracks(
    tracks: Sequence[Mapping[str, Any]], count: int, max_minutes: float
) -> list[Mapping[str, Any]]:
    """I `count` brani più lunghi che non superano `max_minutes`, dal più lungo."""
    fitting = [t for t in tracks if t["durata_s"] <= max_minutes * 60]
    if len(fitting) < count:
        raise BenchError(
            f"servono {count} brani fino a {max_minutes:g} minuti, ce ne sono {len(fitting)}"
        )
    return sorted(fitting, key=lambda t: -t["durata_s"])[:count]


def clear_dir(path: Path, root: Path) -> None:
    """Svuota `path` (e lo toglie) solo se sta strettamente dentro `root`."""
    resolved, resolved_root = path.resolve(), root.resolve()
    if resolved == resolved_root or not resolved.is_relative_to(resolved_root):
        raise BenchError(f"rifiuto di cancellare {path}: non sta dentro {root}")
    shutil.rmtree(resolved, ignore_errors=True)


# ---------------------------------------------------------------- l'app e la sua API


def _kill(pid: int, group: bool = False) -> None:
    with contextlib.suppress(ProcessLookupError, PermissionError):
        (os.killpg if group else os.kill)(pid, signal.SIGKILL)


class AppProcess:
    """L'app in un sottoprocesso nuovo (gruppo proprio): si chiude sempre, anche con Pd."""

    def __init__(self, env: Mapping[str, str], port: int, log_path: Path) -> None:
        self.env, self.port, self.log_path = env, port, log_path
        self.process: subprocess.Popen[bytes] | None = None

    @property
    def pid(self) -> int:
        assert self.process is not None
        return self.process.pid

    def start(self) -> None:
        self.log_path.parent.mkdir(parents=True, exist_ok=True)
        with self.log_path.open("wb") as log:
            self.process = subprocess.Popen(
                launch_command(self.port),
                env=dict(self.env),
                cwd=ROOT,
                stdout=log,
                stderr=subprocess.STDOUT,
                start_new_session=True,
            )

    def alive(self) -> bool:
        return self.process is not None and self.process.poll() is None

    def stop(self) -> None:
        """SIGTERM (l'app ferma Pd da sé), poi SIGKILL a tutto il gruppo e ai figli rimasti."""
        process = self.process
        if process is None:
            return
        leftovers = _descendants(
            {p: s.ppid for p, s in _read_stats(Path("/proc")).items()}, process.pid
        )
        if process.poll() is None:
            process.terminate()
            with contextlib.suppress(subprocess.TimeoutExpired):
                process.wait(timeout=STOP_TIMEOUT_S)
        for pid in leftovers:
            _kill(pid)
        _kill(process.pid, group=True)
        process.wait(timeout=10)


class Api:
    def __init__(self, port: int) -> None:
        self.base = f"http://{HOST}:{port}"

    def call(self, method: str, path: str, body: Any = None, timeout: float = 60.0) -> Any:
        data = None if body is None else json.dumps(body).encode()
        request = urllib.request.Request(
            self.base + path, data=data, method=method, headers={"Content-Type": "application/json"}
        )
        with urllib.request.urlopen(request, timeout=timeout) as response:  # noqa: S310
            return json.loads(response.read())


def wait_until(
    condition: Callable[[], bool], timeout_s: float, what: str, alive: Callable[[], bool]
) -> float:
    """Aspetta che `condition` sia vera; i secondi trascorsi. Ferma la prova se l'app muore."""
    started = time.monotonic()
    while True:
        try:
            if condition():
                return time.monotonic() - started
        except (urllib.error.URLError, ConnectionError, TimeoutError, OSError):
            pass
        if not alive():
            raise BenchError(f"l'app si è chiusa mentre aspettavo: {what}")
        if time.monotonic() - started > timeout_s:
            raise BenchError(f"timeout ({timeout_s:.0f} s): {what}")
        time.sleep(0.25)


# ---------------------------------------------------------------- la prova


@dataclass
class Timings:
    server_up_s: float | None = None  # dal lancio al primo `/api/salute`
    ready_s: float | None = None  # dal lancio a `libreria_pronta`
    engine_s: float | None = None  # dal lancio a motore attivo
    loads: list[tuple[str, float]] = field(default_factory=list)  # brano → secondi fino a «suona»
    waveforms: list[tuple[str, int, float]] = field(default_factory=list)  # brano, punti, secondi
    queue: list[str] = field(default_factory=list)  # percorsi dei brani messi in coda


def run_scenario(
    app: AppProcess,
    api: Api,
    sampler: Sampler,
    args: argparse.Namespace,
    launched_at: float,
    timings: Timings,
) -> list[dict[str, Any]]:
    """L'intero copione. Ritorna l'elenco dei brani (per decifrare le conversioni)."""

    def since_launch() -> float:
        return time.time() - launched_at

    sampler.phase = "avvio"
    wait_until(
        lambda: api.call("GET", "/api/salute")["stato"] == "ok",
        SERVER_TIMEOUT_S,
        "server",
        app.alive,
    )
    timings.server_up_s = since_launch()
    wait_until(
        lambda: api.call("GET", "/api/lettore")["libreria_pronta"],
        READY_TIMEOUT_S,
        "prima scansione",
        app.alive,
    )
    timings.ready_s = since_launch()
    wait_until(
        lambda: api.call("GET", "/api/lettore")["motore"]["stato"] == "attivo",
        ENGINE_TIMEOUT_S,
        "motore Pd attivo",
        app.alive,
    )
    timings.engine_s = since_launch()
    lines = pd_cmdlines(sampler.proc_root, app.pid)
    if not lines or not all(pd_is_silent(line) for line in lines):
        raise BenchError(f"Pd non è senza audio (-noaudio): {lines!r}; non suono niente")

    sampler.phase = "riposo"
    time.sleep(args.riposo)

    tracks: list[dict[str, Any]] = api.call("GET", "/api/brani")
    picked = pick_long_tracks(tracks, args.brani, args.durata_max)
    ids = [t["id"] for t in picked]
    timings.queue = [t["percorso"] for t in picked]
    for position, track in enumerate(picked):
        sampler.phase = f"brano-{position + 1}"
        started = time.monotonic()
        if position == 0:
            api.call(
                "POST", "/api/lettore/suona-coda", {"ids": ids, "indice": 0}, timeout=PLAY_TIMEOUT_S
            )
        else:
            api.call("POST", "/api/lettore/successivo", timeout=PLAY_TIMEOUT_S)
        wait_until(
            lambda track=track: _is_playing(api, track["id"]),
            PLAY_TIMEOUT_S,
            f"brano {track['percorso']} in riproduzione",
            app.alive,
        )
        timings.loads.append((track["percorso"], time.monotonic() - started))
        for points in WAVEFORM_POINTS:
            started = time.monotonic()
            api.call(
                "GET",
                f"/api/brani/{track['id']}/forma-onda?punti={points}",
                timeout=PLAY_TIMEOUT_S,
            )
            timings.waveforms.append((track["percorso"], points, time.monotonic() - started))
        time.sleep(args.tenuta)

    sampler.phase = "riposo-finale"
    api.call("POST", "/api/lettore/stop")
    time.sleep(args.riposo_finale)
    return tracks


def _is_playing(api: Api, track_id: str) -> bool:
    view = api.call("GET", "/api/lettore")
    return view["trasporto"] == "suona" and (view["brano"] or {}).get("id") == track_id


def conversion_rows(
    log: AppLog, tracks: Sequence[Mapping[str, Any]], queue: Sequence[str], windows: Sequence[Any]
) -> list[dict[str, Any]]:
    """Ogni conversione: fase, brano, posizione nella coda di prova (o «fuori coda») e durata."""
    rows = []
    for conversion in log.conversions:
        known = next((t for t in tracks if t["percorso"] == conversion.label), None)
        rows.append(
            {
                "fase": assign_phase(windows, conversion.t),
                "brano": conversion.label,
                "durata_brano_min": round(known["durata_s"] / 60, 1) if known else None,
                "posizione_coda": queue.index(conversion.label) + 1
                if conversion.label in queue
                else "fuori coda",
                "secondi": round(conversion.seconds, 2),
            }
        )
    return rows


def write_conversions_csv(rows: Sequence[Mapping[str, Any]], target: Path) -> None:
    target.parent.mkdir(parents=True, exist_ok=True)
    names = ["fase", "brano", "durata_brano_min", "posizione_coda", "secondi"]
    with target.open("w", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=names)
        writer.writeheader()
        writer.writerows(rows)


def report(
    sampler: Sampler,
    log: AppLog,
    timings: Timings,
    tracks: Sequence[Mapping[str, Any]],
    out: Path,
    interval_s: float,
) -> None:
    stats = summarize(sampler.samples, interval_s)
    windows = phase_windows(sampler.samples)
    rows = conversion_rows(log, tracks, timings.queue, windows)
    write_samples_csv(sampler.samples, out / "campioni.csv")
    write_phases_csv(stats, out / "fasi.csv")
    write_conversions_csv(rows, out / "conversioni.csv")
    sys.stdout.write(format_table(stats) + "\n\n")
    if log.start_t is not None and log.scan_done_t is not None:
        scan_s = log.scan_done_t - log.start_t
        sys.stdout.write(
            f"prima scansione ({log.scan_tracks} brani): {scan_s:.2f} s dal via del server\n"
        )
    for label, value in (
        ("server pronto", timings.server_up_s),
        ("libreria_pronta", timings.ready_s),
        ("motore attivo", timings.engine_s),
    ):
        if value is not None:
            sys.stdout.write(f"{label}: {value:.2f} s dal lancio\n")
    sys.stdout.write(f"conversioni: {len(rows)}\n")
    for row in rows:
        sys.stdout.write(
            f"  {row['fase']:<14} {row['brano']}  ({row['durata_brano_min']} min, "
            f"coda: {row['posizione_coda']}, {row['secondi']} s)\n"
        )
    for label, seconds in timings.loads:
        sys.stdout.write(f"suono dopo {seconds:.1f} s: {label}\n")
    for label, points, seconds in timings.waveforms:
        sys.stdout.write(f"forma d'onda {points}/s dopo {seconds:.2f} s: {label}\n")
    sys.stdout.write(f"file in {out}\n")


def parse_args(argv: Sequence[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Memoria e CPU dell'app Bardloop con una libreria grande"
    )
    parser.add_argument("--libreria", type=Path, default=LIBRARY_DIR)
    parser.add_argument(
        "--dati", type=Path, default=DATA_DIR, help="dentro ~/.cache/bardloop-bench"
    )
    parser.add_argument("--uscita", type=Path, default=DEFAULT_OUT)
    parser.add_argument("--brani", type=int, default=DEFAULT_TRACKS)
    parser.add_argument("--durata-max", type=float, default=DEFAULT_MAX_MINUTES, help="minuti")
    parser.add_argument("--riposo", type=float, default=DEFAULT_REST_S)
    parser.add_argument("--tenuta", type=float, default=DEFAULT_HOLD_S, help="secondi per brano")
    parser.add_argument("--riposo-finale", type=float, default=DEFAULT_REST_S)
    parser.add_argument("--intervallo", type=float, default=INTERVAL_S)
    parser.add_argument("--ram-minima-mb", type=int, default=MIN_AVAILABLE_MB)
    return parser.parse_args(argv)


def main(argv: Sequence[str] | None = None) -> int:
    args = parse_args(argv)
    if not args.libreria.is_dir():
        sys.stderr.write(f"libreria di prova assente: {args.libreria}\n")
        return 2
    try:
        require_free_ram(args.ram_minima_mb)
        clear_dir(args.dati, BENCH_DIR)  # dati nuovi a ogni prova: scansione e conversioni da zero
    except (NotEnoughRam, BenchError) as error:
        sys.stderr.write(f"{error}\n")
        return 2
    args.dati.mkdir(parents=True)
    port = free_port()
    app = AppProcess(build_env(os.environ, args.libreria, args.dati), port, args.uscita / "app.log")
    sampler: Sampler | None = None
    timings, tracks, status = Timings(), [], 0
    launched_at = time.time()
    with exit_on_signals():
        try:
            app.start()
            sampler = Sampler(app.pid)
            sampler.start(args.intervallo)
            tracks = run_scenario(app, Api(port), sampler, args, launched_at, timings)
        except BenchError as error:
            sys.stderr.write(f"prova interrotta: {error}\n")
            status = 1
        finally:
            if sampler is not None:
                sampler.stop()
            app.stop()
            if sampler is not None and sampler.samples:
                log = parse_log(app.log_path.read_text(errors="replace"))
                report(sampler, log, timings, tracks, args.uscita, args.intervallo)
    return status


if __name__ == "__main__":
    sys.exit(main())

"""Banco del motore Pd: memoria e tempi di caricamento, poi buchi nell'audio, sempre in silenzio.

Uso (sempre sotto limiti di risorse, mai a macchina intera):
    systemd-run --user --scope -p CPUQuota=25% -p MemoryMax=2G -- \\
        uv run python scripts/banco_motore.py memoria [--durate 3,6,12,20,30] [--lungo 12]
            [--corto 20] [--frequenza 48000] [--uscita CARTELLA]
    systemd-run --user --scope -p CPUQuota=25% -p MemoryMax=2G -- \\
        uv run python scripts/banco_motore.py audio [--buffer 25,80] [--carichi 0,2]
            [--secondi 20] [--lungo 12]

Rifiuta di partire se `MemAvailable` è sotto 2 GB (`--ram-minima-mb`). Solo Linux.

Modalità `memoria` (ipotesi 0 di docs/efficienza.md): Pd gira con `-nosound`, nessun dispositivo
audio viene toccato. Per ogni durata avvia un Pd nuovo, carica un brano sul deck 0 con gli stessi
comandi dell'app (`carica`, evento `caricato`) e misura tempo di caricamento, VmRSS e VmHWM di Pd
(`/proc/<pid>/status`) prima e dopo; poi carica un brano corto sullo stesso deck (le tabelle non si
restringono: la RSS non dovrebbe scendere); infine, con un Pd nuovo, il brano lungo su entrambi i
deck. I WAV di prova (16 bit stereo, sinusoide) stanno in `~/.cache/bardloop-bench/wav`, scritti a
blocchi: mai in `/tmp`, che è in RAM.

Modalità `pezzo` (punto 4 di docs/piano-finestra-deck.md): Pd `-nosound` (tempo reale, senza
`-batch`) esegue una patch generata che ripete lo schema di un pezzo di `carica` (`soundfiler
read -skip` di K campioni in una tabella di appoggio, poi `array get`/`array set` in una tabella
grande a rotazione, un pezzo ogni 2 ms) e misura ogni pezzo con `realtime`. Un Pd per ogni K
(`--pezzi-k`, default 96000,48000,24000); si scartano i pezzi di un giro (`--riscaldamento`) e si
riportano mediana, 95° percentile e massimo dei successivi `--pezzi`. `--etichetta` dà il nome
alla quota nella tabella e nel CSV `pezzo-<etichetta>.csv`; la quota la dà `systemd-run`:
    systemd-run --user --scope -p CPUQuota=25% -p MemoryMax=1G -- \\
        uv run python scripts/banco_motore.py pezzo --etichetta cpu25 [--pezzi 50]

Modalità `audio`: crea un sink nullo di PipeWire (`bardloop_muto`), avvia Pd su ALSA, device
`pipewire`, e lo indirizza al sink con `PIPEWIRE_NODE` (più `PIPEWIRE_PROPS` per non ricollegarsi
altrove); registra il monitor del sink con `pw-record` e conta buchi e salti con
`tests/engine/glitches.py`. Scenario: il deck 0 suona un loop mentre il deck 1 carica il brano
lungo, per ogni buffer (`-audiobuf`) e carico (processi che occupano un core).

Scenari (`--scenari`, uno o più, ognuno per ogni buffer e carico): `carica` (quello di sopra),
`suona` (il deck 0 suona, nessun caricamento: controllo), `tono` (nessun Pd: `pw-cat` suona la
stessa sinusoide dal PCM che gli arriva da stdin, con `--latency` = buffer: controllo della catena
di registrazione). Opzioni: `--nrt` (Pd senza tempo reale), `--carico-fuori` (i processi di carico
in uno scope di systemd loro, fuori dalla quota dello script), `--tieni-registrazioni`,
`--etichetta`. Ogni riga riporta anche il throttling del cgroup dello script (`cpu.stat`), lo
scheduling di Pd e la forza dei salti.

GUARDIA: prima di mandare a Pd qualunque comando (e ogni volta che se ne manda uno, più ogni
secondo) `PipewireGuard` legge `pw-link -l` e `pw-dump` e verifica che le uscite di Pd siano
collegate SOLO a `bardloop_muto`. Se sono collegate ad altro, a niente o non si riesce a
verificarlo, Pd viene ucciso, il sink rimosso e lo script esce con errore (codice 2). Il sink
nullo si rimuove sempre (`finally`, SIGINT, SIGTERM, SIGHUP) e il sink predefinito di prima si
ripristina se cambia. Lo stesso per il generatore `tono`: `pw-cat` riceve solo silenzio finché
la guardia non ha verificato i suoi collegamenti (`ToneGenerator`).

Risultati: tabella a video e CSV in `.claude/tmp/banco-motore/` (fuori da git).
"""

from __future__ import annotations

import argparse
import asyncio
import contextlib
import csv
import json
import logging
import math
import os
import re
import shutil
import signal
import statistics
import subprocess
import sys
import threading
import time
import wave
from array import array
from collections.abc import AsyncIterator, Callable, Iterator, Mapping, Sequence
from dataclasses import astuple, dataclass, fields
from pathlib import Path
from types import TracebackType
from typing import Any
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import soundfile  # noqa: E402

from lettore.engine import process  # noqa: E402
from lettore.engine.engine import Engine  # noqa: E402
from lettore.engine.process import (  # noqa: E402
    DEFAULT_PATCH,
    EngineConfig,
    output_index,
)
from lettore.engine.protocol import (  # noqa: E402
    AudioLost,
    Command,
    Event,
    Load,
    Loaded,
    LoadFailed,
    LoopFade,
    Play,
    SetLoop,
    Stop,
)
from tests.engine.blackhole_run import (  # noqa: E402
    AMPLITUDE,
    LOOP_FADE_MS,
    LOOP_S,
    WORKER,
    LockBusy,
    audio_lock,
    cpu_load,
)
from tests.engine.glitches import Analysis, NoSignal, analyse, save_worst  # noqa: E402
from tests.engine.pdharness import FULL_SCALE, write_sine_wav  # noqa: E402

logger = logging.getLogger(__name__)

BENCH_DIR = Path.home() / ".cache" / "bardloop-bench"
WAV_DIR = BENCH_DIR / "wav"  # su disco: /tmp è tmpfs, cioè RAM
DEFAULT_OUT = ROOT / ".claude" / "tmp" / "banco-motore"
DEFAULT_RATE = 48000
DEFAULT_DURATIONS = "3,6,12,20,30"  # minuti
DEFAULT_LONG_MINUTES = 12.0
DEFAULT_SHORT_SECONDS = 20
DEFAULT_CHUNKS = "96000,48000,24000"  # campioni per pezzo
DEFAULT_PIECES = 50
PIECE_WAV_SECONDS = 30  # il file da cui si leggono i pezzi, e la tabella grande (come W = 30 s)
MIN_AVAILABLE_MB = 2048
SINK_NAME = "bardloop_muto"
ALSA_PIPEWIRE = "pipewire"  # il PCM ALSA del plugin di PipeWire (`-alsaadd`)
LOAD_TIMEOUT_S = 600.0
SETTLE_S = 0.3  # attesa prima di leggere la memoria: il thread di Pd ha finito di copiare
GUARD_READY_S = 20.0  # tempo perché Pd apra l'uscita e PipeWire la colleghi
GUARD_INTERVAL_S = 1.0
TONE_LEAD_S = 2.0  # il loop suona da questo tempo prima che parta il caricamento
PROC_TIMEOUT_S = 10.0
EXIT_GUARD = 2
SCENARIOS = ("carica", "suona", "tono")
GENERATOR_NODE = "bardloop_tono"
GENERATOR_SILENCE_S = 1.5  # silenzio scritto al generatore prima della guardia: nessun tono prima
GENERATOR_BLOCK_S = 0.5  # il tono si scrive a blocchi di mezzo secondo (480 Hz: periodi interi)
GENERATOR_AHEAD_S = 2.0  # quanto il generatore tiene il tono in anticipo sull'orologio
GENERATOR_PIPE_BYTES = 1 << 20  # la pipe verso `pw-cat`: un ritardo del feeder non la svuota


class NotEnoughRam(RuntimeError):
    """`MemAvailable` è sotto il minimo: la prova non parte."""


class LoadError(RuntimeError):
    """Il motore non ha caricato il brano."""


class SinkError(RuntimeError):
    """Il sink nullo non si crea come previsto."""


class GuardError(RuntimeError):
    """Non è certo che Pd suoni solo nel sink nullo: la prova si ferma."""


class GuardNotReady(GuardError):
    """Pd non ha ancora nodi o collegamenti: a Pd appena avviato si riprova, poi è un errore."""


class GuardViolation(GuardError):
    """Pd è collegato a qualcosa che non è il sink nullo."""


# ---------------------------------------------------------------- memoria e /proc


@dataclass(frozen=True)
class ProcMemory:
    rss_kb: int
    hwm_kb: int

    @property
    def rss_mb(self) -> float:
        return self.rss_kb / 1024

    @property
    def hwm_mb(self) -> float:
        return self.hwm_kb / 1024


def _kb_field(text: str, name: str) -> int:
    found = re.search(rf"^{name}:\s+(\d+)\s*kB", text, re.MULTILINE)
    if found is None:
        raise ValueError(f"{name} non c'è nel testo letto")
    return int(found[1])


def parse_proc_status(text: str) -> ProcMemory:
    """VmRSS e VmHWM (kB) da `/proc/<pid>/status`."""
    return ProcMemory(_kb_field(text, "VmRSS"), _kb_field(text, "VmHWM"))


def read_proc_memory(pid: int) -> ProcMemory:
    return parse_proc_status(Path(f"/proc/{pid}/status").read_text())


def parse_mem_available_kb(text: str) -> int:
    return _kb_field(text, "MemAvailable")


def require_free_ram(minimum_mb: int, meminfo: str | None = None) -> None:
    """Rifiuta di partire con meno di `minimum_mb` MB disponibili: il banco carica brani interi."""
    text = meminfo if meminfo is not None else Path("/proc/meminfo").read_text()
    available_mb = parse_mem_available_kb(text) // 1024
    if available_mb < minimum_mb:
        raise NotEnoughRam(
            f"RAM disponibile {available_mb} MB, sotto il minimo di {minimum_mb} MB: "
            "chiudi qualcosa o abbassa --ram-minima-mb"
        )


# ---------------------------------------------------------------- durate e WAV di prova


def plan_durations(text: str) -> list[float]:
    """Le durate in minuti da «3, 6,12»: ordinate, senza doppioni, finite e positive."""
    values = [part.strip() for part in text.split(",") if part.strip()]
    if not values:
        raise ValueError("nessuna durata indicata")
    minutes = set()
    for value in values:
        number = float(value)  # «x» solleva ValueError
        if not math.isfinite(number) or number <= 0:
            raise ValueError(f"durata non valida: {value!r}")
        minutes.add(number)
    return sorted(minutes)


@dataclass(frozen=True)
class WavSpec:
    seconds: int
    rate: int

    @property
    def frames(self) -> int:
        return self.seconds * self.rate

    @property
    def minutes(self) -> float:
        return self.seconds / 60

    @property
    def name(self) -> str:
        return f"tono-{self.rate}-{self.seconds}s.wav"


def plan_wavs(
    durations: list[float], long_minutes: float, short_seconds: int, rate: int
) -> list[WavSpec]:
    """I WAV da avere: ogni durata, il brano lungo e quello corto, una volta sola, dal più breve."""
    seconds = {max(1, round(m * 60)) for m in [*durations, long_minutes]}
    seconds.add(short_seconds)
    return [WavSpec(s, rate) for s in sorted(seconds)]


def ensure_wav(spec: WavSpec, directory: Path) -> Path:
    """Il WAV di `spec` in `directory`; se manca (o è troncato) lo scrive a blocchi di un secondo.

    Il secondo di tono è `write_sine_wav` di `pdharness`; la frequenza è `rate / 100`, quindi il
    blocco chiude in fase e le ripetizioni sono una sinusoide continua. Si scrive in un file
    `.part` e si rinomina: una prova interrotta non lascia un file che sembra buono."""
    path = directory / spec.name
    if path.is_file() and path.stat().st_size == 44 + spec.frames * 4:
        return path
    directory.mkdir(parents=True, exist_ok=True)
    block_path = directory / f".blocco-{spec.rate}.wav"
    write_sine_wav(block_path, spec.rate, spec.rate, spec.rate / 100, AMPLITUDE)
    with wave.open(str(block_path), "rb") as block_file:
        block = block_file.readframes(block_file.getnframes())
    block_path.unlink()
    part = path.with_name(path.name + ".part")
    try:
        with wave.open(str(part), "wb") as out:
            out.setnchannels(2)
            out.setsampwidth(2)
            out.setframerate(spec.rate)
            for _ in range(spec.seconds):
                out.writeframes(block)
        part.replace(path)
    finally:
        part.unlink(missing_ok=True)
    return path


# ---------------------------------------------------------------- riga di comando di Pd


def pd_command(
    mode: str,
    pd: Path,
    port: int,
    patch: Path,
    rate: int,
    audiobuf_ms: int | None = None,
    output: int | None = None,
    nrt: bool = False,
) -> list[str]:
    """La riga di comando di Pd: quella dell'app (`EngineConfig.command_line`) con due differenze.

    - `memoria`: `-nosound` (sinonimo di `-noaudio`): nessun dispositivo audio.
    - `audio`: il PCM ALSA `pipewire` al posto di `default`, scelto per numero (`output`, dal suo
      elenco) e `-noprefs`; senza `-audiooutdev` Pd aprirebbe la prima scheda vera. `nrt`
      aggiunge `-nrt` (Pd senza priorità di tempo reale; solo `audio`)."""
    if mode not in ("memoria", "audio"):
        raise ValueError(f"modalità sconosciuta: {mode!r}")
    config = EngineConfig(
        pd_path=pd,
        port=port,
        rate=rate,
        audiobuf_ms=audiobuf_ms,
        no_audio=mode == "memoria",
        patch=patch,
    )
    if mode == "memoria":
        line = config.command_line(pd, port, None, patch)
        return ["-nosound" if arg == "-noaudio" else arg for arg in line]
    if output is None:
        raise ValueError("serve il numero dell'uscita ALSA «pipewire»: Pd non parte senza")
    line = config.command_line(pd, port, output, patch)
    if "-alsaadd" not in line or "-audiooutdev" not in line:
        raise ValueError("la modalità audio è solo per Linux con ALSA")
    line[line.index("-alsaadd") + 1] = ALSA_PIPEWIRE
    line.insert(1, "-noprefs")
    if nrt:
        line.insert(1, "-nrt")
    return line


@dataclass(frozen=True)
class BenchConfig(EngineConfig):
    """`EngineConfig` con la riga di comando del banco; `no_audio` sceglie la modalità."""

    nrt: bool = False  # `-nrt`: Pd senza SCHED_FIFO (solo modalità audio)

    def command_line(
        self, pd: Path, port: int, output: int | None = None, patch: Path | None = None
    ) -> list[str]:
        return pd_command(
            "memoria" if self.no_audio else "audio",
            pd,
            port,
            patch or self.patch,
            self.rate,
            self.audiobuf_ms,
            output,
            self.nrt,
        )


def pipewire_target_env(sink: str) -> dict[str, str]:
    """Le variabili che dicono al plugin ALSA di PipeWire dove collegarsi: `PIPEWIRE_NODE` è il
    nodo di destinazione; con `PIPEWIRE_PROPS` il flusso non si ricollega altrove se il nodo
    sparisce."""
    return {
        "PIPEWIRE_NODE": sink,
        "PIPEWIRE_PROPS": "{ node.dont-reconnect=true node.dont-fallback=true }",
    }


@contextlib.contextmanager
def temporary_env(values: Mapping[str, str]) -> Iterator[None]:
    """Le variabili d'ambiente valgono solo dentro il blocco: i processi avviati lì le ereditano."""
    previous = {key: os.environ.get(key) for key in values}
    os.environ.update(values)
    try:
        yield
    finally:
        for key, old in previous.items():
            if old is None:
                os.environ.pop(key, None)
            else:
                os.environ[key] = old


def list_pipewire_devices(pd: Path, timeout: float = 15.0) -> str:
    """L'elenco delle uscite di Pd con il PCM `pipewire` aggiunto (`-listdev`, non apre l'audio)."""
    line = [
        str(pd),
        "-nogui",
        "-noaudio",
        "-stderr",
        "-alsa",
        "-alsaadd",
        ALSA_PIPEWIRE,
        "-listdev",
        "-send",
        "pd quit",
    ]
    result = subprocess.run(line, capture_output=True, text=True, timeout=timeout, check=False)
    return result.stdout + result.stderr


@contextlib.contextmanager
def engine_on_pipewire(listing: str) -> Iterator[None]:
    """Il motore sceglie l'uscita `pipewire` nell'elenco preso prima, non il sink predefinito di
    sistema (le cuffie): stesso meccanismo di `tests/engine/blackhole.py`. Vale per `start`."""
    with (
        mock.patch.object(process, "default_output_name", lambda: ALSA_PIPEWIRE),
        mock.patch.object(process, "list_devices", lambda *args, **kwargs: listing),
    ):
        yield


# ---------------------------------------------------------------- comandi esterni e sink nullo


def run_text(args: list[str]) -> str:
    """Un comando di sistema (`pactl`, `pw-link`, `pw-dump`): stdout, o un'eccezione."""
    result = subprocess.run(
        args, capture_output=True, text=True, timeout=PROC_TIMEOUT_S, check=True
    )
    return result.stdout


@contextlib.contextmanager
def exit_on_signals() -> Iterator[None]:
    """SIGTERM, SIGHUP e SIGINT escono con `SystemExit`, così `finally` e `__exit__` girano:
    senza, SIGTERM ucciderebbe lo script lasciando il sink nullo."""

    def handler(signum: int, frame: object) -> None:
        raise SystemExit(128 + signum)

    signals = (signal.SIGTERM, signal.SIGHUP, signal.SIGINT)
    previous = {number: signal.signal(number, handler) for number in signals}
    try:
        yield
    finally:
        for number, old in previous.items():
            signal.signal(number, old)


class NullSink:
    """Un sink nullo di PipeWire (modulo `module-null-sink` di pulse), rimosso sempre in uscita.

    Se dopo il caricamento il sink predefinito è cambiato, si rimette quello di prima (anche
    all'uscita). Un sink con lo stesso nome già presente (prova interrotta male) fa rifiutare
    la partenza: il server lo rinominerebbe e `PIPEWIRE_NODE` punterebbe al sink sbagliato."""

    def __init__(self, run: Callable[[list[str]], str] = run_text, name: str = SINK_NAME) -> None:
        self._run = run
        self.name = name
        self._previous: str | None = None
        self._module: str | None = None

    def _default(self) -> str | None:
        return self._run(["pactl", "get-default-sink"]).strip() or None

    def _sink_names(self) -> set[str]:
        rows = self._run(["pactl", "list", "short", "sinks"]).splitlines()
        return {row.split("\t")[1] for row in rows if row.count("\t") >= 1}

    def _restore_default(self) -> None:
        if self._previous and self._default() != self._previous:
            self._run(["pactl", "set-default-sink", self._previous])

    def __enter__(self) -> NullSink:
        self._previous = self._default()
        if self.name in self._sink_names():
            raise SinkError(
                f"esiste già un sink {self.name}: toglilo con `pactl list short modules` "
                "e `pactl unload-module <id>`"
            )
        out = self._run(
            [
                "pactl",
                "load-module",
                "module-null-sink",
                f"sink_name={self.name}",
                "sink_properties=device.description=Bardloop-muto",
                "channels=2",
            ]
        ).strip()
        if not out.isdigit():
            raise SinkError(f"pactl load-module ha risposto {out!r}, non un id di modulo")
        self._module = out
        try:
            if self.name not in self._sink_names():
                raise SinkError(f"il sink {self.name} non compare tra i sink dopo il caricamento")
            self._restore_default()
        except BaseException:
            self._unload()
            raise
        return self

    def _unload(self) -> None:
        module, self._module = self._module, None
        if module is None:
            return
        try:
            self._run(["pactl", "unload-module", module])
            self._restore_default()
        except (OSError, subprocess.SubprocessError) as error:
            logger.error(
                "NON riesco a rimuovere il sink %s (modulo %s): fallo a mano con "
                "`pactl unload-module %s` (%s)",
                self.name,
                module,
                module,
                error,
            )

    def __exit__(
        self,
        exc_type: type[BaseException] | None,
        exc: BaseException | None,
        traceback: TracebackType | None,
    ) -> None:
        self._unload()


# ---------------------------------------------------------------- la guardia


@dataclass(frozen=True)
class Link:
    source: str  # porta d'uscita, «nodo:porta»
    target: str  # porta d'ingresso


_LINK_LINE = re.compile(r"^\s*(?:\d+\s+)?\|(->|<-)\s+(?:\d+\s+)?(\S.*?)\s*$")
_PORT_ID = re.compile(r"^\d+\s+")


def parse_pw_links(text: str) -> list[Link]:
    """I collegamenti da `pw-link -l` (anche con `-I`): ogni porta, poi i suoi collegamenti
    indentati, `|->` verso un ingresso, `|<-` da un'uscita. Ogni collegamento compare ai due capi:
    qui una volta sola."""
    links: dict[Link, None] = {}
    port = ""
    for raw in text.splitlines():
        if not raw.strip():
            continue
        found = _LINK_LINE.match(raw)
        if found is None:
            port = _PORT_ID.sub("", raw.strip())
            continue
        other = found[2]
        link = Link(port, other) if found[1] == "->" else Link(other, port)
        links[link] = None
    return list(links)


def node_of(port: str) -> str:
    """Il nodo di una porta «nodo:porta»."""
    return port.rpartition(":")[0]


def pd_node_names(dump: str, pid: int) -> set[str]:
    """I nomi dei nodi di PipeWire creati dal processo `pid`, da `pw-dump`. Nome, soprannome e
    descrizione: più nomi vogliono dire una guardia più severa, mai meno.

    Il plugin ALSA di PipeWire mette il pid sul Client e dà al Node solo `client.id`: un nodo è
    di `pid` se lo dice lui o se lo dice il suo Client."""
    objects = json.loads(dump)

    def props_of(obj: dict[str, Any]) -> dict[str, Any]:
        return (obj.get("info") or {}).get("props") or {}

    def of_pid(props: dict[str, Any]) -> bool:
        return str(props.get("application.process.id")) == str(pid)

    clients = {
        str(obj.get("id"))
        for obj in objects
        if obj.get("type") == "PipeWire:Interface:Client" and of_pid(props_of(obj))
    }
    names: set[str] = set()
    for obj in objects:
        if obj.get("type") != "PipeWire:Interface:Node":
            continue
        props = props_of(obj)
        if not of_pid(props) and str(props.get("client.id")) not in clients:
            continue
        names.update(
            str(props[key])
            for key in ("node.name", "node.nick", "node.description")
            if key in props
        )
    return names


def check_guard(links: list[Link], pd_nodes: set[str], sink: str, label: str = "Pd") -> None:
    """Le uscite di Pd (o di un altro processo, `label`) devono essere collegate al `sink` e a
    nient'altro.

    - nessun nodo di Pd, o nessun suo collegamento: `GuardNotReady` (Pd può non aver finito di
      aprire l'uscita; a prova avviata è comunque un errore);
    - collegato anche ad altro: `GuardViolation`."""
    if not pd_nodes:
        raise GuardNotReady(f"{label} non ha nodi in PipeWire")
    mine = [link for link in links if node_of(link.source) in pd_nodes]
    if not mine:
        raise GuardNotReady(
            f"le uscite di {label} ({', '.join(sorted(pd_nodes))}) non sono collegate"
        )
    others = sorted({node_of(link.target) for link in mine} - {sink})
    if others:
        raise GuardViolation(f"{label} è collegato anche a {', '.join(others)}, non solo a {sink}")


def kill_process(pid: int) -> None:
    with contextlib.suppress(ProcessLookupError):
        os.kill(pid, signal.SIGKILL)


class PipewireGuard:
    """Controlla che Pd (processo `pid`; o un altro processo, `label`) suoni solo dentro `sink`.

    `verify` è un controllo; `wait_ready` aspetta che Pd abbia l'uscita collegata; `start_watch`
    lo ripete ogni `interval` s in un thread e, se fallisce, uccide Pd (`kill`) e ricorda l'errore.
    Se `pw-link` o `pw-dump` non rispondono il risultato è un errore: mai «nessun problema»."""

    def __init__(
        self,
        pid: int,
        sink: str,
        run: Callable[[list[str]], str] = run_text,
        interval: float = GUARD_INTERVAL_S,
        kill: Callable[[int], None] = kill_process,
        label: str = "Pd",
    ) -> None:
        self.pid = pid
        self.sink = sink
        self.label = label
        self._run = run
        self._interval = interval
        self._kill = kill
        self.tripped = threading.Event()
        self.error: GuardError | None = None
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None

    def verify(self) -> None:
        try:
            links = parse_pw_links(self._run(["pw-link", "-l"]))
            nodes = pd_node_names(self._run(["pw-dump"]), self.pid)
        except (OSError, subprocess.SubprocessError, ValueError) as error:
            raise GuardError(
                f"non riesco a verificare i collegamenti di {self.label}: {error}"
            ) from error
        check_guard(links, nodes, self.sink, self.label)

    def wait_ready(self, timeout: float, poll: float = 0.25) -> None:
        deadline = time.monotonic() + timeout
        while True:
            try:
                return self.verify()
            except GuardNotReady:
                if time.monotonic() >= deadline:
                    raise
                time.sleep(poll)

    def start_watch(self) -> None:
        self._thread = threading.Thread(target=self._watch, daemon=True)
        self._thread.start()

    def _watch(self) -> None:
        while not self._stop.wait(self._interval):
            try:
                self.verify()
            except GuardError as error:
                self.error = error
                self.tripped.set()
                self._kill(self.pid)
                return

    def stop_watch(self) -> None:
        self._stop.set()
        if self._thread is not None:
            self._thread.join(timeout=PROC_TIMEOUT_S * 2)

    def raise_if_tripped(self) -> None:
        if self.error is not None:
            raise self.error


class GuardedEngine(Engine):
    """Il motore che manda comandi solo con la guardia attiva e verificata ogni volta."""

    def __init__(self, config: EngineConfig, on_event: Callable[[Event], None]) -> None:
        super().__init__(config, on_event)
        self.guard: PipewireGuard | None = None

    async def send(self, *commands: Command) -> None:
        if self.guard is None:
            raise GuardError("la guardia non è attiva: nessun comando a Pd")
        await asyncio.to_thread(self.guard.verify)
        await super().send(*commands)


# ---------------------------------------------------------------- generatore di tono (`tono`)


def generator_command(sink: str, rate: int, buffer_ms: int) -> list[str]:
    """`pw-cat` in riproduzione: PCM grezzo s16 stereo da stdin, solo verso il nodo `sink`.

    `--target` dà il nodo; `node.dont-fallback` e `node.dont-reconnect` impediscono che il flusso
    finisca altrove (le cuffie) se il nodo non c'è o sparisce; `--latency` è il «buffer» di questo
    scenario. Mai l'uscita predefinita."""
    props = f"{{ node.name={GENERATOR_NODE} node.dont-reconnect=true node.dont-fallback=true }}"
    return [
        "pw-cat",
        "-p",
        "--raw",
        "--target",
        sink,
        "--latency",
        f"{buffer_ms}ms",
        "-P",
        props,
        "--rate",
        str(rate),
        "--channels",
        "2",
        "--format",
        "s16",
        "-",
    ]


def tone_block(rate: int, seconds: float) -> bytes:
    """Il tono del banco (sinusoide a `rate / 100` Hz, ampiezza `AMPLITUDE`) come PCM s16 stereo
    little endian. Un periodo è `rate / 100` campioni: blocchi di durata intera in periodi si
    accodano in fase."""
    if rate % 100:
        raise ValueError(f"la frequenza {rate} Hz non è un multiplo di 100")
    period = rate // 100
    one = [
        round(AMPLITUDE * FULL_SCALE * math.sin(2 * math.pi * i / period)) for i in range(period)
    ]
    frames = round(seconds * rate)
    mono = array("h", one * (frames // period + 1))[:frames]
    stereo = array("h", bytes(4 * frames))
    stereo[0::2] = mono
    stereo[1::2] = mono
    if sys.byteorder == "big":
        stereo.byteswap()
    return stereo.tobytes()


class ToneGenerator:
    """Un generatore di tono senza Pd: `pw-cat` che legge PCM da stdin, con la stessa guardia.

    Prima di ogni tono c'è la guardia: `start` avvia `pw-cat`, gli scrive solo silenzio, aspetta
    che sia collegato SOLO al sink nullo (`PipewireGuard.wait_ready`) e solo allora `play` scrive
    il tono. Se la guardia fallisce `pw-cat` si uccide; durante `play` la guardia si ripete ogni
    `interval` s e un errore ferma la scrittura."""

    def __init__(
        self,
        sink: str,
        rate: int,
        buffer_ms: int,
        popen: Callable[..., Any] = subprocess.Popen,
        run: Callable[[list[str]], str] = run_text,
        kill: Callable[[int], None] = kill_process,
        clock: Callable[[], float] = time.monotonic,
        sleep: Callable[[float], None] = time.sleep,
        interval: float = GUARD_INTERVAL_S,
    ) -> None:
        self.sink = sink
        self.rate = rate
        self.buffer_ms = buffer_ms
        self._popen = popen
        self._run = run
        self._kill = kill
        self._clock = clock
        self._sleep = sleep
        self._interval = interval
        self._proc: Any = None
        self._verified = False
        self.guard: PipewireGuard | None = None

    @property
    def pid(self) -> int:
        assert self._proc is not None
        return int(self._proc.pid)

    def start(self, ready_timeout: float) -> None:
        """Avvia `pw-cat`, scrive solo silenzio e aspetta la guardia; se non passa lo uccide."""
        self._proc = self._popen(
            generator_command(self.sink, self.rate, self.buffer_ms),
            stdin=subprocess.PIPE,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
        with contextlib.suppress(AttributeError, OSError, ValueError):
            import fcntl  # solo POSIX: dentro la funzione (tests/test_portabilita.py)

            fcntl.fcntl(self._proc.stdin.fileno(), fcntl.F_SETPIPE_SZ, GENERATOR_PIPE_BYTES)
        self.guard = PipewireGuard(
            self.pid,
            self.sink,
            self._run,
            self._interval,
            self._kill,
            label="il generatore di tono",
        )
        try:
            self._write(bytes(4 * round(GENERATOR_SILENCE_S * self.rate)))
            self.guard.wait_ready(ready_timeout)
        except BaseException:
            self._kill(self.pid)
            raise
        self.guard.start_watch()
        self._verified = True

    def _write(self, data: bytes) -> None:
        self._proc.stdin.write(data)
        self._proc.stdin.flush()

    def play(self, seconds: float) -> None:
        """Scrive `seconds` di tono, tenendosi `GENERATOR_AHEAD_S` in anticipo sull'orologio, poi
        chiude stdin: `pw-cat` finisce il tono e termina. Senza `start` verificato, nessun
        campione."""
        if not self._verified or self.guard is None:
            raise GuardError("la guardia non ha verificato il generatore: nessun campione")
        block = tone_block(self.rate, GENERATOR_BLOCK_S)
        started = self._clock()
        written = 0.0
        while written < seconds:
            self.guard.raise_if_tripped()
            ahead = written - (self._clock() - started)
            if ahead > GENERATOR_AHEAD_S:
                self._sleep(ahead - GENERATOR_AHEAD_S)
                continue
            piece = min(GENERATOR_BLOCK_S, seconds - written)
            self._write(block[: 4 * round(piece * self.rate)])
            written += piece
        self.guard.raise_if_tripped()
        self._proc.stdin.close()

    def stop(self) -> None:
        """Ferma la guardia, chiude stdin e aspetta `pw-cat`; se non finisce lo uccide."""
        if self.guard is not None:
            self.guard.stop_watch()
        if self._proc is None:
            return
        with contextlib.suppress(OSError, ValueError):
            self._proc.stdin.close()
        try:
            self._proc.wait(timeout=PROC_TIMEOUT_S)
        except subprocess.TimeoutExpired:
            self._proc.kill()
            self._proc.wait()


# ---------------------------------------------------------------- sessione di Pd


class Session:
    """Un motore in esecuzione e i suoi eventi di caricamento, con il tempo di arrivo."""

    def __init__(self, config: EngineConfig, engine_cls: type[Engine] = Engine) -> None:
        self._loads: asyncio.Queue[tuple[float, Loaded | LoadFailed]] = asyncio.Queue()
        self.audio_lost = 0
        self.engine = engine_cls(config, self._on_event)

    def _on_event(self, event: Event) -> None:
        if isinstance(event, Loaded | LoadFailed):
            self._loads.put_nowait((time.perf_counter(), event))
        elif isinstance(event, AudioLost):
            self.audio_lost += 1

    @property
    def pid(self) -> int:
        assert self.engine.pid is not None
        return self.engine.pid

    async def load(self, deck: int, path: Path, timeout: float) -> tuple[float, Loaded]:
        """Il tempo (ms) dal comando `carica` all'evento `caricato`, e l'evento."""
        while not self._loads.empty():
            self._loads.get_nowait()
        start = time.perf_counter()
        await self.engine.send(Load(deck, path))
        try:
            async with asyncio.timeout(timeout):
                while True:
                    arrived, event = await self._loads.get()
                    if event.deck != deck:
                        continue
                    if isinstance(event, LoadFailed):
                        raise LoadError(f"deck {deck}: Pd non ha caricato {path.name}")
                    return (arrived - start) * 1000, event
        except TimeoutError:
            raise LoadError(
                f"deck {deck}: {path.name} non caricato entro {timeout:.0f} s"
            ) from None


@contextlib.asynccontextmanager
async def running_engine(config: EngineConfig) -> AsyncIterator[Session]:
    session = Session(config)
    await session.engine.start()
    try:
        yield session
    finally:
        await session.engine.stop()


# ---------------------------------------------------------------- modalità memoria


@dataclass(frozen=True)
class MemoryPlan:
    durations_min: list[float]
    long_minutes: float = DEFAULT_LONG_MINUTES
    short_seconds: int = DEFAULT_SHORT_SECONDS


@dataclass(frozen=True)
class MemoryRow:
    scenario: str  # singolo, dopo-corto, due-deck
    deck: int
    minutes: float
    frames: int
    load_ms: float
    rss_before_kb: int
    hwm_before_kb: int
    rss_after_kb: int
    hwm_after_kb: int


async def measure_load(
    session: Session, scenario: str, deck: int, path: Path, rate: int, timeout: float
) -> MemoryRow:
    before = read_proc_memory(session.pid)
    load_ms, loaded = await session.load(deck, path, timeout)
    await asyncio.sleep(SETTLE_S)
    after = read_proc_memory(session.pid)
    return MemoryRow(
        scenario,
        deck,
        round(loaded.frames / rate / 60, 2),
        loaded.frames,
        round(load_ms, 1),
        before.rss_kb,
        before.hwm_kb,
        after.rss_kb,
        after.hwm_kb,
    )


async def run_memory(
    pd: Path,
    wav_dir: Path,
    plan: MemoryPlan,
    rate: int = DEFAULT_RATE,
    timeout: float = LOAD_TIMEOUT_S,
    patch: Path = DEFAULT_PATCH,
    on_row: Callable[[MemoryRow], None] = lambda row: None,
) -> list[MemoryRow]:
    """Per ogni durata un Pd nuovo (`-nosound`): brano sul deck 0, poi il corto sullo stesso deck;
    infine un Pd nuovo col brano lungo su entrambi i deck."""
    config = BenchConfig(pd_path=pd, rate=rate, no_audio=True, patch=patch)
    short = ensure_wav(WavSpec(plan.short_seconds, rate), wav_dir)
    rows: list[MemoryRow] = []

    def add(row: MemoryRow) -> None:
        rows.append(row)
        on_row(row)

    for minutes in plan.durations_min:
        track = ensure_wav(WavSpec(max(1, round(minutes * 60)), rate), wav_dir)
        async with running_engine(config) as session:
            await asyncio.sleep(SETTLE_S)
            add(await measure_load(session, "singolo", 0, track, rate, timeout))
            add(await measure_load(session, "dopo-corto", 0, short, rate, timeout))
    long_track = ensure_wav(WavSpec(max(1, round(plan.long_minutes * 60)), rate), wav_dir)
    async with running_engine(config) as session:
        await asyncio.sleep(SETTLE_S)
        for deck in (0, 1):
            add(await measure_load(session, "due-deck", deck, long_track, rate, timeout))
    return rows


def write_csv(rows: Sequence[MemoryRow | AudioRow | PieceRow], path: Path) -> None:
    """Un CSV con le colonne delle righe (quello di `prova_audio_blackhole` conosce solo la sua)."""
    with path.open("w", newline="") as handle:
        writer = csv.writer(handle)
        writer.writerow([field.name for field in fields(rows[0])])
        writer.writerows(astuple(row) for row in rows)


def _mb(kb: int) -> str:
    return f"{kb / 1024:.1f}"


def format_memory_table(rows: list[MemoryRow]) -> str:
    """Tabella markdown: una riga per caricamento. «RSS Δ» è la variazione della RSS di Pd."""
    head = (
        "| scenario | deck | minuti | campioni | carica ms | RSS prima MB | HWM prima MB "
        "| RSS dopo MB | HWM dopo MB | RSS Δ MB |\n"
        "|---|---|---|---|---|---|---|---|---|---|"
    )
    lines = [
        f"| {r.scenario} | {r.deck} | {r.minutes} | {r.frames} | {r.load_ms} | "
        f"{_mb(r.rss_before_kb)} | {_mb(r.hwm_before_kb)} | {_mb(r.rss_after_kb)} | "
        f"{_mb(r.hwm_after_kb)} | {(r.rss_after_kb - r.rss_before_kb) / 1024:+.1f} |"
        for r in rows
    ]
    return "\n".join([head, *lines])


# ---------------------------------------------------------------- modalità pezzo


class PieceError(RuntimeError):
    """La patch di prova non ha dato i tempi attesi."""


@dataclass(frozen=True)
class PieceStats:
    count: int
    median_ms: float
    p95_ms: float
    max_ms: float


@dataclass(frozen=True)
class PieceRow:
    label: str  # per esempio la quota di CPU sotto cui è girata la prova
    k: int  # campioni per pezzo
    pieces: int
    median_ms: float
    p95_ms: float
    max_ms: float


def plan_chunk_sizes(text: str) -> list[int]:
    """I K (campioni per pezzo) da «96000, 48000»: interi positivi, senza doppioni, decrescenti."""
    values = [part.strip() for part in text.split(",") if part.strip()]
    if not values:
        raise ValueError("nessun K indicato")
    sizes = {int(value) for value in values}  # «x» e «1.5» sollevano ValueError
    if min(sizes) <= 0:
        raise ValueError(f"K non valido: {min(sizes)}")
    return sorted(sizes, reverse=True)


def piece_slots(frames: int, k: int) -> int:
    """Quanti pezzi interi stanno nel file: la tabella grande ne ha altrettanti, a rotazione."""
    slots = frames // k
    if slots < 1:
        raise ValueError(f"il file ({frames} campioni) non contiene un pezzo da {k} campioni")
    return slots


def piece_stats(times_ms: Sequence[float]) -> PieceStats:
    """Mediana, 95° percentile (rango più vicino: nessuna interpolazione) e massimo."""
    if not times_ms:
        raise ValueError("nessun tempo da riassumere")
    ordered = sorted(times_ms)
    p95 = ordered[math.ceil(0.95 * len(ordered)) - 1]
    return PieceStats(len(ordered), statistics.median(ordered), p95, ordered[-1])


_PIECE_LINE = re.compile(r"^pezzo: (\S+) (\d+)\s*$", re.MULTILINE)


def parse_piece_times(stderr: str, warmup: int) -> list[float]:
    """I ms dei pezzi dal log di Pd (`pezzo: <ms> <indice>`), senza i primi `warmup`."""
    return [float(ms) for ms, index in _PIECE_LINE.findall(stderr) if int(index) >= warmup]


def piece_patch(wav: Path, k: int, slots: int, total: int) -> str:
    """Una patch che ripete `total` volte lo schema di un pezzo di `carica` (`engine/deck.pd`):
    `soundfiler read -skip` di `k` campioni in `tL`/`tR`, poi `array get` e `array set` nelle
    tabelle grandi `L`/`R` (`slots` pezzi, a rotazione), un pezzo ogni 2 ms come il deck. Il tempo
    di ogni pezzo è `realtime` (ms di orologio): stampa `pezzo: <ms> <indice>`, poi `pd quit`."""
    if re.search(r"[\s;,$\\]", str(wav)):
        raise ValueError(f"percorso non adatto a un messaggio di Pd: {wav}")
    wide = slots * k
    lines = [
        "#N canvas 0 50 900 600 12;",
        "#X obj 10 10 loadbang;",  # 0
        "#X obj 10 40 delay 300;",  # 1
        "#X obj 10 70 t b b;",  # 2: a destra parte il cronometro, a sinistra il pezzo
        "#X obj 200 100 realtime;",  # 3
        "#X obj 10 100 f;",  # 4: indice del pezzo
        "#X obj 60 130 + 1;",  # 5
        f"#X obj 10 160 moses {total};",  # 6: da `total` in poi si esce
        "#X obj 10 190 t f f;",  # 7
        f"#X obj 10 220 mod {slots};",  # 8
        f"#X obj 10 250 * {k};",  # 9: inizio del pezzo nel file e nella tabella grande
        "#X obj 10 280 t f f f;",  # 10
        f"#X msg 10 310 read -skip \\$1 {wav} tL tR;",  # 11
        "#X obj 10 340 soundfiler;",  # 12
        "#X obj 10 370 t b b b;",  # 13
        "#X obj 300 400 array get tL 0;",  # 14
        "#X obj 300 430 array set L;",  # 15
        "#X obj 500 400 array get tR 0;",  # 16
        "#X obj 500 430 array set R;",  # 17
        "#X obj 200 460 pack f f;",  # 18
        "#X obj 200 490 t l l;",  # 19
        "#X obj 300 520 print pezzo;",  # 20
        "#X obj 100 520 delay 2;",  # 21
        "#X msg 600 190 \\; pd quit;",  # 22
        f"#X obj 700 10 table tL {k};",  # 23
        f"#X obj 700 40 table tR {k};",  # 24
        f"#X obj 700 70 table L {wide};",  # 25
        f"#X obj 700 100 table R {wide};",  # 26
    ]
    wires = [
        (0, 0, 1, 0),
        (1, 0, 2, 0),
        (2, 1, 3, 0),
        (2, 0, 4, 0),
        (4, 0, 5, 0),
        (5, 0, 4, 1),
        (4, 0, 6, 0),
        (6, 0, 7, 0),
        (6, 1, 22, 0),
        (7, 1, 18, 1),
        (7, 0, 8, 0),
        (8, 0, 9, 0),
        (9, 0, 10, 0),
        (10, 2, 17, 1),
        (10, 1, 15, 1),
        (10, 0, 11, 0),
        (11, 0, 12, 0),
        (12, 0, 13, 0),
        (13, 2, 14, 0),
        (14, 0, 15, 0),
        (13, 1, 16, 0),
        (16, 0, 17, 0),
        (13, 0, 3, 1),
        (3, 0, 18, 0),
        (18, 0, 19, 0),
        (19, 1, 20, 0),
        (19, 0, 21, 0),
        (21, 0, 2, 0),
    ]
    lines += [f"#X connect {a} {b} {c} {d};" for a, b, c, d in wires]
    return "\n".join(lines) + "\n"


def piece_command(pd: Path, patch: Path, rate: int) -> list[str]:
    """Pd senza dispositivi audio e senza `-batch`: lo scheduler segue il tempo reale, che è ciò
    che `realtime` misura (e ciò che sente il thread di Pd nell'app).

    `-nrt`: di default Pd si mette in SCHED_FIFO se può, e un thread FIFO sfugge a `CPUQuota`
    (cpu.max vale solo per lo scheduler normale): la prova sotto quota misurerebbe come senza.
    Su un PC senza il permesso (`ulimit -r` 0) Pd gira già a priorità normale."""
    return [
        str(pd),
        "-nogui",
        "-nosound",
        "-nrt",
        "-noprefs",
        "-stderr",
        "-r",
        str(rate),
        str(patch),
    ]


def run_pieces(
    pd: Path,
    wav: Path,
    out_dir: Path,
    k: int,
    pieces: int,
    warmup: int,
    rate: int = DEFAULT_RATE,
    timeout: float = LOAD_TIMEOUT_S,
) -> list[float]:
    """I ms di `pieces` pezzi da `k` campioni, dopo `warmup` pezzi scartati (a regime le pagine
    della tabella grande sono già toccate, come nel deck dove si alloca una volta sola)."""
    slots = piece_slots(soundfile.info(wav).frames, k)
    out_dir.mkdir(parents=True, exist_ok=True)
    patch = out_dir / f"pezzo-{k}.pd"
    patch.write_text(piece_patch(wav, k, slots, warmup + pieces))
    result = subprocess.run(
        piece_command(pd, patch, rate),
        capture_output=True,
        text=True,
        timeout=timeout,
        check=False,
    )
    times = parse_piece_times(result.stderr, warmup)
    if len(times) != pieces:
        tail = result.stderr.strip().splitlines()[-5:]
        raise PieceError(f"K={k}: attesi {pieces} tempi, letti {len(times)}; Pd: {tail}")
    return times


def format_piece_table(rows: list[PieceRow]) -> str:
    head = "| quota | K | pezzi | mediana ms | p95 ms | max ms |\n|---|---|---|---|---|---|"
    lines = [
        f"| {r.label} | {r.k} | {r.pieces} | {r.median_ms:.2f} | {r.p95_ms:.2f} | {r.max_ms:.2f} |"
        for r in rows
    ]
    return "\n".join([head, *lines])


# ---------------------------------------------------------------- modalità audio


def plan_scenarios(text: str) -> list[str]:
    """Gli scenari di `audio` da una lista «carica,suona,tono», nell'ordine dato, senza doppioni."""
    names = list(dict.fromkeys(part.strip() for part in text.split(",") if part.strip()))
    unknown = [name for name in names if name not in SCENARIOS]
    if not names or unknown:
        raise ValueError(
            f"scenari non validi {unknown or [text]}: i possibili sono {', '.join(SCENARIOS)}"
        )
    return names


def load_command(outside: bool) -> list[str]:
    """Un processo di carico, che occupa un core. `outside`: in uno scope di systemd suo (senza
    quota), non in quello dello script: la quota di CPU dello script non lo vede."""
    worker = [sys.executable, "-c", WORKER]
    return ["systemd-run", "--user", "--scope", "--quiet", *worker] if outside else worker


@contextlib.contextmanager
def external_cpu_load(workers: int) -> Iterator[list[int]]:
    """`workers` processi di carico fuori dallo scope dello script; si chiudono sempre alla fine.
    `systemd-run --scope` esegue il comando nello stesso processo: il pid è quello del carico."""
    procs = [subprocess.Popen(load_command(outside=True)) for _ in range(workers)]
    try:
        yield [proc.pid for proc in procs]
    finally:
        for proc in procs:
            proc.terminate()
        for proc in procs:
            try:
                proc.wait(timeout=3)
            except subprocess.TimeoutExpired:
                proc.kill()
                proc.wait()


@dataclass(frozen=True)
class CpuStat:
    """I contatori di throttling di un cgroup (`cpu.stat`)."""

    periods: int
    throttled: int
    throttled_ms: float


def parse_cpu_stat(text: str) -> CpuStat:
    values = {
        parts[0]: int(parts[1])
        for line in text.splitlines()
        if len(parts := line.split()) == 2 and parts[1].isdigit()
    }
    return CpuStat(
        values.get("nr_periods", 0),
        values.get("nr_throttled", 0),
        values.get("throttled_usec", 0) / 1000,
    )


def cpu_stat_path(proc_cgroup: str) -> Path | None:
    """Il `cpu.stat` del cgroup di un processo da `/proc/<pid>/cgroup` (solo cgroup v2)."""
    for line in proc_cgroup.splitlines():
        if line.startswith("0::"):
            return Path("/sys/fs/cgroup") / line[3:].lstrip("/") / "cpu.stat"
    return None


def read_cpu_stat() -> CpuStat | None:
    """Il throttling del cgroup di questo script (lo scope di `systemd-run`); `None` se non c'è."""
    try:
        path = cpu_stat_path(Path("/proc/self/cgroup").read_text())
        return None if path is None else parse_cpu_stat(path.read_text())
    except OSError:
        return None


def throttling_since(before: CpuStat | None) -> tuple[int, float]:
    """Periodi con throttling e ms fermi, dal momento di `before`."""
    after = read_cpu_stat()
    if before is None or after is None:
        return 0, 0.0
    return after.throttled - before.throttled, round(after.throttled_ms - before.throttled_ms, 1)


def policy_name(policy: int) -> str:
    """Il nome di una politica di scheduling, senza il flag `SCHED_RESET_ON_FORK`."""
    names = {
        os.SCHED_OTHER: "SCHED_OTHER",
        os.SCHED_FIFO: "SCHED_FIFO",
        os.SCHED_RR: "SCHED_RR",
        os.SCHED_BATCH: "SCHED_BATCH",
        os.SCHED_IDLE: "SCHED_IDLE",
    }
    return names.get(policy & ~os.SCHED_RESET_ON_FORK, str(policy))


def sched_policies(pid: int) -> str:
    """Le politiche di scheduling dei thread di `pid` («SCHED_FIFO+SCHED_OTHER»): sapere se Pd
    gira in tempo reale (e allora sfugge a `CPUQuota`)."""
    found: set[str] = set()
    try:
        for task in Path(f"/proc/{pid}/task").iterdir():
            found.add(policy_name(os.sched_getscheduler(int(task.name))))
    except (OSError, ValueError):
        pass
    return "+".join(sorted(found))


@dataclass(frozen=True)
class AudioSpec:
    rate: int
    buffer_ms: int
    load: int  # processi che occupano un core ciascuno
    seconds: float  # almeno così a lungo dal comando di caricamento del deck 1
    scenario: str = "carica"  # carica, suona o tono (vedi SCENARIOS)
    nrt: bool = False  # Pd con `-nrt`
    outside: bool = False  # carico fuori dallo scope dello script

    @property
    def tag(self) -> str:
        """Il nome della prova nei file."""
        nrt = "-nrt" if self.nrt else ""
        outside = "-fuori" if self.outside else ""
        return f"{self.scenario}-{self.rate}-{self.buffer_ms}ms-carico{self.load}{nrt}{outside}"


@dataclass(frozen=True)
class AudioRow:
    rate: int
    buffer_ms: int
    load: int
    load_ms: float  # caricamento del brano lungo sul deck 1 mentre il deck 0 suona
    events: int | None  # None: nessun tono nella registrazione
    gaps: int | None
    jumps: int | None
    longest_gap_ms: float | None
    audio_lost: int
    note: str
    scenario: str = "carica"
    nrt: bool = False
    outside: bool = False
    throttled: int = 0  # periodi di CPUQuota con throttling durante la prova
    throttled_ms: float = 0.0  # ms di throttling del cgroup dello script
    jump_median_pct: float | None = None  # forza dei salti, % dell'ampiezza
    jump_max_pct: float | None = None
    policy: str = ""  # scheduling di Pd (o del generatore)


def format_audio_table(rows: list[AudioRow]) -> str:
    head = (
        "| Hz | buffer ms | carico | carica ms | eventi | buchi | salti | buco max ms "
        "| audio perso | note | scenario | nrt | fuori | throttling | throttling ms "
        "| salti mediana % | salti max % | scheduling |\n"
        "|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|"
    )
    lines = [
        f"| {r.rate} | {r.buffer_ms} | {r.load} | {r.load_ms} | {r.events} | {r.gaps} | {r.jumps} "
        f"| {r.longest_gap_ms} | {r.audio_lost} | {r.note or '-'} | {r.scenario} "
        f"| {'sì' if r.nrt else 'no'} | {'sì' if r.outside else 'no'} | {r.throttled} "
        f"| {r.throttled_ms} | {r.jump_median_pct} | {r.jump_max_pct} | {r.policy or '-'} |"
        for r in rows
    ]
    return "\n".join([head, *lines])


def start_recorder(sink: str, rate: int, recording: Path) -> subprocess.Popen[bytes]:
    """`pw-record` sul monitor del sink nullo (`stream.capture.sink`): WAV a 16 bit stereo."""
    log = recording.with_suffix(".log").open("wb")
    line = [
        "pw-record",
        "--target",
        sink,
        "-P",
        "{ stream.capture.sink=true }",
        "--rate",
        str(rate),
        "--channels",
        "2",
        "--format",
        "s16",
        str(recording),
    ]
    try:
        return subprocess.Popen(line, stdout=log, stderr=log)
    finally:
        log.close()


def stop_recorder(recorder: subprocess.Popen[bytes]) -> None:
    """SIGINT: `pw-record` chiude il file e scrive l'intestazione."""
    if recorder.poll() is None:
        recorder.send_signal(signal.SIGINT)
        try:
            recorder.wait(timeout=10)
        except subprocess.TimeoutExpired:
            recorder.kill()
            recorder.wait()


def load_processes(spec: AudioSpec) -> contextlib.AbstractContextManager[list[int]]:
    """I processi di carico di `spec`: nello scope dello script o, con `outside`, fuori."""
    return external_cpu_load(spec.load) if spec.outside else cpu_load(spec.load)


async def play_scenario(
    session: Session, spec: AudioSpec, tone: Path, long_track: Path, timeout: float
) -> float:
    """Il deck 0 suona il loop; dopo `TONE_LEAD_S` parte il carico e, nello scenario `carica`, il
    deck 1 carica il brano lungo (`suona`: nessun caricamento). Ritorna i ms di caricamento."""
    rate = spec.rate
    engine = session.engine
    await session.load(0, tone, timeout)
    await engine.send(
        LoopFade(0, LOOP_FADE_MS), SetLoop(0, rate, (1 + LOOP_S) * rate), Play(0, rate, 0)
    )
    await asyncio.sleep(TONE_LEAD_S)
    load_ms = 0.0
    with load_processes(spec):
        start = time.perf_counter()
        rest = spec.seconds
        if spec.scenario == "carica":
            load_ms, _ = await session.load(1, long_track, timeout)
            rest = max(spec.seconds - (time.perf_counter() - start), TONE_LEAD_S)
        await asyncio.sleep(rest)
    # fermarsi con una dissolvenza e restare acceso su silenzio, come la prova con BlackHole
    await engine.send(Stop(0, 50))
    await asyncio.sleep(1.5)
    return load_ms


async def run_audio_once(
    pd: Path,
    sink: str,
    listing: str,
    spec: AudioSpec,
    wav_dir: Path,
    long_track: Path,
    out_dir: Path,
    timeout: float,
    keep: bool = False,
) -> AudioRow:
    """Una prova: Pd sul sink nullo, guardia verificata PRIMA di ogni comando, registrazione,
    analisi. Se la guardia scatta solleva `GuardError`."""
    rate = spec.rate
    out_dir.mkdir(parents=True, exist_ok=True)
    tone = ensure_wav(WavSpec(2 + LOOP_S, rate), wav_dir)
    recording = out_dir / f"registrazione-{spec.tag}.wav"
    config = BenchConfig(
        pd_path=pd,
        rate=rate,
        audiobuf_ms=spec.buffer_ms,
        no_audio=False,
        patch=DEFAULT_PATCH,
        nrt=spec.nrt,
    )
    session = Session(config, GuardedEngine)
    engine = session.engine
    assert isinstance(engine, GuardedEngine)
    recorder = start_recorder(sink, rate, recording)
    guard: PipewireGuard | None = None
    load_ms = 0.0
    policy = ""
    cpu_before = read_cpu_stat()
    try:
        await asyncio.sleep(1.0)
        with engine_on_pipewire(listing), temporary_env(pipewire_target_env(sink)):
            await engine.start()
        try:
            guard = PipewireGuard(session.pid, sink)
            try:
                await asyncio.to_thread(guard.wait_ready, GUARD_READY_S)
            except GuardError as error:
                tail = engine._process.stderr_tail()[-5:]
                raise type(error)(f"{error}; Pd: {tail}") from error
            engine.guard = guard
            guard.start_watch()
            policy = sched_policies(session.pid)
            load_ms = await play_scenario(session, spec, tone, long_track, timeout)
        except BaseException as error:
            if guard is not None and guard.error is not None and error is not guard.error:
                raise guard.error from error
            raise
        finally:
            if guard is not None:
                guard.stop_watch()
    finally:
        await engine.stop()
        stop_recorder(recorder)
    if guard is not None:
        guard.raise_if_tripped()
    throttled, throttled_ms = throttling_since(cpu_before)
    return analyse_recording(
        spec,
        recording,
        out_dir,
        load_ms,
        session.audio_lost,
        keep=keep,
        throttled=throttled,
        throttled_ms=throttled_ms,
        policy=policy,
    )


async def run_tone_once(sink: str, spec: AudioSpec, out_dir: Path, keep: bool = False) -> AudioRow:
    """Scenario `tono`, senza Pd: `pw-cat` suona la stessa sinusoide sul sink nullo, con la
    guardia verificata PRIMA del primo campione di tono. Se la guardia scatta: `GuardError`."""
    out_dir.mkdir(parents=True, exist_ok=True)
    recording = out_dir / f"registrazione-{spec.tag}.wav"
    generator = ToneGenerator(sink, spec.rate, spec.buffer_ms)
    recorder = start_recorder(sink, spec.rate, recording)
    feeder: asyncio.Future[None] | None = None
    policy = ""
    cpu_before = read_cpu_stat()
    try:
        await asyncio.sleep(1.0)
        await asyncio.to_thread(generator.start, GUARD_READY_S)
        policy = sched_policies(generator.pid)
        feeder = asyncio.ensure_future(
            asyncio.to_thread(generator.play, TONE_LEAD_S + spec.seconds)
        )
        await asyncio.sleep(TONE_LEAD_S)
        with load_processes(spec):
            await asyncio.sleep(spec.seconds)
        await feeder
        await asyncio.sleep(1.5)
    finally:
        await asyncio.to_thread(generator.stop)
        if feeder is not None:
            await asyncio.gather(feeder, return_exceptions=True)
        stop_recorder(recorder)
    if generator.guard is not None:
        generator.guard.raise_if_tripped()
    throttled, throttled_ms = throttling_since(cpu_before)
    return analyse_recording(
        spec,
        recording,
        out_dir,
        0.0,
        0,
        keep=keep,
        throttled=throttled,
        throttled_ms=throttled_ms,
        policy=policy,
    )


def analyse_recording(
    spec: AudioSpec,
    recording: Path,
    out_dir: Path,
    load_ms: float,
    audio_lost: int,
    keep: bool = False,
    throttled: int = 0,
    throttled_ms: float = 0.0,
    policy: str = "",
) -> AudioRow:
    """Analizza la registrazione e la cancella (il disco è prezioso), salvo `keep`."""
    data, file_rate = soundfile.read(recording, dtype="float64")
    signal_ = data[:, 0] if data.ndim > 1 else data
    note = "" if file_rate == spec.rate else f"registrata a {file_rate} Hz"
    analysis: Analysis | None = None
    try:
        analysis = analyse(signal_, file_rate)
    except NoSignal as error:
        note = f"{note}; {error}".strip("; ")
    if analysis is not None and analysis.events:
        save_worst(analysis, signal_, out_dir / f"peggiori-{spec.tag}")
    if not keep:
        recording.unlink(missing_ok=True)  # restano CSV e tratti peggiori
    strengths = sorted(100 * jump.strength for jump in analysis.jumps) if analysis else []
    return AudioRow(
        spec.rate,
        spec.buffer_ms,
        spec.load,
        round(load_ms, 1),
        None if analysis is None else analysis.events,
        None if analysis is None else len(analysis.gaps),
        None if analysis is None else len(analysis.jumps),
        None if analysis is None else round(analysis.longest_gap_ms(), 1),
        audio_lost,
        note,
        spec.scenario,
        spec.nrt,
        spec.outside,
        throttled,
        throttled_ms,
        round(statistics.median(strengths), 1) if strengths else None,
        round(strengths[-1], 1) if strengths else None,
        policy,
    )


# ---------------------------------------------------------------- riga di comando


def ints(text: str) -> list[int]:
    return [int(part) for part in text.split(",") if part]


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    common = argparse.ArgumentParser(add_help=False)
    common.add_argument("--frequenza", type=int, default=DEFAULT_RATE)
    common.add_argument("--lungo", type=float, default=DEFAULT_LONG_MINUTES, help="minuti")
    common.add_argument("--uscita", type=Path, default=DEFAULT_OUT, help="cartella dei risultati")
    common.add_argument("--wav", type=Path, default=WAV_DIR, help="cartella dei WAV di prova")
    common.add_argument("--timeout", type=float, default=LOAD_TIMEOUT_S, help="secondi per brano")
    common.add_argument("--ram-minima-mb", type=int, default=MIN_AVAILABLE_MB)
    sub = parser.add_subparsers(dest="mode", required=True)
    memory = sub.add_parser("memoria", parents=[common], help="Pd -nosound: RAM e tempi")
    memory.add_argument("--durate", type=plan_durations, default=plan_durations(DEFAULT_DURATIONS))
    memory.add_argument("--corto", type=int, default=DEFAULT_SHORT_SECONDS, help="secondi")
    piece = sub.add_parser("pezzo", parents=[common], help="Pd -nosound: costo di un pezzo")
    piece.add_argument("--pezzi-k", type=plan_chunk_sizes, default=plan_chunk_sizes(DEFAULT_CHUNKS))
    piece.add_argument("--pezzi", type=int, default=DEFAULT_PIECES, help="pezzi misurati per K")
    piece.add_argument(
        "--riscaldamento", type=int, default=None, help="pezzi scartati (default: un giro)"
    )
    piece.add_argument("--etichetta", default="libero", help="nome della quota, per tabella e CSV")
    audio = sub.add_parser("audio", parents=[common], help="sink nullo PipeWire: buchi")
    audio.add_argument("--buffer", type=ints, default=[25, 80], help="-audiobuf, ms")
    audio.add_argument("--carichi", type=ints, default=[0, 2], help="processi di carico")
    audio.add_argument("--secondi", type=float, default=20.0, help="dal caricamento del deck 1")
    audio.add_argument(
        "--scenari",
        type=plan_scenarios,
        default=["carica"],
        help="carica: il deck 1 carica mentre il deck 0 suona; suona: nessun caricamento; "
        "tono: nessun Pd, pw-cat suona la stessa sinusoide (default carica)",
    )
    audio.add_argument("--nrt", action="store_true", help="Pd con -nrt (senza tempo reale)")
    audio.add_argument(
        "--carico-fuori", action="store_true", help="il carico in uno scope di systemd suo"
    )
    audio.add_argument(
        "--tieni-registrazioni", action="store_true", help="non cancellare i WAV registrati"
    )
    audio.add_argument("--etichetta", default="", help="nome del CSV: audio-<etichetta>.csv")
    return parser.parse_args(argv)


def find_pd_or_exit() -> Path:
    pd = process.find_pd()
    if pd is None or not pd.is_file():
        raise SystemExit(f"Pd non trovato: {process.pd_install_hint()}")
    return pd


def main_memory(args: argparse.Namespace) -> int:
    pd = find_pd_or_exit()
    plan = MemoryPlan(args.durate, args.lungo, args.corto)
    for spec in plan_wavs(
        plan.durations_min, plan.long_minutes, plan.short_seconds, args.frequenza
    ):
        ensure_wav(spec, args.wav)
    args.uscita.mkdir(parents=True, exist_ok=True)
    print(f"Pd {pd}: -nosound, nessun dispositivo audio; WAV in {args.wav}", flush=True)
    rows = asyncio.run(
        run_memory(
            pd,
            args.wav,
            plan,
            args.frequenza,
            args.timeout,
            on_row=lambda row: print(format_memory_table([row]).splitlines()[-1], flush=True),
        )
    )
    write_csv(rows, args.uscita / "memoria.csv")
    print("\n" + format_memory_table(rows))
    print(f"\nCSV: {args.uscita / 'memoria.csv'}")
    return 0


def main_piece(args: argparse.Namespace) -> int:
    pd = find_pd_or_exit()
    wav = ensure_wav(WavSpec(PIECE_WAV_SECONDS, args.frequenza), args.wav)
    frames = soundfile.info(wav).frames
    args.uscita.mkdir(parents=True, exist_ok=True)
    print(f"Pd {pd}: -nosound, tempo reale; pezzi letti da {wav}", flush=True)
    rows: list[PieceRow] = []
    for k in args.pezzi_k:
        warmup = piece_slots(frames, k) if args.riscaldamento is None else args.riscaldamento
        times = run_pieces(
            pd, wav, args.uscita, k, args.pezzi, warmup, args.frequenza, args.timeout
        )
        stats = piece_stats(times)
        row = PieceRow(
            args.etichetta,
            k,
            stats.count,
            round(stats.median_ms, 3),
            round(stats.p95_ms, 3),
            round(stats.max_ms, 3),
        )
        rows.append(row)
        print(format_piece_table([row]).splitlines()[-1], flush=True)
    csv_path = args.uscita / f"pezzo-{args.etichetta}.csv"
    write_csv(rows, csv_path)
    print("\n" + format_piece_table(rows))
    print(f"\nCSV: {csv_path}")
    return 0


def main_audio(args: argparse.Namespace) -> int:
    needs_pd = any(scenario != "tono" for scenario in args.scenari)
    tools = ["pactl", "pw-link", "pw-dump", "pw-record"]
    if "tono" in args.scenari:
        tools.append("pw-cat")
    if args.carico_fuori:
        tools.append("systemd-run")
    missing = [tool for tool in tools if not shutil.which(tool)]
    if missing:
        raise SystemExit(f"mancano gli strumenti di PipeWire: {', '.join(missing)}")
    rate = args.frequenza
    args.uscita.mkdir(parents=True, exist_ok=True)
    pd: Path | None = None
    listing = ""
    output: int | None = None
    long_track = args.wav
    if needs_pd:
        pd = find_pd_or_exit()
        long_track = ensure_wav(WavSpec(max(1, round(args.lungo * 60)), rate), args.wav)
        ensure_wav(WavSpec(2 + LOOP_S, rate), args.wav)
        listing = list_pipewire_devices(pd)
        output = output_index(listing, ALSA_PIPEWIRE)
        if output is None:
            raise SystemExit(f"Pd non elenca il PCM ALSA «{ALSA_PIPEWIRE}»:\n{listing}")
    rows: list[AudioRow] = []
    try:
        with audio_lock(timeout=60), exit_on_signals(), NullSink() as sink:
            target = f"Pd su ALSA «{ALSA_PIPEWIRE}» (uscita {output})" if needs_pd else "senza Pd"
            print(f"sink nullo {sink.name}; {target}")
            for scenario in args.scenari:
                for load in sorted(args.carichi):
                    for buffer_ms in args.buffer:
                        spec = AudioSpec(
                            rate,
                            buffer_ms,
                            load,
                            args.secondi,
                            scenario,
                            nrt=args.nrt and scenario != "tono",
                            outside=args.carico_fuori and load > 0,
                        )
                        if scenario == "tono":
                            coroutine = run_tone_once(
                                sink.name, spec, args.uscita, args.tieni_registrazioni
                            )
                        else:
                            assert pd is not None
                            coroutine = run_audio_once(
                                pd,
                                sink.name,
                                listing,
                                spec,
                                args.wav,
                                long_track,
                                args.uscita,
                                args.timeout,
                                args.tieni_registrazioni,
                            )
                        row = asyncio.run(coroutine)
                        rows.append(row)
                        print(format_audio_table([row]).splitlines()[-1], flush=True)
    except GuardError as error:
        print(f"GUARDIA: {error}. Processo chiuso, sink rimosso.", file=sys.stderr)
        return EXIT_GUARD
    finally:
        if rows:
            name = f"audio-{args.etichetta}.csv" if args.etichetta else "audio.csv"
            write_csv(rows, args.uscita / name)
    print("\n" + format_audio_table(rows))
    return 0


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    logging.basicConfig(level=logging.WARNING, format="%(message)s")
    if not sys.platform.startswith("linux"):
        print("il banco è solo per Linux (usa /proc e PipeWire)", file=sys.stderr)
        return 1
    try:
        require_free_ram(args.ram_minima_mb)
        mains = {"memoria": main_memory, "pezzo": main_piece, "audio": main_audio}
        return mains[args.mode](args)
    except (NotEnoughRam, LoadError, SinkError, LockBusy, PieceError) as error:
        print(f"errore: {error}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())

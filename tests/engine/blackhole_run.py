"""Una prova con audio vero: il motore suona una sinusoide dentro BlackHole, un secondo Pd la
registra, `glitches.analyse` conta buchi e salti. Vedi `blackhole.py` per le protezioni.

Il segnale è una sinusoide di 100 campioni per periodo (480 Hz a 48000, 441 a 44100) in un loop di
2 s con dissolvenza di 30 ms: il percorso vero del motore (deck, due voci, dissolvenza), e un loop
che chiude in fase, così ogni salto in uscita è un difetto dell'audio e non del brano.
"""

from __future__ import annotations

import asyncio
import contextlib
import logging
import os
import re
import signal
import subprocess
import sys
import threading
import time
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np
import soundfile

from lettore.engine.audio_device import default_output_name
from lettore.engine.engine import Engine
from lettore.engine.process import free_port, list_devices
from lettore.engine.protocol import AudioLost, Event, Load, Loaded, LoopFade, Play, SetLoop, Stop
from tests.engine import coreaudio
from tests.engine.audio_guard import AudioGuard
from tests.engine.blackhole import (
    DEVICE,
    RECORDER_PATCH,
    BlackHole,
    BlackHoleConfig,
    BlackHoleUnavailable,
    engine_on_blackhole,
    record_message,
    recorder_command,
    resolve,
)
from tests.engine.glitches import Analysis, NoSignal, analyse
from tests.engine.pdharness import write_sine_wav

logger = logging.getLogger(__name__)

LOCK_NAME = "audio-blackhole"  # lo stesso nome da dare a `exclusive.py`
RECORDER_AUDIOBUF_MS = 500  # il registratore non deve perdere campioni nemmeno sotto carico
RECORDER_LEAD_S = 10.0  # registrazione = durata + questo (avvio del motore e coda)
GUARD_MARGIN_S = 150.0  # oltre durata e coda: attese del registratore (60 + 60) e del motore (30)
LOOP_S = 2
LOOP_FADE_MS = 30
AMPLITUDE = 0.5
WORKER = "while True: pass"


class LockBusy(RuntimeError):
    """Un'altra prova con audio è in corso."""


class BlackHoleBusy(RuntimeError):
    """Un altro Pd tiene aperto BlackHole e non lo lascia."""


class DefaultOutputChanged(RuntimeError):
    """L'uscita predefinita del sistema non è più quella di prima."""


def parse_idle_percent(top_output: str) -> float | None:
    """La CPU libera dall'ultima riga «CPU usage» di `top`."""
    found = re.findall(r"([\d.]+)% idle", top_output)
    return float(found[-1]) if found else None


def cpu_idle_percent() -> float | None:
    """La CPU libera adesso (macOS): il secondo campione di `top`, a un secondo dal primo."""
    result = subprocess.run(
        ["top", "-l", "2", "-n", "0", "-s", "1"], capture_output=True, text=True, check=False
    )
    return parse_idle_percent(result.stdout)


def wait_for_calm(min_idle: float, timeout: float) -> float | None:
    """Aspetta che la CPU libera arrivi a `min_idle` %, al massimo `timeout` s; ritorna l'ultima
    misura (anche se non basta: la prova la registra accanto al risultato)."""
    deadline = time.monotonic() + timeout
    idle = cpu_idle_percent()
    while idle is not None and idle < min_idle and time.monotonic() < deadline:
        time.sleep(5)
        idle = cpu_idle_percent()
    return idle


@contextmanager
def audio_lock(timeout: float | None = None) -> Iterator[None]:
    """Una prova con audio alla volta, anche tra worktree e sessioni: lo stesso lock di
    `~/.claude/skills/team/bin/exclusive.py audio-blackhole`, quindi non va avvolta in
    `exclusive.py` con quel nome (si bloccherebbe da sola)."""
    import fcntl  # solo POSIX: lo strumento gira su macOS, il modulo si carica anche su Windows

    folder = os.environ.get("CLAUDE_LOCK_DIR") or str(Path.home() / ".claude" / "tmp" / "locks")
    path = Path(folder) / f"{LOCK_NAME}.lock"
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "a") as handle:
        deadline = None if timeout is None else time.monotonic() + timeout
        announced = False
        while True:
            try:
                fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
                break
            except BlockingIOError:
                if deadline is not None and time.monotonic() >= deadline:
                    raise LockBusy(f"un'altra prova con audio ha il lock {LOCK_NAME}") from None
                if not announced:
                    logger.warning("in attesa del lock %s", LOCK_NAME)
                    announced = True
                time.sleep(0.1)
        try:
            yield
        finally:
            fcntl.flock(handle, fcntl.LOCK_UN)


@contextmanager
def cpu_load(workers: int) -> Iterator[list[int]]:
    """`workers` processi Python che occupano un core ciascuno; si chiudono sempre alla fine."""
    procs = [subprocess.Popen([sys.executable, "-c", WORKER]) for _ in range(workers)]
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


def parse_blackhole_users(
    ps_output: str, output: int, input_: int, ignore: set[int] | None = None
) -> list[int]:
    """I processi Pd (da `ps -eo pid=,command=`) che aprono BlackHole, tranne quelli in `ignore`."""
    found = []
    for row in ps_output.splitlines():
        pid_text, _, command = row.strip().partition(" ")
        if not pid_text.isdigit():
            continue
        words = command.split()
        if not words or not words[0].endswith("/pd"):
            continue
        opens = ("-audiooutdev", str(output)) in zip(words, words[1:], strict=False) or (
            "-audioindev",
            str(input_),
        ) in zip(words, words[1:], strict=False)
        if opens and int(pid_text) not in (ignore or set()):
            found.append(int(pid_text))
    return found


def blackhole_users(blackhole: BlackHole, ignore: set[int] | None = None) -> list[int]:
    """Chi altro (un'altra prova, un altro agent) sta suonando o ascoltando BlackHole adesso."""
    ps = subprocess.run(["ps", "-eo", "pid=,command="], capture_output=True, text=True, check=False)
    return parse_blackhole_users(ps.stdout, blackhole.output, blackhole.input, ignore)


def wait_until_blackhole_is_free(blackhole: BlackHole, timeout: float = 180.0) -> None:
    """Prima di una prova nessun altro Pd deve usare BlackHole: un'altra prova (anche una vecchia
    suite, che non conosce il lock) la disturberebbe, e la frequenza cambierebbe sotto di noi."""
    deadline = time.monotonic() + timeout
    while users := blackhole_users(blackhole):
        if time.monotonic() >= deadline:
            raise BlackHoleBusy(f"BlackHole è usato da altri Pd (pid {users}): la prova non parte")
        time.sleep(1.0)


def kill_blackhole_users(blackhole: BlackHole) -> None:
    """Uccide subito ogni Pd che usa BlackHole, anche se fermo con SIGSTOP: lo usa il guardiano."""
    for pid in blackhole_users(blackhole):
        with contextlib.suppress(ProcessLookupError):
            os.kill(pid, signal.SIGKILL)


def check_default_output(expected: str | None) -> None:
    """L'uscita predefinita del sistema (le casse) non deve cambiare mai: la prova non la tocca."""
    now = default_output_name()
    if now != expected:
        raise DefaultOutputChanged(f"l'uscita predefinita era {expected!r}, ora è {now!r}")


def find_blackhole(pd: Path) -> BlackHole:
    """BlackHole in CoreAudio e nell'elenco di Pd, letto a macchina calma e con più tempo del
    motore (`pd -listdev` sotto carico supera i 5 s). Senza, `BlackHoleUnavailable`."""
    device = coreaudio.find_device(DEVICE)
    if device is None:
        raise BlackHoleUnavailable(f"{DEVICE} non è installato (brew install --cask blackhole-2ch)")
    return resolve(list_devices(pd, timeout=10.0, attempts=3), device)


@dataclass(frozen=True)
class RunSpec:
    rate: int
    buffer_ms: int
    load: int = 0  # processi che occupano un core ciascuno, durante la riproduzione
    seconds: float = 20.0  # durata della riproduzione
    freeze_ms: int = 0  # per la verifica dello strumento: Pd fermo con SIGSTOP a metà prova


@dataclass
class RunResult:
    spec: RunSpec
    analysis: Analysis
    signal: np.ndarray
    wav: Path
    idle_percent: float | None  # CPU libera prima di avviare la prova
    load_average: float  # carico a 1 minuto prima della prova
    audio_lost: int  # messaggi di audio perso di Pd
    interference: list[str] = field(
        default_factory=list
    )  # altri su BlackHole, o frequenza cambiata
    engine_stderr: list[str] = field(default_factory=list)
    recorder_stderr: list[str] = field(default_factory=list)
    coreaudiod_growth_bytes: int = 0  # il picco di crescita di coreaudiod durante la prova


class _StderrLines:
    """Le righe di stderr di un processo, lette da un thread per non bloccarlo."""

    def __init__(self, proc: subprocess.Popen[str]) -> None:
        self.lines: list[str] = []
        self._changed = threading.Condition()
        self._done = False
        self._thread = threading.Thread(target=self._read, args=(proc,), daemon=True)
        self._thread.start()

    def _read(self, proc: subprocess.Popen[str]) -> None:
        assert proc.stderr is not None
        for line in proc.stderr:
            with self._changed:
                self.lines.append(line.rstrip())
                self._changed.notify_all()
        with self._changed:
            self._done = True
            self._changed.notify_all()

    def wait_for(self, text: str, timeout: float) -> None:
        with self._changed:
            self._changed.wait_for(
                lambda: self._done or any(text in line for line in self.lines), timeout
            )
            if not any(text in line for line in self.lines):
                raise RuntimeError(f"il registratore non ha scritto «{text}»: {self.lines[-5:]}")

    def join(self) -> None:
        self._thread.join(timeout=5)


async def _sleep_watching(
    seconds: float, blackhole: BlackHole, own: set[int], seen: set[int]
) -> None:
    """Dorme `seconds` s e ogni secondo nota chi altro usa BlackHole (nei `seen`)."""
    deadline = time.monotonic() + seconds
    while (left := deadline - time.monotonic()) > 0:
        await asyncio.sleep(min(1.0, left))
        seen.update(await asyncio.to_thread(blackhole_users, blackhole, own))


async def _play(
    pd: Path, blackhole: BlackHole, spec: RunSpec, track: Path, recorder_pid: int, seen: set[int]
) -> tuple[list[Event], list[str]]:
    events: list[Event] = []
    rate = spec.rate
    config = BlackHoleConfig(
        pd_path=pd,
        port=free_port(),
        no_audio=False,
        rate=rate,
        audiobuf_ms=spec.buffer_ms,
        blackhole_output=blackhole.output,
    )
    engine = Engine(config, on_event=events.append)
    with engine_on_blackhole(blackhole):
        await engine.start()
    try:
        await engine.send(Load(0, track))
        async with asyncio.timeout(30):
            while not any(isinstance(event, Loaded) for event in events):
                await asyncio.sleep(0.05)
        await engine.send(
            LoopFade(0, LOOP_FADE_MS), SetLoop(0, rate, (1 + LOOP_S) * rate), Play(0, rate, 0)
        )
        assert engine.pid is not None
        own = {engine.pid, recorder_pid}
        await _sleep_watching(1.0, blackhole, own, seen)
        with cpu_load(spec.load):
            if spec.freeze_ms:
                await _sleep_watching(spec.seconds / 2, blackhole, own, seen)
                os.kill(engine.pid, signal.SIGSTOP)
                try:
                    await asyncio.sleep(spec.freeze_ms / 1000)
                finally:
                    os.kill(engine.pid, signal.SIGCONT)
                await _sleep_watching(spec.seconds / 2, blackhole, own, seen)
            else:
                await _sleep_watching(spec.seconds, blackhole, own, seen)
        # fermarsi con una dissolvenza e restare acceso su silenzio: chiudere Pd di colpo lascia in
        # BlackHole la coda dell'ultimo buffer, che si ripete e sembrerebbe un difetto
        await engine.send(Stop(0, 50))
        await asyncio.sleep(1.0)
        stderr = engine._process.stderr_tail()
    finally:
        await engine.stop()
    return events, stderr


def run_once(pd: Path, blackhole: BlackHole, spec: RunSpec, workdir: Path) -> RunResult:
    """Una prova: suona `spec.seconds` s dentro BlackHole alla frequenza `spec.rate`, registra e
    analizza. La frequenza di BlackHole la rimette a posto chi chiama."""
    workdir.mkdir(parents=True, exist_ok=True)
    expected_output = default_output_name()
    check_default_output(expected_output)
    rate = spec.rate
    tag = f"{rate}-{spec.buffer_ms}ms-carico{spec.load}"
    track = workdir / f"tono-{rate}.wav"
    write_sine_wav(track, (2 + LOOP_S) * rate, rate, rate / 100, AMPLITUDE)
    recording = workdir / f"registrazione-{tag}.wav"
    frames = round((spec.seconds + RECORDER_LEAD_S) * rate)
    milliseconds = round(frames * 1000 / rate) + 300
    wait_until_blackhole_is_free(blackhole)
    coreaudio.set_rate(blackhole.core_audio_id, rate)
    idle = cpu_idle_percent()
    load_average = os.getloadavg()[0]
    line = recorder_command(
        pd,
        RECORDER_PATCH,
        blackhole,
        rate,
        RECORDER_AUDIOBUF_MS,
        record_message(frames, milliseconds, recording),
    )
    guard = AudioGuard(
        max_seconds=spec.seconds + RECORDER_LEAD_S + GUARD_MARGIN_S,
        on_trip=lambda: kill_blackhole_users(blackhole),
    )
    seen: set[int] = set()
    with guard:
        recorder = subprocess.Popen(
            line, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, text=True
        )
        lines = _StderrLines(recorder)
        try:
            lines.wait_for("registrazione: avviata", 60)
            events, engine_stderr = asyncio.run(
                _play(pd, blackhole, spec, track, recorder.pid, seen)
            )
            lines.wait_for("registrazione: finita", RECORDER_LEAD_S + 60)
            recorder.wait(timeout=15)
        finally:
            if recorder.poll() is None:
                recorder.terminate()
                recorder.wait(timeout=5)
            lines.join()
    check_default_output(expected_output)
    interference = [f"un altro Pd ha usato BlackHole (pid {pid})" for pid in sorted(seen)]
    if (now := coreaudio.get_rate(blackhole.core_audio_id)) != rate:
        interference.append(f"BlackHole è passato da {rate} a {now} Hz durante la prova")
    data, file_rate = soundfile.read(recording, dtype="float64")
    assert file_rate == rate, (file_rate, rate)
    signal_ = data[:, 0]
    try:
        analysis = analyse(signal_, rate)
    except NoSignal as error:
        raise NoSignal(
            f"{error}. Registratore: {lines.lines[-6:]}; motore: {engine_stderr[-6:]}; "
            f"altri su BlackHole: {interference}"
        ) from error
    return RunResult(
        spec,
        analysis,
        signal_,
        recording,
        idle,
        load_average,
        sum(isinstance(event, AudioLost) for event in events),
        interference,
        engine_stderr,
        lines.lines,
        guard.peak_growth_bytes,
    )

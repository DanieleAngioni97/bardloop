"""Il processo Pd del motore: configurazione, avvio e arresto."""

from __future__ import annotations

import asyncio
import glob
import logging
import os
import signal
import socket
import subprocess
import time
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from pathlib import Path

from lettore.config import CACHE_DIR, resources_dir
from lettore.engine.audio_device import default_output_name
from lettore.engine.protocol import AudioLost, AudioRecovered, Event

logger = logging.getLogger(__name__)

DEFAULT_PATCH = resources_dir() / "engine" / "motore.pd"
DEFAULT_PID_FILE = CACHE_DIR / "motore.pid"
STOP_TIMEOUT_S = 3.0
# messaggi di Pd quando l'uscita audio smette di rispondere, e quando la riapre
AUDIO_LOST = ("closing audio", "not responding", "portaudio error", "could not start stream")
AUDIO_RECOVERED = ("successfully reopened audio",)


class EngineNotFound(RuntimeError):
    """Pd vanilla non è installato dove ce lo aspettiamo."""


class EngineUnavailable(RuntimeError):
    """Il motore non si avvia o non risponde più."""


def find_pd() -> Path | None:
    """`PD_BIN` se impostato, poi il Pd dentro l'app, poi quello installato in /Applications."""
    if env := os.environ.get("PD_BIN"):
        return Path(env)
    bundled = resources_dir() / "pd" / "bin" / "pd"
    if bundled.is_file():
        return bundled
    found = sorted(glob.glob("/Applications/Pd-*.app/Contents/Resources/bin/pd"))
    return Path(found[-1]) if found else None


@dataclass(frozen=True)
class EngineConfig:
    pd_path: Path | None = None
    port: int = 0  # 0: la sceglie il sistema all'avvio
    rate: int = 48000
    audiobuf_ms: int = 25
    no_audio: bool = False
    patch: Path = field(default=DEFAULT_PATCH)
    pid_file: Path | None = None  # se c'è, un Pd rimasto da un'esecuzione precedente si chiude

    @classmethod
    def from_env(cls, environ: Mapping[str, str] = os.environ) -> EngineConfig:
        """`LETTORE_MOTORE_SENZA_AUDIO=1` avvia Pd senza audio (test, screenshot);
        `LETTORE_MOTORE_PORTA` fissa la porta, altrimenti la sceglie il sistema."""
        return cls(
            port=int(environ.get("LETTORE_MOTORE_PORTA", "0")),
            no_audio=environ.get("LETTORE_MOTORE_SENZA_AUDIO", "") == "1",
            pid_file=DEFAULT_PID_FILE,
        )

    def resolve_pd(self) -> Path:
        pd = self.pd_path or find_pd()
        if pd is None or not pd.is_file():
            raise EngineNotFound(
                f"Pd vanilla non trovato ({pd or 'nessun percorso'}): brew install --cask pd"
            )
        return pd

    def command_line(self, pd: Path, port: int, output: int | None = None) -> list[str]:
        """`output`: il numero dell'uscita scelta in macOS nella lista di `pd -listdev`;
        da solo Pd aprirebbe il primo dispositivo."""
        line = [str(pd), "-nogui", "-noadc", "-stderr"]
        if self.no_audio:
            line.append("-noaudio")
        elif output is not None:
            # per numero: per nome (-audioaddoutdev) Pd 0.56 apre il dispositivo sbagliato
            line += ["-audiooutdev", str(output)]
        line += ["-r", str(self.rate), "-audiobuf", str(self.audiobuf_ms)]
        line += ["-send", f"motore-porta {port}", str(self.patch)]
        return line


def list_devices(pd: Path, timeout: float = 5.0) -> str:
    """L'elenco dei dispositivi audio come lo numera Pd (`-listdev`), senza aprire l'audio;
    vuoto se Pd non risponde (allora il motore apre l'uscita predefinita di Pd)."""
    try:
        result = subprocess.run(
            [str(pd), "-nogui", "-noaudio", "-stderr", "-listdev", "-send", "pd quit"],
            capture_output=True,
            text=True,
            timeout=timeout,
            check=False,
        )
    except (subprocess.TimeoutExpired, OSError) as error:
        logger.warning("elenco dei dispositivi di Pd non leggibile: %s", error)
        return ""
    return result.stderr + result.stdout


def output_index(listing: str, name: str) -> int | None:
    """Il numero dell'uscita `name` nell'elenco di `pd -listdev`; None se non c'è."""
    in_outputs = False
    for line in listing.splitlines():
        if line.startswith("audio output devices:"):
            in_outputs = True
            continue
        if not in_outputs:
            continue
        number, dot, device = line.partition(". ")
        if not dot or not number.isdigit():
            break  # finito l'elenco delle uscite
        # Pd elenca i dispositivi di macOS come «Core Audio: <nome>»
        if device == f"Core Audio: {name}":
            return int(number)
    return None


def port_is_free(port: int) -> bool:
    with socket.socket() as probe:
        try:
            probe.bind(("127.0.0.1", port))
        except OSError:
            return False
    return True


def free_port() -> int:
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        return probe.getsockname()[1]


def command_line_of(pid: int) -> str | None:
    """La riga di comando di un processo vivo, None se non esiste (macOS e Linux)."""
    result = subprocess.run(
        ["ps", "-p", str(pid), "-o", "command="], capture_output=True, text=True, check=False
    )
    return result.stdout.strip() or None


def _wait_exit(pid: int, timeout: float) -> bool:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if command_line_of(pid) is None:
            return True
        time.sleep(0.05)
    return False


def stop_orphan(pid_file: Path, patch: Path) -> None:
    """Chiude il Pd lasciato acceso da un'esecuzione finita male, ma solo se esegue la nostra
    patch: il PID potrebbe essere stato riusato da un altro processo."""
    try:
        pid = int(pid_file.read_text().strip())
    except (FileNotFoundError, ValueError):
        return
    line = command_line_of(pid)
    if line is not None and str(patch) in line:
        logger.warning("chiudo il motore rimasto acceso da prima (PID %s)", pid)
        os.kill(pid, signal.SIGTERM)
        if not _wait_exit(pid, STOP_TIMEOUT_S):
            os.kill(pid, signal.SIGKILL)
    pid_file.unlink(missing_ok=True)


class EngineProcess:
    def __init__(
        self, config: EngineConfig, on_event: Callable[[Event], None] | None = None
    ) -> None:
        self.config = config
        self._on_event = on_event
        self._proc: asyncio.subprocess.Process | None = None
        self._log_task: asyncio.Task[None] | None = None
        self.port = config.port

    @property
    def pid(self) -> int | None:
        return self._proc.pid if self._proc else None

    def alive(self) -> bool:
        return self._proc is not None and self._proc.returncode is None

    async def start(self) -> None:
        pd = self.config.resolve_pd()
        pid_file = self.config.pid_file
        if pid_file is not None:
            await asyncio.to_thread(stop_orphan, pid_file, self.config.patch)
        self.port = self.config.port or free_port()
        if not port_is_free(self.port):
            raise EngineUnavailable(f"la porta {self.port} è già occupata")
        output = None
        name = None if self.config.no_audio else default_output_name()
        if name is not None:
            output = output_index(await asyncio.to_thread(list_devices, pd), name)
            if output is None:
                logger.warning("uscita %r non trovata tra quelle di Pd: uso la predefinita", name)
        line = self.config.command_line(pd, self.port, output)
        logger.info("avvio del motore: %s", " ".join(line))
        self._proc = await asyncio.create_subprocess_exec(
            *line, stdout=asyncio.subprocess.DEVNULL, stderr=asyncio.subprocess.PIPE
        )
        if pid_file is not None:
            pid_file.parent.mkdir(parents=True, exist_ok=True)
            pid_file.write_text(str(self._proc.pid))
        self._log_task = asyncio.create_task(self._log_stderr(self._proc))

    async def _log_stderr(self, proc: asyncio.subprocess.Process) -> None:
        assert proc.stderr is not None
        async for raw in proc.stderr:
            line = raw.decode(errors="replace").rstrip()
            lowered = line.lower()
            event: Event | None = None
            if any(m in lowered for m in AUDIO_LOST):
                event = AudioLost(line)
            elif any(m in lowered for m in AUDIO_RECOVERED):
                event = AudioRecovered(line)
            if event is not None or "error" in lowered:
                logger.warning("Pd: %s", line)
            else:
                logger.info("Pd: %s", line)
            if event is not None and self._on_event is not None:
                self._on_event(event)

    async def stop(self) -> None:
        proc, self._proc = self._proc, None
        if proc is None:
            return
        if proc.returncode is None:
            proc.terminate()
            try:
                await asyncio.wait_for(proc.wait(), STOP_TIMEOUT_S)
            except TimeoutError:
                logger.warning("Pd non si chiude, lo forzo")
                proc.kill()
                await proc.wait()
        if self._log_task is not None:
            await self._log_task
            self._log_task = None
        if self.config.pid_file is not None:
            self.config.pid_file.unlink(missing_ok=True)
        logger.info("motore fermo (codice %s)", proc.returncode)

    def kill(self) -> None:
        """Simula un crash di Pd (solo per i test)."""
        if self._proc is not None and self._proc.returncode is None:
            self._proc.kill()

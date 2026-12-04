"""Il processo Pd del motore: configurazione, avvio e arresto."""

from __future__ import annotations

import asyncio
import ctypes
import glob
import logging
import os
import shutil
import signal
import socket
import subprocess
import sys
import time
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from pathlib import Path, PureWindowsPath
from typing import Any

from lettore.config import CACHE_DIR, resources_dir
from lettore.engine import winjob, winproc
from lettore.engine.audio_device import ALSA_DEFAULT, default_output_name
from lettore.engine.protocol import AudioLost, AudioRecovered, Event

logger = logging.getLogger(__name__)

DEFAULT_PATCH = resources_dir() / "engine" / "motore.pd"
DEFAULT_PID_FILE = CACHE_DIR / "motore.pid"
STOP_TIMEOUT_S = 3.0
PR_SET_PDEATHSIG = 1  # linux/prctl.h
PID_FILE_CLOCK_SLACK_S = 2.0  # il PID file si scrive subito dopo l'avvio di Pd, non prima
# messaggi di Pd quando l'uscita audio smette di rispondere, e quando la riapre
AUDIO_LOST = ("closing audio", "not responding", "portaudio error", "could not start stream")
AUDIO_RECOVERED = ("successfully reopened audio",)


class EngineNotFound(RuntimeError):
    """Pd vanilla non è installato dove ce lo aspettiamo."""


class EngineUnavailable(RuntimeError):
    """Il motore non si avvia o non risponde più."""


def find_pd() -> Path | None:
    """`PD_BIN` se impostato, poi il Pd dentro l'app, poi quello installato nel sistema:
    in /Applications su macOS, in Program Files su Windows, nel PATH su Linux."""
    if env := os.environ.get("PD_BIN"):
        return Path(env)
    if sys.platform == "win32":
        # Pd vanilla portabile a 64 bit, incluso nell'app (docs/ricerche/app-desktop.md)
        candidates = [resources_dir() / "pd" / "bin" / "pd.exe"]
        for variable in ("ProgramFiles", "ProgramFiles(x86)"):
            if root := os.environ.get(variable):
                candidates.append(Path(root) / "Pd" / "bin" / "pd.exe")
        return next((path for path in candidates if path.is_file()), None)
    bundled = resources_dir() / "pd" / "bin" / "pd"
    if bundled.is_file():
        return bundled
    if sys.platform.startswith("linux"):
        on_path = shutil.which("pd")
        return Path(on_path) if on_path else None
    found = sorted(glob.glob("/Applications/Pd-*.app/Contents/Resources/bin/pd"))
    return Path(found[-1]) if found else None


def pd_install_hint() -> str:
    """Come procurarsi Pd, per i messaggi all'utente."""
    if sys.platform == "win32":
        return (
            "reinstalla l'app, oppure installa Pd vanilla a 64 bit da puredata.info "
            "o indica pd.exe con la variabile PD_BIN"
        )
    if sys.platform.startswith("linux"):
        return (
            "reinstalla l'app, che include Pd, oppure indica un Pd vanilla con la variabile "
            "PD_BIN (provato con Pd 0.56; il pacchetto «puredata» di Ubuntu 22.04 è la 0.52, "
            "mai provata)"
        )
    return "installa Pd vanilla: brew install --cask pd"


def no_console() -> dict[str, int]:
    """Su Windows `pd.exe` è un programma a console: da un'app a finestra ne aprirebbe una."""
    if sys.platform != "win32":
        return {}
    return {"creationflags": getattr(subprocess, "CREATE_NO_WINDOW", 0x08000000)}


def die_with_parent() -> dict[str, Any]:
    """Su Linux Pd riceve SIGTERM dal kernel quando muore Python, comunque muoia (`kill -9`,
    crash): `prctl(PR_SET_PDEATHSIG)` nel figlio, tra fork ed exec. Il segnale vale finché vive
    il *thread* che ha avviato Pd: il motore parte dal thread del ciclo di asyncio, che dura quanto
    l'app. Su Windows c'è il Job Object (`winjob`); su macOS niente di equivalente, vedi
    `stop_orphan` al prossimo avvio. Opzioni per `create_subprocess_exec`."""
    if not sys.platform.startswith("linux"):
        return {}
    try:
        prctl = ctypes.CDLL(None, use_errno=True).prctl  # caricata qui: tra fork ed exec no
        prctl.argtypes = [
            ctypes.c_int,
            ctypes.c_ulong,
            ctypes.c_ulong,
            ctypes.c_ulong,
            ctypes.c_ulong,
        ]
    except (OSError, AttributeError) as error:
        logger.warning(
            "Pd potrebbe restare acceso se Python muore (prctl non disponibile): %s", error
        )
        return {}
    parent = os.getpid()

    def set_parent_death_signal() -> None:
        prctl(PR_SET_PDEATHSIG, signal.SIGTERM, 0, 0, 0)
        if os.getppid() != parent:  # Python è morto prima: il segnale non arriverebbe mai
            os._exit(1)

    return {"preexec_fn": set_parent_death_signal}


def _audio_api() -> list[str]:
    """Su Linux Pd sceglie da solo tra ALSA, OSS e JACK a seconda di come è compilato:
    si chiede ALSA, la sola API che ha le schede elencate in modo prevedibile (`-listdev`), e si
    aggiunge il dispositivo «default» (`-alsaadd`, s_main.c): senza, `-audiooutdev` può solo
    indicare una scheda hardware (`hw:N`, `plughw:N`), non il server audio del desktop.
    Su Windows si chiede PortAudio (`-portaudio`, s_main.c): è già l'API di default di Pd se
    compilato con PortAudio (s_stuff.h), ma le preferenze salvate nel registro la sovrascrivono
    e con MMIO il dispositivo 0 non sarebbe il «Sound Mapper». Su macOS la sceglie Pd."""
    if sys.platform.startswith("linux"):
        return ["-alsa", "-alsaadd", ALSA_DEFAULT]
    if sys.platform == "win32":
        return ["-portaudio"]
    return []


DEFAULT_AUDIOBUF_MS = 25
WINDOWS_AUDIOBUF_MS = 80


@dataclass(frozen=True)
class EngineConfig:
    pd_path: Path | None = None
    port: int = 0  # 0: la sceglie il sistema all'avvio
    rate: int = 48000
    audiobuf_ms: int | None = None  # None: quello del sistema, vedi `effective_audiobuf_ms`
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

    def effective_audiobuf_ms(self) -> int:
        """Il buffer audio di Pd (`-audiobuf`, ms). Su Windows 80 ms, il default di Pd stesso
        (s_stuff.h: DEFAULTADVANCE): con PortAudio/MME 25 ms vanno in underrun appena la CPU è
        carica e il buffer ripetuto suona come un ronzio. Altrove 25 ms bastano."""
        if self.audiobuf_ms is not None:
            return self.audiobuf_ms
        return WINDOWS_AUDIOBUF_MS if sys.platform == "win32" else DEFAULT_AUDIOBUF_MS

    def resolve_pd(self) -> Path:
        pd = self.pd_path or find_pd()
        if pd is None or not pd.is_file():
            raise EngineNotFound(
                f"Pd vanilla non trovato ({pd or 'nessun percorso'}); {pd_install_hint()}"
            )
        return pd

    def command_line(self, pd: Path, port: int, output: int | None = None) -> list[str]:
        """`output`: il numero dell'uscita scelta (macOS, Linux) nella lista di `pd -listdev`;
        da solo Pd aprirebbe il primo dispositivo.

        Su Windows il dispositivo 0 è proprio quello giusto: con PortAudio il primo dispositivo
        è il «Sound Mapper» di MME (pa_win_wmme.c, `PaWinMme_Initialize`: l'indice -1, il
        WAVE_MAPPER, viene prima dei dispositivi veri; MME è la prima host API in
        pa_win_hostapis.c), che segue l'uscita predefinita di Windows. Lo si chiede comunque
        esplicito, perché le preferenze di Pd nel registro non lo cambino."""
        if output is None and sys.platform == "win32":
            output = 0
        line = [str(pd), "-nogui", "-noadc", "-stderr"]
        if self.no_audio:
            line.append("-noaudio")
        else:
            line += _audio_api()
            if output is not None:
                # per numero: per nome (-audioaddoutdev) Pd 0.56 apre il dispositivo sbagliato
                line += ["-audiooutdev", str(output)]
        line += ["-r", str(self.rate), "-audiobuf", str(self.effective_audiobuf_ms())]
        line += ["-send", f"motore-porta {port}", str(self.patch)]
        return line


def list_devices(pd: Path, timeout: float = 5.0) -> str:
    """L'elenco dei dispositivi audio come lo numera Pd (`-listdev`), senza aprire l'audio;
    vuoto se Pd non risponde (allora il motore apre l'uscita predefinita di Pd)."""
    try:
        result = subprocess.run(
            [
                str(pd),
                "-nogui",
                "-noaudio",
                "-stderr",
                *_audio_api(),
                "-listdev",
                "-send",
                "pd quit",
            ],
            capture_output=True,
            timeout=timeout,
            check=False,
            **no_console(),
        )
    except (subprocess.TimeoutExpired, OSError) as error:
        logger.warning("elenco dei dispositivi di Pd non leggibile: %s", error)
        return ""
    # Pd scrive i nomi in UTF-8 su ogni sistema (u8_nativetoutf8, s_audio_pa.c e s_audio_mmio.c):
    # con `text=True` Python userebbe la code page ANSI di Windows e gli accenti si rovinerebbero
    return (result.stderr + result.stdout).decode("utf-8", errors="replace")


def _device_labels(name: str) -> tuple[str, ...]:
    """Come `pd -listdev` scrive l'uscita `name`.

    - macOS: «Core Audio: <nome>».
    - Linux: nessun prefisso. Le schede ALSA sono «<scheda> (hardware)» e «<scheda> (plug-in)»;
      il dispositivo aggiunto con `-alsaadd`, che Pd elenca così com'è dopo tutte le schede
      (s_audio_alsa.c, `alsa_getdevs`), è «default» e non ha suffissi.
    - Windows: non si cerca niente nell'elenco, vedi `EngineConfig.command_line`."""
    if sys.platform.startswith("linux"):
        return (name,)
    return (f"Core Audio: {name}",)


def output_index(listing: str, name: str) -> int | None:
    """Il numero dell'uscita `name` nell'elenco di `pd -listdev`; None se non c'è. Se la stessa
    uscita compare più volte vince la prima di `_device_labels`."""
    labels = _device_labels(name)
    found: dict[str, int] = {}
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
        if device in labels:
            found.setdefault(device, int(number))
    return next((found[label] for label in labels if label in found), None)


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
    """La riga di comando di un processo vivo con `ps`, None se non esiste o non si riesce a
    leggere. Solo macOS e Linux: su Windows vedi `winproc.process_info`."""
    try:
        result = subprocess.run(
            ["ps", "-p", str(pid), "-o", "command="], capture_output=True, text=True, check=False
        )
    except OSError as error:  # un sistema minimale senza `ps`
        logger.warning("riga di comando del processo %s non leggibile: %s", pid, error)
        return None
    return result.stdout.strip() or None


def _is_running(pid: int) -> bool:
    if sys.platform == "win32":
        return winproc.process_info(pid) is not None
    return command_line_of(pid) is not None


def _is_our_pd(pid: int, pid_file: Path, patch: Path) -> bool:
    """Il processo `pid` è il Pd che abbiamo lasciato acceso? Su macOS e Linux lo dice la riga di
    comando, che nomina la nostra patch. Su Windows non si legge senza PowerShell né wmic, e
    bastano due cose: l'eseguibile è `pd.exe` e il processo è partito prima che si scrivesse il
    PID file (un PID riusato parte dopo)."""
    if sys.platform != "win32":
        line = command_line_of(pid)
        return line is not None and str(patch) in line
    info = winproc.process_info(pid)
    if info is None or PureWindowsPath(info.image).name.lower() != "pd.exe":
        return False
    try:
        written = pid_file.stat().st_mtime
    except OSError:
        return False
    return info.started <= written + PID_FILE_CLOCK_SLACK_S


def _wait_exit(pid: int, timeout: float) -> bool:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if not _is_running(pid):
            return True
        time.sleep(0.05)
    return False


def stop_orphan(pid_file: Path, patch: Path) -> None:
    """Chiude il Pd lasciato acceso da un'esecuzione finita male, ma solo se esegue la nostra
    patch: il PID potrebbe essere stato riusato da un altro processo.

    Su Windows `os.kill` con qualunque segnale tranne CTRL_C/CTRL_BREAK è `TerminateProcess`:
    SIGTERM chiude subito, senza preavviso, e SIGKILL non esiste (il secondo colpo è un altro
    SIGTERM). Mai `os.kill(pid, 0)` per «è vivo?»: lì ucciderebbe il processo."""
    try:
        pid = int(pid_file.read_text().strip())
    except (FileNotFoundError, ValueError):
        return
    if _is_our_pd(pid, pid_file, patch):
        logger.warning("chiudo il motore rimasto acceso da prima (PID %s)", pid)
        hard_kill = getattr(signal, "SIGKILL", signal.SIGTERM)
        try:
            os.kill(pid, signal.SIGTERM)
            if not _wait_exit(pid, STOP_TIMEOUT_S):
                os.kill(pid, hard_kill)
        except OSError as error:  # già uscito, o accesso negato (Windows)
            logger.warning("il motore rimasto acceso (PID %s) non si chiude: %s", pid, error)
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
            *line,
            stdout=asyncio.subprocess.DEVNULL,
            stderr=asyncio.subprocess.PIPE,
            **no_console(),
            **die_with_parent(),
        )
        if sys.platform == "win32":
            # Pd muore insieme all'app anche se Python viene ucciso
            winjob.bind_to_app_lifetime(self._proc.pid)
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
            # su Windows `terminate()` è TerminateProcess: Pd si chiude senza preavviso (se
            # muore Python ci pensa il Job Object, vedi `winjob`).
            # TODO: messaggio di chiusura via TCP prima di terminare; vedi «Processi e
            # porte» in docs/ricerche/app-desktop.md.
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

"""Il processo Pd del motore: configurazione, avvio e arresto."""

from __future__ import annotations

import asyncio
import ctypes
import glob
import locale
import logging
import os
import re
import shutil
import signal
import socket
import subprocess
import sys
import time
from collections import deque
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from functools import partial
from pathlib import Path, PureWindowsPath
from typing import Any

from lettore.config import CACHE_DIR, resources_dir
from lettore.engine import winjob, winpath, winproc
from lettore.engine.audio_device import ALSA_DEFAULT, default_output_name
from lettore.engine.audio_problems import AudioProblem
from lettore.engine.device_rate import DeviceRate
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


class AudioOutputUnavailable(EngineUnavailable):
    """L'uscita audio non si può scegliere con certezza: il motore non parte, perché Pd da
    solo aprirebbe il dispositivo 0 della sua lista, che può essere un'altra uscita (per
    esempio BlackHole) e non farebbe sentire niente. Il servizio riprova dopo qualche secondo."""


OUTPUT_LIST_HEADER = "audio output devices:"
# l'ultimo elenco letto bene, per Pd e API audio: lo legge solo la diagnostica
_last_listings: dict[tuple[str, ...], str] = {}


WINDOWS_PD_IMAGES = ("pd.exe", "pd.com")  # i nomi con cui gira Pd su Windows


def _console_pd(pd: Path) -> Path:
    """Su Windows `pd.com` accanto a `pd.exe`. Sono lo stesso Pd, ma pd.exe è un programma GUI
    (subsystem WINDOWS, `-mwindows`): senza console non è garantito che stderr e `-listdev`
    arrivino sulla pipe. pd.com è «lo stesso di pd.exe, senza -mwindows» (`src/Makefile.am` di
    Pd 0.56-5), subsystem CONSOLE: la finestra non si apre lo stesso, con `CREATE_NO_WINDOW`
    (`no_console`)."""
    if sys.platform == "win32" and pd.name.lower() == "pd.exe":
        console = pd.with_name("pd.com")
        if console.is_file():
            return console
    return pd


def find_pd() -> Path | None:
    """`PD_BIN` se impostato, poi il Pd dentro l'app, poi quello installato nel sistema:
    in /Applications su macOS, in Program Files su Windows, nel PATH su Linux. Su Windows
    `pd.com` se c'è accanto a `pd.exe`, vedi `_console_pd`."""
    if env := os.environ.get("PD_BIN"):
        return _console_pd(Path(env))
    if sys.platform == "win32":
        # Pd vanilla portabile a 64 bit, incluso nell'app (docs/ricerche/app-desktop.md)
        candidates = [resources_dir() / "pd" / "bin" / "pd.exe"]
        for variable in ("ProgramFiles", "ProgramFiles(x86)"):
            if root := os.environ.get(variable):
                candidates.append(Path(root) / "Pd" / "bin" / "pd.exe")
        found = next((path for path in candidates if path.is_file()), None)
        return _console_pd(found) if found else None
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
    """Su Windows `pd.com` è un programma a console: da un'app a finestra ne aprirebbe una."""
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


DEFAULT_API = "predefinita"  # l'API di sempre di ogni sistema


def available_audio_apis() -> list[str]:
    """Le API audio tra cui scegliere nel sistema in uso: `predefinita` più quelle che il Pd
    del pacchetto ha davvero (`USEAPI_*` in `src/Makefile.am` di Pd 0.56-5, s_main.c).

    - Windows: MMIO (predefinita, `-mmio`, il vecchio MME di Windows, senza PortAudio) e
      PortAudio (`-portaudio`). Il PortAudio del Pd ufficiale ha solo le host API WASAPI e
      ASIO (`src/makefile.mingw`: `-DPA_USE_ASIO -DPA_USE_WASAPI`, niente `PA_USE_WMME`):
      niente «Sound Mapper», e il suo dispositivo 0 non è l'uscita predefinita di Windows. ASIO
      e WASAPI non sono API di Pd a sé: `-asio` imposta la stessa PortAudio di `-portaudio`.
      Il «mmio» salvato nelle impostazioni di prima vale la predefinita.
    - Linux: ALSA (predefinita) e PortAudio (`-portaudio`). JACK è tolto dal pacchetto
      (`--disable-jack`, packaging/prepara_pd.py) e OSS non esiste più sui kernel recenti.
    - macOS: Core Audio, che Pd raggiunge solo tramite PortAudio: nessuna scelta."""
    if sys.platform == "win32" or sys.platform.startswith("linux"):
        return [DEFAULT_API, "portaudio"]
    return [DEFAULT_API]


def _audio_api(api: str = DEFAULT_API) -> list[str]:
    """I flag per l'API audio `api`; un'API che questo sistema non ha vale `predefinita`.

    Predefinita, quella di sempre. Su Linux Pd sceglie da solo tra ALSA, OSS e JACK a seconda di
    come è compilato: si chiede ALSA, la sola API che ha le schede elencate in modo prevedibile
    (`-listdev`), e si aggiunge il dispositivo «default» (`-alsaadd`, s_main.c): senza,
    `-audiooutdev` può solo indicare una scheda hardware (`hw:N`, `plughw:N`), non il server audio
    del desktop. Su Windows la predefinita è MMIO (`-mmio`): il PortAudio del Pd ufficiale non
    ha MME, e il suo dispositivo 0 è il primo WASAPI o ASIO, non l'uscita predefinita di Windows.
    Su macOS la sceglie Pd."""
    if api not in available_audio_apis():
        api = DEFAULT_API
    if api == "mmio":
        return ["-mmio"]
    if api == "portaudio":
        return ["-portaudio"]
    if sys.platform.startswith("linux"):
        return ["-alsa", "-alsaadd", ALSA_DEFAULT]
    if sys.platform == "win32":
        return ["-mmio"]
    return []


DEFAULT_AUDIOBUF_MS = 25
WINDOWS_AUDIOBUF_MS = 80


def system_audiobuf_floor_ms() -> int:
    """Il buffer sotto cui un livello di Qualità non scende: 80 ms su Windows (vedi
    `EngineConfig.effective_audiobuf_ms`), altrove nessun minimo."""
    return WINDOWS_AUDIOBUF_MS if sys.platform == "win32" else 0


@dataclass(frozen=True)
class EngineConfig:
    pd_path: Path | None = None
    port: int = 0  # 0: la sceglie il sistema all'avvio
    rate: int = 48000
    api: str = DEFAULT_API
    audiobuf_ms: int | None = None  # None: quello del sistema, vedi `effective_audiobuf_ms`
    no_audio: bool = False
    patch: Path = field(default=DEFAULT_PATCH)
    pid_file: Path | None = None  # se c'è, un Pd rimasto da un'esecuzione precedente si chiude
    # la finestra dei deck in pezzi di caricamento (`finestra <n>` all'avvio); None: quella di Pd
    window_pieces: int | None = None

    @classmethod
    def from_env(cls, environ: Mapping[str, str] = os.environ) -> EngineConfig:
        """`LETTORE_MOTORE_SENZA_AUDIO=1` avvia Pd senza audio (test, screenshot);
        `LETTORE_MOTORE_PORTA` fissa la porta, altrimenti la sceglie il sistema."""
        return cls(
            port=int(environ.get("LETTORE_MOTORE_PORTA", "0")),
            no_audio=environ.get("LETTORE_MOTORE_SENZA_AUDIO", "") == "1",
            pid_file=DEFAULT_PID_FILE,
        )

    def effective_api(self) -> str:
        """`api`, o `predefinita` se questo sistema non ha quell'API. Con la predefinita il
        motore sceglie l'uscita per numero di `-listdev` (macOS, Linux; su Windows nessuna: la
        sceglie Pd con MMIO); con PortAudio su Linux cerca «default» o «pulse»
        (`pick_portaudio_output`); con PortAudio su Windows la sceglie Pd. `-noprefs` protegge
        la scelta dalle preferenze salvate."""
        return self.api if self.api in available_audio_apis() else DEFAULT_API

    def effective_audiobuf_ms(self) -> int:
        """Il buffer audio di Pd (`-audiobuf`, ms). Su Windows 80 ms, il default di Pd stesso
        (s_stuff.h: DEFAULTADVANCE): con MMIO 25 ms vanno in underrun appena la CPU è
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

    def command_line(
        self, pd: Path, port: int, output: int | None = None, patch: Path | None = None
    ) -> list[str]:
        """`output`: il numero dell'uscita scelta (macOS, Linux) nella lista di `pd -listdev`;
        da solo Pd aprirebbe il primo dispositivo.

        Su Windows nessuna uscita: con `-mmio` e senza `-audiooutdev` Pd apre il dispositivo 0
        di MMIO (s_audio.c: DEFAULTAUDIODEV; s_audio_mmio.c), il primo dell'elenco di Windows,
        che dovrebbe essere il predefinito (_ipotesi_, da provare su un PC vero). Il PortAudio
        del Pd ufficiale non ha MME, quindi nessun «Sound Mapper»: vedi `_audio_api`.
        `-noprefs`: le preferenze di Pd nel registro (API e dispositivi di un Pd installato
        dall'utente) non devono cambiare le scelte di sopra; su Windows sempre, altrove solo con
        un'API scelta a mano.

        `patch`: la patch da aprire se non è `self.patch` (su Windows quella con un percorso
        ASCII, vedi `winpath`)."""
        line = [str(pd), "-nogui", "-noadc", "-stderr"]
        if sys.platform == "win32":
            line.append("-noprefs")
        if self.no_audio:
            line.append("-noaudio")
        else:
            line += _audio_api(self.api)
            if self.effective_api() != DEFAULT_API and "-noprefs" not in line:
                # un'API scelta a mano: le preferenze di Pd (registro di Windows, file di
                # impostazioni) non possono cambiare dispositivo
                line.append("-noprefs")
            if output is not None:
                # per numero: per nome (-audioaddoutdev) Pd 0.56 apre il dispositivo sbagliato
                line += ["-audiooutdev", str(output)]
        line += ["-r", str(self.rate), "-audiobuf", str(self.effective_audiobuf_ms())]
        line += ["-send", f"motore-porta {port}"]
        if self.window_pieces is not None:
            # i messaggi di -send partono dopo l'apertura della patch, a deck fermi: è il comando
            # `finestra` di sempre (motore.pd lo smista ai deck)
            line += ["-send", f"motore-comando finestra {self.window_pieces}"]
        line.append(str(patch or self.patch))
        return line


def describe_audio_start(line: list[str], output_name: str | None) -> str:
    """Cosa Pd riceve per l'audio, per il registro all'avvio: uscita scelta, API e flag
    effettivi (quelli della riga di comando, senza i flag fissi e il patch)."""
    end = line.index("-send") if "-send" in line else len(line)
    flags = [arg for arg in line[1:end] if arg not in ("-nogui", "-noadc", "-stderr")]
    apis = [arg for arg in flags if arg in ("-alsa", "-mmio", "-portaudio", "-noaudio")]
    api = apis[0].removeprefix("-") if apis else "scelta da Pd"
    if "-audiooutdev" in flags:
        number = flags[flags.index("-audiooutdev") + 1]
        output = f"dispositivo {number}"
        if output_name:
            output = f"«{output_name}», {output}"
    else:
        output = f"«{output_name}»" if output_name else "predefinita dell'API"
        if sys.platform == "win32" and api == "mmio":
            output = "predefinita di Windows (dispositivo 0 di MMIO)"
    return f"API {api}; uscita {output}; flag: {' '.join(flags)}"


STDERR_TAIL_LINES = 200  # le righe di Pd che la diagnostica ricorda
BUNDLED_PD_VERSION = "0.56-5"  # il Pd che il pacchetto porta con sé: packaging/prepara_pd.py
PD_FOLDER_VERSION = re.compile(r"^[Pp]d-(\d+\.\d+(?:[-.]\d+)*)(?:\.app)?$")


@dataclass(frozen=True)
class EngineDiagnostics:
    """Cosa sta facendo Pd, per chi aiuta a capire un audio che non va (Impostazioni)."""

    pd_path: Path | None
    pd_version: str | None
    command_line: list[str] | None  # None: Pd non è mai partito
    rate: int
    audiobuf_ms: int
    devices: str  # l'uscita di `pd -listdev`, calcolata alla richiesta
    stderr: list[str]
    device_rate: DeviceRate = field(default_factory=lambda: DeviceRate(None, None, None))
    audio_problems: list[AudioProblem] = field(default_factory=list)


def pd_version_from(pd: Path) -> str | None:
    """La versione di Pd: dalla cartella di installazione, se la nomina («Pd-0.56-5.app» su
    macOS); se è il Pd dentro l'app (`pd/bin`, senza versione nel nome: Windows e Linux), quella
    del pacchetto; altrimenti None: `pd -version` non scrive niente su stdout né su stderr in
    Pd 0.56."""
    for part in pd.parts:
        found = PD_FOLDER_VERSION.match(part)
        if found:
            return found.group(1)
    if pd.is_relative_to(resources_dir() / "pd"):
        return BUNDLED_PD_VERSION
    return None


LISTDEV_ATTEMPTS = 3


def decode_pd_output(raw: bytes) -> str:
    """Il testo che Pd scrive su stderr, una riga alla volta. Pd scrive in UTF-8 su ogni sistema
    (nomi dei dispositivi: `u8_nativetoutf8`, s_audio_pa.c e s_audio_mmio.c), ma su Windows il
    testo dopo i due punti degli errori di MMIO lo scrive Windows (`waveOutGetErrorText`, versione
    ANSI) nella code page del sistema: una riga che non è UTF-8 si rilegge con quella, e solo
    allora con i caratteri sostituiti. Con `text=True` Python userebbe la code page ANSI per
    tutto, e gli accenti dei nomi si rovinerebbero."""
    lines = []
    for line in raw.splitlines(keepends=True):
        try:
            lines.append(line.decode("utf-8"))
        except UnicodeDecodeError:
            encoding = locale.getencoding() if sys.platform == "win32" else "utf-8"
            lines.append(line.decode(encoding, errors="replace"))
    return "".join(lines)


def list_devices(
    pd: Path, timeout: float = 5.0, api: str = DEFAULT_API, attempts: int = LISTDEV_ATTEMPTS
) -> str:
    """L'elenco dei dispositivi audio come lo numera Pd (`-listdev`), senza aprire l'audio.

    Con la macchina carica `-listdev` può superare il tempo: si riprova fino a tre volte,
    raddoppiando l'attesa (5, 10, 20 s). Un esito senza l'elenco delle uscite non conta. Se
    nessun tentativo riesce l'elenco è vuoto: un elenco vecchio non è affidabile per scegliere
    l'uscita, vedi `last_known_devices`.
    `attempts`=1 per chi non può aspettare (la diagnostica)."""
    flags = _audio_api(api)
    key = (str(pd), *flags)
    line = [str(pd), "-nogui", "-noaudio", "-stderr", *flags, "-listdev", "-send", "pd quit"]
    for attempt in range(attempts):
        try:
            result = subprocess.run(
                line,
                capture_output=True,
                timeout=timeout * 2**attempt,
                check=False,
                **no_console(),
            )
        except (subprocess.TimeoutExpired, OSError) as error:
            logger.warning("elenco dei dispositivi di Pd non leggibile: %s", error)
            continue
        listing = decode_pd_output(result.stderr + result.stdout)
        if OUTPUT_LIST_HEADER in listing:
            _last_listings[key] = listing
            return listing
        logger.warning("Pd ha risposto a -listdev senza l'elenco delle uscite")
    return ""


def last_known_devices(pd: Path, api: str = DEFAULT_API) -> str:
    """L'ultimo elenco buono di questo Pd e di questa API, vuoto se non c'è. Solo per la
    diagnostica: gli indici di un elenco vecchio possono essere spostati (un DAC USB staccato),
    quindi l'avvio non lo usa mai."""
    return _last_listings.get((str(pd), *_audio_api(api)), "")


def _device_labels(name: str, api: str = DEFAULT_API) -> tuple[str, ...]:
    """Come `pd -listdev` scrive l'uscita `name`.

    - macOS: «Core Audio: <nome>».
    - Linux con PortAudio: «ALSA: <nome>» (s_audio_pa.c: l'API di PortAudio, due punti, il
      dispositivo; «default» e «pulse» sono dispositivi di PortAudio-ALSA).
    - Linux con ALSA: nessun prefisso. Le schede ALSA sono «<scheda> (hardware)» e
      «<scheda> (plug-in)»; il dispositivo aggiunto con `-alsaadd`, che Pd elenca così com'è
      dopo tutte le schede (s_audio_alsa.c, `alsa_getdevs`), è «default» e non ha suffissi.
    - Windows: non si cerca niente nell'elenco, vedi `EngineConfig.command_line`."""
    if sys.platform.startswith("linux"):
        return (f"ALSA: {name}",) if api == "portaudio" else (name,)
    return (f"Core Audio: {name}",)


def output_index(listing: str, name: str, api: str = DEFAULT_API) -> int | None:
    """Il numero dell'uscita `name` nell'elenco di `pd -listdev`; None se non c'è. Se la stessa
    uscita compare più volte vince la prima di `_device_labels`."""
    labels = _device_labels(name, api)
    found: dict[str, int] = {}
    in_outputs = False
    for line in listing.splitlines():
        if line.startswith(OUTPUT_LIST_HEADER):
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


def pick_output(listing: str, system_default: str) -> int:
    """Il numero dell'uscita predefinita del sistema nell'elenco di `pd -listdev`. Mai il
    dispositivo 0 a caso: se non si trova, `AudioOutputUnavailable`."""
    if OUTPUT_LIST_HEADER not in listing:
        raise AudioOutputUnavailable("Non riesco a leggere le uscite audio (Pd non ha risposto).")
    index = output_index(listing, system_default)
    if index is None:
        raise AudioOutputUnavailable(
            f"L'uscita audio {system_default!r} non risulta tra quelle di Pd."
        )
    return index


PORTAUDIO_LINUX_OUTPUTS = ("default", "pulse")  # in ordine di preferenza


def pick_portaudio_output(listing: str) -> tuple[int, str] | None:
    """Con PortAudio su Linux, l'uscita da aprire: «default» o «pulse» di `-listdev -portaudio`,
    cioè il server audio del desktop. Senza `-audiooutdev` Pd apre la prima voce dell'elenco,
    spesso `hw:0` (HDMI, in esclusiva). Se nessuna delle due c'è, None e sceglie Pd: la persona ha
    scelto a mano questa API. Un elenco illeggibile, invece, rifiuta l'avvio come per l'API
    predefinita."""
    if OUTPUT_LIST_HEADER not in listing:
        raise AudioOutputUnavailable("Non riesco a leggere le uscite audio (Pd non ha risposto).")
    for name in PORTAUDIO_LINUX_OUTPUTS:
        index = output_index(listing, name, "portaudio")
        if index is not None:
            return index, name
    logger.warning(
        "nessuna uscita %s tra quelle di PortAudio: Pd apre la prima dell'elenco",
        " o ".join(repr(name) for name in PORTAUDIO_LINUX_OUTPUTS),
    )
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
    bastano due cose: l'eseguibile è `pd.exe` o `pd.com` e il processo è partito prima che si
    scrivesse il PID file (un PID riusato parte dopo)."""
    if sys.platform != "win32":
        line = command_line_of(pid)
        return line is not None and str(patch) in line
    info = winproc.process_info(pid)
    if info is None or PureWindowsPath(info.image).name.lower() not in WINDOWS_PD_IMAGES:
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
        self.command_line: list[str] | None = None  # l'ultima con cui è partito Pd
        self.output_name: str | None = None  # l'uscita scelta da noi, se Pd l'ha trovata
        self._stderr_tail: deque[str] = deque(maxlen=STDERR_TAIL_LINES)

    @property
    def pid(self) -> int | None:
        return self._proc.pid if self._proc else None

    def stderr_tail(self) -> list[str]:
        """Le ultime righe di stderr di Pd, anche di un'esecuzione precedente: se Pd è morto
        e riparte, il motivo della morte resta leggibile."""
        return list(self._stderr_tail)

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
        self.output_name = None
        # con l'API predefinita l'uscita si sceglie per nome (`_device_labels`); con PortAudio su
        # Linux si cerca il server audio del desktop; con un'altra API (portaudio su Windows)
        # `-audiooutdev` non si passa e Pd apre il predefinito di quell'API
        api = self.config.effective_api()
        if not self.config.no_audio and api == DEFAULT_API:
            name = default_output_name()
            if name is not None:
                output = pick_output(await asyncio.to_thread(list_devices, pd), name)
                self.output_name = name
        elif not self.config.no_audio and api == "portaudio" and sys.platform.startswith("linux"):
            listing = await asyncio.to_thread(partial(list_devices, pd, api=api))
            if picked := pick_portaudio_output(listing):
                output, self.output_name = picked
        try:  # Pd su Windows non apre una patch con un percorso accentato: vedi `winpath`
            patch = await asyncio.to_thread(winpath.ascii_patch, self.config.patch)
        except OSError as error:  # nessuna cartella ASCII, o la copia non riesce
            raise EngineUnavailable(f"Non riesco a preparare la patch per Pd: {error}") from error
        line = self.config.command_line(pd, self.port, output, patch)
        self.command_line = line
        logger.info("avvio del motore: %s", " ".join(line))
        logger.info("audio del motore: %s", describe_audio_start(line, self.output_name))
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
            line = decode_pd_output(raw).rstrip()
            self._stderr_tail.append(line)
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

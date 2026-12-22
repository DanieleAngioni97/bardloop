"""Aggiornamento automatico (m12, passo 4): scarica il pacchetto della release, ne controlla
l'impronta SHA-256, lancia l'installazione e fa chiudere l'app. Solo stdlib.

- Windows: il Setup parte staccato dall'app, in silenzio, e rilancia l'app da `[Run]`.
- Mac: uno script `sh` d'appoggio aspetta l'uscita dell'app, sostituisce `Bardloop.app` con la
  versione nel dmg e la riapre; se un passo fallisce rimette la vecchia.

Tutto ciò che tocca il sistema (piattaforma, Popen, rete, cartella di lavoro) si inietta: i test
non lanciano installer veri né toccano la rete.
"""

from __future__ import annotations

import hashlib
import http.client
import json
import logging
import os
import platform
import re
import shutil
import subprocess
import sys
import tempfile
import threading
import time
from collections.abc import Callable
from dataclasses import dataclass, replace
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any
from urllib.error import URLError
from urllib.parse import urlsplit
from urllib.request import Request, urlopen

import platformdirs

from lettore.config import DATA_NAME
from lettore.updates import Asset, UpdateInfo, parse_version
from lettore.version import VERSION

logger = logging.getLogger(__name__)

# I nomi dei pacchetti vivono in `packaging/pacchetti.py`, che nell'app impacchettata non c'è:
# qui sono ricopiati e un test (`tests/packaging/test_pacchetti.py`) li tiene uguali.
MAC_PACKAGE = "Bardloop-mac-arm64.dmg"
WINDOWS_PACKAGE = "Bardloop-windows-setup.exe"

LOG_FILE = Path(platformdirs.user_log_dir(DATA_NAME, appauthor=False)) / "aggiornamento.log"
TIMEOUT_S = 30.0  # per ogni lettura: una connessione ferma non blocca l'aggiornamento per sempre
CHUNK_BYTES = 256 * 1024
MAX_CHECKSUM_BYTES = 4096  # un `.sha256` vero pesa un centinaio di byte
SCRIPT_NAME = "aggiorna.sh"
# creationflags di Windows (le costanti di `subprocess` esistono solo lì)
DETACHED_PROCESS, CREATE_NEW_PROCESS_GROUP = 0x00000008, 0x00000200
# /FORCECLOSEAPPLICATIONS: senza, un `pd.exe` ancora vivo blocca i file, Inno annulla e rimette la
# vecchia versione. Opzioni: https://jrsoftware.org/ishelp/topic_setupcmdline.htm
WINDOWS_SETUP_ARGS = [
    "/VERYSILENT",
    "/SUPPRESSMSGBOXES",
    "/NORESTART",
    "/CLOSEAPPLICATIONS",
    "/FORCECLOSEAPPLICATIONS",
]
LOG_ARG = "/LOG="  # Inno scrive qui il suo log (file fisso, sovrascritto a ogni installazione)
# Scritto prima di lanciare l'installer, letto al riavvio: dice se l'aggiornamento è riuscito.
# Accanto al log, in una cartella stabile (non temporanea) che nessuna pulizia tocca.
MARKER_FILE = LOG_FILE.with_name("aggiornamento-in-corso.json")
MARKER_MAX_AGE = timedelta(days=1)  # più vecchio: un'installazione dimenticata, non si crede
# l'interfaccia legge lo stato ogni 500 ms: tre letture, perché veda «riavvio» prima che l'app esca
RESTART_PAUSE_S = 1.5
RELAUNCH_ARG = "/RELAUNCH"  # per `ShouldRelaunch` in packaging/bardloop.iss

_SHA256 = re.compile(r"[0-9a-fA-F]{64}")

# --- fasi dello stato (il contratto con l'interfaccia) -------------------------------------

IDLE, DOWNLOADING, VERIFYING, INSTALLING, RESTARTING, FAILED = (
    "fermo",
    "scarica",
    "verifica",
    "installa",
    "riavvio",
    "errore",
)
BUSY = {DOWNLOADING, VERIFYING, INSTALLING, RESTARTING}


@dataclass(frozen=True)
class UpdateStatus:
    phase: str = IDLE
    downloaded: int = 0  # byte
    total: int = 0  # byte; 0 se non lo so
    message: str = ""  # in italiano, pieno solo con `errore`


class UpdateRefused(Exception):  # noqa: N818 - non è un guasto del programma, è un rifiuto
    """L'installazione non può partire; il testo dice perché, in italiano."""


class _Failed(Exception):
    """Un passo dell'aggiornamento è fallito; il testo è per l'utente."""


@dataclass(frozen=True)
class FailedUpdate:
    """Un aggiornamento partito e non riuscito: l'app è ancora alla versione di prima."""

    version: str  # quella attesa
    page_url: str  # la pagina della release, per installare a mano
    log_file: str  # il log del Setup (o dello script del Mac)

    @property
    def message(self) -> str:
        return (
            f"L'aggiornamento a {self.version} non è riuscito: chiudi Bardloop e installa "
            "a mano dalla pagina della release."
        )


def _discard(file: Path) -> None:
    try:
        file.unlink(missing_ok=True)
    except OSError as error:
        logger.warning("aggiornamento: non riesco a cancellare %s (%s)", file, error)


def _write_marker(file: Path, info: UpdateInfo, log_file: Path) -> None:
    file.parent.mkdir(parents=True, exist_ok=True)
    marker = {
        "from_version": VERSION,
        "expected_version": info.version,
        "log_file": str(log_file),
        "page_url": info.page_url,
        "created": datetime.now(UTC).isoformat(),
    }
    file.write_text(json.dumps(marker, ensure_ascii=False), encoding="utf-8")


def take_failed_update(
    marker_file: Path, current: str | None = None, now: datetime | None = None
) -> FailedUpdate | None:
    """Legge e cancella il marcatore di un aggiornamento in corso. Ritorna l'aggiornamento
    non riuscito se la versione in uso è ancora sotto quella attesa; None se non c'è il
    marcatore, è illeggibile o vecchio di più di un giorno, o se l'aggiornamento è riuscito."""
    try:
        raw = marker_file.read_text(encoding="utf-8")
    except FileNotFoundError:
        return None
    except (OSError, UnicodeDecodeError) as error:
        logger.warning("aggiornamento: marcatore illeggibile (%s)", error)
        _discard(marker_file)
        return None
    _discard(marker_file)  # in ogni caso si legge una volta sola
    try:
        data = json.loads(raw)
        expected, page_url = str(data["expected_version"]), str(data.get("page_url", ""))
        log_file = str(data.get("log_file", ""))
        created = datetime.fromisoformat(data["created"])
    except (ValueError, KeyError, TypeError, AttributeError) as error:
        logger.warning("aggiornamento: marcatore non valido (%s)", error)
        return None
    if created.tzinfo is None:
        created = created.replace(tzinfo=UTC)
    if (now or datetime.now(UTC)) - created > MARKER_MAX_AGE:
        return None
    wanted, running = parse_version(expected), parse_version(current or VERSION)
    if wanted is None or running is None or running >= wanted:
        return None
    return FailedUpdate(expected, page_url, log_file)


# --- ambiente e scelta del pacchetto -------------------------------------------------------


@dataclass(frozen=True)
class Environment:
    system: str  # `platform.system()`: Darwin, Windows, Linux
    machine: str  # `platform.machine()`: arm64, AMD64, x86_64
    frozen: bool
    executable: Path
    pid: int

    @classmethod
    def current(cls) -> Environment:
        return cls(
            platform.system(),
            platform.machine(),
            bool(getattr(sys, "frozen", False)),
            Path(sys.executable),
            os.getpid(),
        )


@dataclass(frozen=True)
class Package:
    asset: Asset
    checksum: Asset


def package_name(system: str, machine: str) -> str | None:
    """Il pacchetto di questo sistema, o None se non c'è (Mac Intel e Linux: fuori per ora)."""
    if system == "Darwin" and machine == "arm64":
        return MAC_PACKAGE
    if system == "Windows":
        return WINDOWS_PACKAGE
    return None


def find_package(assets: tuple[Asset, ...], name: str) -> Package | None:
    """Il pacchetto `name` con la sua impronta `.sha256`; senza l'impronta non si installa."""
    by_name = {a.name: a for a in assets}
    asset, checksum = by_name.get(name), by_name.get(f"{name}.sha256")
    if asset is None or checksum is None:
        return None
    return Package(asset, checksum)


def mac_bundle(executable: Path) -> Path | None:
    """`/Applications/Bardloop.app` da `…/Bardloop.app/Contents/MacOS/Bardloop`."""
    parts = executable.parents
    if len(parts) < 3 or parts[0].name != "MacOS" or parts[2].suffix != ".app":
        return None
    return parts[2]


def _is_writable(folder: Path) -> bool:
    return os.access(folder, os.W_OK)


def installability(
    env: Environment,
    assets: tuple[Asset, ...],
    is_writable: Callable[[Path], bool] = _is_writable,
) -> str:
    """Il motivo, in italiano, per cui questa app non può aggiornarsi da sola; vuoto se può."""
    if not env.frozen:
        return "Aggiornamento automatico solo dall'app installata."
    name = package_name(env.system, env.machine)
    if name is None:
        return "Aggiornamento automatico non disponibile su questo sistema."
    if env.system == "Darwin":
        bundle = mac_bundle(env.executable)
        if bundle is None:
            return "Non trovo l'app Bardloop da sostituire: aggiorna dalla pagina della release."
        if "AppTranslocation" in str(bundle):
            return (
                "Bardloop gira da una copia isolata di macOS: spostala nella cartella "
                "Applicazioni e riaprila."
            )
        if not is_writable(bundle.parent):
            return "La cartella di Bardloop non è scrivibile: aggiorna dalla pagina della release."
    if find_package(assets, name) is None:
        return "Questa release non contiene il pacchetto per il tuo sistema."
    return ""


# --- script d'appoggio del Mac -------------------------------------------------------------

MAC_SCRIPT = r"""#!/bin/sh
# Aggiornamento di Bardloop sul Mac. Lo lancia l'app, che poi esce: aspetta la sua uscita,
# sostituisce il bundle con quello del dmg e lo riapre. Se un passo fallisce rimette il vecchio.
# Uso: aggiorna.sh PID DMG BUNDLE LOG
PID="$1"
DMG="$2"
APP="$3"
LOG="$4"
NEW="$APP.nuova"
BACKUP="$APP.vecchia"
MOUNT=""
SWAPPED=0

exec >>"$LOG" 2>&1

log() {
    echo "$(date '+%Y-%m-%d %H:%M:%S') aggiornamento: $*"
}

detach() {
    if [ -n "$MOUNT" ]; then
        hdiutil detach "$MOUNT" -quiet || hdiutil detach "$MOUNT" -force -quiet \
            || log "non riesco a smontare $MOUNT"
        rmdir "$MOUNT" 2>/dev/null
        MOUNT=""
    fi
}

fail() {
    log "ERRORE: $*"
    rm -rf "$NEW"
    if [ "$SWAPPED" = 1 ]; then
        rm -rf "$APP"
        if mv "$BACKUP" "$APP"; then
            log "rimessa la versione precedente"
        else
            log "NON riesco a rimettere la versione precedente: è in $BACKUP"
        fi
    fi
    detach
    rm -f "$DMG"
    open "$APP" || log "non riesco a riaprire la versione precedente"
    exit 1
}

tries=0
while kill -0 "$PID" 2>/dev/null; do
    tries=$((tries + 1))
    if [ "$tries" -gt 240 ]; then
        log "l'app (PID $PID) non esce entro 60 s: non tocco niente"
        exit 1
    fi
    sleep 0.25
done

log "inizio: $DMG su $APP"
rm -rf "$NEW"
[ -d "$APP" ] && rm -rf "$BACKUP"

MOUNT=$(mktemp -d "${TMPDIR:-/tmp}/bardloop-dmg.XXXXXX") || fail "cartella di montaggio non creata"
hdiutil attach -nobrowse -readonly -mountpoint "$MOUNT" "$DMG" \
    || fail "non riesco ad aprire il pacchetto"
ditto "$MOUNT/Bardloop.app" "$NEW" || fail "copia della nuova app non riuscita"
codesign --verify --deep --strict "$NEW" || fail "la firma della nuova app non è valida"

mv "$APP" "$BACKUP" || fail "non riesco a mettere da parte la versione attuale"
SWAPPED=1
mv "$NEW" "$APP" || fail "non riesco a mettere al suo posto la nuova app"
xattr -dr com.apple.quarantine "$APP" || log "xattr: niente da togliere (o non riuscito)"

detach
open "$APP" || fail "non riesco a riaprire Bardloop"
rm -rf "$BACKUP"
rm -f "$DMG"
log "fatto"
"""


def write_mac_script(folder: Path) -> Path:
    script = folder / SCRIPT_NAME
    script.write_text(MAC_SCRIPT, encoding="utf-8")
    script.chmod(0o700)
    return script


# --- l'aggiornamento in corso --------------------------------------------------------------


def _check_url(url: str) -> None:
    """Solo https; http solo verso questo computer (server locale delle prove)."""
    parts = urlsplit(url)
    if parts.scheme == "https" or (
        parts.scheme == "http" and parts.hostname in {"127.0.0.1", "localhost", "::1"}
    ):
        return
    raise _Failed("L'indirizzo dell'aggiornamento non è sicuro: non lo scarico.")


def _default_work_dir() -> Path:
    return Path(tempfile.mkdtemp(prefix="bardloop-aggiornamento-"))


class Updater:
    """Una installazione alla volta; lo stato si legge da qualunque thread."""

    def __init__(
        self,
        env: Environment | None = None,
        *,
        opener: Callable[[Request, float], Any] | None = None,
        popen: Callable[..., Any] = subprocess.Popen,
        work_dir_factory: Callable[[], Path] = _default_work_dir,
        log_file: Path = LOG_FILE,
        marker_file: Path | None = None,
        quit_app: Callable[[], None] | None = None,
        is_writable: Callable[[Path], bool] = _is_writable,
        sleep: Callable[[float], None] = time.sleep,
    ) -> None:
        self.env = env or Environment.current()
        self.quit_app = quit_app  # lo imposta desktop.py: chiude la finestra come l'utente
        self._opener = opener or (lambda request, timeout: urlopen(request, timeout=timeout))  # noqa: S310 - https o loopback, controllato da `_check_url`
        self._popen = popen
        self._work_dir_factory = work_dir_factory
        self._log_file = log_file
        self._marker_file = marker_file or MARKER_FILE  # letto qui, così i test lo spostano
        self._is_writable = is_writable
        self._sleep = sleep
        self._lock = threading.Lock()
        self._state = UpdateStatus()
        self._thread: threading.Thread | None = None

    # -- lettura

    def status(self) -> UpdateStatus:
        with self._lock:
            return self._state

    def installability(self, assets: tuple[Asset, ...]) -> str:
        return installability(self.env, assets, self._is_writable)

    def take_failed_update(self) -> FailedUpdate | None:
        """All'avvio: l'aggiornamento di prima è fallito? Legge e cancella il marcatore."""
        return take_failed_update(self._marker_file)

    def wait(self, timeout_s: float = 10.0) -> bool:
        """Aspetta la fine del thread d'installazione (per i test). True se è finito."""
        thread = self._thread
        if thread is not None:
            thread.join(timeout_s)
            return not thread.is_alive()
        return True

    # -- avvio

    def start(self, info: UpdateInfo) -> None:
        """Avvia download, verifica e installazione in un thread. `UpdateRefused` se non si può."""
        if not info.available:
            raise UpdateRefused("Non c'è nessun aggiornamento da installare.")
        if reason := self.installability(info.assets):
            raise UpdateRefused(reason)
        with self._lock:
            if self._state.phase in BUSY:
                raise UpdateRefused("Un aggiornamento è già in corso.")
            self._state = UpdateStatus(DOWNLOADING)
            self._thread = threading.Thread(
                target=self._run, args=(info,), name="aggiornamento", daemon=True
            )
        self._thread.start()

    # -- il lavoro, nel thread

    def _set(self, **changes: Any) -> None:
        with self._lock:
            self._state = replace(self._state, **changes)

    def _run(self, info: UpdateInfo) -> None:
        work: Path | None = None
        try:
            name = package_name(self.env.system, self.env.machine)
            package = find_package(info.assets, name) if name else None
            if package is None:  # già escluso da `installability`, ma lo stato può essere cambiato
                raise _Failed("Questa release non contiene il pacchetto per il tuo sistema.")
            work = self._work_dir_factory()
            expected = self._fetch_checksum(package.checksum)
            path = self._download(package.asset, work)
            package_file = self._verify(path, expected)
            self._install(package_file, work, info)
        except _Failed as failure:
            self._fail(str(failure), work)
        except (URLError, http.client.HTTPException, TimeoutError, ConnectionError) as error:
            logger.warning("aggiornamento: download non riuscito (%s)", error)
            self._fail(
                "Non riesco a scaricare l'aggiornamento: controlla la connessione e riprova.", work
            )
        except OSError as error:
            logger.warning("aggiornamento: errore sul disco (%s)", error)
            self._fail(
                "Non riesco a scrivere il file dell'aggiornamento: c'è spazio sul disco?", work
            )
        except Exception:
            logger.exception("aggiornamento: errore imprevisto")
            self._fail("L'aggiornamento non è riuscito per un errore imprevisto.", work)
        else:
            self._close_app()

    def _fail(self, message: str, work: Path | None) -> None:
        if work is not None:
            shutil.rmtree(work, ignore_errors=True)  # niente file a metà né pacchetti scartati
        self._set(phase=FAILED, message=message)

    def _request(self, url: str) -> Any:
        _check_url(url)
        request = Request(url, headers={"User-Agent": f"Bardloop/{VERSION}"})  # noqa: S310
        return self._opener(request, TIMEOUT_S)

    def _fetch_checksum(self, asset: Asset) -> str:
        with self._request(asset.url) as reply:
            data = reply.read(MAX_CHECKSUM_BYTES)
        try:
            words = data.decode("ascii").split()
        except UnicodeDecodeError:
            words = []
        if not words or _SHA256.fullmatch(words[0]) is None:
            raise _Failed("L'impronta dell'aggiornamento non è leggibile: non lo installo.")
        return words[0].lower()

    def _download(self, asset: Asset, work: Path) -> Path:
        target = work / asset.name
        part = target.with_name(target.name + ".part")
        with self._request(asset.url) as reply, part.open("wb") as out:
            headers = getattr(reply, "headers", None)
            declared = headers.get("Content-Length") if headers is not None else None
            total = asset.size_bytes or (int(declared) if declared and declared.isdigit() else 0)
            self._set(phase=DOWNLOADING, downloaded=0, total=total)
            done = 0
            while chunk := reply.read(CHUNK_BYTES):
                out.write(chunk)
                done += len(chunk)
                self._set(downloaded=done)
        return part

    def _verify(self, part: Path, expected: str) -> Path:
        self._set(phase=VERIFYING)
        digest = hashlib.sha256()
        with part.open("rb") as file:
            while chunk := file.read(1 << 20):
                digest.update(chunk)
        if digest.hexdigest() != expected:
            logger.warning(
                "aggiornamento: impronta diversa (%s, attesa %s)", digest.hexdigest(), expected
            )
            raise _Failed(
                "Il file scaricato non corrisponde alla sua impronta SHA-256: non lo installo."
            )
        return part.replace(part.with_suffix(""))  # «.part» via: ora il pacchetto è verificato

    def _install(self, package: Path, work: Path, info: UpdateInfo) -> None:
        self._set(phase=INSTALLING)
        marked = False
        try:
            # la cartella del log: Inno si ferma con un errore se non può creare il file
            self._log_file.parent.mkdir(parents=True, exist_ok=True)
            if self.env.system == "Windows":
                command = [
                    str(package),
                    *WINDOWS_SETUP_ARGS,
                    f"{LOG_ARG}{self._log_file}",
                    RELAUNCH_ARG,
                ]
                extra: dict[str, Any] = {
                    "creationflags": DETACHED_PROCESS | CREATE_NEW_PROCESS_GROUP
                }
            else:
                bundle = mac_bundle(self.env.executable)
                if bundle is None:
                    raise _Failed("Non trovo l'app Bardloop da sostituire.")
                script = write_mac_script(work)
                command = [
                    "/bin/sh",
                    str(script),
                    str(self.env.pid),
                    str(package),
                    str(bundle),
                    str(self._log_file),
                ]
                extra = {"start_new_session": True}
            marked = self._mark_update(info)
            self._popen(
                command,
                stdin=subprocess.DEVNULL,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                close_fds=True,
                **extra,
            )
        except OSError as error:
            if marked:
                _discard(self._marker_file)  # non è partito niente: nessun falso «non riuscito»
            logger.warning("aggiornamento: l'installazione non parte (%s)", error)
            raise _Failed("Non riesco ad avviare l'installazione dell'aggiornamento.") from error

    def _mark_update(self, info: UpdateInfo) -> bool:
        """Scrive il marcatore prima di lanciare l'installer. Senza, l'aggiornamento parte lo
        stesso: perde solo la diagnosi di un eventuale fallimento."""
        try:
            _write_marker(self._marker_file, info, self._log_file)
        except OSError as error:
            logger.warning("aggiornamento: marcatore non scritto (%s)", error)
            return False
        return True

    def _close_app(self) -> None:
        self._set(phase=RESTARTING)
        self._sleep(RESTART_PAUSE_S)
        if self.quit_app is None:
            logger.warning("aggiornamento: nessuna funzione per chiudere l'app")
            return
        try:
            self.quit_app()
        except Exception:
            logger.exception("aggiornamento: la chiusura dell'app non è riuscita")

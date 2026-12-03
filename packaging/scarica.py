"""Scarica un file e ne verifica l'impronta SHA-256; estrae uno zip senza uscire dalla cartella.

Solo libreria standard. Lo usano gli script di `packaging/` che girano in CI.
"""

from __future__ import annotations

import hashlib
import logging
import shutil
import ssl
import subprocess
import time
import urllib.error
import urllib.request
import zipfile
from pathlib import Path
from urllib.parse import unquote, urlparse

logger = logging.getLogger("scarica")

CHUNK = 1 << 20
TIMEOUT_S = 120.0
BACKOFF_S = 5.0


def sha256_of(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as file:
        while chunk := file.read(CHUNK):
            digest.update(chunk)
    return digest.hexdigest()


def verify_sha256(path: Path, expected: str) -> None:
    actual = sha256_of(path)
    if actual != expected.lower():
        raise ValueError(
            f"impronta SHA-256 di {path.name} sbagliata: atteso {expected}, trovato {actual}"
        )


def _fetch(url: str, destination: Path) -> None:
    """Python, e curl se Python non riesce a verificare il certificato: sul runner Windows non
    completa la catena di msp.ucsd.edu, curl (Schannel) sì. Il controllo che conta resta
    l'impronta SHA-256 fissata."""
    try:
        with (
            urllib.request.urlopen(url, timeout=TIMEOUT_S) as response,  # noqa: S310
            destination.open("wb") as out,
        ):
            shutil.copyfileobj(response, out, CHUNK)
        return
    except urllib.error.URLError as error:
        curl = shutil.which("curl")
        if not isinstance(error.reason, ssl.SSLCertVerificationError) or curl is None:
            raise
        logger.warning("certificato non verificato da Python (%s): riprovo con curl", error.reason)
    destination.unlink(missing_ok=True)
    subprocess.run(
        [curl, "-fsSL", "--retry", "2", "-o", str(destination), url],
        check=True,
        timeout=TIMEOUT_S * 2,
    )


def download(url: str, directory: Path, sha256: str | None = None, attempts: int = 4) -> Path:
    """Scarica `url` in `directory` (nuova o vuota) con qualche nuovo tentativo.

    Con `sha256` il file sbagliato viene cancellato e l'errore sale: non si usa mai un file
    che non è quello atteso.
    """
    directory.mkdir(parents=True, exist_ok=True)
    destination = directory / Path(unquote(urlparse(url).path)).name
    for attempt in range(1, attempts + 1):
        try:
            logger.info("scarico %s (tentativo %d)", url, attempt)
            _fetch(url, destination)
            break
        except (OSError, subprocess.CalledProcessError, subprocess.TimeoutExpired) as error:
            destination.unlink(missing_ok=True)
            if attempt == attempts:
                raise
            logger.warning("scaricamento fallito (%s): riprovo", error)
            time.sleep(BACKOFF_S * attempt)
    if sha256 is not None:
        try:
            verify_sha256(destination, sha256)
        except ValueError:
            destination.unlink()
            raise
    return destination


def extract_zip(archive: Path, destination: Path) -> None:
    """Estrae lo zip; un membro che finirebbe fuori da `destination` ferma tutto."""
    destination.mkdir(parents=True, exist_ok=True)
    root = destination.resolve()
    with zipfile.ZipFile(archive) as zipped:
        for member in zipped.namelist():
            if not (root / member).resolve().is_relative_to(root):
                raise ValueError(f"{archive.name}: «{member}» esce dalla cartella di destinazione")
        zipped.extractall(destination)

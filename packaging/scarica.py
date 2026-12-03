"""Scarica un file e ne verifica l'impronta SHA-256; estrae uno zip senza uscire dalla cartella.

Solo libreria standard. Lo usano gli script di `packaging/` che girano in CI.
"""

from __future__ import annotations

import hashlib
import logging
import shutil
import ssl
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


def _fetch(url: str, destination: Path, unverified_ok: bool) -> None:
    """Scarica con Python. Se il certificato del sito non si verifica (msp.ucsd.edu sul runner
    Windows: catena non riconosciuta né da Python né da curl/Schannel) e il file ha un'impronta
    SHA-256 fissata, riprova senza verificare il certificato: l'impronta, controllata dopo,
    garantisce comunque che il file sia quello atteso."""
    try:
        _copy(urllib.request.urlopen(url, timeout=TIMEOUT_S), destination)  # noqa: S310
        return
    except urllib.error.URLError as error:
        if not (unverified_ok and isinstance(error.reason, ssl.SSLCertVerificationError)):
            raise
        logger.warning(
            "certificato di %s non verificato (%s): scarico senza verifica, conta l'impronta",
            urlparse(url).hostname,
            error.reason,
        )
    context = ssl._create_unverified_context()  # noqa: S323 - l'impronta fissata è il controllo
    _copy(urllib.request.urlopen(url, timeout=TIMEOUT_S, context=context), destination)  # noqa: S310


def _copy(response: object, destination: Path) -> None:
    with response as source, destination.open("wb") as out:  # type: ignore[attr-defined]
        shutil.copyfileobj(source, out, CHUNK)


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
            _fetch(url, destination, unverified_ok=sha256 is not None)
            break
        except OSError as error:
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

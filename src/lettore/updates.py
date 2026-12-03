"""Controllo degli aggiornamenti: legge l'ultima release su GitHub e la confronta con la versione
in uso. Senza rete, senza release o con una risposta rotta non c'è nessun aggiornamento e nessun
errore: l'app non deve dire nulla (m10, passo 3). Solo stdlib, nessuna dipendenza.
"""

from __future__ import annotations

import http.client
import json
import logging
import os
import re
from dataclasses import dataclass
from typing import Any
from urllib.error import HTTPError
from urllib.request import Request, urlopen

from lettore.version import VERSION

logger = logging.getLogger(__name__)

REPO = "DanieleAngioni97/bardloop"
LATEST_RELEASE_URL = f"https://api.github.com/repos/{REPO}/releases/latest"
URL_ENV = "LETTORE_AGGIORNAMENTI_URL"  # sostituisce l'URL di GitHub: prove con un server locale
TIMEOUT_S = 3.0  # breve: il controllo non deve mai far aspettare l'app
MAX_BODY_BYTES = 1_000_000  # una release vera pesa pochi KB

_VERSION = re.compile(r"[vV]?(\d+)\.(\d+)\.(\d+)")


@dataclass(frozen=True)
class Asset:
    """Un file allegato alla release (zip del Mac, Setup di Windows…)."""

    name: str
    url: str  # download diretto
    size_bytes: int


@dataclass(frozen=True)
class UpdateInfo:
    available: bool
    version: str = ""  # l'ultima release, senza prefisso «v»
    page_url: str = ""  # la pagina della release su GitHub
    assets: tuple[Asset, ...] = ()


NO_UPDATE = UpdateInfo(available=False)


def parse_version(text: str) -> tuple[int, int, int] | None:
    """«1.2.3» o «v1.2.3» → (1, 2, 3); qualunque altra forma → None."""
    match = _VERSION.fullmatch(text.strip())
    if match is None:
        return None
    major, minor, patch = match.groups()
    return int(major), int(minor), int(patch)


def _assets(raw: object) -> tuple[Asset, ...]:
    if not isinstance(raw, list):
        return ()
    found: list[Asset] = []
    for item in raw:
        if not isinstance(item, dict):
            continue
        name, url, size = item.get("name"), item.get("browser_download_url"), item.get("size", 0)
        if not isinstance(name, str) or not isinstance(url, str):
            continue
        found.append(Asset(name, url, size if isinstance(size, int) else 0))
    return tuple(found)


def _fetch_release(url: str, timeout_s: float) -> dict[str, Any] | None:
    request = Request(  # noqa: S310 - URL https fisso di GitHub (i test passano uno locale)
        url,
        headers={"Accept": "application/vnd.github+json", "User-Agent": f"Bardloop/{VERSION}"},
    )
    try:
        with urlopen(request, timeout=timeout_s) as reply:  # noqa: S310
            data = json.loads(reply.read(MAX_BODY_BYTES))
    except HTTPError as error:
        if error.code == 404:
            logger.info("aggiornamenti: nessuna release pubblicata ancora")
        else:
            logger.info("aggiornamenti: GitHub ha risposto %s", error.code)
        return None
    except (OSError, http.client.HTTPException) as error:  # rete assente, timeout, connessione
        logger.info("aggiornamenti: controllo non riuscito (%s)", error)
        return None
    except ValueError as error:  # JSON rotto o testo non decodificabile
        logger.info("aggiornamenti: risposta non leggibile (%s)", error)
        return None
    if not isinstance(data, dict):
        logger.info("aggiornamenti: risposta inattesa")
        return None
    return data


def check_for_update(
    current: str = VERSION, *, url: str | None = None, timeout_s: float = TIMEOUT_S
) -> UpdateInfo:
    """Chiede a GitHub l'ultima release. Sincrona e bloccante (al massimo `timeout_s`): chi la
    chiama dall'app la lancia in un thread. Non solleva mai: ogni problema vale «nessun
    aggiornamento». Senza `url` vale LETTORE_AGGIORNAMENTI_URL, se c'è, altrimenti GitHub."""
    release = _fetch_release(url or os.environ.get(URL_ENV) or LATEST_RELEASE_URL, timeout_s)
    if release is None:
        return NO_UPDATE
    tag, page_url = release.get("tag_name"), release.get("html_url")
    if not isinstance(tag, str) or not isinstance(page_url, str):
        logger.info("aggiornamenti: nella release mancano il tag o la pagina")
        return NO_UPDATE
    latest, mine = parse_version(tag), parse_version(current)
    if latest is None or mine is None:
        logger.info("aggiornamenti: versione non confrontabile (%r contro %r)", tag, current)
        return NO_UPDATE
    return UpdateInfo(
        available=latest > mine,
        version=".".join(map(str, latest)),
        page_url=page_url,
        assets=_assets(release.get("assets")),
    )

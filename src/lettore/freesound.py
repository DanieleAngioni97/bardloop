"""Freesound (https://freesound.org/docs/api/): cerca suoni CC0, accede con OAuth2 e PKCE, scarica.

Cercare e ascoltare le anteprime vuole solo la chiave API; scaricare l'originale vuole il login
dell'utente. Il login usa Freesound stesso come destinazione: dopo «Authorize» la pagina mostra un
codice, che l'utente incolla nell'app. Chiavi e accesso stanno in un file della configurazione
dell'utente, leggibile solo da lui: mai in git né nella cartella dei dati.
"""

from __future__ import annotations

import base64
import hashlib
import json
import logging
import os
import re
import secrets
import time
from collections.abc import Callable, Mapping
from dataclasses import asdict, dataclass, field
from pathlib import Path, PurePosixPath
from typing import Any, BinaryIO, Literal
from urllib.error import HTTPError
from urllib.parse import urlencode
from urllib.request import Request, urlopen

from lettore.filenames import WINDOWS_FORBIDDEN, avoid_windows_device

logger = logging.getLogger(__name__)

API = "https://freesound.org/apiv2"
# la pagina di Freesound che mostra il codice da incollare: è il redirect registrato con le chiavi,
# e Freesound lo vuole sia nell'autorizzazione sia nello scambio del codice
REDIRECT_URI = "https://freesound.org/home/app_permissions/permission_granted/"
CC0_FILTER = 'license:"Creative Commons 0"'
CC0_LICENSE = "creativecommons.org/publicdomain/zero/"
PAGE_SIZE = 20
TIMEOUT_S = 30
# un accesso che scade entro questo margine si rinnova prima di usarlo
REFRESH_MARGIN_S = 60
# formati che la conversione per il motore legge; gli altri (ogg) si scaricano come anteprima mp3
READABLE = {"wav", "aiff", "aif", "flac", "mp3", "m4a"}
MAX_NAME = 80
# tutto ciò che la scheda del suono mostra arriva nella stessa chiamata della ricerca
SEARCH_FIELDS = (
    "id,name,duration,username,license,url,previews,tags,type,images,filesize,"
    "description,avg_rating,num_ratings,num_downloads,created,samplerate,channels"
)
# un originale si legge a pezzi di questa misura, così l'interfaccia vede l'avanzamento
CHUNK_BYTES = 64 * 1024
# tipo di suono della soundboard → filtro di Freesound; lo sparso non ne ha uno. Per i loop i tag,
# non il descrittore loopable: sul catalogo vero scarta quasi tutti gli ambienti (docs/decisioni.md)
LOOP_TAGS = "tag:(loop OR ambience OR ambient OR atmosphere OR soundscape)"
KIND_FILTERS = {"loop": LOOP_TAGS, "colpo": "single_event:true", "sparso": None}

Kind = Literal["loop", "colpo", "sparso"]
SortOrder = Literal["score", "downloads_desc", "rating_desc", "duration_asc"]


class FreesoundError(Exception):
    """Un errore da mostrare all'utente così com'è."""


class NotConfigured(FreesoundError):
    def __init__(self) -> None:
        super().__init__("Freesound non è configurato: inserisci client id e chiave API")


class NotLoggedIn(FreesoundError):
    def __init__(self) -> None:
        super().__init__("Per scaricare serve l'accesso a Freesound: premi Accedi a Freesound")


@dataclass(frozen=True)
class Response:
    status: int
    body: bytes
    length: int | None = None  # Content-Length, se il server l'ha detto


# byte arrivati, byte attesi (None se non si sa)
Progress = Callable[[int, int | None], None]
Transport = Callable[..., Response]  # (request, progress=None)


def read_in_chunks(
    stream: BinaryIO, total: int | None, progress: Progress, size: int = CHUNK_BYTES
) -> bytes:
    """Legge tutto lo stream a pezzi, dicendo a `progress` quanto è arrivato dopo ogni pezzo."""
    parts: list[bytes] = []
    done = 0
    progress(done, total)
    while chunk := stream.read(size):
        parts.append(chunk)
        done += len(chunk)
        progress(done, total)
    return b"".join(parts)


def urllib_transport(request: Request, progress: Progress | None = None) -> Response:
    try:
        with urlopen(request, timeout=TIMEOUT_S) as reply:  # noqa: S310 - solo URL https di Freesound
            header = reply.headers.get("Content-Length")
            length = int(header) if header and header.isdigit() else None
            body = read_in_chunks(reply, length, progress) if progress else reply.read()
            return Response(reply.status, body, length)
    except HTTPError as error:
        return Response(error.code, error.read())


def _text(value: object) -> str | None:
    """Un testo di Freesound; assente, nullo o vuoto → None."""
    if not isinstance(value, str) or not value.strip():
        return None
    return value


def _number[T: (int, float)](value: object, kind: type[T]) -> T | None:
    """Un numero di Freesound; assente, nullo o illeggibile → None (lo zero è un valore)."""
    if isinstance(value, bool) or not isinstance(value, int | float):
        return None
    return kind(value)


_LICENSE_PATH = re.compile(r"creativecommons\.org/licenses/(?P<code>[^/]+)/(?P<version>[^/]+)/?$")


def _license_name(url: object) -> str | None:
    """Il nome leggibile di una licenza data come URL ("CC0", "CC BY-NC 4.0"); un URL che non
    si riconosce resta com'è, così l'utente vede comunque quale licenza è."""
    link = _text(url)
    if link is None:
        return None
    if CC0_LICENSE in link:
        return "CC0"
    match = _LICENSE_PATH.search(link)
    if match is None:
        return link
    code = match["code"].upper() if match["code"] != "sampling+" else "Sampling+"
    return f"CC {code} {match['version']}"


@dataclass(frozen=True)
class Result:
    id: int
    name: str
    duration_s: float
    author: str
    tags: list[str]
    preview: str  # mp3 di alta qualità, ascoltabile senza login
    page: str  # la pagina del suono su Freesound
    waveform: str | None = None  # immagine della forma d'onda, se Freesound l'ha calcolata
    size_bytes: int | None = None  # peso dell'originale
    license: str | None = None
    file_type: str | None = None
    description: str | None = None
    rating: float | None = None
    num_ratings: int | None = None
    downloads: int | None = None
    created: str | None = None
    samplerate: int | None = None
    channels: int | None = None
    waveform_l: str | None = None
    spectrogram_l: str | None = None


@dataclass(frozen=True)
class Filters:
    """Cosa restringe una ricerca, oltre alla licenza CC0 che vale sempre."""

    kind: Kind | None = None
    min_s: float | None = None
    max_s: float | None = None
    sort: SortOrder = "score"

    def query(self) -> str:
        parts = [CC0_FILTER]
        if self.kind and KIND_FILTERS[self.kind]:
            parts.append(KIND_FILTERS[self.kind])
        if self.min_s is not None or self.max_s is not None:
            low = "*" if self.min_s is None else f"{self.min_s:g}"
            high = "*" if self.max_s is None else f"{self.max_s:g}"
            parts.append(f"duration:[{low} TO {high}]")
        return " ".join(parts)


@dataclass(frozen=True)
class SearchPage:
    total: int
    results: list[Result]
    more: bool


@dataclass(frozen=True)
class Downloaded:
    filename: str
    data: bytes
    author: str
    page: str
    preview: bool  # True: l'originale non era leggibile, è l'anteprima mp3


@dataclass
class _Account:
    client_id: str = ""
    api_key: str = ""
    access_token: str | None = None
    refresh_token: str | None = None
    expires_at: float = 0


@dataclass
class _Pending:
    state: str
    verifier: str = field(repr=False)


def _challenge(verifier: str) -> str:
    digest = hashlib.sha256(verifier.encode()).digest()
    return base64.urlsafe_b64encode(digest).rstrip(b"=").decode()


def _filename(name: str, kind: str, sound_id: int) -> str:
    """Un nome di file semplice: niente cartelle né file nascosti, estensione dal tipo, e un nome
    che anche Windows può creare (caratteri vietati, device riservati, spazi e punti finali)."""
    base = PurePosixPath(name.replace("\\", "/")).name.lstrip(".")
    stem, dot, ext = base.rpartition(".")
    if dot and ext.lower() == kind:
        base = stem
    base = WINDOWS_FORBIDDEN.sub(" ", base).strip(" .")[:MAX_NAME].strip(" .")
    return avoid_windows_device(f"{base or f'Freesound {sound_id}'}.{kind}")


class Freesound:
    def __init__(
        self,
        account_file: Path,
        transport: Transport = urllib_transport,
        now: Callable[[], float] = time.time,
    ) -> None:
        self.account_file = account_file
        self._transport = transport
        self._now = now
        self._pending: _Pending | None = None

    # --- conto --------------------------------------------------------------------------

    def _load(self) -> _Account:
        try:
            return _Account(**json.loads(self.account_file.read_text(encoding="utf-8")))
        except FileNotFoundError:
            return _Account()
        except (OSError, ValueError, TypeError) as error:
            logger.warning("conto Freesound illeggibile (%s): %s", self.account_file, error)
            return _Account()

    def _save(self, account: _Account) -> None:
        self.account_file.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.account_file.with_suffix(".tmp")
        fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        with os.fdopen(fd, "w", encoding="utf-8") as file:
            json.dump(asdict(account), file)
        os.replace(tmp, self.account_file)

    def configure(self, client_id: str, api_key: str) -> None:
        """Nuove credenziali: il login fatto con le vecchie non vale più."""
        self._save(_Account(client_id=client_id.strip(), api_key=api_key.strip()))
        self._pending = None

    def status(self) -> dict[str, bool]:
        account = self._load()
        return {
            "configurato": bool(account.client_id and account.api_key),
            "collegato": bool(account.refresh_token),
        }

    def _configured(self) -> _Account:
        account = self._load()
        if not (account.client_id and account.api_key):
            raise NotConfigured
        return account

    # --- richieste ----------------------------------------------------------------------

    def _send(self, request: Request, progress: Progress | None = None) -> Response:
        try:
            if progress:
                return self._transport(request, progress)
            return self._transport(request)
        except OSError as error:
            logger.warning("Freesound non raggiungibile: %s", error)
            raise FreesoundError("Freesound non raggiungibile: controlla la connessione") from error

    def _get_json(self, url: str, account: _Account, missing: str | None = None) -> Any:
        reply = self._send(Request(url, headers={"Authorization": f"Token {account.api_key}"}))
        if reply.status == 404 and missing:
            raise FreesoundError(missing)
        if reply.status == 401:
            raise FreesoundError("Freesound rifiuta la chiave API: controllala nelle Impostazioni")
        if reply.status == 429:
            raise FreesoundError("Troppe richieste a Freesound: riprova tra un minuto")
        if reply.status != 200:
            raise FreesoundError(f"Freesound ha risposto {reply.status}")
        return json.loads(reply.body)

    def _token(self, account: _Account, params: Mapping[str, str]) -> bool:
        body = urlencode(
            {"client_id": account.client_id, "client_secret": account.api_key, **params}
        ).encode()
        reply = self._send(Request(f"{API}/oauth2/access_token/", data=body, method="POST"))
        if reply.status != 200:
            logger.warning("token Freesound rifiutato: %s %s", reply.status, reply.body[:200])
            return False
        tokens = json.loads(reply.body)
        account.access_token = tokens["access_token"]
        account.refresh_token = tokens["refresh_token"]
        account.expires_at = self._now() + float(tokens["expires_in"])
        self._save(account)
        return True

    def _refresh(self, account: _Account) -> None:
        if not account.refresh_token or not self._token(
            account, {"grant_type": "refresh_token", "refresh_token": account.refresh_token}
        ):
            # login revocato o scaduto: si ricomincia dal login
            account.access_token = account.refresh_token = None
            account.expires_at = 0
            self._save(account)
            raise NotLoggedIn

    # --- ricerca ------------------------------------------------------------------------

    def search(self, query: str, page: int = 1, filters: Filters | None = None) -> SearchPage:
        account = self._configured()
        filters = filters or Filters()
        params = {
            "query": query,
            "filter": filters.query(),
            "sort": filters.sort,
            "fields": SEARCH_FIELDS,
            "page": str(page),
            "page_size": str(PAGE_SIZE),
        }
        data = self._get_json(f"{API}/search/?{urlencode(params)}", account)
        return SearchPage(
            total=int(data["count"]),
            results=[self._result(r) for r in data["results"]],
            more=bool(data.get("next")),
        )

    def similar(self, sound_id: int, page: int = 1) -> SearchPage:
        """Suoni vicini a uno dato. Qui Freesound non filtra la licenza: i non CC0 si scartano."""
        account = self._configured()
        params = {"fields": SEARCH_FIELDS, "page": str(page), "page_size": str(PAGE_SIZE)}
        data = self._get_json(
            f"{API}/sounds/{sound_id}/similar/?{urlencode(params)}",
            account,
            missing="Freesound non ha suoni simili a questo: non l'ha ancora analizzato",
        )
        results = [
            self._result(r) for r in data["results"] if CC0_LICENSE in (r.get("license") or "")
        ]
        return SearchPage(total=len(results), results=results, more=bool(data.get("next")))

    @staticmethod
    def _result(raw: Mapping[str, Any]) -> Result:
        images = raw.get("images")
        images = images if isinstance(images, Mapping) else {}
        return Result(
            id=int(raw["id"]),
            name=str(raw["name"]),
            duration_s=float(raw["duration"]),
            author=str(raw["username"]),
            tags=[str(t) for t in raw.get("tags") or []],
            preview=str(raw["previews"]["preview-hq-mp3"]),
            page=str(raw["url"]),
            waveform=_text(images.get("waveform_m")),
            size_bytes=int(raw["filesize"]) if raw.get("filesize") else None,
            license=_license_name(raw.get("license")),
            file_type=_text(raw.get("type")),
            description=_text(raw.get("description")),
            rating=_number(raw.get("avg_rating"), float),
            num_ratings=_number(raw.get("num_ratings"), int),
            downloads=_number(raw.get("num_downloads"), int),
            created=_text(raw.get("created")),
            samplerate=_number(raw.get("samplerate"), int),
            channels=_number(raw.get("channels"), int),
            waveform_l=_text(images.get("waveform_l")),
            spectrogram_l=_text(images.get("spectral_l")),
        )

    # --- login --------------------------------------------------------------------------

    def login_url(self) -> str:
        """La pagina di Freesound dove l'utente autorizza l'app; poi incolla il codice mostrato."""
        account = self._configured()
        self._pending = _Pending(
            state=secrets.token_urlsafe(16), verifier=secrets.token_urlsafe(64)
        )
        params = {
            "client_id": account.client_id,
            "response_type": "code",
            "redirect_uri": REDIRECT_URI,
            "state": self._pending.state,
            "code_challenge": _challenge(self._pending.verifier),
            "code_challenge_method": "S256",
        }
        return f"{API}/oauth2/authorize/?{urlencode(params)}"

    def finish_login(self, code: str) -> None:
        account = self._configured()
        if self._pending is None:
            raise FreesoundError("Prima premi Accedi a Freesound, poi incolla il codice")
        params = {
            "grant_type": "authorization_code",
            "code": code.strip(),
            "redirect_uri": REDIRECT_URI,
            "code_verifier": self._pending.verifier,
        }
        if not self._token(account, params):
            raise FreesoundError(
                "Freesound non accetta il codice: premi di nuovo Accedi a Freesound"
            )
        self._pending = None

    # --- download -----------------------------------------------------------------------

    def download(self, sound_id: int, progress: Progress | None = None) -> Downloaded:
        """Scarica l'originale; `progress` riceve byte arrivati e attesi, pezzo per pezzo."""
        account = self._configured()
        fields = urlencode({"fields": "id,name,type,username,url,previews,filesize"})
        info = self._get_json(f"{API}/sounds/{sound_id}/?{fields}", account)
        kind = str(info["type"]).lower()
        author, page = str(info["username"]), str(info["url"])
        if kind not in READABLE:
            reply = self._send(
                Request(
                    info["previews"]["preview-hq-mp3"],
                    headers={"Authorization": f"Token {account.api_key}"},
                )
            )
            if reply.status != 200:
                raise FreesoundError(
                    f"anteprima non scaricata: Freesound ha risposto {reply.status}"
                )
            name = _filename(str(info["name"]), "mp3", sound_id)
            return Downloaded(name, reply.body, author, page, preview=True)
        if not account.refresh_token:
            raise NotLoggedIn
        if account.expires_at - REFRESH_MARGIN_S <= self._now():
            self._refresh(account)
        expected = int(info["filesize"]) if info.get("filesize") else None

        def on_chunk(done: int, total: int | None) -> None:
            # il peso detto dal server vince su quello del catalogo
            if progress:
                progress(done, total or expected)

        reply = self._original(sound_id, account, on_chunk if progress else None)
        if reply.status == 401:
            self._refresh(account)
            reply = self._original(sound_id, account, on_chunk if progress else None)
        if reply.status != 200:
            raise FreesoundError(f"download non riuscito: Freesound ha risposto {reply.status}")
        return Downloaded(
            _filename(str(info["name"]), kind, sound_id), reply.body, author, page, False
        )

    def _original(
        self, sound_id: int, account: _Account, progress: Progress | None = None
    ) -> Response:
        url = f"{API}/sounds/{sound_id}/download/"
        request = Request(url, headers={"Authorization": f"Bearer {account.access_token}"})
        return self._send(request, progress)

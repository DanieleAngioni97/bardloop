"""Applicazione FastAPI: API sotto /api, stato in tempo reale su /ws, interfaccia React su /."""

from __future__ import annotations

import asyncio
import contextlib
import importlib
import logging
import os
import platform
import sys
import uuid
import webbrowser
from collections.abc import AsyncIterator, Callable, Iterable
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Annotated, Any

from fastapi import (
    BackgroundTasks,
    FastAPI,
    Header,
    HTTPException,
    Query,
    Request,
    WebSocket,
    WebSocketDisconnect,
)
from fastapi import Path as PathParam
from fastapi.responses import (
    FileResponse,
    HTMLResponse,
    JSONResponse,
    Response,
    StreamingResponse,
)

from lettore.analysis.audio import load_mono
from lettore.analysis.cascade_map import analyze_cascade
from lettore.analysis.cascade_refine import refine_cascade
from lettore.analysis.hypotheses import draft_with_hypotheses
from lettore.analysis.tempo import ANALYSIS_VERSION
from lettore.analysis.tempo_map import (
    RATE,
    Suspect,
    TempoMapError,
    analyze_tempo_map,
    section_suspects,
)
from lettore.api import schemas as s
from lettore.api.browser_session import TOKEN_HEADER, BrowserSession, origin_is_local
from lettore.api.index_page import render_index
from lettore.api.service import CommandFailed, EngineDown, EngineFactory, PlayerService
from lettore.config import FREESOUND_FILE, PREFERENCES_FILE, Paths, resources_dir
from lettore.domain import director as d
from lettore.domain import soundboard as sb
from lettore.domain.defaults import (
    AUDIO_RATES,
    DEFAULT_QUALITY,
    QUALITY_LEVELS,
    Defaults,
    resolve_audio,
)
from lettore.domain.sheet import Sheet, new_sheet
from lettore.domain.track import Track
from lettore.engine.audio_device import default_output_name
from lettore.engine.engine import Engine
from lettore.engine.process import (
    DEFAULT_API,
    EngineConfig,
    available_audio_apis,
    system_audiobuf_floor_ms,
)
from lettore.engine.protocol import Event
from lettore.filenames import is_windows_safe
from lettore.freesound import (
    Filters,
    Freesound,
    FreesoundError,
    Kind,
    NotLoggedIn,
    SearchPage,
    SortOrder,
)
from lettore.library.albums import Album
from lettore.library.cache import waveform_json_pieces
from lettore.library.covers import read_cover
from lettore.library.decode import ConversionError, supported_extensions
from lettore.library.ids import track_id
from lettore.self_update import Updater, UpdateRefused
from lettore.storage.json_repositories import JsonPreferences
from lettore.storage.repositories import Playlist
from lettore.updates import UpdateInfo, check_for_update
from lettore.version import VERSION

logger = logging.getLogger(__name__)

DEFAULT_FRONTEND_DIR = resources_dir() / "frontend" / "dist"


def _real_engine(on_event: Callable[[Event], None]) -> Engine:
    return Engine(EngineConfig.from_env(), on_event)


def _audio_api_names() -> dict[str, str]:
    """Come l'interfaccia chiama le API di Pd nel sistema in uso."""
    if sys.platform == "win32":
        return {DEFAULT_API: "Predefinita (MMIO)", "portaudio": "PortAudio (WASAPI, ASIO)"}
    if sys.platform.startswith("linux"):
        return {DEFAULT_API: "Predefinita (ALSA)", "portaudio": "PortAudio"}
    return {DEFAULT_API: "Predefinita (Core Audio)"}


def _freesound_page(found: SearchPage) -> s.FreesoundPage:
    return s.FreesoundPage(
        totale=found.total,
        altri=found.more,
        risultati=[
            s.FreesoundResult(
                id=r.id,
                nome=r.name,
                durata_s=r.duration_s,
                autore=r.author,
                tag=r.tags,
                anteprima=r.preview,
                pagina=r.page,
                forma_onda=r.waveform,
                peso_b=r.size_bytes,
                licenza=r.license,
                tipo_file=r.file_type,
                descrizione=r.description,
                voto_medio=r.rating,
                num_voti=r.num_ratings,
                download=r.downloads,
                creato=r.created,
                frequenza_hz=r.samplerate,
                canali=r.channels,
                forma_onda_l=r.waveform_l,
                spettrogramma_l=r.spectrogram_l,
            )
            for r in found.results
        ],
    )


def _is_plain_name(name: str) -> bool:
    """Un nome che la soundboard accetta (`plain_name`: un file, mai un percorso) e che anche
    Windows può creare: su un altro sistema sarebbe un file che lì non si apre né si copia."""
    try:
        sb.plain_name(name)
    except ValueError:
        return False
    return is_windows_safe(name)


def _write_new_file(folder: Path, name: Path, data: bytes) -> Path:
    """Scrive `data` con il primo nome libero («Porta.wav», «Porta 2.wav»…). La creazione è
    esclusiva: due import con lo stesso nome non si sovrascrivono."""
    folder.mkdir(parents=True, exist_ok=True)
    n = 1
    while True:
        target = folder / (name.name if n == 1 else f"{name.stem} {n}{name.suffix}")
        try:
            with target.open("xb") as file:
                file.write(data)
        except FileExistsError:
            n += 1
            continue
        return target


MAX_IMAGE_BYTES = 2 * 1024 * 1024
WAVEFORM_RESOLUTIONS = frozenset({100, 1000})
# il tipo delle immagini accettate, senza chiederlo al sistema: il registro di Windows può non
# conoscere .webp, e il file uscirebbe come application/octet-stream
IMAGE_TYPES = {
    ".png": "image/png",
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
    ".webp": "image/webp",
}


def _image_suffix(data: bytes) -> str | None:
    """L'estensione che spetta a un'immagine dal suo contenuto (PNG, JPEG, WebP); None se altro."""
    if data.startswith(b"\x89PNG\r\n\x1a\n"):
        return ".png"
    if data.startswith(b"\xff\xd8\xff"):
        return ".jpg"
    if data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return ".webp"
    return None


def _step_when(body: s.SectionStepBody | None) -> dict[str, bool]:
    """Le frecce senza corpo vanno al prossimo giro."""
    quando = body.quando if body is not None else "giro"
    return {"at_end": quando == "fine", "now": quando == "subito"}


_AUTO = object()  # create_app: l'uscita audio di macOS, se il motore suona
PRIVATE_MODULE = "lettore.privato"


def _register_private(app: FastAPI, service: PlayerService) -> None:
    """Gli strumenti privati di sviluppo aggiungono le loro route, se il modulo c'è: la vetrina
    pubblica non ha la cartella, e l'app parte uguale. Un errore nel modulo non si nasconde."""
    try:
        private = importlib.import_module(PRIVATE_MODULE)
    except ModuleNotFoundError as exc:
        if exc.name != PRIVATE_MODULE:
            raise
        return
    private.registra(app, service)


def create_app(
    frontend_dir: Path = DEFAULT_FRONTEND_DIR,
    paths: Paths | None = None,
    engine_factory: EngineFactory | None = None,
    freesound: Freesound | None = None,
    open_url: Callable[[str], object] = webbrowser.open,
    preferences_file: Path = PREFERENCES_FILE,
    output_probe: Callable[[], str | None] | None | object = _AUTO,
    output_poll_s: float = 1.5,
    update_check: Callable[[], UpdateInfo] | None | object = _AUTO,
    browser_session: BrowserSession | None = None,
    updater: Updater | None = None,
) -> FastAPI:
    if output_probe is _AUTO:
        # senza audio (prove, screenshot) non c'è un'uscita da seguire
        output_probe = None if EngineConfig.from_env().no_audio else default_output_name
    if update_check is _AUTO:
        # LETTORE_AGGIORNAMENTI=0 spegne il controllo (test, prove, uso senza rete)
        update_check = None if os.environ.get("LETTORE_AGGIORNAMENTI") == "0" else check_for_update
    service = PlayerService(
        paths or Paths.from_env(),
        engine_factory or _real_engine,
        output_probe=output_probe,  # type: ignore[arg-type]
        output_poll_s=output_poll_s,
    )
    freesound = freesound or Freesound(FREESOUND_FILE)
    # suono in scaricamento → avanzamento: lo scrive il thread del download, lo legge il client
    downloading: dict[int, s.FreesoundProgress] = {}
    preferences = JsonPreferences(preferences_file)

    # ultimo esito del controllo aggiornamenti: None finché non è finito (o se è spento)
    latest_update: s.UpdateView | None = None
    latest_info: UpdateInfo | None = None  # lo stesso esito, com'è per chi installa
    # l'installazione dell'aggiornamento; `desktop.py` le collega la chiusura della finestra
    updates = updater or Updater()
    # un aggiornamento partito prima di questo avvio e non riuscito: l'app è ancora la vecchia, e
    # riproporre l'installazione automatica la farebbe fallire di nuovo
    failed_update = updates.take_failed_update()
    if failed_update is not None:
        logger.warning(
            "aggiornamento a %s non riuscito; log del Setup: %s",
            failed_update.version,
            failed_update.log_file,
        )
        latest_update = s.UpdateView(
            disponibile=False,
            versione=failed_update.version,
            url_pagina=failed_update.page_url,
            asset=[],
            motivo=failed_update.message,
            non_riuscito=True,
        )

    async def run_update_check(check: Callable[[], UpdateInfo]) -> None:
        nonlocal latest_update, latest_info
        try:
            info = await asyncio.to_thread(check)  # rete lenta: mai sul ciclo degli eventi
        except Exception:
            logger.exception("controllo aggiornamenti fallito")
            return
        latest_info = info
        reason = updates.installability(info.assets)
        latest_update = s.UpdateView(
            installabile=not reason,
            motivo=reason,
            disponibile=info.available,
            versione=info.version,
            url_pagina=info.page_url,
            asset=[
                s.UpdateAssetView(nome=a.name, url=a.url, dimensione=a.size_bytes)
                for a in info.assets
            ],
        )

    @asynccontextmanager
    async def lifespan(_: FastAPI) -> AsyncIterator[None]:
        await service.start()
        checker = (
            asyncio.create_task(run_update_check(update_check))  # type: ignore[arg-type]
            if update_check and failed_update is None
            else None
        )
        yield
        if checker:
            checker.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await checker
        await service.stop()

    app = FastAPI(title="Bardloop", lifespan=lifespan)
    app.state.service = service
    app.state.updater = updates

    @app.exception_handler(EngineDown)
    async def engine_down(_: Request, exc: EngineDown) -> JSONResponse:
        return JSONResponse({"detail": f"motore non attivo: {exc}"}, status_code=503)

    @app.exception_handler(FreesoundError)
    async def freesound_error(_: Request, exc: FreesoundError) -> JSONResponse:
        status = 401 if isinstance(exc, NotLoggedIn) else 400
        return JSONResponse({"detail": str(exc)}, status_code=status)

    @app.exception_handler(CommandFailed)
    async def command_failed(_: Request, exc: CommandFailed) -> JSONResponse:
        return JSONResponse({"detail": str(exc)}, status_code=500)

    def track_or_404(item_id: str) -> Track:
        track = service.tracks.get(item_id)
        if track is None:
            raise HTTPException(404, f"brano sconosciuto: {item_id}")
        return track

    def ref_or_404(item_id: str) -> d.TrackRef:
        track_or_404(item_id)
        return service.track_ref(item_id)

    async def act(action: d.UserAction | sb.Action) -> dict[str, Any]:
        await service.act(action)
        return service.snapshot()

    @app.get("/api/salute")
    def salute() -> dict[str, str]:
        return {"stato": "ok"}

    @app.get("/api/versione")
    def versione() -> dict[str, str]:
        return {"versione": VERSION}

    @app.get("/api/diagnostica")
    async def diagnostica() -> s.DiagnosticsView:
        found = await service.engine.diagnostics()
        return s.DiagnosticsView(
            app=VERSION,
            sistema=platform.platform(),
            stato_motore=service.engine_status,
            messaggio_motore=service.engine_message,
            percorso_pd=str(found.pd_path) if found.pd_path else None,
            versione_pd=found.pd_version,
            riga_di_comando=" ".join(found.command_line) if found.command_line else None,
            frequenza_hz=found.rate,
            buffer_ms=found.audiobuf_ms,
            dispositivi=found.devices,
            stderr=found.stderr,
            dispositivo_uscita=found.device_rate.device,
            frequenza_dispositivo_hz=found.device_rate.hz,
            frequenza_dispositivo_nota=found.device_rate.note,
            frequenza_vera_hz=service.engine_rate,
            problemi_audio=[
                s.AudioProblemView(
                    tipo=problem.kind,
                    riga=problem.line,
                    frequenza_chiesta_hz=problem.requested_hz,
                    frequenza_usata_hz=problem.used_hz,
                )
                for problem in found.audio_problems
            ],
        )

    @app.get("/api/app")
    def modalita_app() -> dict[str, bool]:
        """`browser`: l'interfaccia sta in una scheda del browser (Linux), non in una finestra."""
        return {"browser": browser_session is not None}

    if browser_session is not None:
        # i due endpoint che chiudono l'app vogliono il token dell'URL di avvio: una pagina di
        # un altro sito, anche conoscendo la porta, non può spegnere il lettore
        session = browser_session
        # finché il motore suona la scheda non scade (il browser la scarta in background)
        session.is_playing = service.is_playing

        def check_token(token: str | None) -> None:
            if not session.accepts(token):
                raise HTTPException(403, "token non valido")

        @app.post("/api/app/battito")
        def battito(
            token: Annotated[str | None, Header(alias=TOKEN_HEADER)] = None,
        ) -> dict[str, bool]:
            check_token(token)
            session.beat()
            return {"ok": True}

        @app.post("/api/app/esci")
        def esci(
            background: BackgroundTasks,
            token: Annotated[str | None, Header(alias=TOKEN_HEADER)] = None,
        ) -> dict[str, bool]:
            check_token(token)
            # dopo la risposta: la pagina deve poter leggere l'esito prima che il server si fermi
            background.add_task(session.on_quit)
            return {"ok": True}

    @app.get("/api/aggiornamento")
    def aggiornamento() -> dict[str, Any]:
        if latest_update is None:
            return {"controllato": False}
        return latest_update.model_dump()

    def update_status() -> s.UpdateStatusView:
        status = updates.status()
        return s.UpdateStatusView(
            fase=status.phase,
            scaricati=status.downloaded,
            totale=status.total,
            messaggio=status.message,
        )

    @app.post("/api/aggiornamento/installa")
    def installa_aggiornamento() -> s.UpdateStatusView:
        if latest_info is None or not latest_info.available:
            raise HTTPException(409, "Non c'è nessun aggiornamento da installare.")
        try:
            updates.start(latest_info)
        except UpdateRefused as refusal:
            raise HTTPException(409, str(refusal)) from refusal
        return update_status()

    @app.get("/api/aggiornamento/stato")
    def stato_aggiornamento() -> s.UpdateStatusView:
        return update_status()

    # --- libreria ----------------------------------------------------------------------

    @app.get("/api/brani")
    def brani(q: str = "") -> list[s.TrackView]:
        needle = q.casefold().strip()
        tracks = sorted(service.tracks.values(), key=lambda t: t.path.casefold())
        return track_views(
            t
            for t in tracks
            if not needle or needle in f"{t.title} {t.artist} {t.album}".casefold()
        )

    def track_views(tracks: Iterable[Track]) -> list[s.TrackView]:
        sheet_ids = set(service.sheets.list_ids())
        favorites = set(service.favorites.list())
        return [
            s.track_view(
                t,
                service.sheet_for(t.id) if t.id in sheet_ids else None,
                t.id in favorites,
                service.album_of.get(t.id, ""),
            )
            for t in tracks
        ]

    def album_view(album: Album) -> s.AlbumView:
        return s.AlbumView(
            id=album.id,
            titolo=album.title,
            artista=album.artist,
            copertina=album.track_ids[0],
            brani=list(album.track_ids),
        )

    @app.get("/api/album")
    def album() -> list[s.AlbumView]:
        return [album_view(a) for a in service.albums.values()]

    @app.get("/api/album/{item_id}")
    def album_dettaglio(item_id: str) -> s.AlbumDetail:
        found = service.albums.get(item_id)
        if found is None:
            raise HTTPException(404, f"album sconosciuto: {item_id}")
        tracks = track_views(service.tracks[t] for t in found.track_ids)
        return s.AlbumDetail(**album_view(found).model_dump(exclude={"brani"}), brani=tracks)

    @app.get("/api/copertine/{item_id}")
    async def copertina(item_id: str) -> Response:
        track = track_or_404(item_id)
        cover = await asyncio.to_thread(read_cover, service.paths.library / track.path)
        if cover is None:
            raise HTTPException(404, "brano senza copertina")
        data, mime = cover
        return Response(data, media_type=mime, headers={"Cache-Control": "max-age=3600"})

    # --- soundboard ----------------------------------------------------------------------

    def board_or_404(board_id: str) -> sb.Board:
        try:
            board = service.soundboards.get(board_id)
        except ValueError:
            board = None
        if board is None:
            raise HTTPException(404, f"soundboard sconosciuta: {board_id}")
        return board

    @app.get("/api/soundboard")
    def soundboard_elenco() -> list[s.BoardSummary]:
        return [
            s.BoardSummary(id=b.id, nome=b.name, suoni=len(b.sounds), ambientazione=b.setting)
            for b in service.soundboards.list()
        ]

    @app.post("/api/soundboard")
    def soundboard_crea(body: s.NewBoardBody) -> dict[str, Any]:
        board = sb.Board(
            id=f"soundboard-{uuid.uuid4().hex[:8]}",
            nome=body.nome,
            # uno spazio vuoto vale «nessuna ambientazione», come nel campo della pagina
            ambientazione=(body.ambientazione or "").strip() or None,
            gruppi=["Suoni"],
            suoni=[],
            scene=[],
        )
        service.soundboards.save(board)
        return board.model_dump(mode="json")

    @app.get("/api/soundboard/{board_id}")
    def soundboard_leggi(board_id: str) -> dict[str, Any]:
        return board_or_404(board_id).model_dump(mode="json")

    @app.put("/api/soundboard/{board_id}")
    async def soundboard_salva(board_id: str, board: sb.Board) -> dict[str, Any]:
        if board.id != board_id:
            raise HTTPException(422, "l'id nel corpo non è quello del percorso")
        board_or_404(board_id)
        board = board.tidied()  # niente id orfani nelle scene né suoni in un gruppo che non c'è
        service.soundboards.save(board)
        await service.act(sb.BoardSaved(board, service.now_ms()), require_engine=False)
        return board.model_dump(mode="json")

    @app.delete("/api/soundboard/{board_id}")
    async def soundboard_elimina(board_id: str) -> dict[str, Any]:
        board_or_404(board_id)
        service.soundboards.delete(board_id)
        await service.act(sb.BoardDeleted(board_id, service.now_ms()), require_engine=False)
        return service.snapshot()

    @app.post("/api/soundboard/{board_id}/apri")
    async def soundboard_apri(board_id: str) -> dict[str, Any]:
        return await act(sb.Preload(board_or_404(board_id), service.now_ms()))

    @app.post("/api/soundboard/{board_id}/premi/{sound_id}")
    async def soundboard_premi(board_id: str, sound_id: str) -> dict[str, Any]:
        board = board_or_404(board_id)
        if board.sound(sound_id) is None:
            raise HTTPException(404, f"suono sconosciuto: {sound_id}")
        return await act(sb.Press(board, sound_id, service.now_ms()))

    @app.post("/api/soundboard/{board_id}/scena/{scene_id}")
    async def soundboard_scena(board_id: str, scene_id: str) -> dict[str, Any]:
        board = board_or_404(board_id)
        if not any(sc.id == scene_id for sc in board.scenes):
            raise HTTPException(404, f"scena sconosciuta: {scene_id}")
        return await act(sb.ApplyScene(board, scene_id, service.now_ms()))

    @app.put("/api/soundboard/{board_id}/suono/{sound_id}/volume")
    async def soundboard_volume_suono(
        board_id: str, sound_id: str, body: s.VolumeBody
    ) -> dict[str, Any]:
        board = board_or_404(board_id)
        if board.sound(sound_id) is None:
            raise HTTPException(404, f"suono sconosciuto: {sound_id}")
        sounds = [
            x.model_copy(update={"volume": body.volume}) if x.id == sound_id else x
            for x in board.sounds
        ]
        service.soundboards.save(board.model_copy(update={"sounds": sounds}))
        return await act(sb.SetSoundVolume(board_id, sound_id, body.volume))

    @app.post("/api/soundboard/ferma")
    async def soundboard_ferma(body: s.StopBody) -> dict[str, Any]:
        return await act(sb.StopAll(service.now_ms(), immediate=body.subito))

    @app.post("/api/soundboard/chiudi")
    async def soundboard_chiudi() -> dict[str, Any]:
        return await act(sb.Close(service.now_ms()))

    @app.post("/api/soundboard/volume")
    async def soundboard_volume(body: s.VolumeBody) -> dict[str, Any]:
        state = await act(sb.SetBusVolume(body.volume))
        service.remember_board_volume()
        return state

    @app.post("/api/soundboard/file")
    async def soundboard_importa(nome: str, request: Request) -> s.ImportedSound:
        """Un file trascinato sulla soundboard: copiato nella cartella dei suoni (senza
        sovrascrivere) e misurato dalla sua copia per il motore."""
        path = Path(nome)
        if not _is_plain_name(nome) or path.suffix.lower() not in supported_extensions():
            raise HTTPException(422, f"file non accettato: {nome}")
        data = await request.body()
        target = await asyncio.to_thread(
            _write_new_file, service.paths.soundboard_sounds, path, data
        )
        try:
            duration = await asyncio.to_thread(service.cache.sound_duration_s, target)
        except ConversionError as exc:
            target.unlink(missing_ok=True)
            raise HTTPException(422, f"{nome}: non è un audio leggibile") from exc
        return s.ImportedSound(file=target.name, durata_s=round(duration, 3))

    @app.post("/api/soundboard/immagine")
    async def soundboard_immagine(nome: str, request: Request) -> s.ImportedImage:
        """L'immagine di un riquadro: copiata nella cartella dei suoni, senza sovrascrivere.
        Solo PNG, JPEG o WebP (mai SVG), riconosciuti dal contenuto, fino a 2 MB."""
        path = Path(nome)
        if not _is_plain_name(nome) or path.suffix.lower() not in sb.IMAGE_SUFFIXES:
            raise HTTPException(422, f"immagine non accettata (png, jpg o webp): {nome}")
        data = bytearray()
        async for chunk in request.stream():
            data += chunk
            if len(data) > MAX_IMAGE_BYTES:
                raise HTTPException(413, f"{nome}: l'immagine supera i 2 MB")
        if (suffix := _image_suffix(bytes(data))) is None:
            raise HTTPException(422, f"{nome}: non è un'immagine png, jpg o webp")
        # l'estensione segue il contenuto: una foto JPEG chiamata .png diventa .jpg
        same = suffix == ".jpg" and path.suffix.lower() == ".jpeg"
        name = path if same or path.suffix.lower() == suffix else path.with_suffix(suffix)
        target = await asyncio.to_thread(
            _write_new_file, service.paths.soundboard_sounds, name, bytes(data)
        )
        return s.ImportedImage(file=target.name)

    @app.get("/api/preferenze")
    def preferenze() -> dict[str, str]:
        return preferences.all()

    @app.put("/api/preferenze/{chiave}")
    def preferenza(
        chiave: Annotated[str, PathParam(pattern=r"^[A-Za-z0-9._-]{1,64}$")], body: s.PreferenceBody
    ) -> dict[str, str]:
        preferences.set(chiave, body.valore)
        return preferences.all()

    @app.get("/api/freesound")
    def freesound_stato() -> dict[str, bool]:
        return freesound.status()

    @app.put("/api/freesound/credenziali")
    def freesound_credenziali(body: s.FreesoundCredentials) -> dict[str, bool]:
        freesound.configure(body.client_id, body.chiave)
        return freesound.status()

    @app.post("/api/freesound/accesso")
    def freesound_accesso() -> dict[str, str]:
        """Apre nel browser la pagina dove l'utente autorizza l'app; poi incolla il codice."""
        url = freesound.login_url()
        open_url(url)
        return {"url": url}

    @app.post("/api/freesound/codice")
    async def freesound_codice(body: s.FreesoundCode) -> dict[str, bool]:
        await asyncio.to_thread(freesound.finish_login, body.codice)
        return freesound.status()

    @app.get("/api/freesound/cerca")
    async def freesound_cerca(
        q: str,
        pagina: int = 1,
        tipo: Kind | None = None,
        min_s: Annotated[float | None, Query(ge=0)] = None,
        max_s: Annotated[float | None, Query(ge=0)] = None,
        ordine: SortOrder = "score",
    ) -> s.FreesoundPage:
        filters = Filters(kind=tipo, min_s=min_s, max_s=max_s, sort=ordine)
        found = await asyncio.to_thread(freesound.search, q, max(1, pagina), filters)
        return _freesound_page(found)

    @app.get("/api/freesound/suoni/{sound_id}/simili")
    async def freesound_simili(sound_id: int, pagina: int = 1) -> s.FreesoundPage:
        return _freesound_page(await asyncio.to_thread(freesound.similar, sound_id, max(1, pagina)))

    @app.post("/api/freesound/suoni/{sound_id}")
    async def freesound_aggiungi(sound_id: int) -> s.FreesoundSound:
        """Scarica il suono nella cartella dei suoni, come un file trascinato, e lo misura."""

        def progress(done: int, total: int | None) -> None:
            downloading[sound_id] = s.FreesoundProgress(arrivati_b=done, attesi_b=total)

        try:
            sound = await asyncio.to_thread(freesound.download, sound_id, progress)
        finally:
            downloading.pop(sound_id, None)
        target = await asyncio.to_thread(
            _write_new_file, service.paths.soundboard_sounds, Path(sound.filename), sound.data
        )
        try:
            duration = await asyncio.to_thread(service.cache.sound_duration_s, target)
        except ConversionError as exc:
            target.unlink(missing_ok=True)
            raise HTTPException(422, f"{sound.filename}: non è un audio leggibile") from exc
        source = sb.Source(autore=sound.author, pagina=sound.page)
        return s.FreesoundSound(
            file=target.name,
            durata_s=round(duration, 3),
            fonte=source.model_dump(mode="json"),
            anteprima=sound.preview,
        )

    @app.get("/api/freesound/suoni/{sound_id}/scaricamento")
    def freesound_scaricamento(sound_id: int) -> s.FreesoundProgress:
        """Quanto è arrivato dell'originale che si sta scaricando; 404 se non si scarica."""
        if (found := downloading.get(sound_id)) is None:
            raise HTTPException(404, "il suono non si sta scaricando")
        return found

    @app.get("/api/soundboard/file/{nome}")
    async def file_soundboard(nome: str) -> FileResponse:
        # solo un file della cartella, per nome: niente percorsi né file nascosti
        cartella = service.paths.soundboard_sounds
        file = cartella / nome
        if Path(nome).name != nome or nome.startswith(".") or not file.is_file():
            raise HTTPException(404, "suono non trovato")
        return FileResponse(
            file,
            media_type=IMAGE_TYPES.get(file.suffix.lower()),
            headers={"Cache-Control": "max-age=3600"},
        )

    @app.post("/api/libreria/scansiona")
    async def scansiona() -> dict[str, int]:
        await service.rescan()
        return {"brani": len(service.tracks)}

    @app.get("/api/brani/{item_id}/forma-onda")
    async def forma_onda(item_id: str, punti: int = 100) -> StreamingResponse:
        # 100: vista d'insieme; 1000: zoom alto dell'editor (un punto per pixel a 1000 px/s)
        if punti not in WAVEFORM_RESOLUTIONS:
            raise HTTPException(422, f"punti deve essere uno tra {sorted(WAVEFORM_RESOLUTIONS)}")
        track = track_or_404(item_id)
        try:
            await service.ensure_wav(track)  # stesso lock per brano del prefetch: una conversione
            peaks = await asyncio.to_thread(
                service.cache.waveform_peaks, track, service.paths.library, punti
            )
        except ConversionError as exc:
            raise HTTPException(422, str(exc)) from exc
        # JSON a pezzi: fino a 720k picchi (12 minuti a 1000 al secondo), mai tutti in una stringa
        return StreamingResponse(waveform_json_pieces(peaks, punti), media_type="application/json")

    # --- schede e registro -------------------------------------------------------------

    @app.get("/api/schede/{item_id}")
    def scheda(item_id: str) -> JSONResponse:
        track_or_404(item_id)
        sheet = service.sheet_for(item_id)
        if sheet is None:
            raise HTTPException(404, "il brano non ha una scheda")
        return JSONResponse(sheet.to_json_dict())

    def with_default_jump(sheet: dict[str, Any]) -> dict[str, Any]:
        """Una scheda nuova prende la dissolvenza dei salti scelta nelle Impostazioni."""
        fades = {**sheet["dissolvenze_ms"], "salto": service.defaults.salto_schede_nuove_ms}
        return {**sheet, "dissolvenze_ms": fades}

    @app.get("/api/predefiniti")
    def predefiniti() -> Defaults:
        return service.defaults

    @app.get("/api/audio/opzioni")
    def opzioni_audio() -> s.AudioOptionsView:
        names = _audio_api_names()
        system_buffer = EngineConfig().effective_audiobuf_ms()
        levels = []
        for level_id, level in QUALITY_LEVELS.items():
            rate, buffer = resolve_audio(
                Defaults(qualita=level_id),  # type: ignore[arg-type]
                buffer_floor_ms=system_audiobuf_floor_ms(),
            )
            levels.append(
                s.AudioQualityView(
                    id=level_id,
                    nome=level.name,
                    frequenza_hz=rate,
                    buffer_ms=buffer if buffer is not None else system_buffer,
                )
            )
        default_level = next(v for v in levels if v.id == DEFAULT_QUALITY)
        return s.AudioOptionsView(
            api=[s.AudioApiView(id=i, nome=names[i]) for i in available_audio_apis()],
            frequenze_hz=list(AUDIO_RATES),
            qualita=levels,
            predefiniti=s.AudioDefaultsView(
                api_audio=DEFAULT_API,
                qualita=DEFAULT_QUALITY,
                frequenza_hz=default_level.frequenza_hz,
                buffer_ms=default_level.buffer_ms,
            ),
        )

    @app.put("/api/predefiniti")
    async def salva_predefiniti(body: Defaults) -> Defaults:
        # il volume della soundboard e la ripetizione li muovono solo i loro comandi: la pagina
        # delle Impostazioni può averne letto uno vecchio
        remembered = {
            "volume_soundboard": service.defaults.volume_soundboard,
            "ripetizione": service.defaults.ripetizione,
            "riproduzione_casuale": service.defaults.riproduzione_casuale,
        }
        await service.save_defaults(body.model_copy(update=remembered))
        return service.defaults

    @app.get("/api/schede/{item_id}/nuova")
    def scheda_nuova(item_id: str) -> JSONResponse:
        return JSONResponse(with_default_jump(new_sheet(track_or_404(item_id)).to_json_dict()))

    @app.put("/api/schede/{item_id}")
    async def salva_scheda(item_id: str, sheet: Sheet) -> JSONResponse:
        track_or_404(item_id)
        revision = await service.save_sheet(item_id, sheet)
        # chi salva riconosce così la propria revisione tra quelle che arrivano dal lettore
        return JSONResponse(sheet.to_json_dict(), headers={"X-Revisione-Scheda": str(revision)})

    @app.post("/api/schede/{item_id}/analizza")
    async def analizza(item_id: str, body: s.AnalyzeBody | None = None) -> s.AnalysisView:
        """Bozza dell'analisi per ipotesi (il campione della ricerca: il critico sceglie tra copie e
        mappa a tratti), in cache finché il file non cambia. Con `body` l'analisi
        riparte dalla griglia della bozza (o dalla `griglia` data). Su tutto il brano e con le
        `sezioni` dell'utente: con la sua `griglia` la cascata prudente la ritocca dove l'audio lo
        prova, senza la cascata rifà quella della bozza; le sezioni seguono le loro battute. Su un
        tratto (`da_s`, `a_s`) è la mappa del tempo, come per una sezione."""
        track = track_or_404(item_id)
        library = service.paths.library
        path = library / track.path

        def draft() -> dict[str, Any]:
            sheet, suspects = draft_with_hypotheses(track, path)
            return analysis_view(sheet, suspects).model_dump()

        def refine(cached: dict[str, Any], body: s.AnalyzeBody) -> s.AnalysisView:
            sheet = Sheet.model_validate(cached["scheda"])
            reference = body.griglia or sheet.grid
            assert reference is not None  # la bozza dell'analisi ha sempre una griglia
            if body.da_s is None and body.sezioni:
                # la griglia dell'utente si ritocca solo dove l'audio lo prova; senza, la cascata
                # rifà quella della bozza sulle sue sezioni
                cascade = (refine_cascade if body.griglia else analyze_cascade)(
                    load_mono(path, RATE), reference, body.sezioni
                )
                suspects = cascade.suspects + tuple(
                    section_suspects(cascade.grid, cascade.sections)
                )
                moved = sheet.model_copy(
                    update={"grid": cascade.grid, "sections": cascade.sections}
                )
                return analysis_view(moved, suspects)
            found = analyze_tempo_map(load_mono(path, RATE), reference, body.da_s, body.a_s)
            sections = body.sezioni or sheet.sections
            suspects = found.suspects + tuple(section_suspects(found.grid, sections))
            return analysis_view(sheet.model_copy(update={"grid": found.grid}), suspects)

        try:
            cached = await asyncio.to_thread(
                service.cache.analysis_for, track, library, ANALYSIS_VERSION, draft
            )
            view = (
                await asyncio.to_thread(refine, cached, body)
                if body is not None
                else s.AnalysisView.model_validate(cached)
            )
        except (ConversionError, TempoMapError) as exc:
            raise HTTPException(422, str(exc)) from exc
        return view.model_copy(update={"scheda": with_default_jump(view.scheda)})

    def analysis_view(sheet: Sheet, suspects: tuple[Suspect, ...]) -> s.AnalysisView:
        return s.AnalysisView(
            scheda=sheet.to_json_dict(),
            sospetti=[
                s.SuspectView(inizio_s=x.start_s, fine_s=x.end_s, tipo=x.kind, nota=x.note)
                for x in suspects
            ],
        )

    @app.get("/api/cartelle")
    def cartelle() -> dict[str, str]:
        """Cartelle in uso; nell'app desktop si cambiano dalle impostazioni."""
        return {
            "libreria": str(service.paths.library),
            "cartella_dati": str(service.paths.sheets.parent),
        }

    @app.get("/api/registro")
    def registro() -> list[dict[str, Any]]:
        return [
            {
                "quando": e.when.isoformat(),
                "scheda": e.sheet_id,
                "prima": e.before.to_json_dict() if e.before else None,
                "dopo": e.after.to_json_dict(),
            }
            for e in service.change_log.list()
        ]

    # --- preferiti ---------------------------------------------------------------------

    @app.get("/api/preferiti")
    def preferiti() -> list[str]:
        return service.favorites.list()

    @app.put("/api/preferiti/{item_id}")
    def aggiungi_preferito(item_id: str) -> list[str]:
        track_or_404(item_id)
        ids = [item_id, *(x for x in service.favorites.list() if x != item_id)]
        service.favorites.save(ids)
        return ids

    @app.delete("/api/preferiti/{item_id}")
    def togli_preferito(item_id: str) -> list[str]:
        ids = [x for x in service.favorites.list() if x != item_id]
        service.favorites.save(ids)
        return ids

    # --- playlist ----------------------------------------------------------------------

    def playlist_json(playlist: Playlist) -> dict[str, Any]:
        return playlist.model_dump(mode="json")

    @app.get("/api/playlist")
    def playlists() -> list[dict[str, Any]]:
        return [playlist_json(x) for x in service.playlists.list()]

    @app.post("/api/playlist")
    def crea_playlist(body: s.PlaylistBody) -> dict[str, Any]:
        base = track_id(body.nome) or "playlist"
        existing = {x.id for x in service.playlists.list()}
        new_id, n = base, 2
        while new_id in existing:
            new_id, n = f"{base}-{n}", n + 1
        playlist = Playlist(id=new_id, name=body.nome, tracks=tuple(body.brani))
        service.playlists.save(playlist)
        return playlist_json(playlist)

    @app.get("/api/playlist/{item_id}")
    def playlist(item_id: str) -> dict[str, Any]:
        found = service.playlists.get(item_id)
        if found is None:
            raise HTTPException(404, "playlist sconosciuta")
        return playlist_json(found)

    @app.put("/api/playlist/{item_id}")
    def salva_playlist(item_id: str, body: s.PlaylistBody) -> dict[str, Any]:
        playlist = Playlist(id=item_id, name=body.nome, tracks=tuple(body.brani))
        service.playlists.save(playlist)
        return playlist_json(playlist)

    @app.delete("/api/playlist/{item_id}")
    def elimina_playlist(item_id: str) -> dict[str, str]:
        service.playlists.delete(item_id)
        return {"stato": "ok"}

    # --- lettore -----------------------------------------------------------------------

    @app.get("/api/lettore")
    def lettore() -> dict[str, Any]:
        return service.snapshot()

    @app.post("/api/lettore/suona-brano")
    async def suona_brano(body: s.TrackId) -> dict[str, Any]:
        return await act(d.PlayTrack(ref_or_404(body.id)))

    @app.post("/api/lettore/suona-da")
    async def suona_da(body: s.TrackAtBody) -> dict[str, Any]:
        return await act(d.PlayTrackAt(ref_or_404(body.id), body.secondi))

    @app.post("/api/lettore/suona-coda")
    async def suona_coda(body: s.QueueBody) -> dict[str, Any]:
        if body.indice >= len(body.ids):
            raise HTTPException(422, "indice oltre la coda")
        refs = tuple(ref_or_404(i) for i in body.ids)
        return await act(d.PlayQueue(refs, body.indice))

    @app.post("/api/lettore/accoda")
    async def accoda(body: s.TrackId) -> dict[str, Any]:
        return await act(d.Enqueue(ref_or_404(body.id)))

    @app.post("/api/lettore/riproduci-dopo")
    async def riproduci_dopo(body: s.TrackId) -> dict[str, Any]:
        return await act(d.PlayNext(ref_or_404(body.id)))

    @app.post("/api/lettore/suona-dalla-coda")
    async def suona_dalla_coda(body: s.QueueIndexBody) -> dict[str, Any]:
        return await act(d.PlayFromQueue(body.indice))

    @app.post("/api/lettore/togli-dalla-coda")
    async def togli_dalla_coda(body: s.QueueIndexBody) -> dict[str, Any]:
        return await act(d.RemoveFromQueue(body.indice))

    @app.post("/api/lettore/sposta-in-coda")
    async def sposta_in_coda(body: s.QueueMoveBody) -> dict[str, Any]:
        return await act(d.MoveInQueue(body.da, body.a))

    @app.post("/api/lettore/play")
    async def play() -> dict[str, Any]:
        return await act(d.Play())

    @app.post("/api/lettore/pausa")
    async def pausa() -> dict[str, Any]:
        return await act(d.Pause())

    @app.post("/api/lettore/stop")
    async def stop() -> dict[str, Any]:
        return await act(d.Stop())

    @app.post("/api/lettore/posizione")
    async def posizione(body: s.SeekBody) -> dict[str, Any]:
        return await act(d.Seek(body.secondi))

    @app.post("/api/lettore/sezione")
    async def sezione(body: s.SectionBody) -> dict[str, Any]:
        return await act(
            d.SelectSection(body.indice, at_end=body.quando == "fine", now=body.quando == "subito")
        )

    @app.post("/api/lettore/sezione-brano")
    async def sezione_brano(body: s.TrackSectionBody) -> dict[str, Any]:
        return await act(
            d.PlayTrackSection(
                ref_or_404(body.id),
                body.indice,
                at_end=body.quando == "fine",
                now=body.quando == "subito",
            )
        )

    @app.post("/api/lettore/sezione-successiva")
    async def sezione_successiva(body: s.SectionStepBody | None = None) -> dict[str, Any]:
        return await act(d.NextSection(**_step_when(body)))

    @app.post("/api/lettore/sezione-precedente")
    async def sezione_precedente(body: s.SectionStepBody | None = None) -> dict[str, Any]:
        return await act(d.PreviousSection(**_step_when(body)))

    @app.post("/api/lettore/modalita")
    async def modalita(body: s.ModeBody) -> dict[str, Any]:
        return await act(d.SetMode(body.modalita))

    @app.post("/api/lettore/successivo")
    async def successivo() -> dict[str, Any]:
        return await act(d.NextTrack())

    @app.post("/api/lettore/precedente")
    async def precedente() -> dict[str, Any]:
        return await act(d.PreviousTrack())

    @app.post("/api/lettore/ripeti")
    async def ripeti(body: s.RepeatBody) -> dict[str, Any]:
        snapshot = await act(d.SetRepeat(body.modo))
        service.remember_repeat()
        return snapshot

    @app.post("/api/lettore/casuale")
    async def casuale(body: s.ShuffleBody) -> dict[str, Any]:
        snapshot = await act(d.SetShuffle(body.attivo, service.seed_source()))
        service.remember_shuffle()
        return snapshot

    @app.post("/api/lettore/volume")
    async def volume(body: s.VolumeBody) -> dict[str, Any]:
        return await act(d.SetVolume(body.volume))

    @app.post("/api/lettore/muto")
    async def muto(body: s.MuteBody) -> dict[str, Any]:
        return await act(d.SetMuted(body.muto))

    @app.post("/api/lettore/dissolvenza")
    async def dissolvenza(body: s.FadeModeBody) -> dict[str, Any]:
        return await act(d.SetFadeMode(body.modalita))

    @app.post("/api/lettore/griglia-prova")
    async def griglia_prova(body: s.PreviewGridBody) -> dict[str, Any]:
        return await act(d.PreviewGrid(body.id, body.griglia))

    @app.post("/api/lettore/clic")
    async def clic(body: s.ClickBody) -> dict[str, Any]:
        old = service.state.click
        new = d.Click(
            on=old.on if body.acceso is None else body.acceso,
            volume=old.volume if body.volume is None else body.volume,
            sound=old.sound if body.suono is None else body.suono,
        )
        snapshot = await act(d.SetClick(new))
        service.clicks.save(service.state.click)
        return snapshot

    @app.post("/api/motore/riavvia")
    async def riavvia() -> dict[str, Any]:
        await service.restart_engine()
        return service.snapshot()

    # --- stato in tempo reale ----------------------------------------------------------

    @app.websocket("/ws")
    async def ws(websocket: WebSocket) -> None:
        server = websocket.scope.get("server")
        if browser_session and not origin_is_local(
            websocket.headers.get("origin"), server[1] if server else None
        ):
            # il browser lascia a qualunque sito aprire un WebSocket verso 127.0.0.1:porta
            logger.warning("WebSocket rifiutato: origine %r", websocket.headers.get("origin"))
            await websocket.close(code=1008)
            return
        await websocket.accept()
        if browser_session:
            browser_session.websocket_opened()
        listener = service.subscribe()
        receiver = asyncio.create_task(websocket.receive_text())
        try:
            await websocket.send_json(service.snapshot())
            while True:
                getter = asyncio.create_task(listener.get())
                done, _ = await asyncio.wait(
                    {getter, receiver}, return_when=asyncio.FIRST_COMPLETED
                )
                if receiver in done:
                    getter.cancel()
                    receiver.result()  # solleva WebSocketDisconnect se il browser ha chiuso
                    receiver = asyncio.create_task(websocket.receive_text())
                    continue
                await websocket.send_json(getter.result())
        except WebSocketDisconnect:
            logger.debug("WebSocket chiuso")
        finally:
            receiver.cancel()
            service.unsubscribe(listener)
            if browser_session:
                browser_session.websocket_closed()

    _register_private(app, service)

    if (frontend_dir / "index.html").is_file():
        # la pagina porta già il tema salvato: senza, il primo disegno avrebbe quello base

        @app.get("/", include_in_schema=False)
        @app.get("/index.html", include_in_schema=False)
        def index_page() -> HTMLResponse:
            page = (frontend_dir / "index.html").read_text(encoding="utf-8")
            return HTMLResponse(
                render_index(page, service.defaults), headers={"Cache-Control": "no-store"}
            )

        app.frontend("/", directory=frontend_dir)
    else:
        logger.warning("interfaccia non compilata: manca %s", frontend_dir)
    return app

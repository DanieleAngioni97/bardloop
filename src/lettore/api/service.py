"""Il lettore in esecuzione: regista + motore + libreria + salvataggio.

Tutte le azioni (dell'utente e del motore) passano da una sola coda, nell'ordine in cui
arrivano: `decide` produce i comandi, i comandi vanno al motore, lo stato va ai WebSocket.
"""

from __future__ import annotations

import asyncio
import logging
import random
import threading
import time
from collections.abc import Callable
from dataclasses import replace
from datetime import UTC, datetime
from functools import partial
from typing import Any, Protocol, get_args

from lettore.api.schemas import player_view
from lettore.config import Paths
from lettore.domain import director as d
from lettore.domain import soundboard as sb
from lettore.domain.defaults import Defaults
from lettore.domain.sheet import Sheet
from lettore.domain.track import Track
from lettore.engine import protocol as p
from lettore.engine.process import EngineNotFound, EngineUnavailable
from lettore.library.albums import Album, group_albums
from lettore.library.cache import WavCache
from lettore.library.decode import ConversionError
from lettore.library.relink import Signature, TrackIndex, find_moves
from lettore.library.scan import scan_library
from lettore.storage.json_repositories import (
    JsonChangeLogRepository,
    JsonClickRepository,
    JsonDefaultsRepository,
    JsonFavoritesRepository,
    JsonPlaylistRepository,
    JsonSheetRepository,
    JsonSoundboardRepository,
)
from lettore.storage.repositories import ChangeLogEntry
from lettore.storage.soundboard_examples import seed_examples

logger = logging.getLogger(__name__)

LISTENER_BUFFER = 64
SOUNDBOARD_ACTIONS = get_args(sb.Action)


class EngineLike(Protocol):
    async def start(self) -> None: ...
    async def stop(self) -> None: ...
    async def restart(self) -> None: ...
    async def send(self, *commands: p.Command) -> None: ...


EngineFactory = Callable[[Callable[[p.Event], None]], EngineLike]


class EngineDown(RuntimeError):
    """Il motore non è attivo: i comandi del lettore non si possono eseguire."""


class CommandFailed(RuntimeError):
    """Un'azione è fallita per un errore imprevisto; la coda continua."""


async def _in_daemon_thread[T, A](work: Callable[[A], T], arg: A) -> T:
    """Come `asyncio.to_thread`, ma il thread non trattiene la chiusura dell'app.

    macOS può tenere ferma la lettura della libreria col dialogo dei permessi: i thread di
    `to_thread` si aspettano alla fine di `asyncio.run`, e l'app non si chiuderebbe.
    """
    loop = asyncio.get_running_loop()
    future: asyncio.Future[T] = loop.create_future()

    def deliver(outcome: Callable[[], None]) -> None:
        if not future.done():
            outcome()

    def run() -> None:
        try:
            result = work(arg)
        except Exception as exc:  # non si inghiotte: torna intero a chi aspetta
            outcome = partial(future.set_exception, exc)
        else:
            outcome = partial(future.set_result, result)
        try:
            loop.call_soon_threadsafe(deliver, outcome)
        except RuntimeError:
            logger.debug("scansione finita dopo la chiusura dell'app")

    threading.Thread(target=run, name="scansione", daemon=True).start()
    return await future


class PlayerService:
    def __init__(
        self,
        paths: Paths,
        engine_factory: EngineFactory,
        rate: int = 48000,
        output_probe: Callable[[], str | None] | None = None,
        output_poll_s: float = 1.5,
    ) -> None:
        self.paths = paths
        # l'uscita audio scelta in macOS: se cambia ad app aperta, il motore riparte su quella
        self._output_probe = output_probe
        self._output_poll_s = output_poll_s
        self._output_watch: asyncio.Task[None] | None = None
        self.clicks = JsonClickRepository(paths.click)
        self.defaults_repository = JsonDefaultsRepository(paths.defaults)
        self.defaults = self.defaults_repository.get()
        self.state = d.PlayerState(
            rate=rate,
            click=self.clicks.get(),
            settings=d.Settings(crossfade_ms=self.defaults.dissolvenza_brani_ms),
        )
        self.engine = engine_factory(self._on_engine_event)
        self.engine_status = "spento"
        self.engine_message: str | None = None
        self.tracks: dict[str, Track] = {}
        self.albums: dict[str, Album] = {}
        self.album_of: dict[str, str] = {}  # id del brano → id dell'album
        self.library_ready = False  # la prima scansione è finita
        self.sheets = JsonSheetRepository(paths.sheets)
        self.playlists = JsonPlaylistRepository(paths.playlists)
        self.change_log = JsonChangeLogRepository(paths.change_log)
        self.track_index = TrackIndex(paths.track_index)
        self.favorites = JsonFavoritesRepository(paths.favorites)
        self.cache = WavCache(paths.cache, rate)
        self.soundboards = JsonSoundboardRepository(paths.soundboard_boards)
        self.soundboard = sb.SoundboardState(
            volume=self.defaults.volume_soundboard, duck_gain=self.defaults.musica_sotto_colpi
        )
        self._sb_wakeup: asyncio.TimerHandle | None = None
        self._sb_loads: set[asyncio.Task[None]] = set()
        self._queue: asyncio.Queue[tuple[object, asyncio.Future[None] | None]] | None = None
        self._loop: asyncio.AbstractEventLoop | None = None
        self._worker: asyncio.Task[None] | None = None
        self._scan: asyncio.Task[None] | None = None
        self._listeners: set[asyncio.Queue[dict[str, Any]]] = set()
        self._convert_locks: dict[str, asyncio.Lock] = {}
        self._load_sent_at: dict[int, float] = {}  # deck → istante del comando `carica`
        # conversioni anticipate: una alla volta, in sottofondo, dopo quella del brano da
        # suonare (su Windows, lenta: dieci insieme saturano la CPU)
        self._prefetch_queue: asyncio.Queue[str] | None = None
        self._prefetch_pending: set[str] = set()
        self._prefetch_worker: asyncio.Task[None] | None = None

    # --- ciclo di vita -----------------------------------------------------------------

    async def start(self) -> None:
        self._loop = asyncio.get_running_loop()
        try:
            seed_examples(self.soundboards, self.paths.soundboard_sounds)
        except OSError as exc:
            logger.warning("soundboard di esempio non scritte: %s", exc)
        self._queue = asyncio.Queue()
        self._worker = asyncio.create_task(self._run())
        self._prefetch_queue = asyncio.Queue()
        self._prefetch_worker = asyncio.create_task(self._run_prefetch(self._prefetch_queue))
        # la scansione non blocca l'avvio: macOS la può tenere ferma col dialogo dei permessi
        self._scan = asyncio.create_task(self._first_scan())
        await self._start_engine()
        if self._output_probe is not None:
            self._output_watch = asyncio.create_task(self._watch_output(self._output_probe))

    async def _watch_output(self, probe: Callable[[], str | None]) -> None:
        """Pd apre l'uscita una volta sola, all'avvio: se in macOS ne scegli un'altra (casse,
        AirPods) il motore riparte su quella e il brano riprende da dov'era."""
        current = await asyncio.to_thread(probe)
        while True:
            await asyncio.sleep(self._output_poll_s)
            try:
                name = await asyncio.to_thread(probe)
                if name and name != current:
                    logger.info("uscita audio cambiata (%s → %s): riparto il motore", current, name)
                    current = name
                    await self.restart_engine(resume=True)
            except Exception:  # task in background: senza log l'errore sparirebbe
                logger.exception("cambio dell'uscita audio non riuscito")

    async def _first_scan(self) -> None:
        try:
            await self.rescan()
        except Exception:  # task in background: senza log l'errore sparirebbe
            logger.exception("prima scansione della libreria non riuscita")
        finally:
            # anche dopo un errore: l'interfaccia non deve aspettare per sempre
            self.library_ready = True
            self._broadcast()

    async def _start_engine(self, restart: bool = False) -> None:
        try:
            await (self.engine.restart() if restart else self.engine.start())
        except (EngineNotFound, EngineUnavailable) as exc:
            logger.error("motore non avviato: %s", exc)
            self.engine_status, self.engine_message = "errore", str(exc)
        else:
            self.engine_status, self.engine_message = "attivo", None
            volume = self.soundboard.volume
            await self.engine.send(
                *d.click_commands(self.state.click),
                p.SbVolume(volume * volume, sb.VOLUME_RAMP_MS),
            )
        self._broadcast()

    async def stop(self) -> None:
        if self._scan is not None:
            self._scan.cancel()
        if self._output_watch is not None:
            self._output_watch.cancel()
        if self._prefetch_worker is not None:
            self._prefetch_worker.cancel()
        if self._sb_wakeup is not None:
            self._sb_wakeup.cancel()
        self._cancel_sound_loads()
        if self._worker is not None:
            self._worker.cancel()
            try:
                await self._worker
            except asyncio.CancelledError:
                logger.debug("coda delle azioni chiusa")
        if self._prefetch_worker is not None:
            try:
                await self._prefetch_worker
            except asyncio.CancelledError:
                logger.debug("coda delle conversioni anticipate chiusa")
        # anche in "errore" (audio perso) Pd può essere vivo: va fermato comunque
        await self.engine.stop()
        self.engine_status = "spento"

    async def restart_engine(self, resume: bool = False) -> None:
        """Riparte da fermo (per esempio dopo un cambio di casse), con coda e preferenze.
        Con `resume` il brano che suonava si ricarica e riprende da dov'era."""
        # anche in "errore" (audio perso) Pd può essere vivo e tenere la porta: va fermato
        await self._start_engine(restart=True)
        old = self.state
        self.state = d.PlayerState(
            rate=old.rate,
            mode=old.mode,
            queue=old.queue,
            queue_index=old.queue_index,
            volume=old.volume,
            muted=old.muted,
            click=old.click,
            settings=old.settings,
        )
        # il motore nuovo non ha più i suoni in memoria: resta solo il volume della soundboard
        self._cancel_sound_loads()
        self.soundboard = sb.SoundboardState(
            volume=self.soundboard.volume, duck_gain=self.soundboard.duck_gain
        )
        if self.engine_status == "attivo":
            await self.engine.send(p.MasterVolume(old.volume * old.volume), p.Mute(old.muted))
            track = old.current_track
            if resume and track is not None and old.transport is d.Transport.PLAYING:
                await self.act(d.ResumeAt(track, old.queue_index, old.position))
        self._broadcast()

    # --- valori predefiniti -----------------------------------------------------------

    def set_defaults(self, defaults: Defaults) -> None:
        """Salva i predefiniti e li applica subito: al prossimo cambio di brano, al prossimo colpo.
        Senza await: lo stato non cambia sotto i piedi del worker."""
        self.defaults_repository.save(defaults)
        self.defaults = defaults
        settings = replace(self.state.settings, crossfade_ms=defaults.dissolvenza_brani_ms)
        self.state = replace(self.state, settings=settings)
        self.soundboard = replace(self.soundboard, duck_gain=defaults.musica_sotto_colpi)

    def remember_board_volume(self) -> None:
        """Il volume della soundboard si ritrova uguale alla prossima apertura."""
        if self.soundboard.volume != self.defaults.volume_soundboard:
            self.set_defaults(
                self.defaults.model_copy(update={"volume_soundboard": self.soundboard.volume})
            )

    # --- libreria e schede -------------------------------------------------------------

    async def rescan(self) -> None:
        tracks = await _in_daemon_thread(scan_library, self.paths.library)
        self.tracks = {t.id: t for t in tracks}
        self._relink(tracks)
        self.track_index.save(tracks)
        self.albums = {a.id: a for a in group_albums(tracks)}
        self.album_of = {t: a.id for a in self.albums.values() for t in a.track_ids}
        logger.info("libreria: %d brani", len(tracks))

    def _known_signatures(self) -> dict[str, Signature]:
        """L'indice dell'ultima scansione; le schede coprono i brani che l'indice non conosce."""
        known = self.track_index.load()
        for sheet_id in self.sheets.list_ids():
            if sheet_id not in known and (sheet := self.sheet_for(sheet_id)) is not None:
                known[sheet_id] = Signature(sheet.file, None, sheet.duration_s, sheet.title)
        return known

    def _relink(self, tracks: list[Track]) -> None:
        """Schede, playlist e preferiti dei brani spostati passano al nuovo id e percorso."""
        moves = find_moves(self._known_signatures(), tracks)
        for old_id, new_id in moves.items():
            logger.info("brano spostato: %s → %s", old_id, self.tracks[new_id].path)
            sheet = self.sheet_for(old_id)
            if sheet is not None and new_id not in self.sheets.list_ids():
                self.sheets.save(
                    new_id, sheet.model_copy(update={"file": self.tracks[new_id].path})
                )
                self.sheets.delete(old_id)
        if not moves:
            return
        for playlist in self.playlists.list():
            renamed = tuple(moves.get(t, t) for t in playlist.tracks)
            if renamed != playlist.tracks:
                self.playlists.save(playlist.model_copy(update={"tracks": renamed}))
        favorites = self.favorites.list()
        if any(t in moves for t in favorites):
            self.favorites.save([moves.get(t, t) for t in favorites])

    def sheet_for(self, track_id: str) -> Sheet | None:
        try:
            return self.sheets.get(track_id)
        except ValueError as exc:
            logger.warning("%s", exc)
            return None

    def track_ref(self, track_id: str) -> d.TrackRef:
        track = self.tracks[track_id]
        return d.TrackRef(
            track.id, self.cache.wav_path(track), self.sheet_for(track.id), track.duration_s
        )

    async def save_sheet(self, track_id: str, sheet: Sheet) -> None:
        before = self.sheet_for(track_id)
        self.sheets.save(track_id, sheet)
        self.change_log.append(ChangeLogEntry(datetime.now(UTC), track_id, before, sheet))
        await self.act(d.SheetUpdated(track_id, sheet), require_engine=False)

    # --- azioni ------------------------------------------------------------------------

    async def act(self, action: d.UserAction | sb.Action, require_engine: bool = True) -> None:
        if require_engine and self.engine_status != "attivo":
            raise EngineDown(self.engine_message or "motore spento")
        assert self._queue is not None
        if isinstance(action, d.PlayQueue):
            # una coda nuova: le conversioni anticipate rimaste sono della vecchia
            self._drop_queued_prefetch()
        future: asyncio.Future[None] = asyncio.get_running_loop().create_future()
        self._queue.put_nowait((action, future))
        await future
        # solo dopo l'azione: il brano da suonare ha già avuto la sua conversione
        if isinstance(action, d.PlayQueue):
            # il brano scelto l'ha convertito il carica; gli altri, dal successivo in poi
            for ref in action.tracks[action.index + 1 :] + action.tracks[: action.index]:
                self._schedule_prefetch(ref.id)
        elif isinstance(action, d.Enqueue):
            self._schedule_prefetch(action.track.id)

    def _on_engine_event(self, event: p.Event) -> None:
        """Chiamata dal client del motore; sicura anche da un altro thread."""
        self._log_load_event(event)
        if self._loop is None or self._queue is None:
            return
        self._loop.call_soon_threadsafe(self._queue.put_nowait, (event, None))

    def _log_load_event(self, event: p.Event) -> None:
        """Il registro dice quando Pd ha finito di caricare un brano (o non ci è riuscito)."""
        if not isinstance(event, p.Loaded | p.LoadFailed):
            return
        sent = self._load_sent_at.pop(event.deck, None)
        took = f" dopo {time.monotonic() - sent:.2f} s dal comando" if sent is not None else ""
        if isinstance(event, p.Loaded):
            seconds = event.frames / event.rate if event.rate else 0.0
            logger.info("caricato: deck %d, %.1f s%s", event.deck, seconds, took)
        else:
            logger.warning("errore di carica del motore: deck %d%s", event.deck, took)

    async def _run(self) -> None:
        assert self._queue is not None
        while True:
            action, future = await self._queue.get()
            self._note_audio(action)
            try:
                if isinstance(action, SOUNDBOARD_ACTIONS):
                    self.soundboard, commands = sb.decide(self.soundboard, action, random.random)
                    self._wake_soundboard()
                else:
                    self.state, commands = d.decide(self.state, action)  # type: ignore[arg-type]
                await self._send(commands)
            except EngineUnavailable as exc:
                logger.error("motore non raggiungibile: %s", exc)
                self.engine_status, self.engine_message = "errore", str(exc)
            except Exception as exc:
                # un errore imprevisto non ferma la coda, o ogni act() seguente resta appeso
                logger.exception("azione fallita: %r", action)
                message = f"comando non eseguito: {exc}"
                self.state = replace(self.state, error=message)
                if future is not None and not future.done():
                    future.set_exception(CommandFailed(message))
            finally:
                if future is not None and not future.done():
                    future.set_result(None)
                self._broadcast()

    def _note_audio(self, action: object) -> None:
        """Pd vivo ma senza uscita audio: lo stato del motore lo deve dire."""
        if isinstance(action, p.AudioLost):
            logger.error("audio interrotto: %s", action.detail)
            self.engine_status = "errore"
            self.engine_message = (
                "l'uscita audio non risponde più e Pd l'ha chiusa"
                " (casse spente o scollegate, cambio di uscita, Mac in stop)"
            )
        elif isinstance(action, p.AudioRecovered) and self.engine_status == "errore":
            logger.info("audio ripreso: %s", action.detail)
            self.engine_status, self.engine_message = "attivo", None

    async def _send(self, commands: list[p.Command]) -> None:
        """Manda i comandi; prima di un `carica` converte il WAV, se manca."""
        batch: list[p.Command] = []
        for command in commands:
            if isinstance(command, p.SbLoad):
                # la conversione di un loop lungo dura un secondo: non deve fermare la coda
                task = asyncio.create_task(self._load_sound(command))
                self._sb_loads.add(task)
                task.add_done_callback(self._sb_loads.discard)
                continue
            if isinstance(command, p.Load):
                if batch:
                    await self.engine.send(*batch)
                    batch = []
                if not await self._ensure_wav(command):
                    assert self._queue is not None
                    self._queue.put_nowait((p.LoadFailed(command.deck), None))
                    continue
                self._load_sent_at[command.deck] = time.monotonic()
            batch.append(command)
        if batch:
            await self.engine.send(*batch)

    async def _load_sound(self, load: p.SbLoad) -> None:
        """Converte il suono per il motore, poi lo carica; se non si può, il regista lo sa."""
        source = self.paths.soundboard_sounds / load.path.name
        try:
            wav = await asyncio.to_thread(self.cache.sound_wav_for, source)
            await self.engine.send(p.SbLoad(load.slot, wav))
        except (ConversionError, ValueError) as exc:
            logger.error("suono della soundboard non caricato: %s", exc)
        except Exception:
            # qualunque errore (disco, motore caduto): senza questo evento lo slot resterebbe
            # "in caricamento" e nessun altro suono si caricherebbe più
            logger.exception("suono della soundboard non caricato: %s", source.name)
        else:
            return
        assert self._queue is not None
        self._queue.put_nowait((p.SbLoadFailed(load.slot), None))

    def _cancel_sound_loads(self) -> None:
        """I caricamenti in corso valgono per il motore di prima: il nuovo non ha quegli slot."""
        for task in self._sb_loads:
            task.cancel()
        self._sb_loads.clear()

    def now_ms(self) -> float:
        """Orologio della soundboard: millisecondi dall'epoca, confrontabili con il browser."""
        return time.time() * 1000

    def _wake_soundboard(self) -> None:
        """Sveglia per il prossimo suono sparso: un `Tick` nella coda al momento giusto."""
        if self._sb_wakeup is not None:
            self._sb_wakeup.cancel()
            self._sb_wakeup = None
        when = sb.next_wakeup(self.soundboard)
        if when is None or self._loop is None or self._queue is None:
            return
        queue = self._queue
        delay = max(0.0, (when - self.now_ms()) / 1000)
        self._sb_wakeup = self._loop.call_later(
            delay, lambda: queue.put_nowait((sb.Tick(self.now_ms()), None))
        )

    async def _ensure_wav(self, load: p.Load) -> bool:
        try:
            load.to_fudi()
        except ValueError as exc:
            logger.error("%s", exc)
            return False
        track = next((t for t in self.tracks.values() if self.cache.wav_path(t) == load.path), None)
        if track is None:
            logger.error("nessun brano per %s", load.path)
            return False
        try:
            await self._convert(track)
        except ConversionError as exc:
            logger.error("conversione fallita: %s", exc)
            return False
        return True

    async def _convert(self, track: Track) -> None:
        """Una conversione per brano alla volta: chi arriva dopo trova il WAV pronto."""
        lock = self._convert_locks.setdefault(track.id, asyncio.Lock())
        async with lock:
            await asyncio.to_thread(self.cache.wav_for, track, self.paths.library)

    def _schedule_prefetch(self, track_id: str) -> None:
        if self._prefetch_queue is None or track_id in self._prefetch_pending:
            return
        self._prefetch_pending.add(track_id)
        self._prefetch_queue.put_nowait(track_id)

    def _drop_queued_prefetch(self) -> None:
        """Toglie le conversioni anticipate ancora in attesa; quella in corso finisce da sé."""
        if self._prefetch_queue is None:
            return
        while True:
            try:
                track_id = self._prefetch_queue.get_nowait()
            except asyncio.QueueEmpty:
                return
            self._prefetch_pending.discard(track_id)

    async def _run_prefetch(self, queue: asyncio.Queue[str]) -> None:
        """Converte in anticipo i brani della coda, uno alla volta, dopo quello da suonare."""
        while True:
            track_id = await queue.get()
            await self._prefetch(track_id)
            self._prefetch_pending.discard(track_id)

    async def _prefetch(self, track_id: str) -> None:
        track = self.tracks.get(track_id)
        if track is None:
            return
        try:
            await self._convert(track)
        except ConversionError as exc:
            logger.warning("conversione anticipata fallita: %s", exc)
        except Exception:
            # un errore imprevisto (disco pieno) non deve fermare le conversioni seguenti
            logger.exception("conversione anticipata fallita: %s", track_id)

    # --- stato verso l'interfaccia ------------------------------------------------------

    def subscribe(self) -> asyncio.Queue[dict[str, Any]]:
        listener: asyncio.Queue[dict[str, Any]] = asyncio.Queue(LISTENER_BUFFER)
        self._listeners.add(listener)
        return listener

    def unsubscribe(self, listener: asyncio.Queue[dict[str, Any]]) -> None:
        self._listeners.discard(listener)

    def is_playing(self) -> bool:
        """Il motore sta suonando qualcosa: un brano, o un suono della soundboard (colpo o
        sottofondo). In pausa o fermo no."""
        board = self.soundboard
        return self.state.transport is d.Transport.PLAYING or any(
            voice is not None for voice in board.voices
        )

    def snapshot(self) -> dict[str, Any]:
        return player_view(self).model_dump(mode="json")

    def _broadcast(self) -> None:
        if not self._listeners:
            return
        view = self.snapshot()
        for listener in self._listeners:
            if listener.full():
                listener.get_nowait()
            listener.put_nowait(view)

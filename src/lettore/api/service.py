"""Il lettore in esecuzione: regista + motore + libreria + salvataggio.

Tutte le azioni (dell'utente e del motore) passano da una sola coda, nell'ordine in cui
arrivano: `decide` produce i comandi, i comandi vanno al motore, lo stato va ai WebSocket.
"""

from __future__ import annotations

import asyncio
import contextlib
import logging
import random
import threading
import time
from collections.abc import Callable
from contextlib import nullcontext
from dataclasses import replace
from datetime import UTC, datetime
from functools import partial
from pathlib import Path
from typing import Any, Protocol, get_args

from lettore.api.schemas import player_view
from lettore.config import Paths
from lettore.domain import director as d
from lettore.domain import soundboard as sb
from lettore.domain.defaults import Defaults, resolve_audio, resolve_window_pieces
from lettore.domain.grid import to_samples
from lettore.domain.sheet import Sheet
from lettore.domain.track import Track
from lettore.engine import protocol as p
from lettore.engine.process import (
    AudioOutputUnavailable,
    EngineDiagnostics,
    EngineNotFound,
    EngineUnavailable,
    system_audiobuf_floor_ms,
)
from lettore.library.albums import Album, group_albums
from lettore.library.cache import WavCache
from lettore.library.decode import ConversionError
from lettore.library.relink import Signature, TrackIndex, find_moves
from lettore.library.scan import scan_library
from lettore.library.thread_priority import lowered_thread_priority
from lettore.storage.json_repositories import (
    JsonChangeLogRepository,
    JsonClickRepository,
    JsonDefaultsRepository,
    JsonFavoritesRepository,
    JsonPlaylistRepository,
    JsonSessionRepository,
    JsonSheetRepository,
    JsonSoundboardRepository,
)
from lettore.storage.repositories import ChangeLogEntry, Session
from lettore.storage.soundboard_examples import seed_examples

logger = logging.getLogger(__name__)

LISTENER_BUFFER = 64
# brani della coda, dopo quello che suona, convertiti in anticipo: ogni WAV pesa 35 MB e costa
# CPU (su Windows 1-2 s), quindi non tutta la coda
PREFETCH_AHEAD = 2
# quanto `start()` aspetta il motore prima di lasciar partire il server: un Pd che parte in fretta
# è già «attivo» alla prima richiesta, uno lento (`-listdev` a freddo, fino a 35 s) non blocca
ENGINE_START_GRACE_S = 2.0
ENGINE_STARTING_MESSAGE = "Il motore audio si sta avviando."
SOUNDBOARD_ACTIONS = get_args(sb.Action)
# ogni quanto si salva dove si è rimasti, se è cambiato (e alla chiusura)
SESSION_SAVE_S = 5.0


def _random_seed() -> int:
    return random.SystemRandom().getrandbits(31)


class EngineLike(Protocol):
    async def start(self) -> None: ...
    async def stop(self) -> None: ...
    async def restart(self) -> None: ...
    async def send(self, *commands: p.Command) -> None: ...
    async def diagnostics(self) -> EngineDiagnostics: ...
    def set_audio(
        self, api: str, rate: int, buffer_ms: int | None, window_pieces: int | None = None
    ) -> None: ...


EngineFactory = Callable[[Callable[[p.Event], None]], EngineLike]


def _audio_settings(defaults: Defaults) -> tuple[str, int, int | None]:
    """API, frequenza e buffer che Pd riceve: il livello di Qualità, salvo i campi avanzati."""
    rate, buffer_ms = resolve_audio(defaults, buffer_floor_ms=system_audiobuf_floor_ms())
    return defaults.api_audio, rate, buffer_ms


_FLUSH = object()  # segnaposto nella coda: quando il worker lo raggiunge, tutto prima è fatto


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
        output_probe: Callable[[], str | None] | None = None,
        output_poll_s: float = 1.5,
        engine_retry_s: float = 5.0,
        engine_retry_max: int = 6,
        engine_retry_cap_s: float = 60.0,
        engine_start_grace_s: float | None = None,
        seed_source: Callable[[], int] | None = None,
    ) -> None:
        self.paths = paths
        # il seme di ogni mescolamento della coda: i test ne danno uno fisso
        self.seed_source = seed_source or _random_seed
        # l'uscita audio scelta in macOS: se cambia ad app aperta, il motore riparte su quella
        self._output_probe = output_probe
        self._output_poll_s = output_poll_s
        self._output_watch: asyncio.Task[None] | None = None
        # uscita non scelta con certezza: il motore si riprova dopo qualche secondo
        self._engine_retry_s = engine_retry_s
        self._engine_retry_max = engine_retry_max
        self._engine_start_grace_s = (
            ENGINE_START_GRACE_S if engine_start_grace_s is None else engine_start_grace_s
        )
        self._engine_retry_cap_s = engine_retry_cap_s
        self._engine_retry: asyncio.Task[None] | None = None
        self._engine_boot: asyncio.Task[None] | None = None
        self._output_unavailable = False
        self._unavailable_cause = ""
        # un solo avvio o riavvio alla volta: due `Engine.restart()` insieme lasciano un Pd
        # orfano col DSP acceso e un client mai chiuso
        self._engine_lock = asyncio.Lock()
        # il brano da riprendere quando il motore, che non è ripartito, ripartirà
        self._resume_pending: d.ResumeAt | None = None
        self.clicks = JsonClickRepository(paths.click)
        # dove si era rimasti: letto subito (un file piccolo), ripreso quando libreria e motore
        # sono pronti; si riscrive solo dopo la ripresa, o lo stato vuoto cancellerebbe il vecchio
        self.session = JsonSessionRepository(paths.session)
        self._saved_session = self.session.get()
        self._last_saved = self._saved_session or Session()
        self._restore_started = False
        self._session_ready = False
        self._session_saver: asyncio.Task[None] | None = None
        self.defaults_repository = JsonDefaultsRepository(paths.defaults)
        self.defaults = self.defaults_repository.get()
        # la frequenza di Pd: i brani in cache e i campioni del regista la seguono
        rate = _audio_settings(self.defaults)[1]
        self.state = d.PlayerState(
            rate=rate,
            mode=self._last_saved.mode,
            volume=self._last_saved.volume,
            click=self.clicks.get(),
            repeat=self.defaults.ripetizione,
            settings=d.Settings(crossfade_ms=self.defaults.dissolvenza_brani_ms),
            shuffle=self.defaults.riproduzione_casuale,
            shuffle_seed=self.seed_source(),
        )
        self.engine = engine_factory(self._on_engine_event)
        self.engine.set_audio(
            *_audio_settings(self.defaults), window_pieces=resolve_window_pieces(self.defaults)
        )
        self.engine_status = "spento"
        self.engine_message: str | None = None
        self.engine_rate: int | None = None  # frequenza con cui Pd suona davvero, se la ha detta
        self.tracks: dict[str, Track] = {}
        self.albums: dict[str, Album] = {}
        self.album_of: dict[str, str] = {}  # id del brano → id dell'album
        self.library_ready = False  # la prima scansione è finita
        self.sheets = JsonSheetRepository(paths.sheets)
        # salvataggi di ogni scheda dall'avvio: l'editor aperto vede da qui un cambio da fuori
        self.sheet_revisions: dict[str, int] = {}
        self.playlists = JsonPlaylistRepository(paths.playlists)
        self.change_log = JsonChangeLogRepository(paths.change_log)
        self.track_index = TrackIndex(paths.track_index)
        self.favorites = JsonFavoritesRepository(paths.favorites)
        self.cache = WavCache(paths.cache, rate, in_use=self._wavs_in_use)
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
        self._load_failures: dict[int, str] = {}  # deck → perché la conversione è fallita
        # conversioni anticipate: una alla volta, in sottofondo, dopo quella del brano da
        # suonare (su Windows, lenta: dieci insieme saturano la CPU)
        self._prefetch_queue: asyncio.Queue[str] | None = None
        self._prefetch_pending: set[str] = set()
        self._prefetch_window: tuple[str, ...] = ()  # i brani per cui si è già programmato
        self._prefetch_worker: asyncio.Task[None] | None = None
        # le conversioni anticipate non partono mentre ne gira una per il brano da suonare
        self._foreground_conversions = 0
        self._foreground_idle = asyncio.Event()
        self._foreground_idle.set()

    @property
    def loop(self) -> asyncio.AbstractEventLoop | None:
        """Il ciclo degli eventi del servizio, dopo `start()`: chi vive in un altro thread vi
        inoltra le azioni con `run_coroutine_threadsafe`."""
        return self._loop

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
        # il motore parte in sottofondo: con `-listdev` lento (fino a 35 s) il server non può
        # aspettarlo, o la finestra non si apre (`desktop.START_TIMEOUT_S`). L'interfaccia vede
        # lo stato «avvio»; un Pd veloce è già «attivo» alla prima richiesta.
        self._engine_boot = asyncio.create_task(self._boot_engine())
        self._session_saver = asyncio.create_task(self._run_session_saver())
        await asyncio.wait({self._engine_boot}, timeout=self._engine_start_grace_s)
        if self._output_probe is not None:
            self._output_watch = asyncio.create_task(self._watch_output(self._output_probe))

    async def _boot_engine(self) -> None:
        self.engine_status, self.engine_message = "avvio", ENGINE_STARTING_MESSAGE
        try:
            async with self._engine_lock:
                await self._start_engine()
            await self._restore_session()
        except Exception:  # task in background: senza log l'errore sparirebbe
            logger.exception("avvio del motore non riuscito")
            self.engine_status, self.engine_message = "errore", "avvio del motore non riuscito"
            self._broadcast()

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

    def _retry_delay(self, attempt: int) -> float:
        """L'attesa prima del ritento numero `attempt` (da 0): raddoppia, fino al tetto."""
        return min(self._engine_retry_s * 2**attempt, self._engine_retry_cap_s)

    async def _retry_engine(self) -> None:
        """Pd non parte finché l'uscita audio non si sceglie con certezza
        (`AudioOutputUnavailable`): si riprova con attese che crescono (ogni `-listdev` può costare
        decine di secondi), finché parte, l'errore cambia o i tentativi finiscono. In quel caso lo
        stato resta «errore» con un messaggio che dice cosa fare: scegliere l'uscita e premere
        «Riavvia motore»; cambiare uscita di sistema riavvia da solo (`_watch_output`)."""
        attempt = 0
        while self._output_unavailable and attempt < self._engine_retry_max:
            await asyncio.sleep(self._retry_delay(attempt))
            if self._engine_lock.locked():
                # qualcuno sta già riavviando il motore: il suo esito aggiorna
                # `_output_unavailable`, e a ritentare adesso si sovrapporrebbero
                continue
            attempt += 1
            try:
                await self.restart_engine()
            except Exception:  # task in background: senza log l'errore sparirebbe
                logger.exception("nuovo tentativo di avvio del motore non riuscito")
                return
        if self._output_unavailable and self.engine_status == "errore":
            logger.error("uscita audio non trovata dopo %d tentativi: non riprovo più", attempt)
            self.engine_message = (
                f"{self._unavailable_cause} Ho smesso di riprovare dopo {attempt} tentativi: "
                "controlla l'uscita scelta, poi premi «Riavvia motore» nelle Impostazioni."
            )
            self._broadcast()

    async def _first_scan(self) -> None:
        try:
            await self.rescan()
        except Exception:  # task in background: senza log l'errore sparirebbe
            logger.exception("prima scansione della libreria non riuscita")
        finally:
            # anche dopo un errore: l'interfaccia non deve aspettare per sempre
            self.library_ready = True
            self._broadcast()
        await self._restore_session()

    async def _start_engine(self, restart: bool = False) -> None:
        self.engine_rate = None
        self.engine_status, self.engine_message = "avvio", ENGINE_STARTING_MESSAGE
        self._broadcast()
        try:
            await (self.engine.restart() if restart else self.engine.start())
        except (EngineNotFound, EngineUnavailable) as exc:
            logger.error("motore non avviato: %s", exc)
            self.engine_status, self.engine_message = "errore", str(exc)
            self._output_unavailable = isinstance(exc, AudioOutputUnavailable)
            if self._output_unavailable:
                self._unavailable_cause = str(exc)
                self.engine_message = f"{exc} Riprovo tra poco."
            if self._output_unavailable and (
                self._engine_retry is None or self._engine_retry.done()
            ):
                self._engine_retry = asyncio.create_task(self._retry_engine())
        else:
            self._output_unavailable = False
            self.engine_status, self.engine_message = "attivo", None
            volume = self.soundboard.volume
            await self.engine.send(
                *d.click_commands(self.state.click),
                p.MasterVolume(self.state.volume * self.state.volume),
                p.SbVolume(volume * volume, sb.VOLUME_RAMP_MS),
            )
        self._broadcast()

    async def stop(self) -> None:
        self.save_session()
        if self._session_saver is not None:
            self._session_saver.cancel()
        if self._scan is not None:
            self._scan.cancel()
        if self._engine_boot is not None:
            # un avvio ancora in corso (Pd lento): si ferma prima di fermare Pd
            self._engine_boot.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await self._engine_boot
        if self._output_watch is not None:
            self._output_watch.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await self._output_watch
        if self._engine_retry is not None:
            # si aspetta: un riavvio cancellato a metà deve finire di ripulire prima che si
            # fermi Pd, o resterebbe un processo orfano
            self._engine_retry.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await self._engine_retry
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
        async with self._engine_lock:
            await self.engine.stop()
        self.engine_status = "spento"

    async def restart_engine(self, resume: bool = False) -> None:
        """Riparte da fermo (per esempio dopo un cambio di casse), con coda e preferenze.
        Con `resume` il brano che suonava si ricarica e riprende da dov'era. Un riavvio alla
        volta: chi arriva durante un altro aspetta il suo turno."""
        async with self._engine_lock:
            await self._restart_engine_locked(resume)

    async def _restart_engine_locked(self, resume: bool, new_rate: int | None = None) -> None:
        """Il riavvio, con `_engine_lock` già preso. Si ferma prima il motore e si lasciano
        elaborare gli ultimi eventi che aveva già mandato (alla frequenza vecchia, quindi giusti
        per la posizione); solo dopo si riscala alla `new_rate`. La posizione da riprendere è
        quella di prima dell'avvio, e un `Position` del motore vecchio ancora in coda si
        elabora prima di azzerare lo stato, non dopo: mai campioni di un'altra frequenza."""
        # anche in "errore" (audio perso) Pd può essere vivo e tenere la porta: va fermato
        await self.engine.stop()
        await self._flush_events()
        if new_rate is not None:
            self._rescale_to(new_rate)
        old = self.state
        await self._start_engine(restart=True)
        await self._flush_events()
        self.state = d.PlayerState(
            rate=old.rate,
            mode=old.mode,
            queue=old.queue,
            queue_index=old.queue_index,
            volume=old.volume,
            muted=old.muted,
            repeat=old.repeat,
            click=old.click,
            settings=old.settings,
            shuffle=old.shuffle,
            queue_rank=old.queue_rank,
            shuffle_seed=old.shuffle_seed,
        )
        # il motore nuovo non ha più i suoni in memoria: resta solo il volume della soundboard
        self._cancel_sound_loads()
        self.soundboard = sb.SoundboardState(
            volume=self.soundboard.volume, duck_gain=self.soundboard.duck_gain
        )
        track = old.current_track
        if resume and track is not None and old.transport is d.Transport.PLAYING:
            # se il motore non parte (uscita non trovata) il ritento riprenderà da qui
            self._resume_pending = d.ResumeAt(track, old.queue_index, old.position)
        if self.engine_status == "attivo":
            await self.engine.send(p.MasterVolume(old.volume * old.volume), p.Mute(old.muted))
            pending, self._resume_pending = self._resume_pending, None
            if pending is not None:
                await self.act(pending)
        self._broadcast()
        await self._restore_session()

    # --- dove si era rimasti -----------------------------------------------------------

    def _resume_action(self) -> d.ResumeAt | None:
        """Il brano dell'ultima volta, in pausa nel punto salvato e con la sua coda. I brani che
        la libreria non ha più si tolgono dalla coda; se manca quello che suonava, si passa al
        primo che resta dopo (o all'ultimo), dall'inizio. Niente se la persona ha già fatto
        qualcosa."""
        session, state = self._saved_session, self.state
        if (
            session is None
            or state.queue
            or state.current_track is not None
            or state.transport is not d.Transport.STOPPED
        ):
            return None
        alive = [
            (i, track_id) for i, track_id in enumerate(session.queue) if track_id in self.tracks
        ]
        if not alive:
            return None
        saved = session.index if 0 <= session.index < len(session.queue) else 0
        at = next((n for n, (i, _) in enumerate(alive) if i >= saved), len(alive) - 1)
        refs = tuple(self.track_ref(track_id) for _, track_id in alive)
        position_s = session.position_s if alive[at][0] == saved else 0.0
        if position_s >= refs[at].duration_s:
            position_s = 0.0
        return d.ResumeAt(refs[at], at, to_samples(position_s, state.rate), queue=refs, paused=True)

    async def _restore_session(self) -> None:
        """Ritrova dove si era rimasti, una volta sola, quando ci sono libreria e motore: senza
        l'una la coda non ha brani, senza l'altro non si carica niente. Non aspetta nessuno: gira
        in sottofondo, dopo l'avvio."""
        if self._restore_started or not self.library_ready or self.engine_status != "attivo":
            return
        self._restore_started = True
        try:
            if (action := self._resume_action()) is not None:
                await self.act(action)
        except EngineDown:
            self._restore_started = False  # il motore è caduto: si riprova al prossimo avvio
            return
        except Exception:  # task in background: senza log l'errore sparirebbe
            logger.exception("ripresa dell'ultima sessione non riuscita")
            return
        self._session_ready = True

    def _session_snapshot(self) -> Session:
        state = self.state
        return Session(
            queue=tuple(ref.id for ref in state.queue),
            index=state.queue_index,
            position_s=state.position_s,
            mode=state.mode,
            volume=state.volume,
        )

    def save_session(self) -> None:
        """Salva dove si è rimasti, se è cambiato dall'ultima volta."""
        if not self._session_ready:
            return
        snapshot = self._session_snapshot()
        if snapshot == self._last_saved:
            return
        try:
            self.session.save(snapshot)
        except OSError as exc:
            logger.warning("sessione non salvata (%s): %s", self.paths.session, exc)
            return
        self._last_saved = snapshot

    async def _run_session_saver(self) -> None:
        while True:
            await asyncio.sleep(SESSION_SAVE_S)
            self.save_session()

    # --- valori predefiniti -----------------------------------------------------------

    def set_defaults(self, defaults: Defaults) -> None:
        """Salva i predefiniti e li applica subito: al prossimo cambio di brano, al prossimo colpo.
        Senza await: lo stato non cambia sotto i piedi del worker."""
        self.defaults_repository.save(defaults)
        self.defaults = defaults
        settings = replace(self.state.settings, crossfade_ms=defaults.dissolvenza_brani_ms)
        self.state = replace(self.state, settings=settings)
        self.soundboard = replace(self.soundboard, duck_gain=defaults.musica_sotto_colpi)

    async def save_defaults(self, defaults: Defaults) -> None:
        """Come `set_defaults`; se cambiano API, frequenza o buffer di Pd il motore riparte con i
        nuovi e il brano che suonava riprende dallo stesso secondo."""
        before = (_audio_settings(self.defaults), resolve_window_pieces(self.defaults))
        self.set_defaults(defaults)
        after = (_audio_settings(defaults), resolve_window_pieces(defaults))
        if after != before:
            await self._apply_audio(*after[0], window_pieces=after[1])

    async def _apply_audio(
        self, api: str, rate: int, buffer_ms: int | None, window_pieces: int
    ) -> None:
        async with self._engine_lock:
            self.engine.set_audio(api, rate, buffer_ms, window_pieces)
            await self._restart_engine_locked(resume=True, new_rate=rate)

    def _rescale_to(self, rate: int) -> None:
        """La posizione è in campioni: alla nuova frequenza è lo stesso secondo."""
        position = round(self.state.position * rate / self.state.rate)
        self.cache = WavCache(self.paths.cache, rate, in_use=self._wavs_in_use)
        state = replace(self.state, rate=rate, position=position)
        # i brani in coda e sui deck puntano ai WAV della frequenza di prima
        self.state = replace(
            state,
            queue=tuple(self._repathed(ref) for ref in state.queue),
            tracks=(
                None if state.tracks[0] is None else self._repathed(state.tracks[0]),
                None if state.tracks[1] is None else self._repathed(state.tracks[1]),
            ),
        )
        self._prefetch_pending.clear()
        self._prefetch_window = ()

    def remember_repeat(self) -> None:
        """L'ultima ripetizione scelta si ritrova uguale alla prossima apertura."""
        if self.state.repeat != self.defaults.ripetizione:
            self.set_defaults(self.defaults.model_copy(update={"ripetizione": self.state.repeat}))

    def remember_shuffle(self) -> None:
        """L'ultima scelta della riproduzione casuale si ritrova uguale alla prossima apertura."""
        if self.state.shuffle != self.defaults.riproduzione_casuale:
            self.set_defaults(
                self.defaults.model_copy(update={"riproduzione_casuale": self.state.shuffle})
            )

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

    def _repathed(self, ref: d.TrackRef) -> d.TrackRef:
        """Lo stesso brano con il WAV della cache alla frequenza attuale."""
        track = self.tracks.get(ref.id)
        return ref if track is None else replace(ref, wav=self.cache.wav_path(track))

    async def save_sheet(self, track_id: str, sheet: Sheet) -> int:
        """Salva la scheda; restituisce la revisione che questo salvataggio ha dato al brano."""
        before = self.sheet_for(track_id)
        self.sheets.save(track_id, sheet)
        self.change_log.append(ChangeLogEntry(datetime.now(UTC), track_id, before, sheet))
        revision = self.sheet_revisions.get(track_id, 0) + 1
        self.sheet_revisions[track_id] = revision
        await self.act(d.SheetUpdated(track_id, sheet), require_engine=False)
        return revision

    # --- azioni ------------------------------------------------------------------------

    async def act(self, action: d.UserAction | sb.Action, require_engine: bool = True) -> None:
        if require_engine and self.engine_status != "attivo":
            raise EngineDown(self.engine_message or "motore spento")
        assert self._queue is not None
        future: asyncio.Future[None] = asyncio.get_running_loop().create_future()
        self._queue.put_nowait((action, future))
        await future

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

    async def _flush_events(self) -> None:
        """Aspetta che la coda abbia elaborato tutto ciò che c'era quando si chiama."""
        if self._queue is None:
            return
        future: asyncio.Future[None] = asyncio.get_running_loop().create_future()
        self._queue.put_nowait((_FLUSH, future))
        await future

    async def _run(self) -> None:
        assert self._queue is not None
        while True:
            action, future = await self._queue.get()
            if action is _FLUSH:
                assert future is not None
                if not future.done():  # chi aspettava può essere stato annullato (stop)
                    future.set_result(None)
                continue
            self._note_audio(action)
            try:
                if isinstance(action, SOUNDBOARD_ACTIONS):
                    self.soundboard, commands = sb.decide(self.soundboard, action, random.random)
                    self._wake_soundboard()
                else:
                    self.state, commands = d.decide(self.state, action)  # type: ignore[arg-type]
                    if isinstance(action, p.LoadFailed):
                        self._explain_load_failure(action.deck)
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
                # dopo l'azione: il brano da suonare ha già avuto la sua conversione
                self._sync_prefetch()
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
        elif isinstance(action, p.ActualRate):
            self._note_actual_rate(action.hz)
        elif isinstance(action, p.AudioRecovered) and self.engine_status == "errore":
            logger.info("audio ripreso: %s", action.detail)
            self.engine_status, self.engine_message = "attivo", None

    def _note_actual_rate(self, hz: int) -> None:
        """Pd può aprire l'uscita a una frequenza diversa da `-r`: i WAV in cache e le posizioni
        del regista sono a quella chiesta, quindi il brano suonerebbe alterato."""
        self.engine_rate = hz
        if hz != self.state.rate:
            logger.warning(
                "Pd suona a %d Hz, ma la frequenza chiesta è %d Hz: i brani possono suonare "
                "alterati (più veloci o più lenti, con interferenze)",
                hz,
                self.state.rate,
            )
        else:
            logger.info("Pd suona a %d Hz, come chiesto", hz)

    def _explain_load_failure(self, deck: int) -> None:
        """Il regista dice solo «il brano X non si carica»: se la conversione ha dato un motivo
        (disco pieno, file illeggibile), l'utente lo legge accanto."""
        reason = self._load_failures.pop(deck, None)
        if reason and self.state.error:
            self.state = replace(self.state, error=f"{self.state.error}: {reason}")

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
            self._load_failures[load.deck] = str(exc)
            return False
        return True

    async def _convert(self, track: Track, background: bool = False) -> None:
        """Una conversione per brano alla volta: chi arriva dopo trova il WAV pronto.

        `background`: conversione anticipata, con priorità di thread più bassa (su Windows) e
        che non parte mentre ne gira una per il brano da suonare."""
        lock = self._convert_locks.setdefault(track.id, asyncio.Lock())
        if not background:
            self._foreground_conversions += 1
            self._foreground_idle.clear()
        try:
            async with lock:
                await asyncio.to_thread(self._convert_blocking, track, background)
        finally:
            if not background:
                self._foreground_conversions -= 1
                if self._foreground_conversions == 0:
                    self._foreground_idle.set()

    async def ensure_wav(self, track: Track) -> None:
        """Il WAV del brano è pronto (per chi lo chiede fuori dalla riproduzione, come la forma
        d'onda). Passa dal lock per brano: se il prefetch lo sta convertendo, aspetta quello."""
        await self._convert(track)

    def _convert_blocking(self, track: Track, background: bool) -> None:
        with lowered_thread_priority() if background else nullcontext():
            self.cache.wav_for(track, self.paths.library)

    def _schedule_prefetch(self, track_id: str) -> None:
        if self._prefetch_queue is None or track_id in self._prefetch_pending:
            return
        self._prefetch_pending.add(track_id)
        self._prefetch_queue.put_nowait(track_id)

    def _prefetch_targets(self) -> tuple[str, ...]:
        """I brani da convertire in anticipo: i `PREFETCH_AHEAD` dopo quello corrente. La coda
        non gira (niente casuale né ripeti): dopo l'ultimo brano non c'è altro da suonare."""
        state = self.state
        start = max(state.queue_index, -1) + 1
        return tuple(ref.id for ref in state.queue[start : start + PREFETCH_AHEAD])

    def _wavs_in_use(self) -> set[Path]:
        """I WAV che la cache non deve eliminare (tetto): quelli sui deck, quello in arrivo, il
        brano corrente della coda e i prossimi già programmati. Si chiama dal thread di una
        conversione: legge solo `state` (immutabile) e copie degli insiemi."""
        state = self.state
        refs = [*state.tracks]
        if state.transition is not None:
            refs.append(state.transition.track)
        if 0 <= state.queue_index < len(state.queue):
            refs.append(state.queue[state.queue_index])
        wavs = {ref.wav for ref in refs if ref is not None}
        for track_id in {*self._prefetch_window, *self._prefetch_pending}:
            if (track := self.tracks.get(track_id)) is not None:
                wavs.add(self.cache.wav_path(track))
        return wavs

    def _sync_prefetch(self) -> None:
        """Riprogramma le conversioni anticipate quando cambia il brano o la coda: via quelle in
        attesa che non servono più, dentro quelle che mancano."""
        targets = self._prefetch_targets()
        if targets == self._prefetch_window:
            return
        self._prefetch_window = targets
        self._drop_queued_prefetch(keep=set(targets))
        for track_id in targets:
            self._schedule_prefetch(track_id)

    def _drop_queued_prefetch(self, keep: set[str]) -> None:
        """Toglie le conversioni anticipate ancora in attesa, tranne `keep`; quella in corso
        finisce da sé."""
        if self._prefetch_queue is None:
            return
        kept: list[str] = []
        while True:
            try:
                track_id = self._prefetch_queue.get_nowait()
            except asyncio.QueueEmpty:
                break
            if track_id in keep:
                kept.append(track_id)
            else:
                self._prefetch_pending.discard(track_id)
        for track_id in kept:
            self._prefetch_queue.put_nowait(track_id)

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
        await self._foreground_idle.wait()
        try:
            await self._convert(track, background=True)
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

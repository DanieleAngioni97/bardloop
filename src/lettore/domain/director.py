"""Il regista (architettura §4): decide che cosa fa il motore. Puro, senza I/O.

`decide(stato, azione) -> (nuovo stato, comandi)`. Le azioni sono i gesti dell'utente e gli
eventi del motore. Le posizioni sono in campioni alla frequenza del motore.
"""

from __future__ import annotations

import random
from dataclasses import dataclass, field, replace
from enum import StrEnum
from pathlib import Path
from typing import Literal

from lettore.domain.grid import bar_index_at, bar_start_s, piece_at, to_samples
from lettore.domain.sections import DerivedSection, derive_sections
from lettore.domain.sheet import Grid, Sheet
from lettore.engine import protocol as p

Mode = Literal["plain", "adaptive"]
# la ripetizione come Spotify e Tidal: spenta, tutta la coda, il brano che suona
RepeatMode = Literal["off", "queue", "track"]
Loop = tuple[int, int]
NO_LOOP: Loop = (0, 0)


class Transport(StrEnum):
    STOPPED = "fermo"
    LOADING = "caricamento"
    PLAYING = "suona"
    PAUSED = "pausa"


@dataclass(frozen=True)
class TrackRef:
    """Un brano pronto per il motore: il WAV in cache e la sua scheda, se c'è."""

    id: str
    wav: Path
    sheet: Sheet | None
    duration_s: float


@dataclass(frozen=True)
class Settings:
    crossfade_ms: int = 3000  # cambio di brano
    start_fade_ms: int = 20  # partenza da fermo o dalla pausa
    seek_fade_ms: int = 30  # barra di posizione
    stop_fade_ms: int = 300
    previous_threshold_s: float = 3.0  # "brano precedente" come Tidal


FadeMode = Literal["brano", "netto", "dissolvenza"]
# netto: la dissolvenza più corta senza click nel motore (test_sharp_jump_of_10_ms_has_no_click)
SHARP_FADE_MS = 10
JUMP_FADE_MS = 1000  # dissolvenza al volo su una scheda impostata a netto
# dopo un Play, una posizione oltre questo margine dal punto di arrivo era partita prima
HEADING_WINDOW_S = 2.0
HEADING_MAX_HELD = 20  # un secondo di posizioni: poi il motore non ha seguito il Play


@dataclass(frozen=True)
class Click:
    """Il clic del metronomo sui battiti della griglia; volume da 0 a 1 come quello generale."""

    on: bool = False
    volume: float = 0.5
    sound: str = "legno"


def click_commands(click: Click) -> list[p.Command]:
    """Tutto il clic, per esempio all'avvio del motore."""
    return [
        p.ClickOn(click.on),
        p.ClickVolume(click.volume * click.volume),
        p.ClickSound(click.sound),
    ]


@dataclass(frozen=True)
class Transition:
    """Il brano dopo, in caricamento sul deck libero."""

    deck: int
    track: TrackRef
    queue_index: int
    loaded: bool = False
    wait_bar: bool = False
    # con `wait_bar`, il campione del brano che suona su cui passare: il confine del salto di
    # sezione (giro o fine); None = la prossima battuta
    boundary: int | None = None
    section: int | None = None  # la sezione scelta in cui entrare, invece della prima in loop
    at: int | None = None  # il campione da cui partire, in adaptive (PlayTrackAt)


@dataclass(frozen=True)
class PlayerState:
    rate: int = 48000
    mode: Mode = "plain"
    transport: Transport = Transport.STOPPED
    active: int = 0
    tracks: tuple[TrackRef | None, TrackRef | None] = (None, None)
    position: int = 0  # del deck attivo
    section: int | None = None
    pending: int | None = None
    pending_boundary: int | None = None
    pending_loop: Loop | None = None
    # il punto di un Play sul deck che suona: le posizioni di prima, ancora in viaggio, non
    # contano finché non ne arriva una lì (al massimo HEADING_MAX_HELD)
    heading_to: int | None = None
    held_back: int = 0
    loop: Loop = NO_LOOP  # il loop impostato sul deck attivo
    queue: tuple[TrackRef, ...] = ()
    queue_index: int = -1
    transition: Transition | None = None
    volume: float = 1.0
    muted: bool = False
    repeat: RepeatMode = "off"
    click: Click = field(default_factory=Click)
    # scelta al volo dalla barra del lettore, sopra le schede; non si salva
    fade_mode: FadeMode = "brano"
    resume_from: int | None = None  # posizione scelta con la barra durante la pausa
    error: str | None = None
    settings: Settings = field(default_factory=Settings)
    # la griglia della bozza nell'editor (id del brano, griglia): vale finché quel brano suona
    grid_preview: tuple[str, Grid | None] | None = None
    # l'ultima griglia mandata a ogni deck: il motore suona un tratto alla volta
    grid_sent: tuple[p.SetGrid | None, p.SetGrid | None] = (None, None)
    # l'ultima dissolvenza del loop mandata a ogni deck: una sezione può avere la sua
    loop_fade_sent: tuple[float | None, float | None] = (None, None)
    # la riproduzione casuale: `queue` è l'ordine in cui si suona; `queue_rank` dice, per ogni
    # voce, il suo posto nell'ordine di prima (vuoto a casuale spento); il seme dà il prossimo
    # mescolamento
    shuffle: bool = False
    queue_rank: tuple[int, ...] = ()
    shuffle_seed: int = 0

    @property
    def current_track(self) -> TrackRef | None:
        return self.tracks[self.active]

    @property
    def position_s(self) -> float:
        return self.position / self.rate

    @property
    def adaptive(self) -> bool:
        """Adaptive vale solo per un brano con scheda (R3.2)."""
        track = self.current_track
        return self.mode == "adaptive" and track is not None and track.sheet is not None


# --- azioni dell'utente ----------------------------------------------------------------


@dataclass(frozen=True)
class PlayTrack:
    track: TrackRef


@dataclass(frozen=True)
class PlayTrackSection:
    """Passa alla sezione `index` di un altro brano, scelta dall'anteprima nella lista.

    Sul brano che suona vale come `SelectSection`, `at_end` e `now` compresi."""

    track: TrackRef
    index: int
    at_end: bool = False
    now: bool = False


@dataclass(frozen=True)
class PlayTrackAt:
    """Suona un brano da `seconds` in adaptive: il doppio clic sull'onda dell'editor."""

    track: TrackRef
    seconds: float


@dataclass(frozen=True)
class PlayQueue:
    tracks: tuple[TrackRef, ...]
    index: int


@dataclass(frozen=True)
class Enqueue:
    track: TrackRef


@dataclass(frozen=True)
class PlayNext:
    """«Riproduci dopo»: il brano entra nella coda subito dopo quello che suona."""

    track: TrackRef


@dataclass(frozen=True)
class PlayFromQueue:
    """Suona la voce `index` della coda così com'è: l'ordine, anche casuale, non cambia."""

    index: int


@dataclass(frozen=True)
class RemoveFromQueue:
    """«Togli dalla coda»: la voce in posizione `index`; quella che suona non si toglie."""

    index: int


@dataclass(frozen=True)
class MoveInQueue:
    """Trascina una voce dei prossimi: da `source` alla posizione finale `target`."""

    source: int
    target: int


@dataclass(frozen=True)
class Play:
    pass


@dataclass(frozen=True)
class Pause:
    pass


@dataclass(frozen=True)
class Stop:
    pass


@dataclass(frozen=True)
class Seek:
    seconds: float


@dataclass(frozen=True)
class SelectSection:
    """Con `at_end` il cambio aspetta la fine del giro di loop della sezione che suona;
    altrimenti il prossimo giro di battute (m8.4). Con `now` salta subito."""

    index: int
    at_end: bool = False
    now: bool = False


@dataclass(frozen=True)
class NextSection:
    at_end: bool = False
    now: bool = False


@dataclass(frozen=True)
class PreviousSection:
    at_end: bool = False
    now: bool = False


@dataclass(frozen=True)
class SetMode:
    mode: Mode


@dataclass(frozen=True)
class NextTrack:
    pass


@dataclass(frozen=True)
class PreviousTrack:
    pass


@dataclass(frozen=True)
class SetRepeat:
    mode: RepeatMode


@dataclass(frozen=True)
class SetShuffle:
    """Riproduzione casuale; `seed` rende il mescolamento ripetibile (se manca, vale quello dello
    stato)."""

    enabled: bool
    seed: int | None = None


@dataclass(frozen=True)
class SetVolume:
    volume: float


@dataclass(frozen=True)
class SetMuted:
    muted: bool


@dataclass(frozen=True)
class SetFadeMode:
    mode: FadeMode


@dataclass(frozen=True)
class ResumeAt:
    """Dopo un riavvio del motore (l'uscita audio è cambiata): ricarica il brano che suonava
    e riparte dal campione dov'era, con la coda com'era."""

    track: TrackRef
    queue_index: int
    position: int
    # la coda da rimettere (all'avvio dell'app); None = quella che c'è
    queue: tuple[TrackRef, ...] | None = None
    # ricarica e aspetta in pausa nel punto, senza suonare (ripresa all'avvio dell'app)
    paused: bool = False


@dataclass(frozen=True)
class PreviewGrid:
    """La griglia della bozza nell'editor, solo per il motore: il clic la segue, la scheda no."""

    track_id: str
    grid: Grid | None


@dataclass(frozen=True)
class SetClick:
    click: Click


@dataclass(frozen=True)
class SheetUpdated:
    track_id: str
    sheet: Sheet


UserAction = (
    PlayTrack
    | PlayTrackSection
    | PlayTrackAt
    | PlayQueue
    | Enqueue
    | PlayNext
    | PlayFromQueue
    | RemoveFromQueue
    | MoveInQueue
    | Play
    | Pause
    | Stop
    | Seek
    | SelectSection
    | NextSection
    | SetMode
    | NextTrack
    | PreviousTrack
    | SetRepeat
    | SetShuffle
    | SetVolume
    | SetMuted
    | SetClick
    | PreviewGrid
    | SetFadeMode
    | PreviousSection
    | SheetUpdated
    | ResumeAt
)
Action = UserAction | p.Event
Result = tuple[PlayerState, list[p.Command]]


# --- calcoli sulla scheda --------------------------------------------------------------


def _sections(track: TrackRef) -> list[DerivedSection]:
    assert track.sheet is not None
    return derive_sections(track.sheet)


def _loop_of(state: PlayerState, track: TrackRef, index: int) -> Loop:
    """Il loop di una sezione: nessuno se è in `prosegui` o se il suo corpo è vuoto (R4.8)."""
    section = _sections(track)[index]
    if section.on_end != "loop" or section.empty:
        return NO_LOOP
    return (to_samples(section.start_s, state.rate), to_samples(section.end_s, state.rate))


def _entry(state: PlayerState, track: TrackRef, index: int) -> int:
    """Dove si entra in una sezione: la sua pre-sezione, se c'è (R4.3)."""
    return to_samples(_sections(track)[index].pre_start_s, state.rate)


def _section_at(state: PlayerState, track: TrackRef, sample: int) -> int:
    """La sezione del campione `sample` (R4.5), con i confini arrotondati al campione.

    In secondi un inizio come 90.5504… s cade tra due campioni: il salto arriva al campione
    arrotondato, che può stare un soffio prima, e la sezione resterebbe quella di prima.
    """
    index = 0
    for section in _sections(track):
        if to_samples(section.pre_start_s, state.rate) <= sample:
            index = section.index
    return index


def _set_grid(state: PlayerState, deck: int, grid: Grid | None, position: int = 0) -> p.SetGrid:
    """La griglia per il motore: il tratto a battute uguali in cui cade `position`. Con un solo
    marcatore il tratto è uno e vale per tutto il brano."""
    if grid is None:
        return p.SetGrid(deck, 0, 0)
    piece = piece_at(grid, position / state.rate)
    return p.SetGrid(deck, piece.start_s * state.rate, piece.bar_s * state.rate, piece.beats)


def _grid_of(state: PlayerState, deck: int) -> Grid | None:
    track = state.tracks[deck]
    if track is None:
        return None
    if state.grid_preview is not None and state.grid_preview[0] == track.id:
        return state.grid_preview[1]
    return track.sheet.grid if track.sheet else None


def _follow_grid(state: PlayerState, commands: list[p.Command]) -> Result:
    """Dopo ogni decisione: ricorda le griglie mandate e, se la testina del deck attivo è passata
    in un altro tratto della griglia (un'ancora, un salto, un seek), manda il tratto nuovo. Al
    confine il tratto vecchio cade proprio sull'ancora, quindi il cambio arriva in tempo."""
    sent = list(state.grid_sent)
    for command in commands:
        if isinstance(command, p.SetGrid):
            sent[command.deck] = command
    deck = state.active
    if state.tracks[deck] is not None and sent[deck] is not None:
        wanted = _set_grid(state, deck, _grid_of(state, deck), state.position)
        if wanted != sent[deck]:
            commands = [*commands, wanted]
            sent[deck] = wanted
    return replace(state, grid_sent=(sent[0], sent[1])), commands


def _grid_commands(state: PlayerState, deck: int, track: TrackRef) -> list[p.Command]:
    sheet = track.sheet
    loop_fade = sheet.fades.loop if sheet is not None else 30
    return [_set_grid(state, deck, sheet.grid if sheet else None), p.LoopFade(deck, loop_fade)]


def _load_commands(
    state: PlayerState, deck: int, track: TrackRef, position: int = 0
) -> list[p.Command]:
    """Carica il brano sul deck. `position`, se non è 0, è dove partirà: `Prepare` lo dice a Pd
    subito dopo `Load`, così quel punto è già in memoria quando arriva `Play`."""
    prepare = [p.Prepare(deck, position)] if position else []
    return [
        p.Load(deck, track.wav),
        *prepare,
        *_grid_commands(state, deck, track),
        p.SetLoop(deck, 0, 0),
    ]


def _with_entry(commands: list[p.Command], deck: int, position: int) -> list[p.Command]:
    """I comandi di caricamento con l'ingresso a `position` (il punto scelto dall'utente) al posto
    di quello previsto da `_begin_track`."""
    commands = [c for c in commands if not isinstance(c, p.Prepare)]
    if position:
        at = next(i for i, c in enumerate(commands) if isinstance(c, p.Load)) + 1
        commands.insert(at, p.Prepare(deck, position))
    return commands


def _with_loop(state: PlayerState, loop: Loop) -> Result:
    if loop == state.loop:
        return state, []
    return replace(state, loop=loop), [p.SetLoop(state.active, *loop)]


def _clear_pending(state: PlayerState) -> PlayerState:
    return replace(state, pending=None, pending_boundary=None, pending_loop=None, heading_to=None)


def _heading(state: PlayerState, position: int) -> PlayerState:
    return replace(state, heading_to=position, held_back=0)


# --- passi comuni ----------------------------------------------------------------------


def _start(state: PlayerState, position: int, fade_ms: int) -> Result:
    """Il deck attivo suona da `position`; in adaptive con il loop della sezione di lì (R4.5)."""
    state = _clear_pending(replace(state, resume_from=None, error=None))
    commands: list[p.Command] = []
    if state.adaptive:
        track = state.current_track
        assert track is not None
        index = _section_at(state, track, position)
        state, commands = _with_loop(replace(state, section=index), _loop_of(state, track, index))
    commands.append(p.Play(state.active, position, fade_ms))
    if state.transport is Transport.PLAYING:
        # da fermo o in pausa il deck non manda posizioni: nessuna è in viaggio
        state = _heading(state, position)
    return replace(state, transport=Transport.PLAYING, position=position), commands


def _set_track(state: PlayerState, deck: int, track: TrackRef | None) -> PlayerState:
    tracks = list(state.tracks)
    tracks[deck] = track
    return replace(state, tracks=(tracks[0], tracks[1]))


def _begin_track(
    state: PlayerState,
    track: TrackRef,
    queue_index: int,
    section: int | None = None,
) -> Result:
    """Porta in riproduzione un brano: con dissolvenza se ne suona già uno.

    Con `section` il brano entra in quella sezione; senza, dall'inizio anche in adaptive (m19.24).
    """
    if state.transport is Transport.PLAYING:
        free = 1 - state.active
        start_at = 0 if section is None and state.mode == "adaptive" else None
        transition = Transition(
            free,
            track,
            queue_index,
            wait_bar=_waits_for_bar(state),
            section=section,
            at=start_at,
        )
        # dove entrerà, come in `_crossfade`: la sezione scelta, o l'inizio
        entry = 0 if section is None else _entry(state, track, section)
        return replace(state, transition=transition), _load_commands(state, free, track, entry)
    commands: list[p.Command] = []
    if state.transport is Transport.PAUSED:
        commands.append(p.Stop(state.active, 0))
    state = _clear_pending(_set_track(state, state.active, track))
    state = replace(
        state,
        transport=Transport.LOADING,
        queue_index=queue_index,
        position=0 if section is None else _entry(state, track, section),
        section=None,
        loop=NO_LOOP,
        resume_from=None,
        error=None,
    )
    return state, commands + _load_commands(state, state.active, track, state.position)


def _waits_for_bar(state: PlayerState) -> bool:
    """In adaptive, con la griglia, il brano dopo parte alla battuta del brano corrente."""
    current = state.current_track
    return (
        state.adaptive
        and current is not None
        and current.sheet is not None
        and current.sheet.grid is not None
    )


# --- la coda e l'ordine casuale --------------------------------------------------------

# una voce della coda mentre la si ricompone: dov'era (None se è nuova), il brano, il suo posto
# nell'ordine di prima della riproduzione casuale
Entry = tuple[int | None, TrackRef, float]


def _entries(state: PlayerState) -> list[Entry]:
    ranks = state.queue_rank if len(state.queue_rank) == len(state.queue) else None
    return [(i, track, i if ranks is None else ranks[i]) for i, track in enumerate(state.queue)]


def _with_entries(state: PlayerState, entries: list[Entry]) -> PlayerState:
    """La coda ricomposta; la voce che suona e il brano in arrivo la seguono nel nuovo posto."""
    where = {old: new for new, (old, _, _) in enumerate(entries) if old is not None}
    ranks: tuple[int, ...] = ()
    if state.shuffle:
        by_rank = sorted(range(len(entries)), key=lambda k: entries[k][2])
        dense = [0] * len(entries)
        for place, k in enumerate(by_rank):
            dense[k] = place
        ranks = tuple(dense)
    transition = state.transition
    if transition is not None and transition.queue_index in where:
        transition = replace(transition, queue_index=where[transition.queue_index])
    return replace(
        state,
        queue=tuple(track for _, track, _ in entries),
        queue_rank=ranks,
        queue_index=where.get(state.queue_index, state.queue_index),
        transition=transition,
    )


def _insert_at(state: PlayerState, track: TrackRef, at: int, rank: float) -> PlayerState:
    """Il brano entra nella coda in posizione `at`, e nell'ordine di prima al posto `rank`."""
    entries = _entries(state)
    entries.insert(at, (None, track, rank))
    return _with_entries(state, entries)


def _insert_after_current(state: PlayerState, track: TrackRef) -> tuple[PlayerState, int]:
    """Il brano scelto dalla libreria entra nella coda subito dopo quello corrente."""
    at = state.queue_index + 1 if state.queue else 0
    entries = _entries(state)
    # nell'ordine di prima va dopo lo stesso brano (in testa se nessuno suona)
    rank = entries[at - 1][2] + 0.5 if 0 < at <= len(entries) else -1
    return _insert_at(state, track, at, rank), at


def _shuffled_order(
    state: PlayerState, fixed: list[int], not_first: int | None = None
) -> tuple[list[int], int]:
    """Un ordine casuale delle voci della coda: `fixed` resta in testa, il resto si mescola. Con
    `not_first` quella voce non apre il giro (se ce n'è un'altra). Dà anche il seme seguente."""
    rng = random.Random(state.shuffle_seed)
    rest = [i for i in range(len(state.queue)) if i not in fixed]
    rng.shuffle(rest)
    if not fixed and len(rest) > 1 and rest[0] == not_first:
        other = rng.randrange(1, len(rest))
        rest[0], rest[other] = rest[other], rest[0]
    return [*fixed, *rest], rng.getrandbits(31)


def _reordered(state: PlayerState, order: list[int]) -> PlayerState:
    """La coda con le voci nell'ordine `order` (vecchie posizioni, nel nuovo ordine)."""
    entries = _entries(state)
    return _with_entries(state, [entries[i] for i in order])


def _set_shuffle(state: PlayerState, enabled: bool, seed: int | None) -> Result:
    if enabled == state.shuffle:
        return state, []
    if not enabled:
        ranks = [rank for _, _, rank in _entries(state)]
        order = sorted(range(len(ranks)), key=lambda k: ranks[k])
        return _reordered(replace(state, shuffle=False), order), []
    if seed is not None:
        state = replace(state, shuffle_seed=seed)
    state = replace(state, shuffle=True)
    # chi suona resta in testa, e con lui il brano che sta arrivando
    fixed = [i for i in (state.queue_index,) if 0 <= i < len(state.queue)]
    if state.transition is not None and state.transition.queue_index not in fixed:
        fixed.append(state.transition.queue_index)
    order, next_seed = _shuffled_order(state, fixed)
    return replace(_reordered(state, order), shuffle_seed=next_seed), []


def _play_queue(state: PlayerState, tracks: tuple[TrackRef, ...], index: int) -> Result:
    state = replace(state, queue=tracks, queue_rank=())
    if state.shuffle:
        # come su Spotify: il brano scelto apre, gli altri della lista seguono in ordine casuale
        order, seed = _shuffled_order(state, [index])
        state = replace(
            state,
            queue=tuple(tracks[i] for i in order),
            queue_rank=tuple(order),
            shuffle_seed=seed,
        )
        index = 0
    return _begin_track(state, state.queue[index], index)


def _play_next(state: PlayerState, track: TrackRef) -> Result:
    """«Riproduci dopo»: subito dopo il brano che suona, o dopo quello che sta arrivando se il
    passaggio è già cominciato (a suonare dopo sarà lui)."""
    anchor = state.transition.queue_index if state.transition else state.queue_index
    at = anchor + 1 if state.queue else 0
    entries = _entries(state)
    # nell'ordine di prima va dopo lo stesso brano (in testa se nessuno suona)
    rank = entries[at - 1][2] + 0.5 if 0 < at <= len(entries) else -1
    return _insert_at(state, track, at, rank), []


def _remove_from_queue(state: PlayerState, index: int) -> Result:
    if not 0 <= index < len(state.queue) or index == state.queue_index:
        return state, []
    commands: list[p.Command] = []
    transition = state.transition
    if transition is not None and transition.queue_index == index:
        # il brano in arrivo è stato tolto: il passaggio si annulla, il deck libero si ferma
        commands = [p.Stop(transition.deck, 0)]
        state = replace(state, transition=None)
    entries = _entries(state)
    del entries[index]
    return _with_entries(state, entries), commands


def _move_in_queue(state: PlayerState, source: int, target: int) -> Result:
    """Si spostano solo i prossimi: né il brano che suona, né quello che sta arrivando, né i
    brani già suonati."""
    fence = max(state.queue_index, state.transition.queue_index if state.transition else -1)
    last = len(state.queue) - 1
    if source == target or not fence < source <= last or not fence < target <= last:
        return state, []
    order = list(range(len(state.queue)))
    order.insert(target, order.pop(source))
    return _reordered(state, order), []


def _wrap_queue(state: PlayerState) -> PlayerState:
    """Dopo l'ultimo brano con «ripeti coda» il giro riparte; a casuale acceso con un ordine nuovo,
    che non comincia con il brano appena sentito. Chi suona resta nel suo posto, finché non
    arriva il successivo."""
    if not state.shuffle or len(state.queue) < 2:
        return state
    order, seed = _shuffled_order(state, [], not_first=state.queue_index)
    return replace(_reordered(state, order), shuffle_seed=seed)


def _jump_fade(state: PlayerState, sheet_fade: int) -> int:
    """La dissolvenza di un salto di sezione: quella della scheda, salvo la scelta al volo."""
    if state.fade_mode == "netto":
        return SHARP_FADE_MS
    if state.fade_mode == "dissolvenza" and sheet_fade <= SHARP_FADE_MS:
        return JUMP_FADE_MS
    return sheet_fade


def _crossfade(state: PlayerState) -> Result:
    """Il vecchio deck sfuma, il nuovo sale: le curve delle voci sono a potenza costante."""
    transition = state.transition
    assert transition is not None
    old, new, track = state.active, transition.deck, transition.track
    # un salto di sezione ancora in attesa scatterebbe sul deck che sta sfumando
    commands: list[p.Command] = [p.CancelJump(old)] if state.pending is not None else []
    state = _clear_pending(_set_track(state, new, track))
    state = replace(
        state,
        active=new,
        transition=None,
        queue_index=transition.queue_index,
        transport=Transport.PLAYING,
        loop=NO_LOOP,
        section=None,
    )
    position = 0 if transition.at is None else transition.at
    if transition.at is not None:
        state = replace(state, mode="adaptive")
    if state.adaptive:
        index = transition.section
        if index is None:
            index = _section_at(state, track, position)
        if index is None:
            state = replace(state, section=0)
        else:
            if transition.section is not None and transition.at is None:
                position = _entry(state, track, index)
            state, loop_commands = _with_loop(
                replace(state, section=index), _loop_of(state, track, index)
            )
            commands += loop_commands
    fade = SHARP_FADE_MS if state.fade_mode == "netto" else state.settings.crossfade_ms
    commands += [p.Stop(old, fade), p.Play(new, position, fade)]
    return replace(state, position=position), commands


# --- regole ----------------------------------------------------------------------------


def _play(state: PlayerState) -> Result:
    if state.transport is Transport.PAUSED:
        if state.resume_from is not None:
            return _start(state, state.resume_from, state.settings.start_fade_ms)
        return replace(state, transport=Transport.PLAYING), [p.Resume(state.active)]
    if state.transport is Transport.LOADING and state.resume_from is not None:
        # la ripresa all'avvio aspettava in pausa: «Suona» adesso vuol dire partire al caricamento
        return replace(state, resume_from=None), []
    if state.transport is not Transport.STOPPED:
        return state, []
    if state.current_track is not None:
        return _start(state, state.position, state.settings.start_fade_ms)
    if state.queue:
        index = max(state.queue_index, 0)
        return _begin_track(state, state.queue[index], index)
    return state, []


def _drop_transition(state: PlayerState) -> Result:
    transition = state.transition
    if transition is None:
        return state, []
    if transition.section is not None:
        # il brano era entrato in coda solo per il passaggio a una sezione: esce con lui
        at = transition.queue_index
        entries = _entries(state)
        del entries[at]
        state = _with_entries(state, entries)
    return replace(state, transition=None), [p.Stop(transition.deck, 0)]


def _pause(state: PlayerState) -> Result:
    state, commands = _drop_transition(state)
    if state.transport is not Transport.PLAYING:
        return state, commands
    return replace(state, transport=Transport.PAUSED), [*commands, p.Pause(state.active)]


def _stop(state: PlayerState) -> Result:
    state, commands = _drop_transition(state)
    if state.transport in (Transport.PLAYING, Transport.PAUSED):
        commands.append(p.Stop(state.active, state.settings.stop_fade_ms))
    state = _clear_pending(state)
    return replace(
        state, transport=Transport.STOPPED, position=0, section=None, resume_from=None
    ), commands


def _seek(state: PlayerState, seconds: float) -> Result:
    track = state.current_track
    if track is None or state.transport is Transport.LOADING:
        return state, []
    position = to_samples(min(max(seconds, 0.0), track.duration_s), state.rate)
    if state.transport is Transport.PLAYING:
        return _start(state, position, state.settings.seek_fade_ms)
    state = _clear_pending(state)
    if state.transport is Transport.PAUSED:
        # la testina si sposta subito (come Reaper); il motore ripartirà da lì con Play
        return replace(state, position=position, resume_from=position), []
    return replace(state, position=position), []


def _turn_boundary(state: PlayerState, track: TrackRef, at_end: bool, exact: bool = False) -> int:
    """Il campione del cambio di sezione (m8.4); 0 = la prossima battuta per il motore.

    Il giro lo decide la sezione che si lascia e si conta dal suo inizio (I); la fine della
    sezione (o del suo loop) è sempre un confine. Con `at_end` si aspetta proprio la fine.
    Con `exact` anche la prossima battuta è un campione: il passaggio a un altro brano lo
    decide il regista, non il motore.
    """
    assert track.sheet is not None
    index = (
        state.section if state.section is not None else _section_at(state, track, state.position)
    )
    section = _sections(track)[index]
    end = state.loop[1] if state.loop != NO_LOOP else to_samples(section.end_s, state.rate)
    if at_end:
        return end
    turn = section.turn_bars or track.sheet.turn_bars
    grid = _grid_of(state, state.active)
    if grid is None:
        return 0
    bar = bar_index_at(grid, state.position / state.rate) + 1
    if turn == 1 and not exact:
        return 0
    bar += (_turn_start_bar(grid, section.start_s) - bar) % turn
    return min(to_samples(bar_start_s(grid, bar), state.rate), end)


def _turn_start_bar(grid: Grid, start_s: float) -> int:
    """La battuta da cui contano i giri di una sezione: quella in cui comincia, o la dopo se
    l'inizio cade meno di un quarto di battito prima di essa (una griglia corretta dopo può
    lasciarlo lì, e contare dalla battuta prima anticiperebbe ogni cambio di una battuta)."""
    bar = bar_index_at(grid, start_s)
    beats = piece_at(grid, start_s).beats
    following = bar_start_s(grid, bar + 1)
    beat_s = (following - bar_start_s(grid, bar)) / beats
    return bar + 1 if following - start_s < beat_s / 4 else bar


def _handover_boundary(state: PlayerState, at_end: bool) -> int | None:
    """Dove il brano che suona passa a un altro: lo stesso confine di un salto di sezione."""
    track = state.current_track
    if track is None or not _waits_for_bar(state):
        return None
    return _turn_boundary(state, track, at_end, exact=True)


def _bar_sample(state: PlayerState, bar: int) -> int | None:
    """Il campione della battuta `bar` del motore, contata dall'inizio del tratto mandato."""
    sent = state.grid_sent[state.active]
    if sent is None or sent.bar_length <= 0:
        return None
    return round(sent.first_bar + bar * sent.bar_length)


def _handover_at(state: PlayerState, reached: bool) -> Result:
    """Il brano che suona è a una battuta o a un salto: se il confine è raggiunto, si passa."""
    transition = state.transition
    if transition is None or not transition.wait_bar or not reached:
        return state, []
    if transition.loaded:
        return _crossfade(state)
    # ancora in caricamento: passerà alla prima battuta dopo
    return replace(state, transition=replace(transition, boundary=None)), []


def _entry_fade(state: PlayerState, track: TrackRef, index: int) -> int:
    """La dissolvenza d'entrata: della sezione in cui si entra, se ne ha una, se no del brano;
    sopra tutte la scelta al volo del lettore."""
    assert track.sheet is not None
    own = _sections(track)[index].fade_ms
    if own is None:
        return _jump_fade(state, track.sheet.fades.jump)
    return _jump_fade(state, max(own, SHARP_FADE_MS))


def _select_section(
    state: PlayerState, index: int, at_end: bool = False, now: bool = False
) -> Result:
    track = state.current_track
    if not state.adaptive or track is None or not 0 <= index < len(_sections(track)):
        return state, []
    if state.transport is Transport.PLAYING:
        commands: list[p.Command] = []
        if state.transition is not None and state.transition.section is not None:
            # vale l'ultima scelta (R4.4): una sezione di questo brano toglie il passaggio
            state, commands = _drop_transition(state)
        if index == state.section:
            if state.pending is None:
                return state, commands
            return _clear_pending(state), [*commands, p.CancelJump(state.active)]
        assert track.sheet is not None
        loop = _loop_of(state, track, index)
        fade = _entry_fade(state, track, index)
        if now:
            # subito, con la dissolvenza d'entrata: un salto armato non scatterà più
            if state.pending is not None:
                commands.append(p.CancelJump(state.active))
            entry = _entry(state, track, index)
            state, loop_commands = _with_loop(_clear_pending(replace(state, section=index)), loop)
            play = p.Play(state.active, entry, fade)
            state = _heading(state, entry)
            return replace(state, position=entry), [*commands, *loop_commands, play]
        boundary = _turn_boundary(state, track, at_end)
        jump = p.JumpOnBar(state.active, _entry(state, track, index), fade, *loop, boundary)
        state = replace(state, pending=index, pending_boundary=None, pending_loop=loop)
        return state, [*commands, jump]
    if state.transport in (Transport.PAUSED, Transport.STOPPED):
        return _start(state, _entry(state, track, index), state.settings.start_fade_ms)
    return state, []


def _step_section(state: PlayerState, step: int, at_end: bool, now: bool) -> Result:
    if state.section is None or state.section + step < 0:
        return state, []
    return _select_section(state, state.section + step, at_end, now)


def _set_mode(state: PlayerState, mode: Mode) -> Result:
    if mode == state.mode:
        return state, []
    state = replace(state, mode=mode)
    if mode == "plain":
        commands: list[p.Command] = (
            [p.CancelJump(state.active)] if state.pending is not None else []
        )
        state, loop_commands = _with_loop(_clear_pending(replace(state, section=None)), NO_LOOP)
        return state, commands + loop_commands
    track = state.current_track
    if not state.adaptive or track is None:
        return state, []
    if state.transport not in (Transport.PLAYING, Transport.PAUSED):
        return state, []
    index = _section_at(state, track, state.position)
    return _with_loop(replace(state, section=index), _loop_of(state, track, index))


def _queue_step(state: PlayerState, step: int) -> Result:
    index = state.queue_index + step
    if index == len(state.queue) and state.repeat == "queue":
        index = 0  # «Avanti» sull'ultimo brano: la coda riparte dal primo
        state = _wrap_queue(state)
    if not 0 <= index < len(state.queue):
        return state, []
    return _begin_track(state, state.queue[index], index)


def _previous_track(state: PlayerState) -> Result:
    if state.position_s < state.settings.previous_threshold_s and state.queue_index > 0:
        return _queue_step(state, -1)
    return _seek(state, 0.0)


def _play_track(state: PlayerState, track: TrackRef) -> Result:
    """Suona subito un brano scelto dalla libreria: entra nella coda dopo quello corrente."""
    state, at = _insert_after_current(state, track)
    return _begin_track(state, track, at)


def _play_track_section(
    state: PlayerState, track: TrackRef, index: int, at_end: bool = False, now: bool = False
) -> Result:
    """Scegliere una sezione vale l'adaptive; un altro brano entra lì allo stesso confine di
    un salto di sezione (giro o fine), oppure subito con `now` (m5.2)."""
    if track.sheet is None or not 0 <= index < len(_sections(track)):
        return state, []
    state, commands = _set_mode(state, "adaptive")
    wait_bar = _waits_for_bar(state) and not now
    boundary = _handover_boundary(state, at_end) if wait_bar else None
    transition = state.transition
    if transition is not None and transition.track.id == track.id:
        # una nuova scelta sostituisce quella in attesa (R4.4), senza ricaricare il brano
        transition = replace(transition, section=index, wait_bar=wait_bar, boundary=boundary)
        state = replace(state, transition=transition)
        if transition.loaded and not wait_bar:
            state, crossfade = _crossfade(state)
            return state, commands + crossfade
        return state, commands
    current = state.current_track
    if current is not None and current.id == track.id:
        if state.transport is Transport.LOADING:
            return replace(state, position=_entry(state, track, index)), commands
        state, jump = _select_section(state, index, at_end, now)
        return state, commands + jump
    if state.transport is Transport.PLAYING and state.pending is not None:
        # il salto armato scatterebbe alla stessa battuta del passaggio, sul deck che sfuma
        commands.append(p.CancelJump(state.active))
        state = _clear_pending(state)
    state, at = _insert_after_current(state, track)
    state, begin = _begin_track(state, track, at, index)
    if state.transition is not None:
        transition = replace(state.transition, wait_bar=wait_bar, boundary=boundary)
        state = replace(state, transition=transition)
    return state, commands + begin


def _play_track_at(state: PlayerState, track: TrackRef, seconds: float) -> Result:
    """Suona `track` da `seconds` in adaptive, qualunque sia il trasporto (doppio clic dell'editor).

    Il brano corrente riparte da lì; un altro brano entra subito, senza aspettare la battuta,
    perché l'utente ha scelto il punto. L'adaptive si accende solo quando il brano suona.
    """
    position = to_samples(min(max(seconds, 0.0), track.duration_s), state.rate)
    current = state.current_track
    if current is not None and current.id == track.id:
        state, commands = _drop_transition(state)
        # solo il modo, senza comandi: il Seek e il Play di sotto mettono il loop del punto scelto
        state = replace(state, mode="adaptive")
        if state.transport is Transport.LOADING:
            return replace(state, position=position), commands
        state, seek = _seek(state, seconds)
        if state.transport is not Transport.PLAYING:
            state, play = _play(state)
            seek += play
        return state, commands + seek
    transition = state.transition
    if transition is not None and transition.track.id == track.id:
        # una nuova scelta sostituisce quella in attesa, senza ricaricare il brano; il punto
        # è scelto dall'utente: entra subito, anche se il passaggio aspettava la battuta
        transition = replace(transition, at=position, section=None, wait_bar=False)
        state = replace(state, transition=transition)
        return _crossfade(state) if transition.loaded else (state, [])
    commands = []
    if state.transport is Transport.PLAYING and state.pending is not None:
        # il salto armato scatterebbe sul deck che sfuma
        commands.append(p.CancelJump(state.active))
        state = _clear_pending(state)
    state, at = _insert_after_current(state, track)
    state, begin = _begin_track(state, track, at)
    if state.transition is not None:
        # il modo cambia al passaggio: il brano che suona ora non si tocca
        transition = replace(state.transition, wait_bar=False, at=position)
        begin = _with_entry(begin, state.transition.deck, position)
        return replace(state, transition=transition), commands + begin
    begin = _with_entry(begin, state.active, position)
    return replace(state, mode="adaptive", position=position), commands + begin


def _sheet_updated(state: PlayerState, track_id: str, sheet: Sheet) -> Result:
    def update(track: TrackRef | None) -> TrackRef | None:
        return replace(track, sheet=sheet) if track and track.id == track_id else track

    transition = state.transition
    if transition is not None and transition.track.id == track_id:
        transition = replace(transition, track=replace(transition.track, sheet=sheet))
    state = replace(
        state,
        tracks=(update(state.tracks[0]), update(state.tracks[1])),
        queue=tuple(t for t in (update(t) for t in state.queue) if t is not None),
        transition=transition,
    )
    track = state.current_track
    if track is None or track.id != track_id or state.transport is Transport.LOADING:
        return state, []
    commands = _grid_commands(state, state.active, track)
    if state.pending is not None:
        commands.append(p.CancelJump(state.active))
        state = _clear_pending(state)
    if state.adaptive and state.transport in (Transport.PLAYING, Transport.PAUSED):
        index = _section_at(state, track, state.position)
        state, loop_commands = _with_loop(
            replace(state, section=index), _loop_of(state, track, index)
        )
        commands += loop_commands
    return state, commands


# --- eventi del motore -----------------------------------------------------------------


def _hold(state: PlayerState) -> Result:
    """Il brano appena caricato aspetta in pausa dov'è la testina (ripresa all'avvio): in adaptive
    prende il loop della sezione di lì, come `_set_mode` in pausa."""
    state = replace(state, transport=Transport.PAUSED)
    track = state.current_track
    if not state.adaptive or track is None:
        return state, []
    index = _section_at(state, track, state.position)
    return _with_loop(replace(state, section=index), _loop_of(state, track, index))


def _loaded(state: PlayerState, deck: int) -> Result:
    if deck == state.active and state.transport is Transport.LOADING:
        if state.resume_from is not None:
            return _hold(state)
        return _start(state, state.position, state.settings.start_fade_ms)
    transition = state.transition
    if transition is not None and deck == transition.deck:
        state = replace(state, transition=replace(transition, loaded=True))
        if not transition.wait_bar:
            return _crossfade(state)
    return state, []


def _load_failed(state: PlayerState, deck: int) -> Result:
    if deck == state.active and state.transport is Transport.LOADING:
        track = state.current_track
        name = track.id if track else "?"
        state = _set_track(state, deck, None)
        return replace(
            state, transport=Transport.STOPPED, error=f"il brano {name} non si carica"
        ), []
    transition = state.transition
    if transition is not None and deck == transition.deck:
        message = f"il brano {transition.track.id} non si carica"
        return replace(state, transition=None, error=message), []
    return state, []


def _position(state: PlayerState, sample: int) -> Result:
    if state.transport is Transport.LOADING:
        return state, []  # un pos in ritardo del brano di prima: si parte da dove si è scelto
    heading = state.heading_to
    if heading is not None:
        if heading - 1 <= sample <= heading + HEADING_WINDOW_S * state.rate:
            state = replace(state, heading_to=None)
        elif state.held_back < HEADING_MAX_HELD:
            # partita prima del Play: riporterebbe la sezione da dove si è saltati via
            return replace(state, held_back=state.held_back + 1), []
        else:
            state = replace(state, heading_to=None)
    state = replace(state, position=sample)
    track = state.current_track
    # un loop attivo tiene il brano nella sezione: una pos sul punto del loop non la cambia
    if not state.adaptive or state.transport is not Transport.PLAYING or state.loop != NO_LOOP:
        return state, []
    assert track is not None
    index = _section_at(state, track, sample)
    if index == state.section:
        return state, []
    return _with_loop(replace(state, section=index), _loop_of(state, track, index))


def _jumped(state: PlayerState, target: int) -> Result:
    if state.transport is Transport.LOADING:
        return state, []  # un salto in ritardo del brano di prima, come per `pos`
    state = replace(state, position=target)
    track = state.current_track
    if state.pending is None or track is None or not state.adaptive:
        return state, []
    # Pd conta in float a 32 bit: oltre 2^23 campioni un evento può arrivare con un campione in più
    if abs(target - _entry(state, track, state.pending)) > 1:
        return state, []  # un giro del loop, non il salto chiesto
    # è il salto chiesto: la sezione è quella chiesta, anche se il campione arriva uno prima
    loop = state.pending_loop if state.pending_loop is not None else NO_LOOP
    return _clear_pending(replace(state, section=state.pending, loop=loop)), []


def _restart_track(state: PlayerState) -> Result:
    """Il brano è finito e si ripete: il deck ha ancora il suo file, riparte dall'inizio."""
    return _start(state, 0, state.settings.start_fade_ms)


def _ended(state: PlayerState) -> Result:
    if state.transport is not Transport.PLAYING:
        return state, []
    if state.transition is not None:
        if state.transition.loaded:
            return _crossfade(state)
        return replace(state, transition=replace(state.transition, wait_bar=False)), []
    if state.repeat == "track" and state.current_track is not None:
        return _restart_track(state)
    next_index = state.queue_index + 1
    if next_index == len(state.queue) and state.repeat == "queue":
        next_index = 0
        if len(state.queue) == 1 and state.current_track == state.queue[0]:
            return _restart_track(state)  # la coda è questo brano: non serve ricaricarlo
        state = _wrap_queue(state)
    if next_index < len(state.queue):
        state = replace(state, transport=Transport.STOPPED)
        return _begin_track(state, state.queue[next_index], next_index)
    state = _clear_pending(state)
    return replace(state, transport=Transport.STOPPED, position=0, section=None), []


def _engine_event(state: PlayerState, event: p.Event) -> Result:
    match event:
        case p.Loaded(deck=deck):
            return _loaded(state, deck)
        case p.LoadFailed(deck=deck):
            return _load_failed(state, deck)
        case p.Pong() | p.ActualRate() | p.AudioLost() | p.AudioRecovered():
            return state, []
    if event.deck != state.active:
        return state, []
    match event:
        case p.Position(sample=sample):
            return _position(state, sample)
        case p.Bar(index=bar):
            transition = state.transition
            if transition is None:
                return state, []
            sample = _bar_sample(state, bar)
            boundary = transition.boundary
            reached = boundary is None or sample is None or sample >= boundary - 1
            return _handover_at(state, reached)
        case p.Pending(boundary=boundary):
            if state.pending is None:
                return state, []
            return replace(state, pending_boundary=boundary), []
        case p.Jumped(source=source, target=target):
            # un loop che torna indietro dalla fine della sezione: è il confine di `at_end`
            boundary = state.transition.boundary if state.transition else None
            state, commands = _handover_at(state, boundary is not None and source >= boundary - 1)
            if state.transition is None and commands:
                return state, commands
            return _jumped(state, target)
        case p.Ended():
            return _ended(state)
    return state, []


def _follow_loop_fade(state: PlayerState, commands: list[p.Command]) -> Result:
    """Dopo ogni decisione: la dissolvenza del loop del deck attivo è quella della sua sezione,
    se ne ha una propria, altrimenti quella del brano. Si manda solo quando cambia."""
    sent = list(state.loop_fade_sent)
    for command in commands:
        if isinstance(command, p.LoopFade):
            sent[command.deck] = command.fade_ms
    deck = state.active
    track = state.tracks[deck]
    if track is not None and track.sheet is not None and sent[deck] is not None:
        wanted: float = track.sheet.fades.loop
        if state.adaptive and state.section is not None:
            own = _sections(track)[state.section].fade_ms
            if own is not None:
                wanted = max(own, SHARP_FADE_MS)
        if wanted != sent[deck]:
            commands = [*commands, p.LoopFade(deck, wanted)]
            sent[deck] = wanted
    return replace(state, loop_fade_sent=(sent[0], sent[1])), commands


def decide(state: PlayerState, action: Action) -> Result:
    return _follow_loop_fade(*_follow_grid(*_decide(state, action)))


def _decide(state: PlayerState, action: Action) -> Result:
    match action:
        case PlayTrack(track=track):
            return _play_track(state, track)
        case PlayTrackSection(track=track, index=index, at_end=at_end, now=now):
            return _play_track_section(state, track, index, at_end, now)
        case PlayTrackAt(track=track, seconds=seconds):
            return _play_track_at(state, track, seconds)
        case PlayQueue(tracks=tracks, index=index):
            return _play_queue(state, tracks, index)
        case Enqueue(track=track):
            ranks = [rank for _, _, rank in _entries(state)]
            return _insert_at(state, track, len(state.queue), max(ranks, default=-1) + 1), []
        case PlayNext(track=track):
            return _play_next(state, track)
        case PlayFromQueue(index=index):
            if not 0 <= index < len(state.queue):
                return state, []
            return _begin_track(state, state.queue[index], index)
        case RemoveFromQueue(index=index):
            return _remove_from_queue(state, index)
        case MoveInQueue(source=source, target=target):
            return _move_in_queue(state, source, target)
        case SetShuffle(enabled=enabled, seed=seed):
            return _set_shuffle(state, enabled, seed)
        case Play():
            return _play(state)
        case Pause():
            return _pause(state)
        case Stop():
            return _stop(state)
        case Seek(seconds=seconds):
            return _seek(state, seconds)
        case SelectSection(index=index, at_end=at_end, now=now):
            return _select_section(state, index, at_end, now)
        case NextSection(at_end=at_end, now=now):
            return _step_section(state, 1, at_end, now)
        case PreviousSection(at_end=at_end, now=now):
            return _step_section(state, -1, at_end, now)
        case SetMode(mode=mode):
            return _set_mode(state, mode)
        case NextTrack():
            return _queue_step(state, 1)
        case PreviousTrack():
            return _previous_track(state)
        case SetRepeat(mode=mode):
            return replace(state, repeat=mode), []
        case SetVolume(volume=volume):
            volume = min(max(volume, 0.0), 1.0)
            return replace(state, volume=volume), [p.MasterVolume(volume * volume)]
        case SetMuted(muted=muted):
            return replace(state, muted=muted), [p.Mute(muted)]
        case SetFadeMode(mode=mode):
            return replace(state, fade_mode=mode), []
        case PreviewGrid(track_id=track_id, grid=grid):
            track = state.current_track
            if track is None or track.id != track_id:
                return state, []
            state = replace(state, grid_preview=(track_id, grid))
            return state, [_set_grid(state, state.active, grid, state.position)]
        case SetClick(click=click):
            click = replace(click, volume=min(max(click.volume, 0.0), 1.0))
            return replace(state, click=click), click_commands(click)
        case SheetUpdated(track_id=track_id, sheet=sheet):
            return _sheet_updated(state, track_id, sheet)
        case ResumeAt(
            track=track, queue_index=queue_index, position=position, queue=queue, paused=paused
        ):
            if queue is not None:
                # l'ordine di prima del casuale non si è salvato: quello che c'è è l'ordine
                state = replace(state, queue=queue, queue_rank=())
            state, commands = _begin_track(state, track, queue_index)
            if paused:
                # a caricamento finito _loaded lo tiene in pausa qui: `resume_from` lo dice
                commands = _with_entry(commands, state.active, position)
                return replace(state, position=position, resume_from=position), commands
            # a caricamento finito _loaded fa partire il deck da qui
            return replace(state, position=position), commands
    return _engine_event(state, action)

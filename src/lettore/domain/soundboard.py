"""Il regista della soundboard (docs/ux/soundboard/specifica.md §6): decide, il motore esegue.

Come il regista della musica: `decide(stato, azione)` produce il nuovo stato e i comandi `sb`
per il motore, senza I/O. Il tempo arriva dentro le azioni (`ora_ms`), il caso da fuori.
I comandi `SbLoad` portano il nome del file nella cartella dei suoni: il servizio lo converte
nella copia per il motore prima di spedirlo.

I campi del JSON sono in italiano (alias); gli attributi Python in inglese.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping
from dataclasses import dataclass, field, replace
from pathlib import PurePath
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from lettore.engine import protocol as p

FORMAT_VERSION = 2
# i tasti dei riquadri, riga per riga come sulla tastiera; S, N e M sono del lettore
# (frontend/src/lib/soundboard.ts, TASTI_RIQUADRI: stesso ordine)
KEY_ROWS = ("1234567890", "qwertyuiop", "asdfghjkl", "zxcvbnm")
PLAYER_KEYS = frozenset("snm")
TILE_KEYS = "".join(k for k in "".join(KEY_ROWS) if k not in PLAYER_KEYS)
NO_GROUP = "Senza gruppo"  # il gruppo di chi resta senza, se la soundboard non ne ha
FADE_ALL_MS = 2000
STOP_NOW_MS = 20
VOLUME_RAMP_MS = 50
SCENE_RAMP_MS = 1000
# guadagno della musica e rampa in ms; il guadagno si cambia nelle Impostazioni
DUCK_DOWN = (0.5, 150)
DUCK_UP = (1.0, 600)
FIRST_SPARSE_MS = (800, 1500)  # il primo colpo di uno sparso: entro 0,8–2,3 s

Kind = Literal["loop", "colpo", "sparso"]
FileStatus = Literal["attesa", "caricamento", "pronto", "errore"]


class _Model(BaseModel):
    model_config = ConfigDict(
        validate_by_name=True,
        validate_by_alias=True,
        serialize_by_alias=True,
        extra="forbid",
        frozen=True,
    )


class Source(_Model):
    """Da dove viene un suono scaricato: chi l'ha registrato e la sua pagina."""

    author: str = Field(alias="autore")
    page: str = Field(alias="pagina")
    license: str = Field(default="CC0", alias="licenza")


def plain_name(value: str) -> str:
    """Solo un file della cartella dei suoni: niente percorsi né file nascosti."""
    if not value or PurePath(value).name != value or "\\" in value or value.startswith("."):
        raise ValueError(f"nome di file non valido: {value!r}")
    return value


class Variant(_Model):
    file: str
    duration_s: float = Field(alias="durata_s", ge=0)
    source: Source | None = Field(default=None, alias="fonte")

    @field_validator("file")
    @classmethod
    def _plain_name(cls, value: str) -> str:
        return plain_name(value)


# la tavolozza dei riquadri: i colori veri sono i token CSS `--suono-<chiave>`
SoundColor = Literal["rosso", "arancio", "giallo", "verde", "azzurro", "blu", "viola", "rosa"]
# immagini proprie: solo raster, mai SVG (potrebbe contenere script)
IMAGE_SUFFIXES = (".png", ".jpg", ".jpeg", ".webp")


class Sound(_Model):
    id: str
    name: str = Field(alias="nome")
    kind: Kind = Field(alias="tipo")
    group: str = Field(alias="gruppo")
    variants: list[Variant] = Field(alias="varianti")
    volume: float = Field(default=0.8, ge=0, le=1)
    fade_ms: float = Field(default=0, alias="dissolvenza_ms", ge=0)
    interval_s: tuple[float, float] | None = Field(default=None, alias="intervallo_s")
    # aspetto del riquadro, tutto facoltativo: un'icona del set incluso (id di game-icons),
    # un colore della tavolozza, un'immagine nella cartella dei suoni (vince sull'icona)
    icon: str | None = Field(
        default=None, alias="icona", pattern=r"^[a-z0-9]+(-[a-z0-9]+)*$", max_length=64
    )
    color: SoundColor | None = Field(default=None, alias="colore")
    image: str | None = Field(default=None, alias="immagine")
    # il tasto che lo suona: appartiene al suono e lo segue quando si sposta; unico nella
    # soundboard, mai uno dei tre del lettore; None = nessuno
    key: str | None = Field(default=None, alias="tasto")

    @field_validator("image")
    @classmethod
    def _image_name(cls, value: str | None) -> str | None:
        if value is not None and not plain_name(value).lower().endswith(IMAGE_SUFFIXES):
            raise ValueError(f"immagine non accettata (png, jpg o webp): {value!r}")
        return value

    @field_validator("key")
    @classmethod
    def _tile_key(cls, value: str | None) -> str | None:
        if value is None:
            return None
        key = value.lower()
        if len(key) != 1 or key not in TILE_KEYS:
            raise ValueError(
                f"tasto non valido: {value!r} (si usano le cifre e le lettere della tastiera; "
                "S, N e M sono del lettore)"
            )
        return key

    @field_validator("interval_s")
    @classmethod
    def _ordered(cls, value: tuple[float, float] | None) -> tuple[float, float] | None:
        if value is not None and not 0 <= value[0] <= value[1]:
            raise ValueError("intervallo: serve 0 ≤ minimo ≤ massimo")
        return value


class Scene(_Model):
    id: str
    name: str = Field(alias="nome")
    sounds: dict[str, float] = Field(alias="suoni")


def _upgrade_v1(data: dict[str, Any]) -> dict[str, Any]:
    """Da v1 a v2: il tasto che il suono aveva per posizione (gruppo dopo gruppo, i primi 33)
    diventa esplicito. I suoni di un gruppo che non c'è non stavano nella griglia: nessun tasto."""
    upgraded = {k: v for k, v in data.items() if k != "version"} | {"versione": FORMAT_VERSION}
    groups, sounds = data.get("gruppi"), data.get("suoni")
    if not isinstance(groups, list) or not isinstance(sounds, list):
        return upgraded  # forma sbagliata: ci pensa la validazione
    grid = [s for g in groups for s in sounds if isinstance(s, dict) and s.get("gruppo") == g]
    keys: dict[Any, str] = {}
    for sound in grid:
        if len(keys) < len(TILE_KEYS) and sound.get("id") not in keys:
            keys[sound.get("id")] = TILE_KEYS[len(keys)]
    upgraded["suoni"] = [
        {**s, "tasto": keys.get(s.get("id"))} if isinstance(s, dict) else s for s in sounds
    ]
    return upgraded


class Board(_Model):
    version: Literal[2] = Field(default=FORMAT_VERSION, alias="versione")
    id: str
    name: str = Field(alias="nome")
    # raggruppa le soundboard nella loro pagina (Fantasy, Steampunk…); None = «Altre»
    setting: str | None = Field(default=None, alias="ambientazione")
    groups: list[str] = Field(alias="gruppi")
    sounds: list[Sound] = Field(alias="suoni")
    scenes: list[Scene] = Field(default_factory=list, alias="scene")
    ducking: bool = True

    @model_validator(mode="before")
    @classmethod
    def _migrate(cls, data: Any) -> Any:
        """Un file o un corpo di versione 1 si legge come versione 2; si scrive sempre in 2."""
        if isinstance(data, dict) and data.get("versione", data.get("version")) == 1:
            return _upgrade_v1(data)
        return data

    @model_validator(mode="after")
    def _unique_ids(self) -> Board:
        ids = [s.id for s in self.sounds]
        if len(ids) != len(set(ids)):
            raise ValueError("due suoni con lo stesso id")
        keys = [s.key for s in self.sounds if s.key is not None]
        if len(keys) != len(set(keys)):
            raise ValueError("due suoni con lo stesso tasto")
        return self

    def tidied(self) -> Board:
        """La soundboard senza riferimenti rotti, per il salvataggio: gli id di suoni che non
        ci sono più escono dalle scene; un suono di un gruppo che non c'è passa nel primo gruppo
        (o in «Senza gruppo» se la soundboard non ne ha), così non sparisce dalla griglia."""
        ids = {s.id for s in self.sounds}
        groups = list(self.groups)
        known = set(groups)
        if not groups and self.sounds:
            groups = [NO_GROUP]
        sounds = [
            s if s.group in known else s.model_copy(update={"group": groups[0]})
            for s in self.sounds
        ]
        scenes = [
            sc.model_copy(update={"sounds": {i: v for i, v in sc.sounds.items() if i in ids}})
            for sc in self.scenes
        ]
        return self.model_copy(update={"groups": groups, "sounds": sounds, "scenes": scenes})

    def sound(self, sound_id: str) -> Sound | None:
        return next((s for s in self.sounds if s.id == sound_id), None)

    def files(self) -> list[str]:
        """I file della soundboard nell'ordine in cui il motore li carica: prima i suoni con un
        tasto, nell'ordine della tastiera (sono quelli che si suonano a memoria), poi gli altri
        nell'ordine della griglia. Senza doppioni."""
        grid = [s for g in self.groups for s in self.sounds if s.group == g]
        grid += [s for s in self.sounds if s.group not in self.groups]
        keyed = sorted(
            (s for s in grid if s.key is not None), key=lambda s: TILE_KEYS.index(s.key or "")
        )
        ordered = keyed + [s for s in grid if s.key is None]
        return list(dict.fromkeys(v.file for s in ordered for v in s.variants))


# --- stato -------------------------------------------------------------------------------


@dataclass(frozen=True)
class Slot:
    file: str
    status: FileStatus
    used_ms: float


@dataclass(frozen=True)
class Voice:
    sound: str
    slot: int
    loop: bool
    gain: float
    started_ms: float
    duration_ms: float
    variant: int
    gen: int = 0
    fading: bool = False


@dataclass(frozen=True)
class SoundboardState:
    board: Board | None = None
    slots: tuple[Slot | None, ...] = (None,) * p.SB_SLOTS
    voices: tuple[Voice | None, ...] = (None,) * p.SB_VOICES
    lit: tuple[str, ...] = ()
    volumes: Mapping[str, float] = field(default_factory=dict)
    scene: str | None = None
    last_variant: Mapping[str, int] = field(default_factory=dict)
    next_hit: Mapping[str, float] = field(default_factory=dict)
    ducked: bool = False
    duck_gain: float = DUCK_DOWN[0]  # la musica sotto i colpi, dai predefiniti
    volume: float = 1.0
    fading_until_ms: float = 0
    next_gen: int = 1


# --- azioni ------------------------------------------------------------------------------


@dataclass(frozen=True)
class Preload:
    """Carica i file di una soundboard senza attivarla (si apre la sua pagina)."""

    board: Board
    now_ms: float


@dataclass(frozen=True)
class Press:
    board: Board
    sound_id: str
    now_ms: float


@dataclass(frozen=True)
class ApplyScene:
    board: Board
    scene_id: str
    now_ms: float


@dataclass(frozen=True)
class StopAll:
    now_ms: float
    immediate: bool = False


@dataclass(frozen=True)
class Close:
    now_ms: float


@dataclass(frozen=True)
class SetBusVolume:
    volume: float


@dataclass(frozen=True)
class SetSoundVolume:
    board_id: str
    sound_id: str
    volume: float


@dataclass(frozen=True)
class BoardSaved:
    board: Board
    now_ms: float


@dataclass(frozen=True)
class BoardDeleted:
    board_id: str
    now_ms: float


@dataclass(frozen=True)
class Tick:
    """Sveglia del servizio: fa partire i suoni sparsi arrivati al loro momento."""

    now_ms: float


Action = (
    Preload
    | Press
    | ApplyScene
    | StopAll
    | Close
    | SetBusVolume
    | SetSoundVolume
    | BoardSaved
    | BoardDeleted
    | Tick
    | p.SbLoaded
    | p.SbLoadFailed
    | p.SbVoiceEnded
)
Result = tuple[SoundboardState, list[p.Command]]
Random = Callable[[], float]


def next_variant(count: int, last: int | None, rand: Random) -> int:
    """Una variante a caso, mai quella appena suonata se ce n'è un'altra."""
    if count <= 1:
        return 0
    if last is None or not 0 <= last < count:
        return min(int(rand() * count), count - 1)
    other = min(int(rand() * (count - 1)), count - 2)
    return other + 1 if other >= last else other


def _gain(volume: float) -> float:
    """Come il volume della musica: il cursore al quadrato, più naturale all'orecchio."""
    volume = min(max(volume, 0.0), 1.0)
    return volume * volume


def _is_switch(state: SoundboardState, board: Board) -> bool:
    return state.board is None or state.board.id != board.id


def _activate(state: SoundboardState, board: Board) -> SoundboardState:
    """La soundboard diventa quella attiva; aprirne un'altra spegne i suoni della prima."""
    if _is_switch(state, board):
        return replace(
            state, board=board, lit=(), volumes={}, scene=None, next_hit={}, last_variant={}
        )
    return replace(state, board=board)


# --- slot --------------------------------------------------------------------------------


def _slot_of(state: SoundboardState, file: str) -> int | None:
    return next((i for i, s in enumerate(state.slots) if s is not None and s.file == file), None)


def _ensure_slots(
    state: SoundboardState, board: Board, now_ms: float, retry: bool = False
) -> SoundboardState:
    """Uno slot per ogni file della soundboard; se mancano, si libera il meno usato di recente
    tra quelli che non servono né a questa soundboard né a quella attiva e non stanno
    suonando. `retry` riprova i file in errore (si riapre la pagina), non a ogni tasto."""
    slots = list(state.slots)
    wanted = board.files()
    keep = set(wanted) | set(state.board.files() if state.board else [])
    playing = {v.slot for v in state.voices if v is not None}
    for file in wanted:
        index = _slot_of(replace(state, slots=tuple(slots)), file)
        if index is not None:
            current = slots[index]
            assert current is not None
            status = "attesa" if retry and current.status == "errore" else current.status
            slots[index] = replace(current, status=status, used_ms=now_ms)
            continue
        free = [i for i, s in enumerate(slots) if s is None]
        if not free:
            free = sorted(
                (
                    i
                    for i, s in enumerate(slots)
                    if s is not None
                    and s.file not in keep
                    and s.status != "caricamento"
                    and i not in playing
                ),
                key=lambda i: (slots[i].used_ms, i),  # type: ignore[union-attr]
            )
        if not free:
            break
        slots[free[0]] = Slot(file, "attesa", now_ms)
    return replace(state, slots=tuple(slots))


def _pump(state: SoundboardState) -> Result:
    """Un `sb carica` alla volta: il motore carica a pezzi e un nuovo carica fermerebbe il
    precedente."""
    if any(s is not None and s.status == "caricamento" for s in state.slots):
        return state, []
    waiting = [i for i, s in enumerate(state.slots) if s is not None and s.status == "attesa"]
    if not waiting:
        return state, []
    first = min(waiting, key=lambda i: _queue_rank(state, i))
    slot = state.slots[first]
    assert slot is not None
    slots = list(state.slots)
    slots[first] = replace(slot, status="caricamento")
    return replace(state, slots=tuple(slots)), [p.SbLoad(first, PurePath(slot.file))]


def _queue_rank(state: SoundboardState, index: int) -> tuple[int, int]:
    """Prima i file della soundboard attiva, nell'ordine della griglia."""
    slot = state.slots[index]
    assert slot is not None
    files = state.board.files() if state.board else []
    return (files.index(slot.file), index) if slot.file in files else (len(files), index)


def _slot_loaded(state: SoundboardState, index: int, ok: bool) -> SoundboardState:
    slot = state.slots[index] if 0 <= index < len(state.slots) else None
    if slot is None or slot.status != "caricamento":
        return state
    slots = list(state.slots)
    slots[index] = replace(slot, status="pronto" if ok else "errore")
    return replace(state, slots=tuple(slots))


def _ready_slot(state: SoundboardState, file: str) -> int | None:
    index = _slot_of(state, file)
    if index is None:
        return None
    slot = state.slots[index]
    return index if slot is not None and slot.status == "pronto" else None


# --- voci --------------------------------------------------------------------------------


def _free_voice(state: SoundboardState) -> int | None:
    """Una voce libera; se non ce ne sono, il colpo più vecchio, poi la voce che sfuma da più
    tempo. Un loop acceso non si ruba mai."""
    for i, v in enumerate(state.voices):
        if v is None:
            return i
    candidates = [
        (0 if not v.loop else 1, v.started_ms, i)
        for i, v in enumerate(state.voices)
        if v is not None and (not v.loop or v.fading)
    ]
    return min(candidates)[2] if candidates else None


def _set_voice(state: SoundboardState, index: int, voice: Voice | None) -> SoundboardState:
    voices = list(state.voices)
    voices[index] = voice
    return replace(state, voices=tuple(voices))


def _volume_of(state: SoundboardState, sound: Sound) -> float:
    return state.volumes.get(sound.id, sound.volume)


def _hit(state: SoundboardState, sound: Sound, now_ms: float, rand: Random) -> Result:
    """Un colpo: una variante a caso, su una voce libera; la musica si abbassa."""
    if not sound.variants:
        return state, []
    variant = next_variant(len(sound.variants), state.last_variant.get(sound.id), rand)
    chosen = sound.variants[variant]
    slot = _ready_slot(state, chosen.file)
    voice = _free_voice(state)
    if slot is None or voice is None:
        return state, []
    gain, gen = _gain(_volume_of(state, sound)), state.next_gen
    state = _set_voice(
        state,
        voice,
        Voice(sound.id, slot, False, gain, now_ms, chosen.duration_s * 1000, variant, gen),
    )
    state = replace(state, last_variant={**state.last_variant, sound.id: variant}, next_gen=gen + 1)
    commands: list[p.Command] = [p.SbPlay(voice, slot, gain, sound.fade_ms, False, gen)]
    if state.board is not None and state.board.ducking and not state.ducked:
        state = replace(state, ducked=True)
        commands.append(p.SbDucking(state.duck_gain, DUCK_DOWN[1]))
    return state, commands


def _reconcile(state: SoundboardState, before: Board | None, now_ms: float, rand: Random) -> Result:
    """Porta le voci dei loop allo stato voluto: accesi e pronti suonano, gli altri sfumano
    con la loro dissolvenza (letta anche dalla soundboard di prima, se è appena cambiata).
    Gli sparsi accesi ricevono il loro primo appuntamento."""
    commands: list[p.Command] = []
    board = state.board
    lit = set(state.lit)
    for i, v in enumerate(state.voices):
        if v is None or not v.loop or v.fading:
            continue
        sound = board.sound(v.sound) if board else None
        if sound is None or v.sound not in lit or sound.kind != "loop":
            old = sound or (before.sound(v.sound) if before else None)
            state = _set_voice(state, i, replace(v, fading=True))
            commands.append(p.SbFade(i, old.fade_ms if old else 0))
    if board is None:
        return state, commands
    playing = {v.sound for v in state.voices if v is not None and v.loop and not v.fading}
    next_hit = dict(state.next_hit)
    for sound_id in state.lit:
        sound = board.sound(sound_id)
        if sound is None:
            continue
        if sound.kind == "sparso":
            if sound_id not in next_hit:
                low, spread = FIRST_SPARSE_MS
                next_hit[sound_id] = now_ms + low + rand() * spread
            continue
        if sound.kind != "loop" or sound_id in playing:
            continue
        ready = [
            (k, slot)
            for k, var in enumerate(sound.variants)
            if (slot := _ready_slot(state, var.file)) is not None
        ]
        voice = _free_voice(state)
        if not ready or voice is None:
            continue
        k, slot = ready[min(int(rand() * len(ready)), len(ready) - 1)]
        gain = _gain(_volume_of(state, sound))
        gen = state.next_gen
        state = _set_voice(state, voice, Voice(sound_id, slot, True, gain, now_ms, 0, k, gen))
        state = replace(state, next_gen=gen + 1)
        commands.append(p.SbPlay(voice, slot, gain, sound.fade_ms, True, gen))
    sparse = {s.id for s in board.sounds if s.kind == "sparso"}
    next_hit = {s: t for s, t in next_hit.items() if s in lit and s in sparse}
    return replace(state, next_hit=next_hit), commands


def _sparse_due(state: SoundboardState, now_ms: float, rand: Random) -> Result:
    commands: list[p.Command] = []
    if state.board is None:
        return state, commands
    for sound_id, when in sorted(state.next_hit.items(), key=lambda kv: kv[1]):
        sound = state.board.sound(sound_id)
        if when > now_ms or sound is None:
            continue
        state, out = _hit(state, sound, now_ms, rand)
        commands += out
        low, high = sound.interval_s or (10, 30)
        later = now_ms + (low + rand() * (high - low)) * 1000
        state = replace(state, next_hit={**state.next_hit, sound_id: later})
    return state, commands


def _update_gains(state: SoundboardState, ramp_ms: float) -> Result:
    commands: list[p.Command] = []
    board = state.board
    if board is None:
        return state, commands
    for i, v in enumerate(state.voices):
        sound = board.sound(v.sound) if v is not None else None
        if v is None or v.fading or sound is None:
            continue
        gain = _gain(_volume_of(state, sound))
        if gain != v.gain:
            state = _set_voice(state, i, replace(v, gain=gain))
            commands.append(p.SbVoiceVolume(i, gain, ramp_ms))
    return state, commands


def _stop_all(state: SoundboardState, now_ms: float, immediate: bool) -> Result:
    ms = STOP_NOW_MS if immediate else FADE_ALL_MS
    voices = tuple(replace(v, fading=True) if v is not None else None for v in state.voices)
    state = replace(
        state, voices=voices, lit=(), scene=None, next_hit={}, fading_until_ms=now_ms + ms
    )
    return state, [p.SbFadeAll(ms)]


def _voice_ended(state: SoundboardState, index: int, gen: int) -> SoundboardState:
    """Libera la voce, ma solo se la fine è della suonata in corso: quella di una voce rubata
    può arrivare dopo il furto."""
    if not 0 <= index < len(state.voices):
        return state
    voice = state.voices[index]
    if voice is None or voice.gen != gen:
        return state
    return _set_voice(state, index, None)


def _release_ducking(state: SoundboardState) -> Result:
    """La musica risale quando non suona più nessun colpo, comunque sia finito (fine, furto)."""
    if state.ducked and not any(v is not None and not v.loop for v in state.voices):
        return replace(state, ducked=False), [p.SbDucking(*DUCK_UP)]
    return state, []


# --- decide ------------------------------------------------------------------------------


def decide(state: SoundboardState, action: Action, rand: Random) -> Result:
    commands: list[p.Command] = []
    now_ms = getattr(action, "now_ms", 0.0)
    before = state.board
    match action:
        case Preload(board=board):
            state = _ensure_slots(state, board, now_ms, retry=True)
        case Press(board=board, sound_id=sound_id):
            state = _ensure_slots(_activate(state, board), board, now_ms)
            sound = board.sound(sound_id)
            if sound is not None and sound.kind == "colpo":
                state, out = _hit(state, sound, now_ms, rand)
                commands += out
            elif sound is not None:
                on = sound_id in state.lit
                lit = tuple(s for s in state.lit if s != sound_id) if on else (*state.lit, sound_id)
                state = replace(state, lit=lit, scene=None)
        case ApplyScene(board=board, scene_id=scene_id):
            scene = next((s for s in board.scenes if s.id == scene_id), None)
            if scene is not None:
                state = _ensure_slots(_activate(state, board), board, now_ms)
                kinds = {s.id: s.kind for s in board.sounds}
                lit = tuple(s for s in scene.sounds if kinds.get(s) in ("loop", "sparso"))
                volumes = {**state.volumes, **scene.sounds}
                state = replace(state, lit=lit, volumes=volumes, scene=scene_id)
                state, out = _update_gains(state, SCENE_RAMP_MS)
                commands += out
        case StopAll(immediate=immediate):
            return _stop_all(state, now_ms, immediate)
        case Close():
            state, commands = _stop_all(state, now_ms, immediate=False)
            return replace(state, board=None), commands
        case BoardDeleted(board_id=board_id):
            if state.board is None or state.board.id != board_id:
                return state, []
            state, commands = _stop_all(state, now_ms, immediate=False)
            return replace(state, board=None), commands
        case SetBusVolume(volume=volume):
            volume = min(max(volume, 0.0), 1.0)
            return replace(state, volume=volume), [p.SbVolume(_gain(volume), VOLUME_RAMP_MS)]
        case SetSoundVolume(board_id=board_id, sound_id=sound_id, volume=volume):
            if state.board is None or state.board.id != board_id:
                return state, []
            state = replace(state, volumes={**state.volumes, sound_id: volume})
            return _update_gains(state, VOLUME_RAMP_MS)
        case BoardSaved(board=board) if state.board is None or state.board.id != board.id:
            # non attiva: solo i file nuovi nel motore, così i suoi riquadri sono pronti
            state = _ensure_slots(state, board, now_ms)
        case BoardSaved(board=board):
            kinds = {s.id: s.kind for s in board.sounds}
            lit = tuple(s for s in state.lit if kinds.get(s) in ("loop", "sparso"))
            state = _ensure_slots(replace(state, board=board, lit=lit), board, now_ms)
            state, out = _update_gains(state, VOLUME_RAMP_MS)
            commands += out
            if state.ducked and not board.ducking:
                state = replace(state, ducked=False)
                commands.append(p.SbDucking(*DUCK_UP))
        case Tick():
            state, out = _sparse_due(state, now_ms, rand)
            commands += out
        case p.SbLoaded(slot=slot):
            state = _slot_loaded(state, slot, ok=True)
        case p.SbLoadFailed(slot=slot):
            state = _slot_loaded(state, slot, ok=False)
        case p.SbVoiceEnded(voice=voice, gen=gen):
            state = _voice_ended(state, voice, gen)
    state, out = _reconcile(state, before, now_ms, rand)
    commands += out
    state, out = _release_ducking(state)
    commands += out
    state, out = _pump(state)
    return state, commands + out


def next_wakeup(state: SoundboardState) -> float | None:
    """Quando il servizio deve mandare il prossimo `Tick`: il primo suono sparso in arrivo."""
    return min(state.next_hit.values(), default=None)


# --- vista -------------------------------------------------------------------------------


@dataclass(frozen=True)
class HitView:
    suono: str
    variante: int
    inizio_ms: float
    durata_ms: float


@dataclass(frozen=True)
class SoundboardView:
    attiva: str | None
    accesi: list[str]
    colpi: list[HitView]
    scena: str | None
    volume: float
    volumi: dict[str, float]
    musica_abbassata: bool
    sfuma_fino_ms: float
    file: dict[str, FileStatus]


def view(state: SoundboardState, now_ms: float) -> SoundboardView:
    hits = [
        HitView(v.sound, v.variant, v.started_ms, v.duration_ms)
        for v in state.voices
        if v is not None and not v.loop and not v.fading
    ]
    return SoundboardView(
        attiva=state.board.id if state.board else None,
        accesi=list(state.lit),
        colpi=hits,
        scena=state.scene,
        volume=state.volume,
        volumi=dict(state.volumes),
        musica_abbassata=state.ducked,
        sfuma_fino_ms=state.fading_until_ms if state.fading_until_ms > now_ms else 0,
        file={s.file: s.status for s in state.slots if s is not None},
    )

"""Protocollo del motore Pd (docs/architettura.md §3.3): comandi in uscita, eventi in entrata.

Solo dati e testo, nessun I/O: il regista produce comandi, il client li spedisce.
Posizioni e lunghezze sono in campioni alla frequenza del motore.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from pathlib import PurePath

DECKS = (0, 1)
# FUDI separa i messaggi con ";" e gli atomi con spazi; "," divide i messaggi in Pd e "$"
# apre un argomento. Pd ricompone il simbolo se questi caratteri hanno "\" davanti.
_FUDI_SPECIAL = re.compile(r"([ ;,$\\])")
# Tab e a capo non hanno un escape che Pd rilegga.
_UNSAFE_PATH = re.compile(r"[^\S ]")


def _num(value: float) -> str:
    """Numero in testo senza esponente: Pd lo rilegge con tutte le cifre."""
    if float(value).is_integer():
        return str(int(value))
    return f"{value:.6f}".rstrip("0").rstrip(".")


def _deck(deck: int) -> str:
    if deck not in DECKS:
        raise ValueError(f"deck inesistente: {deck}")
    return str(deck)


def _path_atom(path: PurePath) -> str:
    # Pd vuole "/" anche su Windows; "\" resterebbe un escape.
    text = path.as_posix()
    if not path.is_absolute() or _UNSAFE_PATH.search(text):
        raise ValueError(f"percorso non adatto al motore: {text!r}")
    return _FUDI_SPECIAL.sub(r"\\\1", text)


def _message(*atoms: str) -> str:
    return " ".join(atoms) + ";"


@dataclass(frozen=True)
class Load:
    deck: int
    path: PurePath

    def to_fudi(self) -> str:
        return _message("carica", _deck(self.deck), _path_atom(self.path))


@dataclass(frozen=True)
class Prepare:
    """Dopo `Load`: da dove partirà il brano. Il motore porta in memoria quel punto mentre il
    deck è fermo, così `Play` lo trova già pronto."""

    deck: int
    position: float

    def to_fudi(self) -> str:
        return _message("prepara", _deck(self.deck), _num(self.position))


@dataclass(frozen=True)
class SetGrid:
    """Griglia delle battute, con i battiti per il clic; `SetGrid(d, 0, 0)` la toglie."""

    deck: int
    first_bar: float
    bar_length: float
    beats_per_bar: int = 0

    def to_fudi(self) -> str:
        return _message(
            "griglia",
            _deck(self.deck),
            _num(self.first_bar),
            _num(self.bar_length),
            str(self.beats_per_bar),
        )


@dataclass(frozen=True)
class Play:
    deck: int
    position: float
    fade_ms: float

    def to_fudi(self) -> str:
        return _message("suona", _deck(self.deck), _num(self.position), _num(self.fade_ms))


@dataclass(frozen=True)
class SetLoop:
    """Loop su `[start, end)`; `SetLoop(d, 0, 0)` lo toglie."""

    deck: int
    start: float
    end: float

    def to_fudi(self) -> str:
        return _message("loop", _deck(self.deck), _num(self.start), _num(self.end))


@dataclass(frozen=True)
class JumpOnBar:
    """Al campione `boundary` (con 0, alla prossima battuta) salta a `position` e imposta il loop
    `[loop_start, loop_end)`. Il confine si manda sempre, anche 0: Pd tiene l'ultimo ricevuto."""

    deck: int
    position: float
    fade_ms: float
    loop_start: float
    loop_end: float
    boundary: float = 0

    def to_fudi(self) -> str:
        return _message(
            "alla-battuta",
            _deck(self.deck),
            _num(self.position),
            _num(self.fade_ms),
            _num(self.loop_start),
            _num(self.loop_end),
            _num(self.boundary),
        )


@dataclass(frozen=True)
class CancelJump:
    deck: int

    def to_fudi(self) -> str:
        return _message("annulla", _deck(self.deck))


@dataclass(frozen=True)
class Pause:
    deck: int

    def to_fudi(self) -> str:
        return _message("pausa", _deck(self.deck))


@dataclass(frozen=True)
class Resume:
    deck: int

    def to_fudi(self) -> str:
        return _message("riprendi", _deck(self.deck))


@dataclass(frozen=True)
class Stop:
    deck: int
    fade_ms: float

    def to_fudi(self) -> str:
        return _message("ferma", _deck(self.deck), _num(self.fade_ms))


@dataclass(frozen=True)
class DeckVolume:
    """Volume del deck con una rampa; il motore applica la curva a potenza costante."""

    deck: int
    volume: float
    ramp_ms: float

    def to_fudi(self) -> str:
        return _message("volume-deck", _deck(self.deck), _num(self.volume), _num(self.ramp_ms))


@dataclass(frozen=True)
class LoopFade:
    deck: int
    fade_ms: float

    def to_fudi(self) -> str:
        return _message("dissolvenza-loop", _deck(self.deck), _num(self.fade_ms))


@dataclass(frozen=True)
class MasterVolume:
    volume: float

    def to_fudi(self) -> str:
        return _message("volume", _num(self.volume))


@dataclass(frozen=True)
class Mute:
    muted: bool

    def to_fudi(self) -> str:
        return _message("muto", "1" if self.muted else "0")


CLICK_SOUNDS = ("legno", "bip", "hihat")


@dataclass(frozen=True)
class ClickOn:
    on: bool

    def to_fudi(self) -> str:
        return _message("clic", "acceso", "1" if self.on else "0")


@dataclass(frozen=True)
class ClickVolume:
    """Volume del clic, lineare come `MasterVolume`."""

    volume: float

    def to_fudi(self) -> str:
        return _message("clic", "volume", _num(self.volume))


@dataclass(frozen=True)
class ClickSound:
    sound: str

    def to_fudi(self) -> str:
        if self.sound not in CLICK_SOUNDS:
            raise ValueError(f"suono del clic sconosciuto: {self.sound}")
        return _message("clic", "suono", self.sound)


@dataclass(frozen=True)
class Ping:
    n: int

    def to_fudi(self) -> str:
        return _message("ping", str(self.n))


# --- soundboard (docs/ux/soundboard/specifica.md §5) ---------------------------------

SB_SLOTS = 64
SB_VOICES = 16


def _index(value: int, size: int, what: str) -> str:
    if not 0 <= value < size:
        raise ValueError(f"{what} inesistente: {value}")
    return str(value)


@dataclass(frozen=True)
class SbLoad:
    """Legge un WAV in uno slot della soundboard; risponde `SbLoaded` o `SbLoadFailed`."""

    slot: int
    path: PurePath

    def to_fudi(self) -> str:
        return _message("sb", "carica", _index(self.slot, SB_SLOTS, "slot"), _path_atom(self.path))


@dataclass(frozen=True)
class SbPlay:
    """La voce suona lo slot dall'inizio, salendo al volume in `fade_ms`. `gen` torna indietro
    con `SbVoiceEnded`: distingue la fine di questa suonata da quella di una voce rubata."""

    voice: int
    slot: int
    volume: float
    fade_ms: float
    loop: bool
    gen: int = field(default=0, compare=False)

    def to_fudi(self) -> str:
        return _message(
            "sb",
            "suona",
            _index(self.voice, SB_VOICES, "voce"),
            _index(self.slot, SB_SLOTS, "slot"),
            _num(self.volume),
            _num(self.fade_ms),
            "1" if self.loop else "0",
            str(self.gen),
        )


@dataclass(frozen=True)
class SbVoiceVolume:
    voice: int
    volume: float
    ramp_ms: float

    def to_fudi(self) -> str:
        return _message(
            "sb",
            "volume-voce",
            _index(self.voice, SB_VOICES, "voce"),
            _num(self.volume),
            _num(self.ramp_ms),
        )


@dataclass(frozen=True)
class SbFade:
    """La voce scende a 0 in `fade_ms` e si ferma; poi arriva `SbVoiceEnded`."""

    voice: int
    fade_ms: float

    def to_fudi(self) -> str:
        return _message("sb", "sfuma", _index(self.voice, SB_VOICES, "voce"), _num(self.fade_ms))


@dataclass(frozen=True)
class SbFadeAll:
    fade_ms: float

    def to_fudi(self) -> str:
        return _message("sb", "sfuma-tutto", _num(self.fade_ms))


@dataclass(frozen=True)
class SbVolume:
    """Volume del bus della soundboard, lineare; fuori dal volume generale."""

    volume: float
    ramp_ms: float

    def to_fudi(self) -> str:
        return _message("sb", "volume", _num(self.volume), _num(self.ramp_ms))


@dataclass(frozen=True)
class SbDucking:
    """Guadagno della musica (somma dei deck) sotto la soundboard."""

    gain: float
    ramp_ms: float

    def to_fudi(self) -> str:
        return _message("sb", "ducking", _num(self.gain), _num(self.ramp_ms))


@dataclass(frozen=True)
class SbLoopFade:
    fade_ms: float

    def to_fudi(self) -> str:
        return _message("sb", "dissolvenza-loop", _num(self.fade_ms))


Command = (
    Load
    | Prepare
    | SetGrid
    | Play
    | SetLoop
    | JumpOnBar
    | CancelJump
    | Pause
    | Resume
    | Stop
    | DeckVolume
    | LoopFade
    | MasterVolume
    | Mute
    | ClickOn
    | ClickVolume
    | ClickSound
    | Ping
    | SbLoad
    | SbPlay
    | SbVoiceVolume
    | SbFade
    | SbFadeAll
    | SbVolume
    | SbDucking
    | SbLoopFade
)


@dataclass(frozen=True)
class Loaded:
    deck: int
    frames: int
    rate: int


@dataclass(frozen=True)
class LoadFailed:
    deck: int


@dataclass(frozen=True)
class Position:
    deck: int
    sample: int


@dataclass(frozen=True)
class Bar:
    deck: int
    index: int


@dataclass(frozen=True)
class Pending:
    """Un salto è in attesa: avverrà al campione `boundary`."""

    deck: int
    boundary: int


@dataclass(frozen=True)
class Jumped:
    deck: int
    source: int
    target: int


@dataclass(frozen=True)
class Ended:
    deck: int


@dataclass(frozen=True)
class Pong:
    n: int


@dataclass(frozen=True)
class ActualRate:
    """La frequenza di campionamento con cui Pd suona davvero (può non essere quella chiesta)."""

    hz: int


@dataclass(frozen=True)
class AudioLost:
    """Pd ha chiuso l'audio (l'uscita non risponde): letto dai suoi messaggi, non da FUDI."""

    detail: str


@dataclass(frozen=True)
class AudioRecovered:
    """Pd ha riaperto l'uscita audio."""

    detail: str


@dataclass(frozen=True)
class SbLoaded:
    slot: int
    frames: int


@dataclass(frozen=True)
class SbLoadFailed:
    slot: int


@dataclass(frozen=True)
class SbVoiceEnded:
    """Una voce della soundboard è finita da sola o ha finito di sfumare."""

    voice: int
    gen: int


@dataclass(frozen=True)
class WindowSize:
    """La finestra dei deck è stata allocata: `samples` campioni per voce (solo diagnosi)."""

    deck: int
    samples: int


@dataclass(frozen=True)
class EngineNotice:
    """Un avviso del motore, per esempio `carica-sincrona`: un salto o una partenza ha trovato il
    brano fuori finestra e Pd ha caricato il pezzo subito (solo diagnosi)."""

    deck: int
    kind: str


Event = (
    Loaded
    | LoadFailed
    | Position
    | Bar
    | Pending
    | Jumped
    | Ended
    | Pong
    | ActualRate
    | AudioLost
    | AudioRecovered
    | SbLoaded
    | SbLoadFailed
    | SbVoiceEnded
    | WindowSize
    | EngineNotice
)


def _ints(words: list[str], count: int) -> list[int] | None:
    if len(words) != count:
        return None
    try:
        return [int(float(w)) for w in words]
    except ValueError:
        return None


def parse_event(line: str) -> Event | None:
    """Una riga FUDI (senza `;`) → evento; None se sconosciuta o malformata."""
    name, *args = line.split() or [""]
    if name in ("errore", "sb-errore") and len(args) == 2 and args[1] == "carica":
        values = _ints(args[:1], 1)
        if not values:
            return None
        return LoadFailed(values[0]) if name == "errore" else SbLoadFailed(values[0])
    if name == "avviso" and len(args) == 2:
        values = _ints(args[:1], 1)
        return EngineNotice(values[0], args[1]) if values else None
    shapes: dict[str, tuple[int, type]] = {
        "caricato": (3, Loaded),
        "pos": (2, Position),
        "battuta": (2, Bar),
        "attesa": (2, Pending),
        "salto": (3, Jumped),
        "fine": (1, Ended),
        "pong": (1, Pong),
        "frequenza": (1, ActualRate),
        "sb-caricato": (2, SbLoaded),
        "sb-fine": (2, SbVoiceEnded),
        "finestra": (2, WindowSize),
    }
    if name not in shapes:
        return None
    count, kind = shapes[name]
    values = _ints(args, count)
    return kind(*values) if values is not None else None

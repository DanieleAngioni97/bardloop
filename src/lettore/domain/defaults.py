"""Valori predefiniti che l'utente cambia nelle Impostazioni (m7.30).

Valgono per tutto il lettore, non per una scheda o una soundboard: quanto dura il passaggio tra
due brani, quanto si abbassa la musica sotto un colpo, da che durata un suono importato è un loop,
il volume della soundboard all'avvio, la dissolvenza dei salti di una scheda nuova e l'aspetto
dell'interfaccia (il tema, le sue decorazioni e i tre colori del tema personale).
"""

from __future__ import annotations

import math
import re
from dataclasses import dataclass
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

# gli stessi id di frontend/src/lib/temi.ts, che sono anche i nomi dei file in frontend/src/temi/
THEMES = (
    "base",
    "ottone",
    "roccia",
    "taverna",
    "neon",
    "cianotipo",
    "brevetto",
    "pergamena",
    "lava",
    "bosco",
    "militech",
    "afterlife",
    "manuale",
    "frontiera",
    "personale",
)
HEX_COLOR = r"^#[0-9a-f]{6}$"
# le frequenze che Pd può aprire con `-r`
AUDIO_RATES = (22050, 32000, 44100, 48000, 88200, 96000)
# la frequenza di prima della Qualità: un file di predefiniti vecchio la salvava sempre, anche non
# scelta, quindi vale «non scelta» (vedi `JsonDefaultsRepository`)
LEGACY_DEFAULT_RATE = 48000

Quality = Literal["alta", "normale", "bassa"]


@dataclass(frozen=True)
class QualityLevel:
    """Cosa fissa un livello di Qualità: la frequenza di Pd e il buffer audio (None: quello
    predefinito del sistema)."""

    name: str
    rate: int
    buffer_ms: int | None
    # quanti secondi di brano tiene in memoria ogni voce dei deck (la finestra circolare, vedi
    # `window_pieces`); sul PC peggiore di docs/efficienza.md bastano 20 s a 22050 Hz (circa 30 MB)
    window_s: float


# VALORI PROVVISORI, da rivedere dopo le misure (docs/efficienza.md). È l'unico posto dove si
# cambiano: l'interfaccia legge i valori da `/api/audio/opzioni`.
QUALITY_LEVELS: dict[str, QualityLevel] = {
    "alta": QualityLevel("Alta", 48000, None, 30),
    "normale": QualityLevel("Normale", 32000, 50, 30),
    "bassa": QualityLevel("Bassa", 22050, 80, 20),
}
# la finestra dei deck si conta in pezzi di caricamento (`engine/deck.pd`, K = 96000 campioni);
# Pd non scende sotto 3 pezzi
WINDOW_PIECE_SAMPLES = 96000
WINDOW_MIN_PIECES = 3
# il più efficiente: chi vuole un suono più pieno alza la qualità
DEFAULT_QUALITY: Quality = "bassa"


class CustomColors(BaseModel):
    """I tre colori scelti per il tema «Personale»; gli altri token si ricavano nell'interfaccia."""

    model_config = ConfigDict(frozen=True, extra="ignore")

    fondo: str = Field(default="#12131f", pattern=HEX_COLOR)
    primario: str = Field(default="#4fe3d6", pattern=HEX_COLOR)
    secondario: str = Field(default="#f2b33d", pattern=HEX_COLOR)

    @field_validator("fondo", "primario", "secondario", mode="before")
    @classmethod
    def _normalized(cls, value: Any) -> Any:
        """Maiuscolo e forma corta (#fff) di un file ritoccato a mano valgono come la lunga."""
        if isinstance(value, str) and re.fullmatch(r"#[0-9a-fA-F]{3}", value):
            value = "#" + "".join(c * 2 for c in value[1:])
        return value.lower() if isinstance(value, str) else value


class Defaults(BaseModel):
    model_config = ConfigDict(frozen=True, extra="ignore")

    dissolvenza_brani_ms: int = Field(default=3000, ge=0, le=10_000)
    # guadagno della musica mentre suona un colpo di una soundboard con il ducking acceso
    musica_sotto_colpi: float = Field(default=0.5, ge=0, le=1)
    # un suono importato più corto di così diventa un colpo, gli altri un loop
    soglia_colpo_s: float = Field(default=10, gt=0, le=120)
    # l'ultimo volume della soundboard: si ritrova uguale alla prossima apertura
    volume_soundboard: float = Field(default=1.0, ge=0, le=1)
    # l'ultima ripetizione scelta con il pulsante del lettore: spenta, coda o brano
    ripetizione: Literal["off", "queue", "track"] = "off"
    # l'ultima scelta del pulsante casuale: si ritrova uguale alla prossima apertura
    riproduzione_casuale: bool = False
    salto_schede_nuove_ms: int = Field(default=1000, ge=10, le=10_000)
    # il tema scelto: un id sconosciuto (un tema tolto, un file modificato a mano) vale «base»
    tema: str = "base"
    # le decorazioni del tema (filetti, grane, ornamenti) si spengono lasciando i colori
    decorazioni: bool = True
    colori_personali: CustomColors = CustomColors()
    # come Pd parla con la scheda audio (Impostazioni → Ascolto); cambiarli riavvia il motore.
    # `qualita` fissa frequenza e buffer (`QUALITY_LEVELS`); `frequenza_hz` e `buffer_ms`, se
    # presenti, li scavalcano (Avanzate). `predefinita` è l'API di sempre del sistema; una che il
    # sistema non ha (file copiato da un altro computer) vale `predefinita` al momento dell'uso.
    api_audio: Literal["predefinita", "portaudio", "mmio"] = "predefinita"
    qualita: Quality = DEFAULT_QUALITY
    # None: la frequenza del livello di qualità
    frequenza_hz: Literal[22050, 32000, 44100, 48000, 88200, 96000] | None = None
    # None: il buffer del livello; se anche il livello non ne ha, quello del sistema (25 ms, 80 su
    # Windows)
    buffer_ms: int | None = Field(default=None, ge=10, le=500)

    @field_validator("tema", mode="before")
    @classmethod
    def _known_theme(cls, value: Any) -> str:
        return value if value in THEMES else "base"


def resolve_audio(defaults: Defaults, *, buffer_floor_ms: int = 0) -> tuple[int, int | None]:
    """Frequenza e buffer (None: quello del sistema) che Pd riceve: il livello di qualità, salvo i
    campi avanzati. `buffer_floor_ms` è il minimo del sistema (80 su Windows): alza il buffer del
    livello, non quello scelto a mano."""
    level = QUALITY_LEVELS[defaults.qualita]
    rate = defaults.frequenza_hz if defaults.frequenza_hz is not None else level.rate
    if defaults.buffer_ms is not None:
        return rate, defaults.buffer_ms
    if level.buffer_ms is None:
        return rate, None
    return rate, max(level.buffer_ms, buffer_floor_ms)


def window_pieces(seconds: float, rate: int) -> int:
    """I pezzi (`WINDOW_PIECE_SAMPLES` campioni) che coprono `seconds` alla frequenza `rate`:
    per eccesso, mai meno del minimo di Pd."""
    return max(WINDOW_MIN_PIECES, math.ceil(seconds * rate / WINDOW_PIECE_SAMPLES))


def resolve_window_pieces(defaults: Defaults) -> int:
    """La finestra dei deck che Pd riceve con `finestra <n>`: i secondi del livello di Qualità alla
    frequenza effettiva (una frequenza scelta a mano cambia i pezzi, non i secondi)."""
    rate, _ = resolve_audio(defaults)
    return window_pieces(QUALITY_LEVELS[defaults.qualita].window_s, rate)


# il fondo di ogni tema (`--notte` del suo file in frontend/src/temi/), per il colore della
# finestra nativa prima che la pagina si disegni; il tema personale usa il suo fondo scelto
THEME_BACKGROUNDS: dict[str, str] = {
    "base": "#12131f",
    "ottone": "#1c1713",
    "roccia": "#121616",
    "taverna": "#1e1610",
    "neon": "#0a0b1a",
    "cianotipo": "#0d2540",
    "brevetto": "#f5f0e4",
    "pergamena": "#efe0bc",
    "lava": "#0f0e0e",
    "bosco": "#0f1813",
    "militech": "#121410",
    "afterlife": "#1c1116",
    "manuale": "#ffffff",
    "frontiera": "#1d1611",
}


def window_background(defaults: Defaults) -> str:
    """Il colore di fondo del tema scelto, `#rrggbb`."""
    if defaults.tema == "personale":
        return defaults.colori_personali.fondo
    return THEME_BACKGROUNDS.get(defaults.tema, THEME_BACKGROUNDS["base"])

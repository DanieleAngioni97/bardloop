"""Valori predefiniti che l'utente cambia nelle Impostazioni (m7.30).

Valgono per tutto il lettore, non per una scheda o una soundboard: quanto dura il passaggio tra
due brani, quanto si abbassa la musica sotto un colpo, da che durata un suono importato è un loop,
il volume della soundboard all'avvio, la dissolvenza dei salti di una scheda nuova e l'aspetto
dell'interfaccia (il tema, le sue decorazioni e i tre colori del tema personale).
"""

from __future__ import annotations

import re
from typing import Any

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
    salto_schede_nuove_ms: int = Field(default=1000, ge=10, le=10_000)
    # il tema scelto: un id sconosciuto (un tema tolto, un file modificato a mano) vale «base»
    tema: str = "base"
    # le decorazioni del tema (filetti, grane, ornamenti) si spengono lasciando i colori
    decorazioni: bool = True
    colori_personali: CustomColors = CustomColors()

    @field_validator("tema", mode="before")
    @classmethod
    def _known_theme(cls, value: Any) -> str:
        return value if value in THEMES else "base"

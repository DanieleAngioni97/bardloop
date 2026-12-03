"""Valori predefiniti che l'utente cambia nelle Impostazioni (m7.30).

Valgono per tutto il lettore, non per una scheda o una soundboard: quanto dura il passaggio tra
due brani, quanto si abbassa la musica sotto un colpo, da che durata un suono importato è un loop,
il volume della soundboard all'avvio e la dissolvenza dei salti di una scheda nuova.
"""

from __future__ import annotations

from pydantic import BaseModel, ConfigDict, Field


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

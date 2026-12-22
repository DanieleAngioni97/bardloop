"""Interfacce del salvataggio: il resto dell'app non sa se sotto ci sono file o un database (N7)."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from typing import Literal, Protocol

from pydantic import BaseModel, ConfigDict, Field

from lettore.domain.sheet import Sheet


class Playlist(BaseModel):
    model_config = ConfigDict(
        validate_by_name=True, validate_by_alias=True, serialize_by_alias=True, frozen=True
    )

    id: str
    name: str = Field(alias="nome")
    tracks: tuple[str, ...] = Field(default=(), alias="brani")


@dataclass(frozen=True)
class ChangeLogEntry:
    """Un salvataggio di scheda nel registro (R5.5)."""

    when: datetime
    sheet_id: str
    before: Sheet | None
    after: Sheet


class SheetRepository(Protocol):
    def list_ids(self) -> list[str]: ...
    def get(self, sheet_id: str) -> Sheet | None: ...
    def save(self, sheet_id: str, sheet: Sheet) -> None: ...
    def delete(self, sheet_id: str) -> None: ...


class PlaylistRepository(Protocol):
    def list(self) -> list[Playlist]: ...
    def get(self, playlist_id: str) -> Playlist | None: ...
    def save(self, playlist: Playlist) -> None: ...
    def delete(self, playlist_id: str) -> None: ...


class FavoritesRepository(Protocol):
    def list(self) -> list[str]: ...
    def save(self, track_ids: list[str]) -> None: ...


class ChangeLogRepository(Protocol):
    def append(self, entry: ChangeLogEntry) -> None: ...
    def list(self) -> list[ChangeLogEntry]: ...


class Session(BaseModel):
    """Dove la persona era rimasta: la coda con il brano che suonava (l'indice), la posizione in
    secondi (non in campioni: la frequenza del motore può cambiare tra due avvii), il modo e il
    volume. Un file con un valore fuori misura non vale: si riparte da zero."""

    model_config = ConfigDict(
        validate_by_name=True,
        validate_by_alias=True,
        serialize_by_alias=True,
        frozen=True,
        extra="ignore",
    )

    queue: tuple[str, ...] = Field(default=(), alias="coda")
    index: int = Field(default=-1, alias="indice")
    position_s: float = Field(default=0.0, ge=0.0, allow_inf_nan=False, alias="posizione_s")
    mode: Literal["plain", "adaptive"] = Field(default="plain", alias="modalita")
    volume: float = Field(default=1.0, ge=0.0, le=1.0, allow_inf_nan=False)

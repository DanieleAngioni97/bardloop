"""Un brano della libreria, come lo vedono le regole del lettore."""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class Track:
    id: str
    path: str  # relativo alla libreria, con "/"
    title: str
    artist: str
    album: str
    duration_s: float
    size_b: int = 0  # dimensione del file: riconosce i brani spostati (library.relink)
    album_artist: str = ""
    disc_no: int = 0
    track_no: int = 0

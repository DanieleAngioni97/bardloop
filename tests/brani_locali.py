"""Brani veri della libreria locale, per i test che li misurano davvero.

Percorsi e nomi dei brani non stanno nel repo: li legge `tests/brani-locali.toml`, ignorato da
git (modello in `tests/brani-locali.esempio.toml`). Senza il file o senza il brano, il test si
salta. Un percorso relativo parte dalla cartella `audio/` del progetto.
"""

from __future__ import annotations

import tomllib
from dataclasses import dataclass
from pathlib import Path

import pytest

PROJECT_DIR = Path(__file__).resolve().parents[1]
CONFIG = Path(__file__).parent / "brani-locali.toml"
LIBRARY = PROJECT_DIR / "audio"


@dataclass(frozen=True)
class LocalTrack:
    path: Path
    relative: str  # come nella libreria: percorso relativo a `audio/`
    title: str
    artist: str


def read_local_tracks(config: Path, library: Path) -> dict[str, LocalTrack]:
    if not config.exists():
        return {}
    tracks = {}
    for key, entry in tomllib.loads(config.read_text()).items():
        relative = str(entry["percorso"])
        path = Path(relative).expanduser()
        tracks[key] = LocalTrack(
            path=path if path.is_absolute() else library / relative,
            relative=relative,
            title=str(entry.get("titolo", "")),
            artist=str(entry.get("artista", "")),
        )
    return tracks


def local_track(key: str, config: Path = CONFIG) -> LocalTrack | None:
    track = read_local_tracks(config, LIBRARY).get(key)
    return track if track is not None and track.path.exists() else None


def require_local_track(key: str, config: Path = CONFIG) -> LocalTrack:
    track = local_track(key, config)
    if track is None:
        pytest.skip(f"brano locale «{key}» assente (tests/brani-locali.toml)")
    return track

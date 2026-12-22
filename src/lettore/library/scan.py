"""Scansione della cartella della libreria: un `Track` per ogni file audio leggibile."""

from __future__ import annotations

import logging
from collections import defaultdict
from dataclasses import replace
from pathlib import Path

import mutagen

from lettore.domain.track import Track
from lettore.library.decode import supported_extensions
from lettore.library.ids import track_id

logger = logging.getLogger(__name__)


def _first_tag(tags: object, key: str) -> str:
    try:
        values = tags[key]  # type: ignore[index]
    except (KeyError, TypeError, ValueError):
        return ""
    return str(values[0]).strip() if values else ""


def _number(tags: object, key: str) -> int:
    """ "3/12" → 3; assente o illeggibile → 0."""
    text = _first_tag(tags, key).split("/")[0].strip()
    return int(text) if text.isdigit() else 0


def read_track(root: Path, file: Path) -> Track | None:
    """Tag e durata di un file; None se non è un audio leggibile."""
    rel = file.relative_to(root).as_posix()
    try:
        audio = mutagen.File(file, easy=True)
    except (mutagen.MutagenError, OSError) as exc:
        logger.warning("file audio illeggibile, lo salto: %s (%s)", rel, exc)
        return None
    if audio is None or audio.info is None or not audio.info.length:
        logger.warning("file audio senza durata, lo salto: %s", rel)
        return None
    tags = audio.tags
    return Track(
        id=track_id(rel),
        path=rel,
        title=_first_tag(tags, "title") or file.stem,
        artist=_first_tag(tags, "artist"),
        album=_first_tag(tags, "album"),
        duration_s=float(audio.info.length),
        size_b=file.stat().st_size,
        album_artist=_first_tag(tags, "albumartist"),
        disc_no=_number(tags, "discnumber"),
        track_no=_number(tags, "tracknumber"),
    )


def _is_audio(root: Path, file: Path, extensions: frozenset[str]) -> bool:
    hidden = any(part.startswith(".") for part in file.relative_to(root).parts)
    return file.is_file() and not hidden and file.suffix.lower() in extensions


def scan_library(root: Path) -> list[Track]:
    """Tutti i brani della cartella, ordinati per percorso, con id unici."""
    extensions = supported_extensions()
    files = sorted((f for f in root.rglob("*") if _is_audio(root, f, extensions)), key=str)
    tracks = [t for f in files if (t := read_track(root, f)) is not None]
    by_id: dict[str, list[int]] = defaultdict(list)
    for i, track in enumerate(tracks):
        by_id[track.id].append(i)
    for indices in by_id.values():
        if len(indices) > 1:
            for i in indices:
                tracks[i] = replace(tracks[i], id=track_id(tracks[i].path, keep_extension=True))
    return tracks

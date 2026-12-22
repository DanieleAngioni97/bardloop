"""Importazione: copia i brani di una cartella nella libreria, ordinati come fa l'app Musica.

`Artista dell'album/Album/1-04 Titolo.mp3` (il disco solo se c'è). Copia e non sposta: i file
d'origine restano dove sono. Un file uguale già presente si salta, uno diverso non si sovrascrive.
Le schede dei brani importati si riagganciano alla scansione (library.relink).
"""

from __future__ import annotations

import logging
import re
import shutil
from pathlib import Path

from lettore.domain.track import Track
from lettore.library.albums import album_title, group_albums
from lettore.library.scan import scan_library

logger = logging.getLogger(__name__)

UNKNOWN_ARTIST = "Artista sconosciuto"
_UNSAFE = re.compile(r'[/:\\*?"<>|]')


def _safe(name: str) -> str:
    """Un nome valido per una cartella o un file su macOS e Windows."""
    return _UNSAFE.sub("_", name).strip().lstrip(".") or "_"


def _file_name(track: Track, suffix: str) -> str:
    if track.track_no and track.disc_no:
        prefix = f"{track.disc_no}-{track.track_no:02d} "
    elif track.track_no:
        prefix = f"{track.track_no:02d} "
    else:
        prefix = ""
    return _safe(prefix + track.title) + suffix.lower()


def _free_name(dest: Path) -> Path:
    n = 2
    while (candidate := dest.with_name(f"{dest.stem} ({n}){dest.suffix}")).exists():
        n += 1
    return candidate


def import_folder(source: Path, library: Path, dry_run: bool = False) -> list[tuple[Path, Path]]:
    """Coppie (origine, destinazione) dei file copiati; con `dry_run` non copia nulla."""
    tracks = scan_library(source)
    artist_of = {t: a.artist for a in group_albums(tracks) for t in a.track_ids}
    copied = []
    for track in tracks:
        origin = source / track.path
        folder = library / _safe(artist_of[track.id] or UNKNOWN_ARTIST) / _safe(album_title(track))
        dest = folder / _file_name(track, origin.suffix)
        if dest.exists():
            if dest.stat().st_size == origin.stat().st_size:
                logger.info("già nella libreria, salto: %s", dest.relative_to(library))
                continue
            dest = _free_name(dest)
        if not dry_run:
            dest.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(origin, dest)
        copied.append((origin, dest))
    return copied

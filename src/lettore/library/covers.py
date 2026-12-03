"""Copertina di un brano: dai tag del file, altrimenti da un'immagine nella sua cartella."""

from __future__ import annotations

import logging
from pathlib import Path

import mutagen
from mutagen.id3 import ID3
from mutagen.mp4 import MP4Cover

logger = logging.getLogger(__name__)

FOLDER_IMAGES = ("cover", "folder", "front", "copertina", "album")
IMAGE_TYPES = {".jpg": "image/jpeg", ".jpeg": "image/jpeg", ".png": "image/png"}


def _from_tags(file: Path) -> tuple[bytes, str] | None:
    try:
        audio = mutagen.File(file)
    except (mutagen.MutagenError, OSError) as exc:
        logger.warning("tag illeggibili, niente copertina: %s (%s)", file.name, exc)
        return None
    if audio is None:
        return None
    pictures = getattr(audio, "pictures", None)  # FLAC
    if pictures:
        return bytes(pictures[0].data), pictures[0].mime
    tags = audio.tags
    if isinstance(tags, ID3):  # MP3, e WAV/AIFF con ID3
        frames = tags.getall("APIC")
        if frames:
            return bytes(frames[0].data), frames[0].mime
    elif tags is not None and "covr" in tags:  # MP4/M4A
        cover = tags["covr"][0]
        png = getattr(cover, "imageformat", None) == MP4Cover.FORMAT_PNG
        return bytes(cover), "image/png" if png else "image/jpeg"
    return None


def _from_folder(folder: Path) -> tuple[bytes, str] | None:
    images = {
        f.stem.casefold(): f
        for f in folder.iterdir()
        if f.is_file() and f.suffix.casefold() in IMAGE_TYPES
    }
    for name in FOLDER_IMAGES:
        if (image := images.get(name)) is not None:
            return image.read_bytes(), IMAGE_TYPES[image.suffix.casefold()]
    return None


def read_cover(file: Path) -> tuple[bytes, str] | None:
    """Byte e tipo MIME dell'immagine, oppure None."""
    return _from_tags(file) or _from_folder(file.parent)

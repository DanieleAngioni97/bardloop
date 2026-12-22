"""Album della libreria, ricavati dai tag dei brani come fanno i lettori in streaming."""

from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass
from pathlib import PurePosixPath

from lettore.domain.track import Track
from lettore.library.ids import track_id

VARIOUS_ARTISTS = "Artisti vari"
NO_ALBUM = "Senza album"


@dataclass(frozen=True)
class Album:
    id: str
    title: str
    artist: str
    track_ids: tuple[str, ...]  # nell'ordine del disco


def album_title(track: Track) -> str:
    """Il tag album; senza tag, il nome della cartella del brano."""
    if track.album:
        return track.album
    folder = PurePosixPath(track.path).parent.name
    return folder or NO_ALBUM


def _order(track: Track) -> tuple[int, int, str]:
    return (track.disc_no, track.track_no, track.path.casefold())


def group_albums(tracks: list[Track]) -> list[Album]:
    """Un album per titolo e artista dell'album, ordinati per titolo."""
    groups: dict[tuple[str, str], list[Track]] = defaultdict(list)
    for t in tracks:
        groups[(album_title(t).casefold(), t.album_artist.casefold())].append(t)
    # un brano senza "artista dell'album" va con l'album omonimo che ce l'ha, se è uno solo
    for key in [k for k in groups if not k[1]]:
        tagged = [k for k in groups if k[0] == key[0] and k[1]]
        if len(tagged) == 1:
            groups[tagged[0]].extend(groups.pop(key))
    albums = []
    for members in groups.values():
        members.sort(key=_order)
        first = members[0]
        title = album_title(first)
        tagged_artist = next((t.album_artist for t in members if t.album_artist), "")
        artists = {t.artist for t in members if t.artist}
        if tagged_artist or len(artists) != 1:
            artist = tagged_artist or (VARIOUS_ARTISTS if artists else "")
        else:
            artist = artists.pop()
        albums.append(
            Album(
                id=track_id(f"{artist}/{title}") or "album",
                title=title,
                artist=artist,
                track_ids=tuple(t.id for t in members),
            )
        )
    return sorted(albums, key=lambda a: (a.title.casefold(), a.artist.casefold()))

from __future__ import annotations

from pathlib import Path

from mutagen.easymp4 import EasyMP4
from mutagen.mp4 import MP4, MP4Cover

from lettore.domain.track import Track
from lettore.library.albums import group_albums
from lettore.library.covers import read_cover
from lettore.library.scan import scan_library
from tests.brani_locali import require_local_track
from tests.library.test_library import write_tagged_m4a, write_wav

JPEG = b"\xff\xd8\xff\xe0copertina"


def track(
    path: str,
    artist: str = "A",
    album: str = "Disco",
    album_artist: str = "",
    disc: int = 0,
    number: int = 0,
) -> Track:
    return Track(
        path,
        path,
        path,
        artist,
        album,
        1.0,
        album_artist=album_artist,
        disc_no=disc,
        track_no=number,
    )


def test_scan_reads_album_artist_disc_and_track_number(tmp_path: Path) -> None:
    file = tmp_path / "x.m4a"
    write_tagged_m4a(file, "Titolo", "Artista", "Disco", 0.5)
    tags = EasyMP4(file)
    tags["albumartist"], tags["tracknumber"], tags["discnumber"] = "Band", "3/12", "2/2"
    tags.save()

    (found,) = scan_library(tmp_path)

    assert (found.album_artist, found.disc_no, found.track_no) == ("Band", 2, 3)


def test_albums_group_by_album_and_sort_by_disc_then_number() -> None:
    tracks = [
        track("cd2/01", disc=2, number=1),
        track("cd1/02", disc=1, number=2),
        track("cd1/01", disc=1, number=1),
        track("altro", album="Altro"),
    ]

    albums = {a.title: a for a in group_albums(tracks)}

    assert list(albums) == ["Altro", "Disco"]
    assert albums["Disco"].track_ids == ("cd1/01", "cd1/02", "cd2/01")
    assert albums["Disco"].artist == "A"


def test_album_artist_tag_wins_and_mixed_artists_are_various() -> None:
    mixed = group_albums([track("1", artist="X"), track("2", artist="Y")])
    tagged = group_albums([track("1", artist="X", album_artist="OST"), track("2", artist="Y")])

    assert mixed[0].artist == "Artisti vari"
    assert tagged[0].artist == "OST"


def test_same_title_by_different_album_artists_are_two_albums() -> None:
    albums = group_albums(
        [
            track("1", album="Best of", album_artist="X"),
            track("2", album="Best of", album_artist="Y"),
        ]
    )

    assert sorted(a.artist for a in albums) == ["X", "Y"]
    assert len({a.id for a in albums}) == 2


def test_track_without_album_takes_its_folder_name() -> None:
    albums = group_albums([track("Cartella/brano.mp3", album=""), track("sciolto.mp3", album="")])

    assert sorted(a.title for a in albums) == ["Cartella", "Senza album"]


def test_cover_from_mp4_tags(tmp_path: Path) -> None:
    file = tmp_path / "x.m4a"
    write_tagged_m4a(file, "T", "A", "D", 0.5)
    tags = MP4(file)
    tags["covr"] = [MP4Cover(JPEG, imageformat=MP4Cover.FORMAT_JPEG)]
    tags.save()

    assert read_cover(file) == (JPEG, "image/jpeg")


def test_cover_from_image_in_the_folder(tmp_path: Path) -> None:
    write_wav(tmp_path / "Album" / "a.wav", [0] * 100)
    (tmp_path / "Album" / "Cover.JPG").write_bytes(JPEG)

    assert read_cover(tmp_path / "Album" / "a.wav") == (JPEG, "image/jpeg")


def test_no_cover_is_none(tmp_path: Path) -> None:
    write_wav(tmp_path / "a.wav", [0] * 100)

    assert read_cover(tmp_path / "a.wav") is None


def test_cover_from_mp3_tags_of_the_real_library() -> None:
    data, mime = read_cover(require_local_track("a").path) or (b"", "")

    assert mime.startswith("image/") and len(data) > 1000

from __future__ import annotations

from pathlib import Path

import pytest
from mutagen.easymp4 import EasyMP4

from lettore.__main__ import main
from lettore.library.importer import import_folder
from tests.library.test_library import write_tagged_m4a, write_wav


def tagged(path: Path, title: str, artist: str, album: str, disc: str, number: str) -> None:
    write_tagged_m4a(path, title, artist, album, 0.3)
    tags = EasyMP4(path)
    tags["discnumber"], tags["tracknumber"] = disc, number
    tags.save()


def test_import_copies_into_artist_album_disc_track_title(tmp_path: Path) -> None:
    source, library = tmp_path / "scaricati", tmp_path / "libreria"
    tagged(source / "cd1" / "x.m4a", "Primo: atto", "Uno", "OST", "1/2", "4/9")
    tagged(source / "cd2" / "y.m4a", "Secondo", "Due", "OST", "2/2", "1/9")
    write_wav(source / "Sfuso" / "senza tag.wav", [0] * 100)

    copied = import_folder(source, library)

    assert sorted(dest.relative_to(library).as_posix() for _, dest in copied) == [
        "Artista sconosciuto/Sfuso/senza tag.wav",
        "Artisti vari/OST/1-04 Primo_ atto.m4a",
        "Artisti vari/OST/2-01 Secondo.m4a",
    ]
    assert (source / "cd1" / "x.m4a").exists()  # copia, l'originale resta


def test_import_twice_skips_files_already_there(tmp_path: Path) -> None:
    source, library = tmp_path / "scaricati", tmp_path / "libreria"
    write_wav(source / "a.wav", [0] * 100)

    assert len(import_folder(source, library)) == 1
    assert import_folder(source, library) == []
    assert len(list(library.rglob("*.wav"))) == 1


def test_import_never_overwrites_a_different_file(tmp_path: Path) -> None:
    source, library = tmp_path / "scaricati", tmp_path / "libreria"
    write_wav(source / "Album" / "a.wav", [0] * 100)
    write_wav(library / "Artista sconosciuto" / "Album" / "a.wav", [0] * 300)

    ((_, dest),) = import_folder(source, library)

    assert dest.name == "a (2).wav"


def test_dry_run_copies_nothing(tmp_path: Path) -> None:
    source, library = tmp_path / "scaricati", tmp_path / "libreria"
    write_wav(source / "a.wav", [0] * 100)

    assert len(import_folder(source, library, dry_run=True)) == 1
    assert not library.exists()


def test_cli_importa_copies_into_the_configured_library(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    source, library = tmp_path / "scaricati", tmp_path / "libreria"
    write_wav(source / "a.wav", [0] * 100)
    monkeypatch.setenv("LETTORE_LIBRERIA", str(library))

    assert main(["importa", str(source), "--prova"]) == 0
    assert not library.exists()
    assert main(["importa", str(source)]) == 0
    assert (library / "Artista sconosciuto" / "Senza album" / "a.wav").exists()

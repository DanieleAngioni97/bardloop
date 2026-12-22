from __future__ import annotations

from pathlib import Path

import pytest

from tests.brani_locali import read_local_tracks


def test_local_tracks_resolve_relative_to_the_library_and_keep_names(tmp_path: Path) -> None:
    config = tmp_path / "brani-locali.toml"
    elsewhere = tmp_path / "altrove" / "due.mp3"  # assoluto anche su Windows («/x» non lo è)
    config.write_text(
        '[a]\npercorso = "Album/01 - Uno.mp3"\ntitolo = "Uno"\nartista = "Qualcuno"\n'
        f'[b]\npercorso = "{elsewhere.as_posix()}"\n'
    )

    tracks = read_local_tracks(config, tmp_path / "audio")

    assert tracks["a"].path == tmp_path / "audio" / "Album/01 - Uno.mp3"
    assert tracks["a"].relative == "Album/01 - Uno.mp3"
    assert (tracks["a"].title, tracks["a"].artist) == ("Uno", "Qualcuno")
    assert tracks["b"].path == elsewhere
    assert (tracks["b"].title, tracks["b"].artist) == ("", "")


def test_local_tracks_expand_the_home_folder(tmp_path: Path) -> None:
    config = tmp_path / "brani-locali.toml"
    config.write_text('[a]\npercorso = "~/Musica/uno.mp3"\n')

    assert read_local_tracks(config, tmp_path)["a"].path == Path.home() / "Musica/uno.mp3"


def test_missing_config_means_no_local_tracks(tmp_path: Path) -> None:
    assert read_local_tracks(tmp_path / "non-esiste.toml", tmp_path) == {}


def test_example_config_is_valid_and_names_no_real_track() -> None:
    example = Path(__file__).parent / "brani-locali.esempio.toml"

    tracks = read_local_tracks(example, Path("/audio"))

    assert set(tracks) == {"a", "b", "c", "d", "e", "f"}
    assert all(t.title.startswith("Brano ") for t in tracks.values())


@pytest.mark.parametrize("key", ["a", "b"])
def test_require_skips_when_the_track_is_absent(key: str, tmp_path: Path) -> None:
    from tests.brani_locali import require_local_track

    with pytest.raises(pytest.skip.Exception):
        require_local_track(key, config=tmp_path / "vuoto.toml")

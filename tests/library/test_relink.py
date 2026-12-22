from __future__ import annotations

import json
from pathlib import Path

from lettore.domain.track import Track
from lettore.library.relink import Signature, TrackIndex, find_moves
from lettore.library.scan import scan_library
from tests.library.test_library import write_wav


def track(track_id: str, size_b: int, duration_s: float, title: str = "T") -> Track:
    return Track(track_id, f"{track_id}.mp3", title, "", "", duration_s, size_b)


def sig(size_b: int | None, duration_s: float, title: str = "T") -> Signature:
    return Signature(path="vecchio.mp3", size_b=size_b, duration_s=duration_s, title=title)


def test_unchanged_library_has_no_moves() -> None:
    assert find_moves({"a": sig(100, 10.0)}, [track("a", 100, 10.0)]) == {}


def test_moved_file_is_found_by_size_and_duration() -> None:
    moves = find_moves({"vecchio": sig(100, 10.0)}, [track("nuovo", 100, 10.0, title="Altro")])
    assert moves == {"vecchio": "nuovo"}


def test_retagged_file_is_found_by_duration_and_title() -> None:
    moves = find_moves(
        {"vecchio": sig(100, 10.0, "Brano Uno")}, [track("nuovo", 180, 10.0, "brano uno")]
    )
    assert moves == {"vecchio": "nuovo"}


def test_signature_without_size_uses_duration_and_title() -> None:
    moves = find_moves({"vecchio": sig(None, 10.0, "X")}, [track("nuovo", 100, 10.001, "X")])
    assert moves == {"vecchio": "nuovo"}


def test_ambiguous_candidates_are_left_alone() -> None:
    tracks = [track("n1", 100, 10.0), track("n2", 100, 10.0)]
    assert find_moves({"vecchio": sig(100, 10.0)}, tracks) == {}


def test_different_duration_is_not_a_move() -> None:
    assert find_moves({"vecchio": sig(100, 10.0)}, [track("nuovo", 100, 12.0)]) == {}


def test_track_already_known_is_not_a_candidate() -> None:
    previous = {"vecchio": sig(100, 10.0), "altro": sig(100, 10.0)}
    assert find_moves(previous, [track("altro", 100, 10.0)]) == {}


def test_each_new_track_takes_one_old_id() -> None:
    previous = {"v1": sig(100, 10.0, "A"), "v2": sig(200, 10.0, "A")}
    moves = find_moves(previous, [track("n1", 100, 10.0, "A")])
    assert moves == {"v1": "n1"}


def test_index_round_trip(tmp_path: Path) -> None:
    index = TrackIndex(tmp_path / "indice-brani.json")
    assert index.load() == {}
    index.save([track("a", 100, 10.0, "Titolo")])
    assert index.load() == {
        "a": Signature(path="a.mp3", size_b=100, duration_s=10.0, title="Titolo")
    }
    assert json.loads((tmp_path / "indice-brani.json").read_text())["a"]["dimensione_b"] == 100


def test_scan_reads_file_size(tmp_path: Path) -> None:
    write_wav(tmp_path / "a.wav", [0] * 4410)
    (found,) = scan_library(tmp_path)
    assert found.size_b == (tmp_path / "a.wav").stat().st_size

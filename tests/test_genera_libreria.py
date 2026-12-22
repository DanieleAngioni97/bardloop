"""Libreria finta per le misure di efficienza: piano deterministico, file, tag e spazio."""

from __future__ import annotations

from pathlib import Path

import pytest

# the generator encodes MP3 with PyAV, a dependency only on Linux and Windows
pytest.importorskip("av")

from lettore.library.scan import scan_library  # noqa: E402
from scripts.genera_libreria import (  # noqa: E402
    DEFAULT_OUT,
    MIN_FREE_BYTES,
    SpaceError,
    check_space,
    estimate_bytes,
    generate,
    main,
    plan_library,
)

TINY = {"albums": 2, "tracks": 2, "min_s": 2, "max_s": 3, "long_minutes": (), "seed": 7}


def test_plan_library_same_seed_gives_same_durations() -> None:
    first = plan_library(albums=3, tracks=4, min_s=180, max_s=720, long_minutes=(), seed=1)
    again = plan_library(albums=3, tracks=4, min_s=180, max_s=720, long_minutes=(), seed=1)
    other = plan_library(albums=3, tracks=4, min_s=180, max_s=720, long_minutes=(), seed=2)

    assert [t.duration_s for t in first] == [t.duration_s for t in again]
    assert [t.duration_s for t in first] != [t.duration_s for t in other]


def test_plan_library_defaults_are_ten_albums_of_twelve_plus_the_long_ones() -> None:
    plan = plan_library()

    regular = [t for t in plan if t.album != "Lunghi"]
    long = [t for t in plan if t.album == "Lunghi"]
    assert len(regular) == 120
    assert all(180 <= t.duration_s <= 720 for t in regular)
    assert [t.duration_s for t in long] == [1200, 1800]


def test_plan_library_uses_distinct_tempi_inside_an_album() -> None:
    plan = plan_library(albums=1, tracks=6, min_s=2, max_s=3, long_minutes=(), seed=3)

    assert len({t.bpm for t in plan}) > 1
    assert [t.number for t in plan] == [1, 2, 3, 4, 5, 6]


def test_estimate_bytes_follows_duration_and_bitrate() -> None:
    plan = plan_library(albums=1, tracks=1, min_s=100, max_s=100, long_minutes=(), seed=1)

    assert estimate_bytes(plan, bitrate_kbps=128) == pytest.approx(100 * 16000, rel=0.05)


def test_default_estimate_is_about_one_gigabyte() -> None:
    gigabytes = estimate_bytes(plan_library(), bitrate_kbps=128) / 1e9

    assert 0.7 < gigabytes < 1.3


def test_check_space_refuses_when_free_space_would_drop_below_the_reserve() -> None:
    with pytest.raises(SpaceError, match="libero"):
        check_space(10**9, free_bytes=MIN_FREE_BYTES + 5 * 10**8, max_gb=2)


def test_check_space_accepts_when_the_reserve_is_kept() -> None:
    check_space(10**9, free_bytes=MIN_FREE_BYTES + 2 * 10**9, max_gb=2)


def test_check_space_refuses_an_estimate_over_the_ceiling() -> None:
    with pytest.raises(SpaceError, match="max-gb"):
        check_space(3 * 10**9, free_bytes=10**12, max_gb=2)


def test_default_output_is_not_in_tmp() -> None:
    assert DEFAULT_OUT.parts[-2:] == ("bardloop-bench", "libreria")
    assert not str(DEFAULT_OUT).startswith("/tmp")


@pytest.fixture(scope="module")
def library(tmp_path_factory: pytest.TempPathFactory) -> Path:
    out = tmp_path_factory.mktemp("libreria")
    generate(plan_library(**TINY), out, free_bytes=lambda _: 10**12)
    return out


def test_generate_writes_artist_album_numbered_files(library: Path) -> None:
    files = sorted(p.relative_to(library).as_posix() for p in library.rglob("*") if p.is_file())

    assert len(files) == 4
    assert all(f.count("/") == 2 for f in files)
    assert all(Path(f).name[:2] in {"01", "02"} for f in files)
    assert not any(f.endswith(".part") for f in files)


def test_scan_library_finds_the_generated_tracks_with_their_tags(library: Path) -> None:
    tracks = scan_library(library)

    assert len(tracks) == 4
    first = tracks[0]
    assert first.artist == "Artista 01"
    assert first.album == "Album 01"
    assert first.track_no == 1
    assert first.title
    assert {t.track_no for t in tracks} == {1, 2}
    for track, spec in zip(tracks, plan_library(**TINY), strict=True):
        assert track.duration_s == pytest.approx(spec.duration_s, abs=0.15)


def test_generate_is_idempotent_and_skips_complete_files(library: Path) -> None:
    before = {p: p.stat().st_mtime_ns for p in library.rglob("*") if p.is_file()}

    written = generate(plan_library(**TINY), library, free_bytes=lambda _: 10**12)

    assert written == 0
    assert before == {p: p.stat().st_mtime_ns for p in library.rglob("*") if p.is_file()}


def test_generate_rewrites_a_file_left_half_done(tmp_path: Path) -> None:
    plan = plan_library(**TINY)
    generate(plan, tmp_path, free_bytes=lambda _: 10**12)
    leftover = next(tmp_path.rglob("*.mp3"))
    leftover.unlink()
    leftover.with_name(leftover.name + ".part").write_bytes(b"abc")

    written = generate(plan, tmp_path, free_bytes=lambda _: 10**12)

    assert written == 1
    assert leftover.stat().st_size > 1000
    assert not list(tmp_path.rglob("*.part"))


def test_generate_is_deterministic_in_content(tmp_path: Path) -> None:
    one, two = tmp_path / "uno", tmp_path / "due"
    for out in (one, two):
        generate(plan_library(**TINY), out, free_bytes=lambda _: 10**12)

    names = sorted(p.relative_to(one) for p in one.rglob("*.mp3"))
    assert names == sorted(p.relative_to(two) for p in two.rglob("*.mp3"))
    assert all((one / n).read_bytes() == (two / n).read_bytes() for n in names)


def test_main_runs_the_small_library_and_reports_the_estimate(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    niceness: list[int] = []
    monkeypatch.setattr("os.nice", niceness.append, raising=False)  # non su Windows
    args = ["--album", "1", "--brani", "1", "--durata-min", "2", "--durata-max", "2"]
    code = main([*args, "--lunghi", "", "--uscita", str(tmp_path)], lambda _: 10**12)

    assert code == 0
    assert len(list(tmp_path.rglob("*.mp3"))) == 1
    assert "stima" in capsys.readouterr().out
    assert niceness == [10]

"""La cache dei WAV ha un tetto: superato, si tolgono i meno usati di recente (LRU), mai quelli
in uso. Decoder finto, file piccoli, tetto in byte."""

from __future__ import annotations

import logging
import os
import time
from collections.abc import Callable
from pathlib import Path

import pytest

from lettore.domain.track import Track
from lettore.library.cache import DEFAULT_CACHE_LIMIT_BYTES, WavCache
from tests.library.test_decode import FakeDecoder
from tests.library.test_library import write_wav

FRAMES = 1000
WAV_BYTES = 44 + FRAMES * 2 * 2  # intestazione + stereo a 16 bit


def track(name: str) -> Track:
    return Track(name, f"{name}.wav", name, "", "", 1.0)


@pytest.fixture
def library(tmp_path: Path) -> Path:
    root = tmp_path / "lib"
    for name in "abcd":
        write_wav(root / f"{name}.wav", [0] * 10)
    return root


def make_cache(
    tmp_path: Path,
    files: float,
    in_use: Callable[[], set[Path]] = set,
    rate: int = 48000,
) -> WavCache:
    """Una cache con il tetto di `files` WAV."""
    return WavCache(
        tmp_path / "cache",
        rate,
        decoder=FakeDecoder(frames=FRAMES),
        limit_bytes=int(files * WAV_BYTES),
        in_use=in_use,
    )


def age(path: Path, seconds_ago: int) -> None:
    """Ultimo uso `seconds_ago` secondi fa, senza toccare la data di modifica."""
    when = time.time_ns() - seconds_ago * 10**9
    os.utime(path, ns=(when, path.stat().st_mtime_ns))


def present(cache: WavCache, names: str) -> list[str]:
    return [n for n in names if cache.wav_path(track(n)).exists()]


def test_default_limit_is_four_gigabytes() -> None:
    assert DEFAULT_CACHE_LIMIT_BYTES == 4 * 1024**3


def test_conversion_over_the_limit_evicts_the_least_recently_used(
    tmp_path: Path, library: Path
) -> None:
    cache = make_cache(tmp_path, 2.5)
    for name, ago in (("a", 300), ("b", 200)):
        age(cache.wav_for(track(name), library), ago)

    cache.wav_for(track("c"), library)

    assert present(cache, "abc") == ["b", "c"]


def test_using_a_wav_protects_it_from_the_next_eviction(tmp_path: Path, library: Path) -> None:
    cache = make_cache(tmp_path, 2.5)
    for name, ago in (("a", 300), ("b", 200)):
        age(cache.wav_for(track(name), library), ago)

    cache.wav_for(track("a"), library)  # riusato: ora è il più recente
    cache.wav_for(track("c"), library)

    assert present(cache, "abc") == ["a", "c"]


def test_reusing_a_wav_keeps_its_modification_date(tmp_path: Path, library: Path) -> None:
    """La forma d'onda salvata vale finché il WAV non è più recente di lei."""
    cache = make_cache(tmp_path, 5)
    wav = cache.wav_for(track("a"), library)
    mtime = wav.stat().st_mtime_ns

    cache.wav_for(track("a"), library)

    assert wav.stat().st_mtime_ns == mtime


def test_a_wav_in_use_is_never_evicted(tmp_path: Path, library: Path) -> None:
    in_use = {tmp_path / "cache" / "48000" / "a.wav"}
    cache = make_cache(tmp_path, 2.5, in_use=lambda: in_use)
    for name, ago in (("a", 300), ("b", 200)):
        age(cache.wav_for(track(name), library), ago)

    cache.wav_for(track("c"), library)

    assert present(cache, "abc") == ["a", "c"]


def test_the_wav_just_converted_is_kept_even_if_it_alone_exceeds_the_limit(
    tmp_path: Path, library: Path
) -> None:
    cache = make_cache(tmp_path, 0.5)

    cache.wav_for(track("a"), library)

    assert present(cache, "a") == ["a"]


def test_partial_conversions_and_soundboard_copies_are_left_alone(
    tmp_path: Path, library: Path
) -> None:
    cache = make_cache(tmp_path, 1.5)
    partial = cache.directory / "x.abc.parziale.wav"
    sound = cache.directory / "soundboard" / "0123456789abcdef.wav"
    for extra in (partial, sound):
        extra.parent.mkdir(parents=True, exist_ok=True)
        extra.write_bytes(b"\0" * WAV_BYTES * 3)
        age(extra, 1000)
    age(cache.wav_for(track("a"), library), 300)

    cache.wav_for(track("b"), library)

    assert partial.exists() and sound.exists()
    assert present(cache, "ab") == ["b"]


def test_wavs_of_other_sample_rates_count_and_go_first(tmp_path: Path, library: Path) -> None:
    other = make_cache(tmp_path, 10, rate=44100)
    age(other.wav_for(track("a"), library), 1000)
    cache = make_cache(tmp_path, 2.5)
    age(cache.wav_for(track("b"), library), 300)

    cache.wav_for(track("c"), library)

    assert present(other, "a") == []
    assert present(cache, "bc") == ["b", "c"]


def test_eviction_is_logged(
    tmp_path: Path, library: Path, caplog: pytest.LogCaptureFixture
) -> None:
    cache = make_cache(tmp_path, 1.5)
    age(cache.wav_for(track("a"), library), 300)
    caplog.set_level(logging.INFO, logger="lettore.library.cache")

    cache.wav_for(track("b"), library)

    [line] = [r.getMessage() for r in caplog.records if "eliminat" in r.getMessage()]
    assert "a.wav" in line


def test_a_wav_that_cannot_be_deleted_does_not_break_the_conversion(
    tmp_path: Path, library: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    cache = make_cache(tmp_path, 1.5)
    age(cache.wav_for(track("a"), library), 300)

    def refuse(self: Path, missing_ok: bool = False) -> None:
        raise PermissionError("file aperto")

    monkeypatch.setattr(Path, "unlink", refuse)

    assert cache.wav_for(track("b"), library).exists()

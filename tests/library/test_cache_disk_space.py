"""La cache dei WAV non deve riempire il disco: il tetto scende con lo spazio libero, prima di
convertire si fa posto, e un disco pieno è un `ConversionError` chiaro, senza parziali.
Disco finto (`disk_usage` iniettato), decoder finto: nessun disco vero pieno."""

from __future__ import annotations

import errno
from collections.abc import Callable
from pathlib import Path
from typing import NamedTuple

import pytest

from lettore.domain.track import Track
from lettore.library.cache import (
    CACHE_MIN_FREE_BYTES,
    DEFAULT_CACHE_LIMIT_BYTES,
    PARTIAL_SUFFIX,
    WavCache,
)
from lettore.library.decode import ConversionError
from tests.library.test_cache_limit import age
from tests.library.test_decode import FakeDecoder
from tests.library.test_library import write_wav

RATE = 48000
FRAMES = 24000  # mezzo secondo a 48 kHz
WAV_BYTES = 44 + FRAMES * 2 * 2
RESERVE = 100_000  # spazio da lasciare libero, nei test
DISK = 1_000_000


class Usage(NamedTuple):
    total: int
    used: int
    free: int


class FakeDisk:
    """Un disco di `total` byte: `outside` sono i byte di altri programmi; la cache occupa
    ciò che ha davvero scritto nella sua cartella, così eliminare un WAV libera spazio."""

    def __init__(self, root: Path, total: int, free_when_empty: int) -> None:
        self.root = root
        self.total = total
        self.outside = total - free_when_empty

    def __call__(self, path: Path) -> Usage:
        cached = sum(f.stat().st_size for f in self.root.rglob("*") if f.is_file())
        used = self.outside + cached
        return Usage(self.total, used, self.total - used)


def track(name: str) -> Track:
    return Track(name, f"{name}.wav", name, "", "", 0.5)  # 0,5 s: WAV_BYTES a 48 kHz


@pytest.fixture
def library(tmp_path: Path) -> Path:
    root = tmp_path / "lib"
    for name in "abcd":
        write_wav(root / f"{name}.wav", [0] * 10)
    return root


def make_cache(
    tmp_path: Path,
    free_when_empty: int,
    decoder: object | None = None,
    in_use: Callable[[], set[Path]] = set,
    limit_bytes: int = DEFAULT_CACHE_LIMIT_BYTES,
) -> tuple[WavCache, FakeDisk]:
    root = tmp_path / "cache"
    disk = FakeDisk(root, DISK, free_when_empty)
    cache = WavCache(
        root,
        RATE,
        decoder=decoder or FakeDecoder(frames=FRAMES),  # type: ignore[arg-type]
        limit_bytes=limit_bytes,
        in_use=in_use,
        disk_usage=disk,
        min_free_bytes=RESERVE,
    )
    return cache, disk


def present(cache: WavCache, names: str) -> list[str]:
    return [n for n in names if cache.wav_path(track(n)).exists()]


def leftovers(cache: WavCache) -> list[Path]:
    return sorted(cache.directory.glob(f"*{PARTIAL_SUFFIX}")) if cache.directory.exists() else []


def test_default_reserve_is_one_gigabyte() -> None:
    assert CACHE_MIN_FREE_BYTES == 1024**3


def test_effective_limit_is_the_configured_one_when_the_disk_has_room(tmp_path: Path) -> None:
    cache, _ = make_cache(tmp_path, free_when_empty=900_000, limit_bytes=300_000)

    assert cache.effective_limit_bytes() == 300_000


def test_effective_limit_shrinks_with_the_free_space_of_the_disk(tmp_path: Path) -> None:
    cache, _ = make_cache(tmp_path, free_when_empty=300_000, limit_bytes=10**9)

    assert cache.effective_limit_bytes() == 300_000 - RESERVE


def test_effective_limit_counts_what_the_cache_already_holds(tmp_path: Path, library: Path) -> None:
    """I WAV già in cache sono spazio che la cache può tenere: il tetto non cala se li scrive."""
    cache, _ = make_cache(tmp_path, free_when_empty=300_000, limit_bytes=10**9)
    cache.wav_for(track("a"), library)

    assert cache.effective_limit_bytes() == 300_000 - RESERVE


def test_effective_limit_is_zero_when_the_disk_is_below_the_reserve(tmp_path: Path) -> None:
    cache, _ = make_cache(tmp_path, free_when_empty=RESERVE // 2)

    assert cache.effective_limit_bytes() == 0


def test_low_free_space_evicts_the_least_recently_used_before_converting(
    tmp_path: Path, library: Path
) -> None:
    cache, _ = make_cache(tmp_path, free_when_empty=340_000)  # due WAV sì, il terzo no
    for name, ago in (("a", 300), ("b", 200)):
        age(cache.wav_for(track(name), library), ago)

    cache.wav_for(track("c"), library)

    assert present(cache, "abc") == ["b", "c"]


def test_the_eviction_before_conversion_frees_only_what_is_needed(
    tmp_path: Path, library: Path
) -> None:
    cache, _ = make_cache(tmp_path, free_when_empty=450_000)
    for name, ago in (("a", 300), ("b", 200)):
        age(cache.wav_for(track(name), library), ago)

    cache.wav_for(track("c"), library)

    assert present(cache, "abc") == ["a", "b", "c"]


def test_not_enough_space_even_after_eviction_is_a_clear_error_without_partials(
    tmp_path: Path, library: Path
) -> None:
    decoder = FakeDecoder(frames=FRAMES)
    cache, _ = make_cache(tmp_path, free_when_empty=RESERVE + WAV_BYTES // 2, decoder=decoder)

    with pytest.raises(ConversionError, match="spazio su disco insufficiente"):
        cache.wav_for(track("a"), library)

    assert decoder.calls == []
    assert present(cache, "a") == []
    assert leftovers(cache) == []


def test_wavs_in_use_are_not_evicted_to_make_room(tmp_path: Path, library: Path) -> None:
    in_use = {tmp_path / "cache" / str(RATE) / "a.wav"}
    cache, _ = make_cache(tmp_path, free_when_empty=340_000, in_use=lambda: in_use)
    for name, ago in (("a", 300), ("b", 200)):
        age(cache.wav_for(track(name), library), ago)

    cache.wav_for(track("c"), library)

    assert present(cache, "abc") == ["a", "c"]


def test_when_everything_is_in_use_the_error_leaves_the_cache_untouched(
    tmp_path: Path, library: Path
) -> None:
    in_use = {tmp_path / "cache" / str(RATE) / f"{n}.wav" for n in "ab"}
    decoder = FakeDecoder(frames=FRAMES)
    cache, _ = make_cache(tmp_path, free_when_empty=340_000, decoder=decoder, in_use=lambda: in_use)
    for name, ago in (("a", 300), ("b", 200)):
        age(cache.wav_for(track(name), library), ago)
    calls = len(decoder.calls)

    with pytest.raises(ConversionError, match="spazio su disco insufficiente"):
        cache.wav_for(track("c"), library)

    assert present(cache, "abc") == ["a", "b"]
    assert len(decoder.calls) == calls
    assert leftovers(cache) == []


def test_a_wav_already_in_cache_is_served_even_when_the_disk_is_full(
    tmp_path: Path, library: Path
) -> None:
    cache, disk = make_cache(tmp_path, free_when_empty=340_000)
    cache.wav_for(track("a"), library)
    disk.outside += 10**9  # il disco si riempie

    assert cache.wav_for(track("a"), library).exists()


class FullDiskDecoder:
    """Scrive un po' del WAV e poi il disco si riempie."""

    def __init__(self, error: Callable[[], BaseException]) -> None:
        self.error = error

    def to_wav(self, source: Path, target: Path, rate: int, channels: int) -> None:
        target.write_bytes(b"RIFF" + b"\0" * 1000)
        raise self.error()


def _enospc() -> OSError:
    return OSError(errno.ENOSPC, "No space left on device")


def _wrapped_enospc() -> ConversionError:
    """Come i decoder: l'`OSError` del disco diventa un `ConversionError` con la causa."""
    error = ConversionError("a.wav: [Errno 28] No space left on device")
    error.__cause__ = _enospc()
    return error


@pytest.mark.parametrize("make_error", [_enospc, _wrapped_enospc])
def test_a_full_disk_during_the_write_is_the_same_clear_error_without_partials(
    tmp_path: Path, library: Path, make_error: Callable[[], BaseException]
) -> None:
    cache, _ = make_cache(tmp_path, free_when_empty=900_000, decoder=FullDiskDecoder(make_error))

    with pytest.raises(ConversionError, match="spazio su disco insufficiente"):
        cache.wav_for(track("a"), library)

    assert present(cache, "a") == []
    assert leftovers(cache) == []


def test_an_opaque_write_error_with_the_disk_now_full_is_reported_as_full_disk(
    tmp_path: Path, library: Path
) -> None:
    """libsndfile dice solo «System error»: se il disco è sotto la riserva è la causa."""
    holder: list[FakeDisk] = []

    def error() -> BaseException:
        holder[0].outside += 900_000  # altri programmi hanno preso lo spazio
        return ConversionError("a.wav: System error.")

    cache, disk = make_cache(tmp_path, free_when_empty=900_000, decoder=FullDiskDecoder(error))
    holder.append(disk)

    with pytest.raises(ConversionError, match="spazio su disco insufficiente"):
        cache.wav_for(track("a"), library)

    assert leftovers(cache) == []


def test_an_unrelated_conversion_error_keeps_its_message(tmp_path: Path, library: Path) -> None:
    cache, _ = make_cache(
        tmp_path,
        free_when_empty=900_000,
        decoder=FullDiskDecoder(lambda: ConversionError("a.wav: file corrotto")),
    )

    with pytest.raises(ConversionError, match="file corrotto"):
        cache.wav_for(track("a"), library)

    assert leftovers(cache) == []


def test_a_full_disk_while_converting_a_soundboard_sound_is_the_same_error(
    tmp_path: Path,
) -> None:
    sound = tmp_path / "suoni" / "s.wav"
    write_wav(sound, [0] * 10)
    cache, _ = make_cache(tmp_path, free_when_empty=900_000, decoder=FullDiskDecoder(_enospc))

    with pytest.raises(ConversionError, match="spazio su disco insufficiente"):
        cache.sound_wav_for(sound)

    assert not list((cache.directory / "soundboard").glob("*.wav"))


def test_an_unreadable_disk_usage_falls_back_to_the_configured_limit(
    tmp_path: Path, library: Path
) -> None:
    def broken(path: Path) -> Usage:
        raise OSError("volume non raggiungibile")

    cache = WavCache(
        tmp_path / "cache",
        RATE,
        decoder=FakeDecoder(frames=FRAMES),
        limit_bytes=123_456,
        disk_usage=broken,
    )

    assert cache.effective_limit_bytes() == 123_456
    assert cache.wav_for(track("a"), library).exists()


def test_default_disk_usage_is_the_real_one(tmp_path: Path, library: Path) -> None:
    """Senza iniezione la cache legge il disco vero: la conversione normale funziona."""
    cache = WavCache(tmp_path / "cache", RATE, decoder=FakeDecoder(frames=FRAMES))

    assert 0 <= cache.effective_limit_bytes() <= DEFAULT_CACHE_LIMIT_BYTES
    assert cache.wav_for(track("a"), library).exists()

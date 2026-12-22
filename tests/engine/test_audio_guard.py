"""Il guardiano delle prove con audio vero: ferma tutto se `coreaudiod` cresce troppo o se la prova
supera il suo tempo. Il 2026-12-05 `coreaudiod` è arrivato a 11,5 GB durante una prova in
BlackHole e il Mac si è riavviato (watchdog)."""

from __future__ import annotations

import threading
from collections.abc import Callable, Iterator

import pytest

from tests.engine.audio_guard import AudioGuard, AudioGuardTripped, parse_rss_bytes

GB = 1024**3


def test_parse_rss_bytes_reads_kilobytes_from_ps() -> None:
    assert parse_rss_bytes("  11534336\n") == 11534336 * 1024


def test_parse_rss_bytes_without_a_process_is_none() -> None:
    assert parse_rss_bytes("") is None


def readings(values: list[int | None], done: threading.Event) -> Callable[[], int | None]:
    """Restituisce i valori in ordine, poi ripete l'ultimo e segnala `done`."""
    it: Iterator[int | None] = iter(values)
    last: list[int | None] = [None]

    def read() -> int | None:
        try:
            last[0] = next(it)
        except StopIteration:
            done.set()
        return last[0]

    return read


def test_audio_guard_when_coreaudiod_grows_past_the_limit_kills_and_raises() -> None:
    tripped = threading.Event()
    done = threading.Event()
    guard = AudioGuard(
        max_growth_bytes=GB,
        max_seconds=60,
        on_trip=tripped.set,
        read_rss=readings([100 * 2**20, 600 * 2**20, 100 * 2**20 + GB + 1], done),
        interval=0.01,
    )
    with pytest.raises(AudioGuardTripped, match="coreaudiod"), guard:
        assert tripped.wait(2)
    assert guard.peak_growth_bytes > GB


def test_audio_guard_when_the_run_is_too_long_kills_and_raises() -> None:
    tripped = threading.Event()
    guard = AudioGuard(
        max_growth_bytes=GB,
        max_seconds=0.05,
        on_trip=tripped.set,
        read_rss=lambda: 100 * 2**20,
        interval=0.01,
    )
    with pytest.raises(AudioGuardTripped, match="tempo"), guard:
        assert tripped.wait(2)


def test_audio_guard_with_stable_memory_lets_the_run_finish() -> None:
    trips: list[None] = []
    done = threading.Event()
    guard = AudioGuard(
        max_growth_bytes=GB,
        max_seconds=60,
        on_trip=lambda: trips.append(None),
        read_rss=readings([100 * 2**20, 150 * 2**20, 120 * 2**20], done),
        interval=0.01,
    )
    with guard:
        assert done.wait(2)
    assert trips == []
    assert guard.peak_growth_bytes == 50 * 2**20


def test_audio_guard_without_coreaudiod_still_enforces_the_deadline() -> None:
    tripped = threading.Event()
    guard = AudioGuard(
        max_growth_bytes=GB,
        max_seconds=0.05,
        on_trip=tripped.set,
        read_rss=lambda: None,
        interval=0.01,
    )
    with pytest.raises(AudioGuardTripped, match="tempo"), guard:
        assert tripped.wait(2)


def test_audio_guard_keeps_the_error_of_the_run_when_it_trips() -> None:
    """Se la prova fallisce perché il guardiano ha ucciso Pd, l'errore dice il motivo vero."""
    tripped = threading.Event()
    guard = AudioGuard(
        max_growth_bytes=GB,
        max_seconds=0.05,
        on_trip=tripped.set,
        read_rss=lambda: None,
        interval=0.01,
    )
    with pytest.raises(AudioGuardTripped) as error, guard:
        assert tripped.wait(2)
        raise RuntimeError("il registratore non ha scritto «registrazione: finita»")
    assert isinstance(error.value.__cause__, RuntimeError)

"""Il registro di ogni conversione dice quanto è durata, con quale decodificatore e quante
conversioni giravano insieme: serve a capire un Play lento su Windows senza rifare la prova."""

from __future__ import annotations

import logging
import threading
from collections.abc import Iterator
from pathlib import Path

import pytest

from lettore.domain.track import Track
from lettore.library.cache import WavCache
from lettore.library.decode import RoutingDecoder
from tests.library.test_decode import FakeDecoder
from tests.library.test_library import write_wav


class ClockOf:
    """Un orologio che restituisce i tempi dati, uno a ogni lettura."""

    def __init__(self, *times: float) -> None:
        self._times: Iterator[float] = iter(times)

    def __call__(self) -> float:
        return next(self._times)


class SoundfileLike(FakeDecoder):
    extensions = frozenset({".wav", ".flac"})


class PyAVLike(FakeDecoder):
    extensions = frozenset({".m4a"})


def messages(caplog: pytest.LogCaptureFixture) -> list[str]:
    return [r.getMessage() for r in caplog.records if r.getMessage().startswith("convertito")]


def test_conversion_log_has_duration_and_decoder(
    tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    root = tmp_path / "lib"
    write_wav(root / "a.wav", [0] * 10)
    cache = WavCache(tmp_path / "cache", 48000, decoder=FakeDecoder(), clock=ClockOf(10.0, 12.5))
    caplog.set_level(logging.INFO, logger="lettore.library.cache")

    cache.wav_for(Track("a", "a.wav", "a", "", "", 1.0), root)

    [line] = messages(caplog)
    assert "in 2.50 s" in line
    assert "FakeDecoder" in line
    assert "1 conversioni" in line


def test_conversion_log_names_the_decoder_that_routing_picked(
    tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    root = tmp_path / "lib"
    write_wav(root / "a.wav", [0] * 10)
    (root / "b.m4a").write_bytes(b"x")
    routing = RoutingDecoder([SoundfileLike(), PyAVLike()])
    cache = WavCache(tmp_path / "cache", 48000, decoder=routing)
    caplog.set_level(logging.INFO, logger="lettore.library.cache")

    cache.wav_for(Track("a", "a.wav", "a", "", "", 1.0), root)
    cache.wav_for(Track("b", "b.m4a", "b", "", "", 1.0), root)

    first, second = messages(caplog)
    assert "SoundfileLike" in first
    assert "PyAVLike" in second


def test_conversion_log_counts_the_conversions_running_together(
    tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    root = tmp_path / "lib"
    write_wav(root / "a.wav", [0] * 10)
    write_wav(root / "b.wav", [0] * 10)
    first_started, second_done = threading.Event(), threading.Event()

    class Interleaved(FakeDecoder):
        def to_wav(self, source: Path, target: Path, rate: int, channels: int) -> None:
            if source.name == "a.wav":
                first_started.set()
                assert second_done.wait(5)
            super().to_wav(source, target, rate, channels)

    cache = WavCache(tmp_path / "cache", 48000, decoder=Interleaved())
    caplog.set_level(logging.INFO, logger="lettore.library.cache")
    worker = threading.Thread(
        target=cache.wav_for, args=(Track("a", "a.wav", "a", "", "", 1.0), root)
    )
    worker.start()
    assert first_started.wait(5)

    cache.wav_for(Track("b", "b.wav", "b", "", "", 1.0), root)
    second_done.set()
    worker.join(5)

    by_name = {m.split()[1]: m for m in messages(caplog)}
    assert "2 conversioni" in by_name["b.wav"]
    assert "2 conversioni" in by_name["a.wav"]  # ha visto l'altra partire mentre girava

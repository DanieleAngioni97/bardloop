"""Il tetto della cache non tocca i WAV che il lettore sta usando: quelli sui deck, quello in
arrivo e i prossimi brani già programmati. Un tetto di 1 byte li metterebbe tutti fuori."""

from __future__ import annotations

import os
import time
from typing import Any

import pytest

from lettore.config import Paths

from .conftest import Harness, write_wav


@pytest.fixture
def library(paths: Paths) -> list[str]:
    write_wav(paths.library / "Album" / "Terzo.wav", 1.0)
    write_wav(paths.library / "Album" / "Quarto.wav", 1.0)
    return ["album-senza-scheda", "album-con-scheda", "album-terzo", "album-quarto"]


def service_of(api: Harness) -> Any:
    return api.client.app.state.service  # type: ignore[attr-defined]


def test_eviction_spares_the_playing_track_and_the_prefetched_ones(
    library: list[str], api: Harness
) -> None:
    service = service_of(api)
    service.cache.limit_bytes = 1
    stale = service.cache.directory / "vecchio.wav"
    stale.parent.mkdir(parents=True, exist_ok=True)
    stale.write_bytes(b"\0" * 100)
    old = time.time_ns() - 1000 * 10**9
    os.utime(stale, ns=(old, stale.stat().st_mtime_ns))

    api.act("suona-coda", {"ids": library, "indice": 0})
    api.wait(lambda s: not service._prefetch_pending)

    assert not stale.exists()
    for track_id in library[:3]:
        assert service.cache.wav_path(service.tracks[track_id]).exists()


def test_the_cache_rebuilt_for_a_new_rate_keeps_the_protection(api: Harness) -> None:
    service = service_of(api)

    service._rescale_to(44100)

    assert service.cache.rate == 44100
    assert service.cache._in_use == service._wavs_in_use

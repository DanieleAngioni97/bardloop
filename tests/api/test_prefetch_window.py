"""La conversione anticipata riguarda solo i prossimi brani della coda (`PREFETCH_AHEAD`), non
tutta: una playlist da 450 brani non deve riempire il disco di WAV (35 MB l'uno) e occupare la
CPU per ore. Si riprogramma quando cambia il brano o la coda."""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest

from lettore.api.service import PREFETCH_AHEAD
from lettore.config import Paths
from lettore.domain.track import Track

from .conftest import Harness, write_wav


@pytest.fixture
def library(paths: Paths) -> list[str]:
    write_wav(paths.library / "Album" / "Terzo.wav", 1.0)
    write_wav(paths.library / "Album" / "Quarto.wav", 1.0)
    return ["album-senza-scheda", "album-con-scheda", "album-terzo", "album-quarto"]


def service_of(api: Harness) -> Any:
    return api.client.app.state.service  # type: ignore[attr-defined]


def record_conversions(api: Harness) -> list[str]:
    service = service_of(api)
    started: list[str] = []
    real: Callable[[Track, Path], Path] = service.cache.wav_for

    def wav_for(track: Track, library: Path) -> Path:
        started.append(track.id)
        return real(track, library)

    service.cache.wav_for = wav_for
    return started


def unique(ids: list[str]) -> list[str]:
    """Gli id nell'ordine d'inizio, una volta sola: rivedere un WAV già pronto non converte."""
    return list(dict.fromkeys(ids))


def settle(api: Harness) -> None:
    """Le conversioni anticipate programmate sono finite."""
    service = service_of(api)
    api.wait(lambda s: not service._prefetch_pending)


def test_prefetch_covers_the_next_two_tracks_only() -> None:
    assert PREFETCH_AHEAD == 2


def test_playing_a_queue_converts_only_the_next_two_tracks(
    library: list[str], api: Harness
) -> None:
    started = record_conversions(api)

    api.act("suona-coda", {"ids": library, "indice": 0})
    settle(api)

    assert unique(started) == library[:3]


def test_queue_positions_before_the_current_track_are_not_converted(
    library: list[str], api: Harness
) -> None:
    started = record_conversions(api)

    api.act("suona-coda", {"ids": library, "indice": 2})
    settle(api)

    assert unique(started) == [library[2], library[3]]


def test_changing_track_moves_the_window_forward(library: list[str], api: Harness) -> None:
    started = record_conversions(api)
    api.act("suona-coda", {"ids": library, "indice": 0})
    settle(api)
    assert library[3] not in started

    api.act("successivo")
    api.wait(lambda s: s["indice_coda"] == 1)
    settle(api)

    assert unique(started)[-1] == library[3]


def test_enqueueing_beyond_the_window_does_not_convert(library: list[str], api: Harness) -> None:
    started = record_conversions(api)
    api.act("suona-coda", {"ids": library[:2], "indice": 0})
    settle(api)

    api.act("accoda", {"id": library[2]})
    api.act("accoda", {"id": library[3]})
    settle(api)

    assert unique(started) == library[:3]


def test_a_new_queue_replaces_the_window(library: list[str], api: Harness) -> None:
    started = record_conversions(api)
    api.act("suona-coda", {"ids": library[:2], "indice": 0})
    settle(api)

    api.act("suona-coda", {"ids": library[2:], "indice": 0})
    settle(api)

    assert unique(started) == library

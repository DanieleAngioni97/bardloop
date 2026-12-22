"""Le conversioni MP3 → WAV: il brano da suonare si converte subito; quelle anticipate degli
altri brani della coda girano una alla volta, in sottofondo, e non lo ritardano. Su Windows la
conversione è lenta e dieci insieme saturavano la CPU: il brano scelto partiva dopo 45 s."""

from __future__ import annotations

import threading
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest

from lettore.config import Paths
from lettore.domain.track import Track
from lettore.engine import protocol as p

from .conftest import Harness, write_wav


class SlowCache:
    """Avvolge `WavCache.wav_for`: registra l'ordine d'inizio e quante conversioni in
    sottofondo girano insieme; `gate` fa aspettare i brani non scelti, `pause_s` simula un
    decoder lento."""

    def __init__(self, real: Callable[[Track, Path], Path], chosen: str) -> None:
        self.real = real
        self.chosen = chosen
        self.lock = threading.Lock()
        self.started: list[str] = []
        self.active: set[str] = set()
        self.max_background = 0
        self.gate = threading.Event()
        self.gate.set()
        self.pause_s = 0.0

    def wav_for(self, track: Track, library: Path) -> Path:
        background = track.id != self.chosen
        with self.lock:
            self.started.append(track.id)
            self.active.add(track.id)
            if background:
                self.max_background = max(self.max_background, len(self.active - {self.chosen}))
        try:
            if background:
                self.gate.wait(5)
                threading.Event().wait(self.pause_s)
            return self.real(track, library)
        finally:
            with self.lock:
                self.active.discard(track.id)


@pytest.fixture
def library(paths: Paths) -> list[str]:
    write_wav(paths.library / "Album" / "Terzo.wav", 1.0)
    write_wav(paths.library / "Album" / "Quarto.wav", 1.0)
    return ["album-senza-scheda", "album-con-scheda", "album-terzo", "album-quarto"]


def service_of(api: Harness) -> Any:
    return api.client.app.state.service  # type: ignore[attr-defined]


def install(api: Harness, chosen: str) -> SlowCache:
    service = service_of(api)
    slow = SlowCache(service.cache.wav_for, chosen)
    service.cache.wav_for = slow.wav_for
    return slow


def loads(api: Harness) -> list[p.Load]:
    return [c for c in api.engine.sent if isinstance(c, p.Load)]


def play_queue(api: Harness, ids: list[str], index: int) -> None:
    api.act("suona-coda", {"ids": ids, "indice": index})


def wait_all_converted(api: Harness, ids: list[str]) -> None:
    service = service_of(api)
    api.wait(lambda s: all(service.cache.wav_path(service.tracks[i]).exists() for i in ids))


def test_chosen_track_converts_first_not_in_queue_order(library: list[str], api: Harness) -> None:
    slow = install(api, library[2])

    play_queue(api, library, 2)
    api.wait(lambda s: s["trasporto"] == "caricamento")

    assert slow.started[0] == library[2]


def test_chosen_track_loads_while_the_others_are_still_converting(
    library: list[str], api: Harness
) -> None:
    slow = install(api, library[3])
    slow.gate.clear()
    try:
        play_queue(api, library, 3)
        api.wait(lambda s: s["trasporto"] == "caricamento")

        assert [load.path.stem for load in loads(api)] == [library[3]]
    finally:
        slow.gate.set()


def test_background_conversions_run_one_at_a_time(library: list[str], api: Harness) -> None:
    slow = install(api, library[0])
    slow.pause_s = 0.05

    play_queue(api, library, 0)
    wait_all_converted(api, library[:3])

    assert set(slow.started) == set(library[:3])
    assert slow.max_background == 1


def test_new_queue_drops_the_stale_background_conversions(library: list[str], api: Harness) -> None:
    """Scegliendo un altro album, le conversioni anticipate rimaste del vecchio non passano
    davanti al brano successivo del nuovo."""
    slow = install(api, library[0])
    slow.gate.clear()
    service = service_of(api)
    try:
        play_queue(api, library, 0)
        # il worker è fermo sul primo brano anticipato; gli altri due aspettano in coda
        api.wait(lambda s: library[1] in slow.started)

        play_queue(api, [library[0]], 0)
    finally:
        slow.gate.set()
    api.wait(lambda s: not service._prefetch_pending)

    assert library[2] not in slow.started
    assert library[3] not in slow.started

"""Le conversioni anticipate non devono rubare CPU al brano che si sta per suonare: girano con
priorità di thread più bassa (su Windows) e non partono mentre ne gira una per il brano scelto.
Decoder e priorità sono finti: nessun suono, nessuna chiamata a Windows."""

from __future__ import annotations

import threading
import time
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from pathlib import Path
from typing import Any

import pytest

from lettore.config import Paths
from lettore.domain.track import Track

from .conftest import Harness, write_wav

THREAD = threading.local()


@contextmanager
def fake_lowered_priority() -> Iterator[None]:
    THREAD.lowered = True
    try:
        yield
    finally:
        THREAD.lowered = False


class Recorder:
    """Avvolge `WavCache.wav_for`: ricorda in che ordine partono le conversioni e se il loro
    thread aveva la priorità bassa; `hold` ferma quelle degli id indicati finché non si libera."""

    def __init__(self, real: Callable[[Track, Path], Path]) -> None:
        self.real = real
        self.started: list[str] = []
        self.lowered: dict[str, bool] = {}
        self.hold: dict[str, threading.Event] = {}

    def wav_for(self, track: Track, library: Path) -> Path:
        self.started.append(track.id)
        self.lowered[track.id] = getattr(THREAD, "lowered", False)
        gate = self.hold.get(track.id)
        if gate is not None:
            assert gate.wait(5)
        return self.real(track, library)


@pytest.fixture
def library(paths: Paths) -> list[str]:
    write_wav(paths.library / "Album" / "Terzo.wav", 1.0)
    write_wav(paths.library / "Album" / "Quarto.wav", 1.0)
    return ["album-senza-scheda", "album-con-scheda", "album-terzo", "album-quarto"]


@pytest.fixture
def recorder(api: Harness, monkeypatch: pytest.MonkeyPatch) -> Recorder:
    monkeypatch.setattr(
        "lettore.api.service.lowered_thread_priority", fake_lowered_priority, raising=True
    )
    service: Any = api.client.app.state.service  # type: ignore[attr-defined]
    recorder = Recorder(service.cache.wav_for)
    service.cache.wav_for = recorder.wav_for
    return recorder


def wait_until(condition: Callable[[], bool], timeout: float = 5.0) -> None:
    deadline = time.monotonic() + timeout
    while not condition():
        assert time.monotonic() < deadline, "condizione non raggiunta"
        time.sleep(0.01)


def test_background_conversions_run_at_a_lower_priority_than_the_chosen_track(
    library: list[str], api: Harness, recorder: Recorder
) -> None:
    api.act("suona-coda", {"ids": library, "indice": 0})
    service: Any = api.client.app.state.service  # type: ignore[attr-defined]
    api.wait(lambda s: all(service.cache.wav_path(service.tracks[i]).exists() for i in library[:3]))

    assert recorder.lowered[library[0]] is False
    assert [recorder.lowered[i] for i in library[1:3]] == [True, True]


def test_no_background_conversion_starts_while_the_chosen_track_converts(
    library: list[str], api: Harness, recorder: Recorder
) -> None:
    first, second, third, chosen = library[0], library[1], library[2], library[3]
    held, chosen_hold = threading.Event(), threading.Event()
    recorder.hold[second] = held  # la conversione anticipata in corso
    recorder.hold[chosen] = chosen_hold  # quella del brano scelto dopo
    api.act("suona-coda", {"ids": library, "indice": 0})
    wait_until(lambda: second in recorder.started)

    play = threading.Thread(target=api.act, args=("suona-brano", {"id": chosen}))
    play.start()
    try:
        wait_until(lambda: chosen in recorder.started)
        held.set()  # l'anticipata finisce: la prossima (terzo) deve aspettare il brano scelto
        time.sleep(0.3)

        assert third not in recorder.started
    finally:
        chosen_hold.set()
        held.set()
        play.join(5)
    wait_until(lambda: third in recorder.started)
    assert first in recorder.started

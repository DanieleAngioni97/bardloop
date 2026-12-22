"""Disco pieno: un brano che non si può convertire non si carica, con il motivo nel messaggio;
l'app continua a funzionare e la conversione anticipata non riprova a ogni azione.
Conversione finta (`wav_for`): nessun disco pieno, nessun suono."""

from __future__ import annotations

import threading
from collections import Counter
from pathlib import Path
from typing import Any

import pytest

from lettore.config import Paths
from lettore.domain.track import Track
from lettore.library.decode import ConversionError

from .conftest import WITH_SHEET, WITHOUT_SHEET, Harness, write_wav

DISK_FULL = "spazio su disco insufficiente per convertire il brano: libera spazio e riprova"


class FullDisk:
    """Avvolge `WavCache.wav_for`: i brani in `failing` non si convertono, gli altri sì."""

    def __init__(self, real: Any, failing: set[str]) -> None:
        self.real = real
        self.failing = failing
        self.calls: Counter[str] = Counter()
        self.lock = threading.Lock()

    def wav_for(self, track: Track, library: Path) -> Path:
        with self.lock:
            self.calls[track.id] += 1
        if track.id in self.failing:
            raise ConversionError(f"{track.path}: {DISK_FULL}")
        return self.real(track, library)


def install(api: Harness, failing: set[str]) -> FullDisk:
    service: Any = api.client.app.state.service  # type: ignore[attr-defined]
    full = FullDisk(service.cache.wav_for, failing)
    service.cache.wav_for = full.wav_for
    return full


def test_a_track_that_cannot_be_converted_fails_to_load_with_the_reason(api: Harness) -> None:
    install(api, {WITHOUT_SHEET})

    api.act("suona-brano", {"id": WITHOUT_SHEET})
    state = api.wait(lambda s: s["errore"] is not None)

    assert state["trasporto"] == "fermo"
    assert "non si carica" in state["errore"]
    assert "spazio su disco insufficiente" in state["errore"]


def test_the_app_keeps_working_after_a_disk_full_failure(api: Harness) -> None:
    install(api, {WITHOUT_SHEET})
    api.act("suona-brano", {"id": WITHOUT_SHEET})
    api.wait(lambda s: s["errore"] is not None)

    api.act("suona-brano", {"id": WITH_SHEET})  # un brano già in cache o convertibile
    state = api.wait(lambda s: s["trasporto"] == "caricamento")

    assert state["errore"] is None


@pytest.fixture
def queue(paths: Paths) -> list[str]:
    write_wav(paths.library / "Album" / "Terzo.wav", 1.0)
    write_wav(paths.library / "Album" / "Quarto.wav", 1.0)
    return ["album-senza-scheda", "album-con-scheda", "album-terzo", "album-quarto"]


def test_a_failed_background_conversion_is_not_retried_at_every_action(
    queue: list[str], api: Harness
) -> None:
    full = install(api, {queue[1], queue[2]})

    api.act("suona-coda", {"ids": queue, "indice": 0})
    api.wait(lambda s: full.calls[queue[1]] >= 1 and full.calls[queue[2]] >= 1)
    for _ in range(5):  # ogni azione passa dal ciclo che riprogramma le conversioni
        api.act("pausa")
        api.act("play")

    assert full.calls[queue[1]] == 1
    assert full.calls[queue[2]] == 1
    assert api.state()["errore"] is None  # la conversione anticipata non disturba chi ascolta

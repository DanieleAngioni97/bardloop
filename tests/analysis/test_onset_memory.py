"""Il picco di memoria dell'inviluppo non cresce con la finestra: su un PC con la RAM quasi piena
lo spettrogramma intero (frame × finestra, FFT e potenza vivi insieme) pesava centinaia di MB.
Si misura con `tracemalloc`, che numpy usa per i suoi buffer: indipendente dal sistema."""

from __future__ import annotations

import tracemalloc
from collections.abc import Callable

import numpy as np
import pytest

from lettore.analysis import onset
from lettore.analysis.onset import onset_strength
from lettore.analysis.tempo import FINE_HOP, FINE_RATE, _onset_envelope
from tests.analysis.test_characterization import noise

MB = 1024 * 1024
LIMIT_MB = 80  # prima: 700 MB (inviluppo) e 1,9 GB (onset_strength) su 60 s; ora circa 40 e 60


def traced_peak_mb(work: Callable[[], np.ndarray]) -> float:
    tracemalloc.start()
    try:
        tracemalloc.reset_peak()
        work()
        return tracemalloc.get_traced_memory()[1] / MB
    finally:
        tracemalloc.stop()


def sixty_seconds() -> np.ndarray:
    return (0.1 * noise(60 * FINE_RATE, 5)).astype(np.float32)


def test_onset_strength_of_a_minute_stays_under_the_memory_limit() -> None:
    y = sixty_seconds()

    peak = traced_peak_mb(lambda: onset_strength(y, FINE_RATE, FINE_HOP))

    assert peak < LIMIT_MB


def test_onset_envelope_of_a_minute_stays_under_the_memory_limit() -> None:
    y = sixty_seconds()

    peak = traced_peak_mb(lambda: _onset_envelope(y, FINE_RATE, FINE_HOP))

    assert peak < LIMIT_MB


def test_onset_strength_is_the_same_for_any_block_size(monkeypatch: pytest.MonkeyPatch) -> None:
    """I sotto-blocchi di frame sono un dettaglio di memoria: il risultato è identico bit a bit."""
    y = (0.1 * noise(3 * FINE_RATE, 6)).astype(np.float32)
    whole = onset_strength(y, FINE_RATE, FINE_HOP)

    for size in (2, 7, 513, 10**6):
        monkeypatch.setattr(onset, "_BLOCK_FRAMES", size)
        assert np.array_equal(onset_strength(y, FINE_RATE, FINE_HOP), whole), size

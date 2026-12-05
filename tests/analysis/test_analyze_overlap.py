"""L'inviluppo fine e la ricerca del periodo non dipendono l'uno dall'altro: `analyze` li fa
correre insieme (numpy rilascia il GIL nelle FFT e nei prodotti), con lo stesso risultato."""

from __future__ import annotations

import threading

import numpy as np
import pytest

from lettore.analysis import tempo
from lettore.analysis.tempo import COARSE_RATE, FINE_RATE, analyze
from tests.analysis.test_tempo_range import drum_loop


def test_analyze_computes_the_two_envelopes_at_the_same_time(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    real = tempo._onset_envelope
    both_started = threading.Barrier(2, timeout=2)
    overlapped: list[bool] = []

    def envelope(y: np.ndarray, rate: int, hop: int, *args: int) -> np.ndarray:
        try:
            both_started.wait()
            overlapped.append(True)
        except threading.BrokenBarrierError:
            overlapped.append(False)
        return real(y, rate, hop, *args)

    monkeypatch.setattr(tempo, "_onset_envelope", envelope)

    analyze(drum_loop(120.0, COARSE_RATE, 12), drum_loop(120.0, FINE_RATE, 12))

    assert overlapped == [True, True]


def test_analyze_overlapping_the_envelopes_keeps_the_result() -> None:
    result = analyze(drum_loop(100.0, COARSE_RATE), drum_loop(100.0, FINE_RATE))

    assert result.bpm == pytest.approx(100.0, rel=0.01)
    assert len(result.bars) >= 27

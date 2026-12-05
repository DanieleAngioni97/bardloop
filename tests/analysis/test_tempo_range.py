"""Il tempo di un brano lento (sotto 80 BPM) e di uno veloce si ritrova col suo valore, non al
doppio né a metà. Segnali sintetici: cassa, rullante e charleston generati in numpy."""

from __future__ import annotations

import numpy as np
import pytest

from lettore.analysis.tempo import COARSE_RATE, FINE_RATE, analyze

FIRST_BAR_S = 0.5


def drum_loop(bpm: float, rate: int, bars: int = 28) -> np.ndarray:
    """4/4: sul primo battito cassa e piatto forti, sul terzo una cassa leggera, sul secondo e sul
    quarto un rullante appena accennato, charleston sugli ottavi, su un fruscio leggero."""
    rng = np.random.default_rng(11)
    beat_s = 60.0 / bpm
    y = 0.003 * rng.standard_normal(int((FIRST_BAR_S + bars * 4 * beat_s + 1.0) * rate))

    def hit(when: float, sound: np.ndarray, gain: float) -> None:
        i = int(round(when * rate))
        part = y[i : i + len(sound)]
        part += gain * sound[: len(part)]

    t = np.arange(int(0.25 * rate)) / rate
    kick = np.sin(2 * np.pi * (50 + 90 * np.exp(-t / 0.03)) * t) * np.exp(-t / 0.08)
    snare = rng.standard_normal(len(t)) * np.exp(-t / 0.05)
    hat = rng.standard_normal(int(0.04 * rate)) * np.exp(-np.arange(int(0.04 * rate)) / rate / 0.01)
    for bar in range(bars):
        start = FIRST_BAR_S + bar * 4 * beat_s
        hit(start, kick, 1.0)
        hit(start, snare, 1.0)
        hit(start + 2 * beat_s, kick, 0.3)
        hit(start + beat_s, snare, 0.08)
        hit(start + 3 * beat_s, snare, 0.08)
        for eighth in range(8):
            hit(start + eighth * beat_s / 2, hat, 0.03)
    return y.astype(np.float32)


@pytest.mark.parametrize("bpm", [62.0, 65.0, 70.0, 79.0, 100.0, 150.0, 170.0])
def test_analyze_synthetic_drums_finds_the_true_tempo(bpm: float) -> None:
    result = analyze(drum_loop(bpm, COARSE_RATE), drum_loop(bpm, FINE_RATE))

    assert result.bpm == pytest.approx(bpm, rel=0.01)
    assert result.beats_per_bar == 4
    bar_s = 4 * 60.0 / bpm
    offset = (result.first_bar_s - FIRST_BAR_S + bar_s / 2) % bar_s - bar_s / 2
    assert abs(offset) < 0.03

"""Battiti e marcatori su un inviluppo sparso (m19.9.3.1): l'interpolazione parabolica di un
picco non deve mai spostare un battito di più di mezzo frame, altrimenti i battiti tornano
indietro, i confini dei tratti non crescono e il BPM di un marcatore esce negativo."""

from __future__ import annotations

import numpy as np
import pytest

from lettore.analysis.tempo_map import (
    FPS,
    RATE,
    REFINE_MAX,
    _beats,
    _refine,
    analyze_tempo_map,
)
from lettore.domain.sheet import Grid, TempoMarker

DURATION_S = 20.0
PERIOD_S = 0.5  # 120 BPM


def sparse_envelope(jitter_frames: float, seed: int = 0) -> np.ndarray:
    """Un attacco netto a ogni battito che poi decade in linea retta (appena concava), come lo
    stem di uno strumento isolato; il periodo ballerino porta la DP a scegliere frame sul
    decadimento, dove la curvatura è quasi nulla."""
    rng = np.random.default_rng(seed)
    env = np.zeros(int(DURATION_S * FPS))
    length = int(0.3 * FPS)
    x = np.arange(length)
    decay = 1 - x / length - 1e-6 * x**2
    for k in range(int(DURATION_S / PERIOD_S) - 2):
        start = int(round((k * PERIOD_S + PERIOD_S) * FPS + rng.normal(0, jitter_frames)))
        part = env[start : start + length]
        part += decay[: len(part)] * (1 + 0.2 * rng.random())
    return env


def silence() -> np.ndarray:
    return np.zeros(int(DURATION_S * RATE), dtype=np.float32)


def test_refine_on_a_straight_slope_stays_within_the_bound() -> None:
    env = np.array([0.28687, 0.27712, 0.26736])  # quasi una retta: curvatura minima, negativa
    assert abs(_refine(env, 1) - 1) <= REFINE_MAX


def test_refine_on_the_flank_of_an_attack_climbs_to_the_peak() -> None:
    """La DP sceglie spesso un frame sul fianco dell'attacco: il vertice della parabola, a pochi
    frame, è il picco."""
    x = np.arange(12, dtype=float)
    env = -((x - 6.2) ** 2)  # picco vero tra il frame 6 e il 7
    assert _refine(env, 4) == pytest.approx(6.2)


def test_refine_on_a_true_peak_interpolates_the_parabola() -> None:
    x = np.arange(5, dtype=float)
    env = -((x - 2.3) ** 2)  # picco vero tra il frame 2 e il 3
    assert _refine(env, 2) == pytest.approx(2.3)


def test_beats_on_a_sparse_envelope_never_go_backwards() -> None:
    found = _beats(silence(), 0.0, DURATION_S, 60.0 / PERIOD_S, False, envelope=sparse_envelope(2))
    assert np.all(np.diff(found.times) > 0)


def test_tempo_map_on_a_sparse_envelope_has_increasing_bars_and_positive_bpm() -> None:
    grid = Grid(first_bar_s=0.5, markers=(TempoMarker(bar=0, bpm=60.0 / PERIOD_S, beats=4),))
    found = analyze_tempo_map(silence(), grid, envelope=sparse_envelope(2))
    bars = [m.bar for m in found.grid.markers]
    assert bars == sorted(set(bars))
    assert all(m.bpm > 0 for m in found.grid.markers)

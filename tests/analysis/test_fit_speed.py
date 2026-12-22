"""La segmentazione della mappa del tempo adatta una retta o una parabola a ogni tratto possibile
(oltre 100 000 adattamenti su un brano di 6 minuti, tre quarti del tempo della mappa): deve dare
gli stessi numeri di `np.polyfit`, in una frazione del tempo."""

from __future__ import annotations

import time

import numpy as np
import pytest

from lettore.analysis.tempo_map import _fit


def fit_by_polyfit(times: np.ndarray, a: int, b: int, ramp: bool) -> tuple[float, np.ndarray]:
    """Come `_fit` prima dell'ottimizzazione: un `np.polyfit` per tratto."""
    x = np.arange(b - a + 1, dtype=float)
    y = times[a : b + 1]
    coef = np.polyfit(x, y, 2 if ramp else 1)
    residual = y - np.polyval(coef, x)
    return float(np.sum(residual**2)), coef


@pytest.fixture(scope="module")
def beats() -> np.ndarray:
    """Quattrocento battiti a 118 BPM con un po' di rumore e una rampa nella seconda metà."""
    rng = np.random.default_rng(5)
    n = np.arange(400)
    period = 60 / 118 - 2e-5 * np.clip(n - 200, 0, None)
    return 3.2 + np.cumsum(period) + rng.normal(0, 0.004, len(n))


@pytest.mark.parametrize("ramp", [False, True])
@pytest.mark.parametrize(("a", "b"), [(0, 7), (12, 44), (30, 250), (0, 399)])
def test_fit_matches_polyfit(beats: np.ndarray, a: int, b: int, ramp: bool) -> None:
    sse, coef = _fit(beats, a, b, ramp)
    expected_sse, expected_coef = fit_by_polyfit(beats, a, b, ramp)

    assert coef == pytest.approx(expected_coef, rel=1e-8, abs=1e-10)
    assert sse == pytest.approx(expected_sse, rel=1e-6, abs=1e-12)


def test_fit_on_trusted_beats_only_ignores_the_others(beats: np.ndarray) -> None:
    trusted = np.ones(len(beats), dtype=bool)
    trusted[20:23] = False
    outlier = beats.copy()
    outlier[21] += 0.2  # un battito fuori posto, non fidato: non sposta la retta

    _, coef = _fit(outlier, 0, 60, False, trusted)
    _, expected = _fit(beats, 0, 60, False, trusted)

    assert coef == pytest.approx(expected, rel=1e-9, abs=1e-10)


def test_fit_is_several_times_faster_than_polyfit(beats: np.ndarray) -> None:
    windows = [(i, i + n) for n in (4, 9, 17, 33, 64) for i in range(0, 300, 25)]

    def best_of_three(function) -> float:  # type: ignore[no-untyped-def]
        runs = []
        for _ in range(3):
            start = time.perf_counter()
            for a, b in windows:
                function(beats, a, b, False)
                function(beats, a, b, True)
            runs.append(time.perf_counter() - start)
        return min(runs)

    # confronto con polyfit sulla stessa macchina: regge anche con la CPU occupata
    assert best_of_three(_fit) < best_of_three(fit_by_polyfit) / 3

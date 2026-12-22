"""Il pettine di armoniche è il costo dell'analisi del tempo (oltre l'80 % dei secondi su un
brano di 6 minuti): deve dare lo stesso numero della definizione, in una frazione del tempo."""

from __future__ import annotations

import time

import numpy as np
import pytest

from lettore.analysis.tempo import ALL_HARMONICS, FOUR_FOUR, _comb

FRAME_RATE = 22050 / 128


def comb_by_definition(
    env: np.ndarray, times: np.ndarray, period: float, harmonics: tuple[int, ...]
) -> float:
    """Una trasformata di Fourier per armonica, come la formula del docstring di `_comb`."""
    return sum(abs(np.dot(env, np.exp(2j * np.pi * k * times / period))) for k in harmonics)


@pytest.fixture(scope="module")
def signal() -> tuple[np.ndarray, np.ndarray]:
    """Sei minuti di inviluppo (la durata dei brani lunghi) con una pulsazione a 1,97 s."""
    rng = np.random.default_rng(3)
    times = np.arange(int(360 * FRAME_RATE)) / FRAME_RATE
    env = rng.random(len(times)) + 2.0 * (np.cos(2 * np.pi * times / 1.97) > 0.9)
    return env, times


@pytest.mark.parametrize("harmonics", [ALL_HARMONICS, FOUR_FOUR, (1,)])
def test_comb_matches_the_definition(
    signal: tuple[np.ndarray, np.ndarray], harmonics: tuple[int, ...]
) -> None:
    env, times = signal

    for period in (1.31, 1.97, 3.94):
        assert _comb(env, times, period, harmonics) == pytest.approx(
            comb_by_definition(env, times, period, harmonics), rel=1e-9
        )


def test_comb_over_all_harmonics_is_several_times_faster_than_the_definition(
    signal: tuple[np.ndarray, np.ndarray],
) -> None:
    env, times = signal
    periods = 1.97 * (1 + np.arange(12) * 2e-4)

    def best_of_three(function) -> float:  # type: ignore[no-untyped-def]
        runs = []
        for _ in range(3):
            start = time.perf_counter()
            for period in periods:
                function(env, times, float(period), ALL_HARMONICS)
            runs.append(time.perf_counter() - start)
        return min(runs)

    # confronto con la definizione sulla stessa macchina: regge anche con la CPU occupata
    assert best_of_three(_comb) < best_of_three(comb_by_definition) / 3

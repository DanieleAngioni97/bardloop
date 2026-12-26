"""`copies.lag` calcola la correlazione di tutti gli spostamenti in un colpo solo: deve dare gli
stessi numeri del ciclo uno spostamento alla volta (la definizione), con la ricerca stretta del
righello e con quella larga delle battute irregolari."""

from __future__ import annotations

import numpy as np
import pytest

from lettore.analysis.copies import lag


def lag_by_loop(
    env: np.ndarray, fps: float, a: float, b: float, length: float, search_s: float
) -> tuple[float, float]:
    """La definizione: un coefficiente di correlazione per spostamento, vertice della parabola."""
    n = int(length * fps)
    ia, ib = int(round(a * fps)), int(round(b * fps))
    r = int(search_s * fps)
    x = env[ia : ia + n] - env[ia : ia + n].mean()
    best, best_c = 0, -1.0
    cs = []
    for d in range(-r, r + 1):
        y = env[ib + d : ib + d + n]
        y = y - y.mean()
        c = float(x @ y / (np.linalg.norm(x) * np.linalg.norm(y) + 1e-9))
        cs.append(c)
        if c > best_c:
            best, best_c = d, c
    k = best + r
    frac = 0.0
    if 0 < k < len(cs) - 1:
        den = cs[k - 1] - 2 * cs[k] + cs[k + 1]
        frac = 0.5 * (cs[k - 1] - cs[k + 1]) / den if den else 0.0
    return (ib + best + frac - ia) / fps, best_c


def pulse_train(length: int, period: int, seed: int) -> np.ndarray:
    """Un inviluppo di attacchi: impulsi ogni `period` campioni, più rumore."""
    rng = np.random.default_rng(seed)
    env = rng.random(length).astype(np.float32) * 0.1
    env[::period] += 1.0
    return env


@pytest.mark.parametrize("search_s", [0.12, 0.6])
def test_lag_matches_the_loop_over_shifts(search_s: float) -> None:
    fps = 100.0
    env = pulse_train(3000, period=50, seed=1)
    env[1500:1560] += pulse_train(60, period=7, seed=2)  # un tratto riconoscibile
    env[600:660] += env[1500:1560] - env[600:660]  # la sua copia, spostata di 90 campioni

    found = lag(env, fps, 15.0, 6.0, 0.6, search_s)
    expected = lag_by_loop(env, fps, 15.0, 6.0, 0.6, search_s)

    assert found[0] == pytest.approx(expected[0], abs=1e-6)
    assert found[1] == pytest.approx(expected[1], abs=1e-5)


def test_lag_outside_the_signal_is_nan_with_no_correlation() -> None:
    env = pulse_train(500, period=50, seed=3)

    d, c = lag(env, 100.0, 0.0, 4.9, 0.5, 0.6)

    assert np.isnan(d)
    assert c == 0.0

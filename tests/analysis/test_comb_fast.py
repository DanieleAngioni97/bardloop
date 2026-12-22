"""Il pettine si chiama circa 1600 volte per brano, sempre sullo stesso inviluppo: la conversione
a complesso si fa una volta, i tempi sono regolari (la fase si costruisce a blocchi, senza un
esponenziale per campione) e i blocchi stanno nella cache. Stesso numero della definizione."""

from __future__ import annotations

import time

import numpy as np
import pytest

from lettore.analysis import tempo
from lettore.analysis.tempo import ALL_HARMONICS, FOUR_FOUR, _bar_period, _comb
from tests.analysis.test_comb_speed import FRAME_RATE, comb_by_definition


@pytest.fixture(scope="module")
def signal() -> tuple[np.ndarray, np.ndarray]:
    rng = np.random.default_rng(8)
    times = np.arange(int(90 * FRAME_RATE)) / FRAME_RATE
    env = rng.random(len(times)) + 2.0 * (np.cos(2 * np.pi * times / 1.97) > 0.9)
    return env, times


@pytest.mark.parametrize("harmonics", [ALL_HARMONICS, FOUR_FOUR, (1,), (3, 5)])
def test_comb_with_a_regular_frame_rate_matches_the_definition(
    signal: tuple[np.ndarray, np.ndarray], harmonics: tuple[int, ...]
) -> None:
    env, times = signal

    for period in (1.31, 1.97, 3.94):
        found = _comb(env, times, period, harmonics, frame_rate=FRAME_RATE)

        assert found == pytest.approx(comb_by_definition(env, times, period, harmonics), rel=1e-9)


def test_comb_takes_a_complex_envelope_with_the_same_result(
    signal: tuple[np.ndarray, np.ndarray],
) -> None:
    env, times = signal

    real = _comb(env, times, 1.97, ALL_HARMONICS, frame_rate=FRAME_RATE)
    cplx = _comb(env.astype(np.complex128), times, 1.97, ALL_HARMONICS, frame_rate=FRAME_RATE)

    assert cplx == real


def test_comb_does_not_depend_on_the_block_size(
    signal: tuple[np.ndarray, np.ndarray], monkeypatch: pytest.MonkeyPatch
) -> None:
    env, times = signal
    whole = _comb(env, times, 1.97, ALL_HARMONICS, frame_rate=FRAME_RATE)

    for size in (1, 100, 4097, 10**6):
        monkeypatch.setattr(tempo, "_COMB_BLOCK", size)
        assert _comb(env, times, 1.97, ALL_HARMONICS, frame_rate=FRAME_RATE) == pytest.approx(
            whole, rel=1e-9
        )
        assert _comb(env, times, 1.97, ALL_HARMONICS) == pytest.approx(whole, rel=1e-9)


def test_bar_period_converts_the_envelope_to_complex_once(
    signal: tuple[np.ndarray, np.ndarray], monkeypatch: pytest.MonkeyPatch
) -> None:
    env, _ = signal
    seen: list[tuple[np.dtype, int]] = []
    real = tempo._comb

    def spy(env: np.ndarray, *args: object, **kwargs: object) -> float:
        seen.append((env.dtype, id(env)))
        return real(env, *args, **kwargs)  # type: ignore[arg-type]

    monkeypatch.setattr(tempo, "_comb", spy)

    _bar_period(env, 22050, 128)

    assert len(seen) > 100
    assert {dtype for dtype, _ in seen} == {np.dtype(np.complex128)}
    assert len({i for _, i in seen}) == 1


def test_comb_with_a_regular_frame_rate_is_faster_than_the_generic_path(
    signal: tuple[np.ndarray, np.ndarray],
) -> None:
    env, times = signal
    env = np.tile(env, 8)
    times = np.arange(len(env)) / FRAME_RATE
    periods = 1.97 * (1 + np.arange(12) * 2e-4)

    def best_of_three(**kwargs: float) -> float:
        runs = []
        for _ in range(3):
            start = time.perf_counter()
            for period in periods:
                _comb(env, times, float(period), ALL_HARMONICS, **kwargs)
            runs.append(time.perf_counter() - start)
        return min(runs)

    # confronto con il percorso generico sulla stessa macchina: regge anche con la CPU occupata
    assert best_of_three(frame_rate=FRAME_RATE) < best_of_three() / 1.4

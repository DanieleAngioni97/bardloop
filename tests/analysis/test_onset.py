"""Inviluppo degli attacchi e autocorrelazione con numpy, senza librosa."""

from __future__ import annotations

import numpy as np

from lettore.analysis.onset import autocorrelate, onset_strength

RATE, HOP = 22050, 128


def click_track(clicks_s: list[float], seconds: float = 3.0) -> np.ndarray:
    y = np.zeros(int(RATE * seconds), dtype=np.float32)
    burst = np.random.default_rng(0).standard_normal(256).astype(np.float32) * 0.5
    for t in clicks_s:
        start = int(t * RATE)
        y[start : start + len(burst)] += burst
    return y


def test_onset_strength_has_one_frame_per_hop() -> None:
    y = click_track([0.5])

    env = onset_strength(y, RATE, HOP)

    assert env.shape == (1 + len(y) // HOP,)
    assert env.min() >= 0


def test_onset_strength_peaks_on_the_clicks() -> None:
    clicks = [0.5, 1.25, 2.0]
    env = onset_strength(click_track(clicks), RATE, HOP)

    peaks = np.argsort(env)[-3:]
    found = sorted(round(float(p * HOP / RATE), 2) for p in peaks)
    for click, seen in zip(clicks, found, strict=True):
        assert abs(seen - click) <= 2 * HOP / RATE


def test_onset_strength_of_silence_is_zero() -> None:
    env = onset_strength(np.zeros(RATE, dtype=np.float32), RATE, HOP)

    assert not env.any()


def test_autocorrelate_matches_the_direct_sum() -> None:
    x = np.random.default_rng(1).standard_normal(500)

    expected = np.correlate(x, x, mode="full")[len(x) - 1 :]

    np.testing.assert_allclose(autocorrelate(x), expected, atol=1e-9)

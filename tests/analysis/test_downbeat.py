"""Il «uno» si sceglie per posizione nella battuta, su tutto il brano, non dall'attacco più forte.

Segnali sintetici di cui si sa tutto: ogni battito ha lo stesso clic (o uno più forte altrove),
e il «uno» si riconosce da una cassa o da un cambio d'armonia sulla linea di battuta.
"""

from __future__ import annotations

import numpy as np
import pytest

from lettore.analysis.downbeat import choose_downbeat
from lettore.analysis.tempo import COARSE_RATE, FINE_RATE, analyze

BPM = 100.0
BEAT_S = 60.0 / BPM
BAR_S = 4 * BEAT_S
FIRST_BAR_S = 0.37  # il «uno» vero, in secondi
BARS = 24
CHORDS = ((220.0, 277.2, 329.6), (196.0, 246.9, 293.7), (174.6, 220.0, 261.6))


def _click(rate: int, rng: np.random.Generator) -> np.ndarray:
    n = int(0.03 * rate)
    return rng.standard_normal(n) * np.exp(-np.arange(n) / (0.006 * rate))


def _kick(rate: int) -> np.ndarray:
    t = np.arange(int(0.2 * rate)) / rate
    return np.sin(2 * np.pi * (45 + 60 * np.exp(-t / 0.03)) * t) * np.exp(-t / 0.07)


def _put(y: np.ndarray, when: float, sound: np.ndarray, rate: int, gain: float) -> None:
    i = int(round(when * rate))
    part = y[i : i + len(sound)]
    part += gain * sound[: len(part)]


def kick_on_the_bar_line(rate: int, first: float = FIRST_BAR_S) -> np.ndarray:
    """Clic su ogni battito, il più forte sul terzo; sul «uno» una cassa e un clic più piano."""
    rng = np.random.default_rng(3)
    y = 0.002 * rng.standard_normal(int((first + BARS * BAR_S + 1.0) * rate))
    click, kick = _click(rate, rng), _kick(rate)
    for bar in range(BARS):
        start = first + bar * BAR_S
        for k in range(4):
            _put(y, start + k * BEAT_S, click, rate, 1.0 if k == 2 else 0.5)
        _put(y, start, kick, rate, 0.7)
    return y.astype(np.float32)


def chord_change_on_the_bar_line(rate: int, first: float = FIRST_BAR_S) -> np.ndarray:
    """Clic tutti uguali su ogni battito; l'accordo tenuto cambia a ogni battuta, sul «uno»."""
    rng = np.random.default_rng(5)
    n = int((first + BARS * BAR_S + 1.0) * rate)
    y = 0.002 * rng.standard_normal(n)
    click = _click(rate, rng)
    t = np.arange(n) / rate
    bar = np.floor((t - first) / BAR_S).astype(int)
    for index, chord in enumerate(CHORDS):
        tone = sum(np.sin(2 * np.pi * f * t) for f in chord) / len(chord)
        y += 0.15 * tone * ((bar % len(CHORDS)) == index) * (bar >= 0)
    for b in range(BARS * 4):
        _put(y, first + b * BEAT_S, click, rate, 0.5)
    return y.astype(np.float32)


def intro_without_the_kick(rate: int, first: float = FIRST_BAR_S) -> np.ndarray:
    """Come la cassa sul «uno», ma le prime sei battute sono solo clic: decide il resto."""
    y = kick_on_the_bar_line(rate, first)
    kick = _kick(rate)
    for bar in range(6):  # toglie la cassa dell'intro
        _put(y, first + bar * BAR_S, kick, rate, -0.7)
    return y


def _offset(found: float, first: float = FIRST_BAR_S) -> float:
    """Distanza dal «uno» vero, a meno di una battuta intera, in secondi."""
    return abs((found - first + BAR_S / 2) % BAR_S - BAR_S / 2)


@pytest.mark.parametrize("shift", [0, 1, 2, 3])
@pytest.mark.parametrize("signal", [kick_on_the_bar_line, chord_change_on_the_bar_line])
def test_choose_downbeat_finds_the_bar_line_whatever_beat_comes_first(shift: int, signal) -> None:
    """La fase del battito è nota, e il «uno» può essere uno qualunque dei quattro battiti da lì:
    è quello della cassa o del cambio d'accordo, non il battito col clic più forte."""
    first = FIRST_BAR_S + shift * BEAT_S
    y = signal(COARSE_RATE, first)

    found, confidence = choose_downbeat(y, COARSE_RATE, BAR_S, first % BEAT_S)

    assert _offset(found, first) < 0.01
    assert confidence > 1.0


def test_choose_downbeat_uses_the_whole_track_not_the_intro() -> None:
    first = FIRST_BAR_S + 2 * BEAT_S
    y = intro_without_the_kick(COARSE_RATE, first)

    found, _ = choose_downbeat(y, COARSE_RATE, BAR_S, first % BEAT_S)

    assert _offset(found, first) < 0.01


@pytest.mark.parametrize("signal", [kick_on_the_bar_line, chord_change_on_the_bar_line])
def test_analyze_picks_the_bar_line_over_the_strongest_onset(signal) -> None:
    result = analyze(signal(COARSE_RATE), signal(FINE_RATE))

    assert result.bpm == pytest.approx(BPM, rel=0.01)
    assert _offset(result.first_bar_s) < 0.03


def test_choose_downbeat_works_at_another_sample_rate() -> None:
    first = FIRST_BAR_S + BEAT_S
    y = kick_on_the_bar_line(FINE_RATE, first)

    found, _ = choose_downbeat(y, FINE_RATE, BAR_S, first % BEAT_S)

    assert _offset(found, first) < 0.01


def test_choose_downbeat_on_a_track_too_short_to_vote_keeps_the_first_beat() -> None:
    y = kick_on_the_bar_line(COARSE_RATE)[: int(2 * BAR_S * COARSE_RATE)]

    found, confidence = choose_downbeat(y, COARSE_RATE, BAR_S, 0.2)

    assert found == pytest.approx(0.2)
    assert confidence == 1.0

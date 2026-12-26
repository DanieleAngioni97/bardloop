"""L'ottava del tempo: tra T, 2T e T/2 vince quella che il brano sostiene, non quella che cade
nella finestra. Segnali sintetici di click (numpy), con accenti che rendono ambiguo il livello
metrico: un click per battito con il "uno" in rilievo, tutti uguali, o cassa e rullante."""

from __future__ import annotations

import numpy as np
import pytest

from lettore.analysis.tempo import COARSE_RATE, FINE_RATE, analyze

FIRST_BAR_S = 0.5
BARS = 28

ACCENT_ONE = (1.0, 0.4, 0.6, 0.4)  # il "uno" spicca, il terzo battito un poco
KICK_SNARE = (1.0, 0.6, 0.8, 0.6)  # cassa su 1 e 3, rullante più debole su 2 e 4
FLAT = (1.0, 1.0, 1.0, 1.0)  # nessun accento: decide solo il tempo più verosimile


def clicks(bpm: float, rate: int, accents: tuple[float, ...], eighths: float = 0.0) -> np.ndarray:
    """Un click per battito (sinusoide a 1 kHz che decade), 4/4, su un fruscio leggero; con
    `eighths` un click più debole a metà di ogni battito."""
    rng = np.random.default_rng(3)
    beat_s = 60.0 / bpm
    y = 0.003 * rng.standard_normal(int((FIRST_BAR_S + BARS * 4 * beat_s + 1.0) * rate))
    t = np.arange(int(0.05 * rate)) / rate
    sound = np.sin(2 * np.pi * 1000.0 * t) * np.exp(-t / 0.01)

    def hit(when: float, gain: float) -> None:
        i = int(round(when * rate))
        part = y[i : i + len(sound)]
        part += gain * sound[: len(part)]

    for beat in range(BARS * 4):
        start = FIRST_BAR_S + beat * beat_s
        hit(start, accents[beat % 4])
        if eighths:
            hit(start + beat_s / 2, eighths)
    return y.astype(np.float32)


def estimated_bpm(bpm: float, accents: tuple[float, ...], eighths: float = 0.0) -> float:
    result = analyze(
        clicks(bpm, COARSE_RATE, accents, eighths), clicks(bpm, FINE_RATE, accents, eighths)
    )
    return result.bpm


@pytest.mark.parametrize("bpm", [70.0, 75.0, 85.0, 150.0, 170.0])
def test_analyze_accented_bar_keeps_the_octave_of_the_bar(bpm: float) -> None:
    """Un click per battito, il "uno" in rilievo: né il doppio (140, 150, 170) né la metà."""
    assert estimated_bpm(bpm, ACCENT_ONE) == pytest.approx(bpm, rel=0.01)


@pytest.mark.parametrize("bpm", [130.0, 170.0])
def test_analyze_accented_bar_with_eighths_keeps_the_octave_of_the_bar(bpm: float) -> None:
    assert estimated_bpm(bpm, ACCENT_ONE, eighths=0.25) == pytest.approx(bpm, rel=0.01)


@pytest.mark.parametrize("bpm", [130.0, 150.0])
def test_analyze_flat_clicks_do_not_fall_to_half_tempo(bpm: float) -> None:
    """Senza accenti la battuta non si vede, ma 130 o 150 BPM sono tempi verosimili: non 65 o 75."""
    assert estimated_bpm(bpm, FLAT) == pytest.approx(bpm, rel=0.01)


@pytest.mark.parametrize("bpm", [130.0, 150.0])
def test_analyze_kick_and_snare_do_not_fall_to_half_tempo(bpm: float) -> None:
    assert estimated_bpm(bpm, KICK_SNARE) == pytest.approx(bpm, rel=0.01)


# Groove veloce: cassa su 1 e 3, rullante sul "e" del secondo e del quarto, charleston sugli ottavi.
# A 160 BPM non deve cadere a 80, che è solo la lettura a metà tempo dello stesso groove.
OFFBEAT_GROOVE = [
    (0, "kick", 1.0),
    (8, "kick", 0.7),
    (6, "snare", 0.7),
    (14, "snare", 0.7),
    *[(p, "hat", 0.25 if p % 4 == 0 else 0.12) for p in range(0, 16, 2)],
]  # (posizione in sedicesimi, strumento, guadagno)


def groove(bpm: float, rate: int, seed: int) -> np.ndarray:
    rng = np.random.default_rng(seed)
    sixteenth_s = 60.0 / bpm / 4
    y = 0.003 * rng.standard_normal(int((FIRST_BAR_S + BARS * 16 * sixteenth_s + 1.0) * rate))
    t = np.arange(int(0.12 * rate)) / rate
    noise = rng.standard_normal(len(t))
    sounds = {
        "kick": np.sin(2 * np.pi * (60 + 90 * np.exp(-t / 0.02)) * t) * np.exp(-t / 0.06),
        "snare": (0.8 * noise + np.sin(2 * np.pi * 190 * t)) * np.exp(-t / 0.05),
        "hat": noise * np.exp(-t / 0.012),
    }
    for bar in range(BARS):
        for position, instrument, gain in OFFBEAT_GROOVE:
            i = int(round((FIRST_BAR_S + (bar * 16 + position) * sixteenth_s) * rate))
            part = y[i : i + len(t)]
            part += gain * sounds[instrument][: len(part)]
    return y.astype(np.float32)


@pytest.mark.parametrize("seed", [1, 2, 3, 4])
def test_analyze_fast_drum_groove_does_not_fall_to_half_tempo(seed: int) -> None:
    result = analyze(groove(160.0, COARSE_RATE, seed), groove(160.0, FINE_RATE, seed))
    assert result.bpm == pytest.approx(160.0, rel=0.01)

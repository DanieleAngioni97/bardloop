"""Tempo, griglia, energia per battuta e sezioni suggerite (R6), col metodo di docs/brani.md.

1. Inviluppo degli attacchi (`onset.onset_strength`, lo stesso calcolo di librosa).
2. Periodo della battuta: candidati dai picchi dell'autocorrelazione tra 80 e 180 BPM in 4/4;
   vince quello la cui quarta parte è un battito vero, poi si affina con un pettine di
   armoniche (la battuta e le sue suddivisioni fino al sedicesimo).
3. Fase: si ripiega l'inviluppo fine sul battito; tra i quattro battiti il "uno" è quello con
   l'attacco più netto (inviluppo medio in ±10 ms). Il margine sul secondo dice quanto è sicuro.
4. Volume e attacchi per battuta; le sezioni cambiano dove cambiano di colpo.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass
from pathlib import Path

import numpy as np

from lettore.analysis.audio import load_mono
from lettore.analysis.onset import autocorrelate, onset_strength
from lettore.analysis.segments import suggest_changes
from lettore.domain.grid import bar_start_s
from lettore.domain.sheet import Grid, Section, Sheet, TempoMarker
from lettore.domain.track import Track

logger = logging.getLogger(__name__)

BEATS_PER_BAR = 4
MIN_BPM, MAX_BPM = 80.0, 180.0
COARSE_RATE, COARSE_HOP = 22050, 128  # inviluppo leggero per il periodo (5,8 ms)
FINE_RATE, FINE_HOP = 44100, 64  # inviluppo fine per la fase (1,45 ms), come in brani.md
ALL_HARMONICS = tuple(range(1, 17))  # la battuta e le suddivisioni fino al sedicesimo
FOUR_FOUR = (1, 2, 4, 8, 16)  # battuta, mezza battuta, battito, ottavo, sedicesimo
CANDIDATES = 4
DOWNBEAT_WINDOW_S = 0.010


@dataclass(frozen=True)
class BarStats:
    index: int
    start_s: float
    db: float  # volume medio (RMS) in dB
    onset: float  # attacchi medi, inviluppo normalizzato a media 1


@dataclass(frozen=True)
class Analysis:
    duration_s: float
    bpm: float
    first_bar_s: float
    beats_per_bar: int
    downbeat_confidence: float  # attacco del "uno" / attacco del secondo battito più netto
    bars: tuple[BarStats, ...]
    changes: tuple[int, ...]  # battute in cui comincia una nuova sezione

    @property
    def bar_s(self) -> float:
        return self.beats_per_bar * 60.0 / self.bpm


def _onset_envelope(y: np.ndarray, rate: int, hop: int, chunk_s: int = 20) -> np.ndarray:
    """Inviluppo calcolato a pezzi sovrapposti: niente spettrogramma enorme in memoria."""
    step, pad = chunk_s * rate, rate
    parts = []
    for start in range(0, len(y), step):
        a, b = max(0, start - pad), min(len(y), start + step + pad)
        env = onset_strength(y[a:b], rate, hop)
        skip = (start - a) // hop
        parts.append(env[skip : skip + step // hop])
    return np.concatenate(parts)


def _comb(env: np.ndarray, times: np.ndarray, period: float, harmonics: tuple[int, ...]) -> float:
    """Quanto l'inviluppo si ripete con questo periodo, sommando le armoniche indicate."""
    total = 0.0
    for k in harmonics:
        total += abs(np.dot(env, np.exp(2j * np.pi * k * times / period)))
    return total


def _bar_period(env: np.ndarray, rate: int, hop: int) -> float:
    """Periodo della battuta in 4/4: tra i picchi dell'autocorrelazione vince quello la cui
    quarta parte è un battito vero (armoniche 1, 2, 4, 8, 16), poi si affina col pettine."""
    frame_rate = rate / hop
    ac = autocorrelate(env - env.mean())
    lags = np.arange(len(ac)) / frame_rate
    lo, hi = BEATS_PER_BAR * 60 / MAX_BPM, BEATS_PER_BAR * 60 / MIN_BPM
    window = np.flatnonzero((lags >= lo) & (lags <= hi))
    peaks = [i for i in window if ac[i] >= ac[i - 1] and ac[i] >= ac[i + 1]] or [
        int(window[np.argmax(ac[window])])
    ]
    candidates = sorted(peaks, key=lambda i: ac[i], reverse=True)[:CANDIDATES]
    times = np.arange(len(env)) / frame_rate

    def refine(period: float, span: float, step: float, harmonics: tuple[int, ...]) -> float:
        grid = np.arange(period * (1 - span), period * (1 + span), step)
        return float(grid[np.argmax([_comb(env, times, g, harmonics) for g in grid])])

    def four_four(period: float) -> float:
        return _comb(env, times, period, FOUR_FOUR) / env.sum()

    coarse = [refine(float(lags[i]), 0.01, 2e-4, ALL_HARMONICS) for i in candidates]
    period = max(coarse, key=four_four)
    return refine(period, 4e-4, 1e-5, ALL_HARMONICS)


def _beat_phase(env: np.ndarray, times: np.ndarray, beat: float, bins: int = 400) -> float:
    """Dove cade l'attacco del battito, in secondi da 0 a `beat`."""
    hist = np.bincount(
        ((times % beat) / beat * bins).astype(int) % bins, weights=env, minlength=bins
    )
    kernel = np.exp(-0.5 * (np.arange(-6, 7) / 2.5) ** 2)
    smooth = np.convolve(np.r_[hist[-6:], hist, hist[:6]], kernel, "valid")
    i = int(np.argmax(smooth))
    left, mid, right = smooth[i - 1], smooth[i], smooth[(i + 1) % bins]
    shift = 0.5 * (left - right) / (left - 2 * mid + right) if left - 2 * mid + right else 0.0
    return ((i + 0.5 + shift) / bins * beat) % beat


def _downbeat(
    env: np.ndarray, times: np.ndarray, period: float, beat_phase: float
) -> tuple[float, float]:
    beat = period / BEATS_PER_BAR
    sharpness = []
    for k in range(BEATS_PER_BAR):
        phase = beat_phase + k * beat
        distance = np.abs(((times - phase + period / 2) % period) - period / 2)
        sharpness.append(float(env[distance < DOWNBEAT_WINDOW_S].mean()))
    order = np.argsort(sharpness)[::-1]
    confidence = sharpness[order[0]] / sharpness[order[1]]
    return (beat_phase + order[0] * beat) % period, confidence


def _bar_stats(
    y: np.ndarray, rate: int, env: np.ndarray, hop: int, first: float, period: float
) -> tuple[BarStats, ...]:
    norm = env / (env.mean() + 1e-12)
    bars = []
    n = 0
    while (start := first + n * period) + period <= len(y) / rate + period / 2:
        a, b = int(start * rate), min(len(y), int((start + period) * rate))
        if b - a < rate // 10:
            break
        rms = float(np.sqrt(np.mean(y[a:b] ** 2)))
        onset = float(norm[a // hop : max(a // hop + 1, b // hop)].mean())
        bars.append(BarStats(n, round(float(start), 4), float(20 * np.log10(rms + 1e-9)), onset))
        n += 1
    return tuple(bars)


def analyze(y_coarse: np.ndarray, y_fine: np.ndarray) -> Analysis:
    coarse = _onset_envelope(y_coarse, COARSE_RATE, COARSE_HOP)
    period = _bar_period(coarse, COARSE_RATE, COARSE_HOP)
    fine = _onset_envelope(y_fine, FINE_RATE, FINE_HOP)
    times = np.arange(len(fine)) * FINE_HOP / FINE_RATE
    beat_phase = _beat_phase(fine, times, period / BEATS_PER_BAR)
    first, confidence = _downbeat(fine, times, period, beat_phase)
    bars = _bar_stats(y_fine, FINE_RATE, fine, FINE_HOP, first, period)
    return Analysis(
        duration_s=len(y_fine) / FINE_RATE,
        bpm=float(BEATS_PER_BAR * 60 / period),
        first_bar_s=round(float(first), 4),
        beats_per_bar=BEATS_PER_BAR,
        downbeat_confidence=round(confidence, 3),
        bars=bars,
        changes=tuple(suggest_changes(bars)),
    )


# da aumentare a ogni cambio dell'analisi: le bozze in cache della versione prima si rifanno
ANALYSIS_VERSION = 2


def analyze_file(path: Path) -> Analysis:
    logger.info("analisi di %s", path.name)
    return analyze(load_mono(path, COARSE_RATE), load_mono(path, FINE_RATE))


def steady_grid(analysis: Analysis) -> Grid:
    """La griglia a tempo fisso che l'analisi stima per tutto il brano."""
    marker = TempoMarker(bar=0, bpm=round(analysis.bpm, 3), beats=analysis.beats_per_bar)
    return Grid(first_bar_s=analysis.first_bar_s, markers=(marker,))


def draft_sheet(track: Track, analysis: Analysis, grid: Grid | None = None) -> Sheet:
    """Bozza di scheda (R6.1): INTRO, una sezione per cambio suggerito, CODA in `prosegui`.
    Con `grid` (la mappa del tempo) le sezioni cominciano sulle sue battute."""
    if grid is None:
        grid = steady_grid(analysis)
    starts = [0.0] + [round(bar_start_s(grid, n), 3) for n in analysis.changes]
    sections = []
    for i, start in enumerate(starts):
        if i == 0:
            name, on_end = "INTRO", "prosegui" if len(starts) > 1 else "loop"
        elif i == len(starts) - 1:
            name, on_end = "CODA", "prosegui"
        else:
            name, on_end = chr(ord("A") + i - 1), "loop"
        sections.append(Section(name=name, start_s=start, on_end=on_end))
    return Sheet(
        file=track.path,
        title=track.title,
        duration_s=track.duration_s,
        end_s=track.duration_s,
        grid=grid,
        sections=tuple(sections),
        note=f"Bozza automatica; sicurezza del primo battito x{analysis.downbeat_confidence}.",
    )

"""Tempo, griglia, energia per battuta e sezioni suggerite (R6), col metodo di docs/brani.md.

1. Inviluppo degli attacchi (`onset.onset_strength`, lo stesso calcolo di librosa).
2. Periodo della battuta in 4/4: candidati dai picchi dell'autocorrelazione tra 40 e 250 BPM, con
   il doppio e la metà di ciascuno (le tre ottave). Ognuno si affina con un pettine di armoniche
   e vince quello col battito più sostenuto (battito, ottavo e sedicesimo presenti insieme,
   media dei logaritmi) pesato da un prior log-normale sul tempo, che sceglie tra le ottave
   senza un limite rigido. Poi si affina il vincitore con tutte le armoniche.
3. Fase: si ripiega l'inviluppo fine sul battito; il "uno" è uno dei quattro battiti, scelto per
   posizione nella battuta su tutto il brano (`downbeat`: cambio di spettro, cassa). Il margine
   sul secondo dice quanto è sicuro.
4. Volume e attacchi per battuta; le sezioni cambiano dove cambiano di colpo.
"""

from __future__ import annotations

import logging
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from pathlib import Path

import numpy as np

from lettore.analysis.audio import load_mono_at
from lettore.analysis.downbeat import choose_downbeat
from lettore.analysis.onset import autocorrelate, onset_strength
from lettore.analysis.segments import suggest_changes
from lettore.domain.grid import bar_start_s, snap_to_bar
from lettore.domain.sheet import Grid, Section, Sheet, TempoMarker
from lettore.domain.track import Track

logger = logging.getLogger(__name__)

BEATS_PER_BAR = 4
MIN_BPM, MAX_BPM = 40.0, 250.0  # confini esterni; dentro, l'ottava la sceglie il prior
PRIOR_BPM = 80.0  # centro del prior log-normale sul tempo, tarato sul maestro (librosa: 120)
PRIOR_OCTAVES = 1.0  # e la sua deviazione standard, in ottave (come librosa)
PEAKS = 14  # picchi dell'autocorrelazione da cui partono i candidati: con 6 il tempo giusto manca
COARSE_RATE, COARSE_HOP = 22050, 128  # inviluppo leggero per il periodo (5,8 ms)
FINE_RATE, FINE_HOP = 44100, 64  # inviluppo fine per la fase (1,45 ms), come in brani.md
ALL_HARMONICS = tuple(range(1, 17))  # la battuta e le suddivisioni fino al sedicesimo
FOUR_FOUR = (1, 2, 4, 8, 16)  # battuta, mezza battuta, battito, ottavo, sedicesimo
PULSE = (1, 2, 4)  # armoniche del battito: il battito, l'ottavo, il sedicesimo
BAR_WEIGHT = 0.15  # peso dell'accento di battuta (prima armonica) accanto al battito
_COMB_BLOCK = 8192  # campioni per blocco del pettine: fase e potenze (16 byte l'una) in cache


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
    downbeat_confidence: float  # 1 + margine del "uno" sul secondo candidato, vedi `downbeat`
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


def _comb(
    env: np.ndarray,
    times: np.ndarray,
    period: float,
    harmonics: tuple[int, ...],
    frame_rate: float | None = None,
) -> float:
    """Quanto l'inviluppo si ripete con questo periodo, sommando le armoniche indicate. Un solo
    esponenziale: le armoniche successive sono le sue potenze (un esponenziale per armonica
    costava sette volte tanto, e il pettine è l'80 % dell'analisi). Lavora a blocchi di
    `_COMB_BLOCK` campioni, che stanno nella cache. Con `frame_rate` i tempi sono `i / frame_rate`
    e la fase di un blocco è quella del suo primo campione per una tabella di fasi uguale in
    ogni blocco: niente esponenziale per campione. Un `env` già complesso evita la conversione
    a ogni prodotto (il chiamante che lo usa mille volte lo converte una volta)."""
    wanted = sorted(set(harmonics))
    top = wanted[-1] if wanted else 0
    sums = dict.fromkeys(wanted, 0j)
    step = 2 * np.pi / (frame_rate * period) if frame_rate else 0.0
    table = np.exp(1j * step * np.arange(min(_COMB_BLOCK, len(env)))) if frame_rate else None
    for start in range(0, len(env), _COMB_BLOCK):
        stop = min(start + _COMB_BLOCK, len(env))
        if table is not None:
            phase = table[: stop - start] * np.exp(1j * step * start)
        else:
            phase = np.exp(2j * np.pi * times[start:stop] / period)
        block = np.asarray(env[start:stop], dtype=np.complex128)
        power = np.ones_like(phase)
        for k in range(1, top + 1):
            power *= phase
            if k in sums:
                sums[k] += np.dot(block, power)
    return float(sum(abs(v) for v in sums.values()))


def _bar_period(env: np.ndarray, rate: int, hop: int) -> float:
    """Periodo della battuta in 4/4. I candidati sono i picchi dell'autocorrelazione tra
    `MIN_BPM` e `MAX_BPM`, ciascuno col doppio e la metà. Un candidato vale quanto il suo battito
    è sostenuto, cioè la media dei logaritmi delle armoniche `PULSE` del battito (se ne manca una
    il punteggio crolla: un'ottava sbagliata ha il battito debole o gli ottavi assenti), più il
    prior log-normale sul tempo, che sceglie senza un limite rigido tra tempi in rapporto 2:1."""
    frame_rate = rate / hop
    ac = autocorrelate(env - env.mean())
    lags = np.arange(len(ac)) / frame_rate
    lo, hi = BEATS_PER_BAR * 60 / MAX_BPM, BEATS_PER_BAR * 60 / MIN_BPM
    window = np.flatnonzero((lags >= lo) & (lags <= hi) & (np.arange(len(ac)) < len(ac) - 1))
    peaks = [i for i in window if ac[i] >= ac[i - 1] and ac[i] >= ac[i + 1]] or [
        int(window[np.argmax(ac[window])])
    ]
    seeds = sorted(peaks, key=lambda i: ac[i], reverse=True)[:PEAKS]
    periods: list[float] = []
    for i in seeds:
        for octave in (1.0, 2.0, 0.5):
            period = float(lags[i]) * octave
            if lo <= period <= hi and all(abs(period / p - 1) > 0.01 for p in periods):
                periods.append(period)
    times = np.arange(len(env)) / frame_rate
    env_c = env.astype(np.complex128)  # una conversione sola: il pettine si chiama ~1600 volte

    def comb(period: float, harmonics: tuple[int, ...]) -> float:
        return _comb(env_c, times, period, harmonics, frame_rate=frame_rate)

    def refine(period: float, span: float, step: float, harmonics: tuple[int, ...]) -> float:
        grid = np.arange(period * (1 - span), period * (1 + span), step)
        return float(grid[np.argmax([comb(g, harmonics) for g in grid])])

    def refine_beat(period: float) -> float:
        """Affina sul solo battito (armoniche `PULSE`): un quarto del lavoro del pettine intero."""
        grid = np.arange(period * 0.99, period * 1.01, 2e-4 * period)
        beat = [comb(g / BEATS_PER_BAR, PULSE) for g in grid]
        return float(grid[np.argmax(beat)])

    def score(period: float) -> float:
        beat = period / BEATS_PER_BAR
        pulse = np.mean([np.log(comb(beat, (h,)) + 1e-12) for h in PULSE])
        pulse += BAR_WEIGHT * np.log(comb(period, (1,)) + 1e-12)
        octaves = np.log2(BEATS_PER_BAR * 60 / period / PRIOR_BPM)
        return float(pulse - 0.5 * (octaves / PRIOR_OCTAVES) ** 2)

    refined = [refine_beat(p) for p in periods]
    period = max(refined, key=score)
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
    return analyze_with_envelope(y_coarse, y_fine)[0]


def analyze_with_envelope(y_coarse: np.ndarray, y_fine: np.ndarray) -> tuple[Analysis, np.ndarray]:
    """L'analisi e l'inviluppo leggero (a COARSE_RATE e COARSE_HOP) da cui nasce: la mappa del
    tempo sullo stesso brano lo riusa invece di ricalcolarlo."""
    analysis, coarse, _ = analyze_with_envelopes(y_coarse, y_fine)
    return analysis, coarse


def analyze_with_envelopes(
    y_coarse: np.ndarray, y_fine: np.ndarray
) -> tuple[Analysis, np.ndarray, np.ndarray]:
    """Come `analyze_with_envelope`, più l'inviluppo fine (a FINE_RATE e FINE_HOP): la bozza per
    ipotesi (`hypotheses`) lo riusa invece di ricalcolarlo."""
    # l'inviluppo fine non aspetta il periodo: corrono insieme (le FFT di numpy rilasciano il GIL)
    with ThreadPoolExecutor(max_workers=1) as pool:
        fine_job = pool.submit(_onset_envelope, y_fine, FINE_RATE, FINE_HOP)
        coarse = _onset_envelope(y_coarse, COARSE_RATE, COARSE_HOP)
        period = _bar_period(coarse, COARSE_RATE, COARSE_HOP)
        fine = fine_job.result()
    times = np.arange(len(fine)) * FINE_HOP / FINE_RATE
    beat_phase = _beat_phase(fine, times, period / BEATS_PER_BAR)
    first, confidence = choose_downbeat(y_coarse, COARSE_RATE, period, beat_phase, BEATS_PER_BAR)
    bars = _bar_stats(y_fine, FINE_RATE, fine, FINE_HOP, first, period)
    analysis = Analysis(
        duration_s=len(y_fine) / FINE_RATE,
        bpm=float(BEATS_PER_BAR * 60 / period),
        first_bar_s=round(float(first), 4),
        beats_per_bar=BEATS_PER_BAR,
        downbeat_confidence=round(confidence, 3),
        bars=bars,
        changes=tuple(suggest_changes(bars)),
    )
    return analysis, coarse, fine


# da aumentare a ogni cambio dell'analisi: le bozze in cache della versione prima si rifanno
ANALYSIS_VERSION = 9  # 9: la bozza per ipotesi con metrica per tratto, battuta irregolare e rampe
# 8: la bozza da zero è il campione della ricerca (hypotheses.py)
# 7: la bozza era quella della cascata (cascade_map.draft_with_cascade)


def analyze_file(path: Path) -> Analysis:
    logger.info("analisi di %s", path.name)
    coarse, fine = load_mono_at(path, (COARSE_RATE, FINE_RATE))  # una sola decodifica
    return analyze(coarse, fine)


def steady_grid(analysis: Analysis) -> Grid:
    """La griglia a tempo fisso che l'analisi stima per tutto il brano."""
    marker = TempoMarker(bar=0, bpm=round(analysis.bpm, 3), beats=analysis.beats_per_bar)
    return Grid(first_bar_s=analysis.first_bar_s, markers=(marker,))


def draft_sheet(track: Track, analysis: Analysis, grid: Grid | None = None) -> Sheet:
    """Bozza di scheda (R6.1): INTRO, una sezione per cambio suggerito, CODA in `prosegui`.
    Con `grid` (la mappa del tempo) le sezioni cominciano sulla sua battuta più vicina al
    cambio: le battute di `analysis.changes` contano sulla griglia a tempo fisso."""
    steady = steady_grid(analysis)
    if grid is None:
        grid = steady
    times = (snap_to_bar(grid, bar_start_s(steady, n)) for n in analysis.changes)
    starts = [0.0] + sorted({round(t, 3) for t in times if 0.0 < t < track.duration_s})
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

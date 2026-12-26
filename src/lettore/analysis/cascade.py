"""Conti della cascata (m19.9.18.2): solo calcoli, niente I/O, per l'analisi a cascata della
griglia ritmica.

- `attack_time`: l'istante di un attacco vicino a un punto, sul segnale e non sull'inviluppo di
  onset, che arriva in ritardo.
- `fit_tempo`: BPM e fase da battiti numerati e dai loro attacchi, con la retta robusta e il
  BPM intero se non costa più di un millisecondo.
- `bridge`: il raccordo tra due sezioni a tempi diversi, che atterra sul primo battito dopo.
- `intro_with_pickup`: l'audio prima del primo «uno» è la pre-sezione dell'intro.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass

import numpy as np

from lettore.domain.grid import bar_start_s
from lettore.domain.sheet import Grid, Section, TempoMarker

STEP_S = 0.002  # passo dell'inviluppo: il massimo del valore assoluto ogni 2 ms
BEFORE_S = (-0.2, -0.08)  # dove si misura il livello prima dell'attacco (mediana)
AFTER_S = (0.0, 0.15)  # dove si misura il livello dopo (80° percentile)
SEARCH_S = (-0.08, 0.14)  # dove si cerca il primo passo sopra la metà del salto
AFTER_PERCENTILE = 80.0
MIN_JUMP = 1.5  # sotto questo rapporto dopo/prima non c'è un attacco chiaro

# la retta dei battiti (`fit_tempo`)
OUTLIER_MADS = 3.0  # un attacco oltre 3 MAD dalla retta non conta
MIN_MAD_S = 0.001  # con scarti quasi nulli la soglia non scende sotto 1 ms
ROUND_COST_S = 0.001  # il BPM intero vale se lo scarto quadratico medio sale di meno di 1 ms

# il raccordo (`bridge`)
SINGLE_RAMP_TOL_S = 0.005  # una rampa unica atterra se sbaglia di meno di 5 ms
TWO_PIECES_TOL_S = 0.001  # due tratti col BPM di mezzo trovato atterrano entro 1 ms
BISECTION_STEPS = 100


def attack_time(
    y: np.ndarray,
    rate: int,
    near_s: float,
    *,
    step_s: float = STEP_S,
    before_s: tuple[float, float] = BEFORE_S,
    after_s: tuple[float, float] = AFTER_S,
    search_s: tuple[float, float] = SEARCH_S,
    min_jump: float = MIN_JUMP,
) -> float | None:
    """L'istante dell'attacco vicino a `near_s` su un segnale mono, o None se non c'è.

    L'inviluppo è il massimo del valore assoluto a passi di `step_s`. Il livello prima è la
    mediana su `before_s`, quello dopo l'80° percentile su `after_s` (secondi relativi a
    `near_s`); l'attacco è il primo passo di `search_s` sopra prima + metà del salto, e se ne
    cerca il campione esatto dentro il passo. Senza un salto di almeno `min_jump` volte, o con
    una finestra fuori dal segnale, non c'è un attacco chiaro."""
    step = max(1, round(step_s * rate))
    base = round(near_s * rate)
    first = int(np.floor(min(before_s[0], after_s[0], search_s[0]) * rate / step))
    last = int(np.ceil(max(before_s[1], after_s[1], search_s[1]) * rate / step))
    start, end = base + first * step, base + last * step
    if start < 0 or end > len(y):
        return None
    blocks = np.abs(y[start:end]).reshape(last - first, step)
    envelope = blocks.max(axis=1)
    times = (np.arange(first, last) * step) / rate

    def within(span: tuple[float, float]) -> np.ndarray:
        return (times >= span[0]) & (times < span[1])

    if not (within(before_s).any() and within(after_s).any() and within(search_s).any()):
        return None
    before = float(np.median(envelope[within(before_s)]))
    after = float(np.percentile(envelope[within(after_s)], AFTER_PERCENTILE))
    if after <= 0.0 or after < min_jump * before:
        return None
    threshold = before + (after - before) / 2.0
    candidates = np.flatnonzero(within(search_s) & (envelope > threshold))
    if candidates.size == 0:
        return None
    block = int(candidates[0])
    sample = int(np.argmax(blocks[block] > threshold))
    return (start + block * step + sample) / rate


@dataclass(frozen=True)
class TempoFit:
    """Il tempo stimato dai battiti: `phase_s` è l'istante del battito 0."""

    bpm: float
    phase_s: float
    rms_s: float  # scarto quadratico medio dei battiti buoni
    residuals_s: tuple[float, ...]  # per ogni battito: istante misurato meno istante del modello
    rounded: bool  # il BPM è stato portato all'intero


def fit_tempo(beat_indices: Sequence[int], times_s: Sequence[float]) -> TempoFit:
    """BPM e fase da battiti numerati e dai loro attacchi.

    Retta ai minimi quadrati, poi si scartano i punti oltre 3 MAD e si stima di nuovo. Poi si
    prova il BPM intero più vicino, con la fase ristimata a tempo fisso: vale se lo scarto
    quadratico medio sale di meno di 1 ms. Gli scarti sono per tutti i battiti, lo scarto
    quadratico medio solo per quelli buoni."""
    if len(beat_indices) != len(times_s) or len(beat_indices) < 2:
        raise ValueError("servono almeno due battiti, con un attacco ciascuno")
    beats = np.asarray(beat_indices, dtype=np.float64)
    times = np.asarray(times_s, dtype=np.float64)
    if np.ptp(beats) == 0:
        raise ValueError("servono almeno due battiti diversi")

    def line(good: np.ndarray) -> tuple[float, float]:
        slope, phase = np.polyfit(beats[good], times[good], 1)
        return float(slope), float(phase)

    good = np.ones(len(beats), dtype=bool)
    slope, phase = line(good)
    off = times - (phase + slope * beats)
    mad = float(np.median(np.abs(off - np.median(off))))
    limit = OUTLIER_MADS * max(mad, MIN_MAD_S)
    kept = np.abs(off - np.median(off)) <= limit
    if kept.sum() >= 2 and np.ptp(beats[kept]) > 0:
        good = kept
        slope, phase = line(good)
    bpm = 60.0 / slope

    def rms(period: float, start: float) -> float:
        return float(np.sqrt(np.mean((times[good] - (start + period * beats[good])) ** 2)))

    free_rms = rms(slope, phase)
    rounded = False
    whole = float(round(bpm))
    if whole > 0 and whole != bpm:
        period = 60.0 / whole
        start = float(np.mean(times[good] - period * beats[good]))
        if rms(period, start) - free_rms < ROUND_COST_S:
            bpm, phase, slope, rounded = whole, start, period, True
    residuals = times - (phase + slope * beats)
    return TempoFit(bpm, phase, rms(slope, phase), tuple(float(r) for r in residuals), rounded)


@dataclass(frozen=True)
class Bridge:
    """Un raccordo: marcatori con le battute contate dall'inizio del raccordo (battuta 0)."""

    markers: tuple[TempoMarker, ...]
    bars: int  # le battute del raccordo: l'ultimo marcatore sta sulla battuta `bars`
    landing_error_s: float  # dove atterra meno `land_s`, letto sulla griglia: > 0 è in ritardo
    mid_bpm: float | None  # il BPM in mezzo nei raccordi a due tratti


def bridge(
    start_s: float,
    bpm_from: float,
    land_s: float,
    bpm_to: float,
    beats_per_bar: int,
    max_bars: int = 4,
) -> Bridge | None:
    """Il raccordo che parte a `start_s` al tempo `bpm_from` e atterra sul primo battito della
    sezione dopo, `land_s`, dove il tempo diventa `bpm_to`; None se nessuno regge.

    Prima una rampa lineare unica su N battute (da 1 a `max_bars`) se atterra entro 5 ms.
    Altrimenti due tratti lineari, bpm_from → b_mid e b_mid → bpm_to, con b_mid trovato per
    bisezione perché atterri esatto: la soluzione con meno battute, b_mid tra i due tempi.
    L'atterraggio si legge sulla griglia dei marcatori, non con la formula. Tempi uguali e fase
    diversa è un salto di fase: nessun raccordo."""
    duration = land_s - start_s
    if duration <= 0:
        return None

    def landing_error(markers: tuple[TempoMarker, ...], bars: int) -> float:
        return bar_start_s(Grid(first_bar_s=start_s, markers=markers), bars) - land_s

    changing = bpm_from != bpm_to
    for bars in range(1, max_bars + 1):
        markers = (
            TempoMarker(bar=0, bpm=bpm_from, beats=beats_per_bar, gradual=changing),
            TempoMarker(bar=bars, bpm=bpm_to, beats=beats_per_bar),
        )
        error = landing_error(markers, bars)
        if abs(error) <= SINGLE_RAMP_TOL_S:
            return Bridge(markers, bars, error, None)
    if not changing:
        return None

    low, high = sorted((bpm_from, bpm_to))
    for bars in range(2, max_bars + 1):
        for first in sorted(range(1, bars), key=lambda k: abs(k - bars / 2)):

            def duration_at(mid: float, first: int = first, bars: int = bars) -> float:
                return (
                    120.0
                    * beats_per_bar
                    * (first / (bpm_from + mid) + (bars - first) / (mid + bpm_to))
                )

            # la durata scende al salire di b_mid: serve che la richiesta stia tra gli estremi
            if not duration_at(high) <= duration <= duration_at(low):
                continue
            lo, hi = low, high
            for _ in range(BISECTION_STEPS):
                mid = (lo + hi) / 2.0
                if duration_at(mid) > duration:
                    lo = mid
                else:
                    hi = mid
            mid = (lo + hi) / 2.0
            markers = (
                TempoMarker(bar=0, bpm=bpm_from, beats=beats_per_bar, gradual=True),
                TempoMarker(bar=first, bpm=mid, beats=beats_per_bar, gradual=True),
                TempoMarker(bar=bars, bpm=bpm_to, beats=beats_per_bar),
            )
            error = landing_error(markers, bars)
            if abs(error) <= TWO_PIECES_TOL_S:
                return Bridge(markers, bars, error, mid)
    return None


def intro_with_pickup(sections: Sequence[Section], first_bar_s: float) -> tuple[Section, ...]:
    """Se la prima sezione comincia prima del primo «uno» e non ha una pre-sezione, comincia su
    `first_bar_s` con `pre_s = 0.0`: l'audio prima del primo «uno» suona come pre-sezione
    dell'intro (un'abitudine dell'utente). Il resto resta com'è."""
    result = tuple(sections)
    if result and result[0].start_s < first_bar_s and result[0].pre_s is None:
        result = (result[0].model_copy(update={"start_s": first_bar_s, "pre_s": 0.0}), *result[1:])
    return result

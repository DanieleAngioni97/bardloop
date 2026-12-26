"""Fase, battere e «uno» su un tempo fisso (m19.9.26).

Il tempo fisso dell'analisi trova già bene i battiti; sbaglia spesso la fase tra battere e levare
e il «uno». Qui si tiene il suo BPM e si lascia decidere il critico:

- la fase si affina sul termine battiti (±mezzo battito a passi di 2 ms, poi ±2 ms a 0,25 ms);
- se la cassa sta sul levare, la fase si sposta di mezzo battito (`low_onbeat`);
- il «uno» e la metrica (3 o 4 battiti) si scelgono provando ogni «uno» possibile.
"""

from __future__ import annotations

import numpy as np

from lettore.analysis.critic import Signals, beat_term, downbeat_salience
from lettore.domain.sheet import Grid, TempoMarker

METERS = (4, 3)
METER_MARGIN = (
    0.3  # il 3/4 deve battere il 4/4 di tanto, in z: il 4/4 è di gran lunga il più comune
)
LOW_MARGIN = 0.8  # la cassa sul levare di più di tanto, in z: la fase va sul battere
COARSE_STEP_S = 0.002
FINE_SPAN_S, FINE_STEP_S = 0.002, 0.00025
ONBEAT_REACH_S = 0.02  # dove si cerca la cassa attorno a un battito


def fixed_grid(bpm: float, first: float, beats: int) -> Grid:
    return Grid(first_bar_s=first, markers=(TempoMarker(bar=0, bpm=bpm, beats=beats),))


def best_phase(signals: Signals, bpm: float, first: float, span: float = 0.5) -> float:
    """La fase (istante di un battito) che massimizza il termine battiti, entro ±`span` battiti
    da `first`."""
    beat = 60.0 / bpm
    duration_s = signals.duration_s
    k = np.arange(-int(first / beat), int((duration_s - first) / beat))

    def value(t0: float) -> float:
        times = t0 + k * beat
        times = times[(times >= 0) & (times < duration_s)]
        return float(beat_term(signals, times).mean())

    coarse = np.arange(-beat * span, beat * span, COARSE_STEP_S)
    t0 = first + coarse[int(np.argmax([value(first + d) for d in coarse]))]
    fine = np.arange(-FINE_SPAN_S, FINE_SPAN_S + 1e-5, FINE_STEP_S)
    return t0 + fine[int(np.argmax([value(t0 + d) for d in fine]))]


def downbeat_choice(signals: Signals, bpm: float, phase: float) -> tuple[int, int, float]:
    """(battiti per battuta, primo battito che è un «uno», margine) dal termine «uno»: i battiti
    sono contati da `phase` modulo il battito."""
    beat = 60.0 / bpm
    times = np.arange(phase % beat, signals.duration_s, beat)
    salience = downbeat_salience(signals, times, np.full(len(times), beat))
    best: dict[int, tuple[float, int]] = {}
    for meter in METERS:
        scores = []
        for k in range(meter):
            one = (np.arange(len(times)) - k) % meter == 0
            scores.append(salience[one].mean() - salience[~one].mean())
        best[meter] = (max(scores), int(np.argmax(scores)))
    meter = 3 if best[3][0] > best[4][0] + METER_MARGIN else 4
    return meter, best[meter][1], best[meter][0]


def choose_meter(signals: Signals, beats: np.ndarray) -> tuple[int, int]:
    """(battiti per battuta, primo battito che è un «uno») come `downbeat_choice`, ma su battiti
    qualsiasi (`beats`: gli istanti, anche con il tempo che cambia)."""
    gaps = np.diff(beats, append=beats[-1] + (beats[-1] - beats[-2]))
    salience = downbeat_salience(signals, beats, gaps)
    index = np.arange(len(beats))
    best: dict[int, tuple[float, int]] = {}
    for meter in METERS:
        scores = [
            salience[index % meter == k].mean() - salience[index % meter != k].mean()
            for k in range(meter)
        ]
        best[meter] = (max(scores), int(np.argmax(scores)))
    meter = 3 if best[3][0] > best[4][0] + METER_MARGIN else 4
    return meter, best[meter][1]


def low_onbeat(signals: Signals, bpm: float, phase: float) -> float:
    """Quanto la banda bassa (cassa) sta sui battiti più che a metà tra due battiti, in z:
    positivo = la fase è sul battere, negativo = sul levare."""
    beat = 60.0 / bpm
    on = np.arange(phase % beat, signals.duration_s, beat)
    off = on + beat / 2
    a = signals.peak_near("low_rise", on, ONBEAT_REACH_S)
    b = signals.peak_near("low_rise", off[off < signals.duration_s], ONBEAT_REACH_S)
    return float((a.mean() - b.mean()) / (np.r_[a, b].std() + 1e-9))


def refine_steady(signals: Signals, grid: Grid, on_kick: bool) -> Grid:
    """Il tempo fisso di `grid` con fase, metrica e «uno» scelti dal critico. Con `on_kick`, se la
    cassa sta sul levare la fase si sposta di mezzo battito."""
    bpm = grid.markers[0].bpm
    phase = best_phase(signals, bpm, grid.first_bar_s)
    if on_kick and low_onbeat(signals, bpm, phase) < -LOW_MARGIN:
        phase = best_phase(signals, bpm, phase + 30.0 / bpm, span=0.1)
    meter, k, _ = downbeat_choice(signals, bpm, phase)
    beat = 60.0 / bpm
    return fixed_grid(bpm, phase % beat + k * beat, meter)

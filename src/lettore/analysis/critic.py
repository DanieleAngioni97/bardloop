"""Il critico (m19.9.26): un punteggio di qualunque griglia contro l'audio, senza riferimento.

Tre termini, per tratto di brano:

- **battiti**: l'inviluppo fine (normalizzato in locale) sui battiti, con il ritardo del suo picco
  sull'attacco (`LAG_S`, misurato sulle schede dell'utente): sale se i battiti cadono sugli
  attacchi;
- **uno**: quanto gli inizi di battuta sono «più uno» degli altri battiti (cambio di timbro e di
  energia prima e dopo, salita del basso: gli stessi segni di `downbeat.py`, per battito);
- **battere**: la cassa sui battiti più che a metà tra due battiti, che separa il battere dal
  levare;
- **semplicità**: meno marcatori.

Serve a scegliere tra griglie candidate di generatori diversi, e dentro un generatore a cercare
fase e tempo. Il codice è la versione dell'app di `tools/orecchie/.../ricerca/critico.py`.
"""

from __future__ import annotations

from dataclasses import dataclass
from functools import cached_property
from typing import Any

import numpy as np

from lettore.analysis.downbeat import COMPARE_MAX_S, LEAD_S, _band_db, _mean_between
from lettore.analysis.downbeat import HOP as BAND_HOP
from lettore.analysis.tempo import FINE_HOP, FINE_RATE, _onset_envelope
from lettore.analysis.tempo_map import RATE
from lettore.domain.grid import segments
from lettore.domain.sheet import Grid

FINE_FPS = FINE_RATE / FINE_HOP
BAND_FPS = RATE / BAND_HOP
LAG_S = 0.006  # l'inviluppo fine ha il picco ~6 ms dopo il battito della persona
REACH_S = 0.002  # il battito si cerca entro ±2 ms
ONBEAT_REACH_S = 0.02  # e la cassa entro ±20 ms
ONBEAT_WEIGHT = 0.5
DOWNBEAT_WEIGHT = 0.15
MARKER_COST = 0.01  # per ogni marcatore oltre il primo
NORM_WINDOW_S = 4.0  # l'inviluppo si divide per la sua media su 4 s: le parti piano contano uguale


def local_norm(x: np.ndarray, fps: float, window_s: float = NORM_WINDOW_S) -> np.ndarray:
    """`x` diviso per la sua media mobile su `window_s`."""
    w = max(1, min(len(x), int(window_s * fps)))  # più corto della finestra: tutto il segnale
    mean = np.convolve(x, np.ones(w) / w, mode="same")
    return x / (mean + 1e-6 + 0.05 * float(x.mean()))


def _dilate(x: np.ndarray, radius: int) -> np.ndarray:
    """Il massimo di `x` entro ±`radius` campioni (fuori dal segnale 0), per gli indici da
    -`radius` a len(x) + `radius` - 1."""
    n = len(x)
    padded = np.pad(np.maximum(x, 0.0), 2 * radius)
    out = padded[0 : n + 2 * radius]
    for k in range(1, 2 * radius + 1):
        out = np.maximum(out, padded[k : k + n + 2 * radius])
    return out


class Signals:
    """L'audio di un brano (mono a RATE e a FINE_RATE) e i segnali che se ne ricavano, calcolati
    una volta sola:

    - `fine`: inviluppo degli attacchi a FINE_RATE (passo 1,45 ms): la fase;
    - `bands`: energia in dB per banda (6 sotto 250 Hz, 18 sopra) a RATE (passo 11,6 ms): «uno»
      e timbro;
    - `low_rise`: la salita dell'energia sotto 250 Hz, per frame: la cassa.
    """

    def __init__(self, y: np.ndarray, y_fine: np.ndarray, fine: np.ndarray | None = None) -> None:
        """`fine`: l'inviluppo fine di `y_fine`, se già calcolato (`analyze_with_envelopes`)."""
        self.y = y
        self.y_fine = y_fine
        self._fine = fine
        self._dilated: dict[tuple[str, int], np.ndarray] = {}
        self.memo: dict[object, Any] = {}  # per i calcoli di chi usa i segnali

    @property
    def duration_s(self) -> float:
        return len(self.y) / RATE

    @property
    def fine(self) -> np.ndarray:
        if self._fine is None:
            self._fine = _onset_envelope(self.y_fine, FINE_RATE, FINE_HOP).astype(np.float32)
        return self._fine

    @cached_property
    def fine_norm(self) -> np.ndarray:
        return local_norm(self.fine, FINE_FPS)

    @cached_property
    def bands(self) -> tuple[np.ndarray, int]:
        return _band_db(self.y, RATE)

    @cached_property
    def band_totals(self) -> np.ndarray:
        """Somma cumulata delle bande per frame, con uno zero in testa."""
        db, _ = self.bands
        return np.pad(np.cumsum(db, axis=1, dtype=np.float64), ((0, 0), (1, 0)))

    @cached_property
    def low_rise(self) -> np.ndarray:
        db, n_low = self.bands
        return np.maximum(0.0, np.diff(db[:n_low], axis=1, prepend=db[:n_low, :1])).sum(axis=0)

    def peak_near(self, name: str, times: np.ndarray, reach_s: float) -> np.ndarray:
        """Il massimo del segnale `name` ("fine_norm" o "low_rise") entro ±`reach_s` dagli istanti
        `times`; fuori dal segnale 0."""
        x, fps = (self.fine_norm, FINE_FPS) if name == "fine_norm" else (self.low_rise, BAND_FPS)
        radius = int(round(reach_s * fps))
        key = (name, radius)
        if key not in self._dilated:
            self._dilated[key] = _dilate(x, radius)
        table = self._dilated[key]
        idx = np.round(np.asarray(times) * fps).astype(int) + radius
        ok = (idx >= 0) & (idx < len(table))
        return np.where(ok, table[np.clip(idx, 0, len(table) - 1)], 0.0)


# --- la griglia come battiti -----------------------------------------------------------------


def bar_starts(grid: Grid, until_s: float) -> np.ndarray:
    """Gli inizi di battuta di `grid`, dalla battuta 0, finché stanno prima di `until_s`."""
    out: list[float] = []
    for piece in segments(grid):
        n = piece.bar
        while piece.end_bar is None or n < piece.end_bar:
            start = piece.start_s + (n - piece.bar) * piece.bar_s
            if start >= until_s:
                return np.asarray(out)
            out.append(start)
            n += 1
    return np.asarray(out)


def beat_grid(grid: Grid, duration_s: float, start_s: float = 0.0) -> tuple[np.ndarray, np.ndarray]:
    """I battiti di `grid` tra `start_s` e la fine, e per ognuno la posizione nella battuta (0 =
    «uno»). Anche in una rampa i battiti di una battuta sono equidistanti."""
    bars = bar_starts(grid, duration_s + 30.0)
    if len(bars) < 2:
        return np.empty(0), np.empty(0, dtype=int)
    marker_bars = np.array([m.bar for m in grid.markers])
    marker_beats = np.array([m.beats for m in grid.markers])
    per_bar = marker_beats[np.searchsorted(marker_bars, np.arange(len(bars) - 1), side="right") - 1]
    bar_of = np.repeat(np.arange(len(bars) - 1), per_bar)
    pos = np.arange(per_bar.sum()) - np.repeat(np.cumsum(per_bar) - per_bar, per_bar)
    length = (bars[1:] - bars[:-1])[bar_of]
    times = bars[bar_of] + pos * length / per_bar[bar_of]
    keep = (times >= start_s) & (times < duration_s)
    return times[keep], pos[keep]


# --- i termini -------------------------------------------------------------------------------


def beat_term(signals: Signals, times: np.ndarray) -> np.ndarray:
    """Per battito: l'inviluppo fine normalizzato sul battito (più il ritardo del picco)."""
    return signals.peak_near("fine_norm", times + LAG_S, REACH_S)


def downbeat_salience(signals: Signals, times: np.ndarray, beat_s: np.ndarray) -> np.ndarray:
    """Per battito: quanto somiglia a un «uno» (somma di z: cambio su tutte le bande, cambio sotto
    250 Hz, salita del basso), come `downbeat.scores_from_bands` ma su battiti qualsiasi."""
    _, n_low = signals.bands
    total, rise = signals.band_totals, signals.low_rise
    hop_s = 1.0 / BAND_FPS
    span = np.minimum(beat_s, COMPARE_MAX_S)
    cut = times - LEAD_S
    after = _mean_between(total, hop_s, cut, cut + span)
    before = _mean_between(total, hop_s, np.maximum(0, cut - span), cut)
    change = np.abs(after - before)
    idx = np.round(times / hop_s).astype(int)
    lo, hi = np.clip(idx - 6, 0, len(rise) - 1), np.clip(idx + 4, 0, len(rise) - 1)
    attack = np.array([rise[a : b + 1].max() for a, b in zip(lo, hi, strict=True)])

    def z(v: np.ndarray) -> np.ndarray:
        return (v - v.mean()) / (v.std() + 1e-9)

    return z(change.mean(axis=1)) + z(change[:, :n_low].mean(axis=1)) + z(attack)


def onbeat_term(signals: Signals, times: np.ndarray, gaps: np.ndarray) -> float:
    """La cassa sui battiti più che a metà tra due battiti, in z: separa il battere dal levare."""
    a = signals.peak_near("low_rise", times, ONBEAT_REACH_S)
    b = signals.peak_near("low_rise", times + gaps / 2, ONBEAT_REACH_S)
    return float((a.mean() - b.mean()) / (np.r_[a, b].std() + 1e-9))


@dataclass(frozen=True)
class Vote:
    beats: float  # media del termine battiti
    downbeat: float  # «uno» meno gli altri battiti, in z
    markers: int
    total: float
    onbeat: float = 0.0


def score(signals: Signals, grid: Grid) -> Vote:
    """Il punteggio di `grid` su tutto il brano: più alto = più convincente."""
    times, pos = beat_grid(grid, signals.duration_s)
    if len(times) < 4:
        return Vote(0.0, 0.0, len(grid.markers), -1e9)
    beats = float(beat_term(signals, times).mean())
    gaps = np.diff(times, append=times[-1] + (times[-1] - times[-2]))
    salience = downbeat_salience(signals, times, gaps)
    one = pos == 0
    downbeat = (
        float(salience[one].mean() - salience[~one].mean()) if one.any() and (~one).any() else 0.0
    )
    onbeat = onbeat_term(signals, times, gaps)
    total = (
        beats
        + DOWNBEAT_WEIGHT * downbeat
        + ONBEAT_WEIGHT * onbeat
        - MARKER_COST * (len(grid.markers) - 1)
    )
    return Vote(beats, downbeat, len(grid.markers), total, onbeat)

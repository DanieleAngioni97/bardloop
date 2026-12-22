"""Mappa del tempo a marcatori (m8.3), col metodo della ricerca docs/ricerche/analisi-ritmica.md §C.

1. Tempogramma armonico (battito, ottavi, sedicesimi) e Viterbi: la curva del BPM, continua.
2. Battiti con la programmazione dinamica di Ellis, guidata da quella curva; si toglie il
   ritardo dell'inviluppo e si rimettono i battiti persi o in più.
3. Primi di battuta: sugli accenti se sono netti (così si vede un 4/4 che diventa 3/4),
   altrimenti ogni tanti battiti quanti ne dice la griglia di partenza.
4. Tratti a BPM fisso o a rampa con una DP sui segmenti. Un tratto corto e rumoroso dove il
   tempogramma non si muove è un errore dei battiti, spesso un passaggio in controtempo: i
   battiti dopo si rimettono in fase con quelli prima, e il punto diventa sospetto.
5. Marcatori con confini esatti, e punti sospetti da controllare a orecchio.

Si parte sempre da una griglia (quella della scheda o la stima di `tempo.analyze`): da lì
vengono il primo «uno», i battiti per battuta e il BPM attorno a cui cercare. Su un tratto
[a, b] cambiano solo le battute del tratto; quelle prima e dopo restano dove sono.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass
from functools import cache
from pathlib import Path
from typing import Literal

import numpy as np

from lettore.analysis.audio import load_mono_at
from lettore.analysis.tempo import (
    COARSE_HOP,
    COARSE_RATE,
    FINE_RATE,
    _onset_envelope,
    analyze_with_envelope,
    draft_sheet,
    steady_grid,
)
from lettore.domain.grid import bar_index_at, bar_start_s
from lettore.domain.sheet import Grid, Section, Sheet, TempoMarker
from lettore.domain.track import Track

logger = logging.getLogger(__name__)

RATE, HOP = COARSE_RATE, COARSE_HOP
FPS = RATE / HOP
WINDOW_S, STEP_S = 8.0, 1.0  # tempogramma: finestra e passo
HARMONICS = (1, 2, 4)  # battito, ottavi, sedicesimi
BAND = 0.2  # il BPM si cerca entro ±20 % da quello della griglia di partenza
BPM_STEP = 0.25
JUMP = 100.0  # Viterbi: costo di un salto per unità di log-BPM al secondo
TIGHTNESS = 100.0  # Ellis: penalità sul log-rapporto tra intervallo e periodo atteso
PAD_S = 4.0  # contesto attorno a un tratto, per il tempogramma
ANCHOR = 4.0  # l'«uno» di un tratto: quanto rinforza gli attacchi vicini
ANCHOR_WIDTH = 0.12  # e fin dove, in battiti
ACCENT = 1.25  # accenti netti: il 10 % più forte dei battiti supera la mediana di un quarto
PENALTY = (
    0.02  # s² per tratto, doppia per una rampa: il massimo, tarato sui due brani della ricerca m8.2
)
PENALTY_PER_NOISE = 400.0  # con battiti precisi la penalità scende con il loro rumore
PENALTY_MIN = 1e-5
MAX_PIECE_BARS = 64
SHORT_BARS = 2
NOISY_S = 0.02  # scarto rms dei battiti oltre cui un tratto corto è sospetto
UNSTEADY_S, UNSTEADY_RATIO = 0.01, 2.0  # tempo incerto: oltre 10 ms e il doppio del brano
STEADY = 0.015  # tempogramma fermo: entro l'1,5 % dal tratto vicino
MAX_SLIPS = 8  # passaggi incerti da rimettere in fase, al massimo
SAME_BPM = 0.003  # due tratti fissi vicini entro lo 0,3 % sono lo stesso tempo
CHANGE = 0.01  # un cambio di tempo oltre l'1 % si segnala
OFF_BAR_S = 0.03  # un «uno» trovato a più di 30 ms dalla griglia si segnala

SuspectKind = Literal["cambio", "battiti", "battuta", "sezione"]


class TempoMapError(ValueError):
    """Il tratto chiesto non si può analizzare (troppo corto, senza battiti)."""


@dataclass(frozen=True)
class Suspect:
    """Un punto da controllare a orecchio (Q21), da `start_s` a `end_s`."""

    start_s: float
    end_s: float
    kind: SuspectKind
    note: str


@dataclass(frozen=True)
class TempoMap:
    grid: Grid
    suspects: tuple[Suspect, ...]


@dataclass(frozen=True)
class _Piece:
    first: int  # indice del primo di battuta (in `downbeats`) dove comincia
    last: int  # indice del primo di battuta dove finisce
    ramp: bool
    coef: np.ndarray  # tempo del battito in funzione del battito dall'inizio del tratto
    rms_s: float
    beats: int  # battiti per battuta


# --- 1. curva del BPM ---


def _local_bpm(env: np.ndarray, ref_bpm: float) -> tuple[np.ndarray, np.ndarray]:
    """BPM locale ogni STEP_S: tempogramma di Fourier sommato sulle armoniche, poi il percorso
    più probabile con un costo sui salti (segue le rampe, rifiuta i picchi isolati)."""
    win = int(WINDOW_S * FPS)
    centers = np.arange(win // 2, len(env) - win // 2, int(STEP_S * FPS))
    if not len(centers):
        return np.array([len(env) / FPS / 2]), np.array([ref_bpm])
    axis = np.arange(ref_bpm * (1 - BAND), ref_bpm * (1 + BAND), BPM_STEP)
    t = np.arange(win) / FPS
    hann = np.hanning(win)
    frames = np.stack(
        [(env[c - win // 2 : c - win // 2 + win] - env.mean()) * hann for c in centers]
    )
    strength = np.zeros((len(axis), len(centers)))
    for k in HARMONICS:
        basis = np.exp(-2j * np.pi * (k * axis[:, None] / 60.0) * t[None, :])
        strength += np.abs(basis @ frames.T)
    obs = strength / (strength.max(axis=0, keepdims=True) + 1e-12)
    log_bpm = np.log(axis)
    trans = JUMP * np.abs(log_bpm[:, None] - log_bpm[None, :]) * STEP_S
    score = obs[:, 0].copy()
    back = np.zeros(obs.shape, dtype=int)
    for j in range(1, obs.shape[1]):
        cand = score[None, :] - trans
        back[:, j] = np.argmax(cand, axis=1)
        score = obs[:, j] + cand[np.arange(len(axis)), back[:, j]]
    path = [int(np.argmax(score))]
    for j in range(obs.shape[1] - 1, 0, -1):
        path.append(int(back[path[-1], j]))
    return centers / FPS, axis[path[::-1]]


# --- 2. battiti ---


def _track_beats(env: np.ndarray, period_frames: np.ndarray) -> np.ndarray:
    """DP di Ellis (2007) con un periodo atteso che cambia nel tempo: i frame dei battiti."""
    n = len(env)
    norm = env / (env.std() + 1e-12)
    score = norm.copy()
    back = -np.ones(n, dtype=int)
    for t in range(n):
        p = period_frames[t]
        lo, hi = int(t - 2 * p), int(t - p / 2)
        if hi <= 0:
            continue
        prev = np.arange(max(0, lo), hi)
        cand = score[prev] - TIGHTNESS * np.log((t - prev) / p) ** 2
        k = int(np.argmax(cand))
        score[t] = norm[t] + cand[k]
        back[t] = prev[k]
    tail = np.arange(max(0, n - int(period_frames[-1])), n)
    t = int(tail[np.argmax(score[tail])])
    beats = [t]
    while back[t] >= 0:
        t = int(back[t])
        beats.append(t)
    return np.array(beats[::-1])


def _latency(y: np.ndarray, times: np.ndarray, offset_s: float) -> float:
    """Di quanto l'inviluppo arriva dopo l'attacco vero: la mediana, sui battiti, della distanza
    dal punto in cui l'energia (finestre di 1 ms) sale più in fretta. Toglie un ritardo
    costante senza seguire le incertezze del singolo battito."""
    step = RATE // 1000
    offsets = []
    for t in times:
        a = int((t - offset_s - 0.05) * RATE)
        b = int((t - offset_s + 0.01) * RATE)
        if a < 0 or b > len(y):
            continue
        frames = y[a:b][: (b - a) // step * step].reshape(-1, step)
        energy = np.log10(np.mean(frames.astype(np.float64) ** 2, axis=1) + 1e-12)
        rise = int(np.argmax(np.diff(energy))) + 1
        offsets.append(a / RATE + rise * step / RATE + offset_s - t)
    return float(np.median(offsets)) if offsets else 0.0


def _repair(times: np.ndarray, curve: tuple[np.ndarray, np.ndarray]) -> np.ndarray:
    """Rimette i battiti che la DP ha perso (un intervallo lungo il doppio) e toglie quelli in
    più (due intervalli che insieme fanno un battito): un battito perso sposterebbe l'«uno» di
    tutte le battute dopo."""
    period = 60.0 / np.interp(times, *curve)
    out = [float(times[0])]
    k = 1
    while k < len(times):
        gap = times[k] - out[-1]
        ratio = gap / period[k]
        if ratio < 0.6 and k + 1 < len(times) and (times[k + 1] - out[-1]) / period[k] < 1.4:
            k += 1  # un battito di troppo: si salta
            continue
        missing = round(ratio) - 1 if ratio > 1.6 else 0
        out += [out[-1] + gap * (j + 1) / (missing + 1) for j in range(missing)]
        out.append(float(times[k]))
        k += 1
    return np.array(out)


def _refine(env: np.ndarray, frame: int) -> float:
    """Il picco dell'attacco tra due frame, con un'interpolazione parabolica."""
    if not 0 < frame < len(env) - 1:
        return float(frame)
    left, mid, right = env[frame - 1], env[frame], env[frame + 1]
    curve = left - 2 * mid + right
    return frame + (0.5 * (left - right) / curve if curve < 0 else 0.0)


# --- 3. primi di battuta ---


def _downbeats(strengths: np.ndarray, first: int, beats_per_bar: int) -> tuple[list[int], bool]:
    """Gli indici dei battiti che aprono una battuta, da `first` in poi. Se gli accenti sono
    netti (mai due di fila, mai più di 16 battiti senza, ogni metrica per almeno due battute)
    seguono gli accenti, e la metrica può cambiare; altrimenti uno ogni `beats_per_bar`."""
    rest = strengths[first:]
    low, high = np.median(rest), np.percentile(rest, 90)
    strong = np.flatnonzero(rest > (low + high) / 2) + first
    gaps = np.diff(strong)
    clear = high > ACCENT * low and len(strong) >= 3 and strong[0] == first
    # una metrica dura almeno due battute: uno spazio isolato è un accento perso, non un cambio
    runs = np.diff(np.flatnonzero(np.r_[True, gaps[1:] != gaps[:-1], True])) if clear else []
    if clear and gaps.min() >= 2 and gaps.max() <= 16 and min(runs) >= 2:
        return [int(i) for i in strong], True
    return list(range(first, len(strengths), beats_per_bar)), False


# --- 4. tratti ---


@cache
def _least_squares(points: int, degree: int) -> tuple[np.ndarray, np.ndarray]:
    """Matrice di Vandermonde dei battiti 0..points-1 e la sua pseudo-inversa: la segmentazione
    adatta lo stesso numero di punti decine di migliaia di volte, e `np.polyfit` rifà ogni volta
    la scomposizione (tre quarti del tempo della mappa)."""
    design = np.vander(np.arange(points, dtype=float), degree + 1)
    return design, np.linalg.pinv(design)


def _fit(
    times: np.ndarray, a: int, b: int, ramp: bool, trusted: np.ndarray | None = None
) -> tuple[float, np.ndarray]:
    """Retta o parabola battito → tempo, sui soli battiti `trusted` (quelli di un passaggio in
    controtempo, riconosciuti da `_clean`, non spostano il tempo)."""
    degree = 2 if ramp else 1
    y = times[a : b + 1]
    if trusted is None and len(y) > degree:
        design, pinv = _least_squares(len(y), degree)
        coef = pinv @ y
        residual = y - design @ coef
        return float(residual @ residual), coef
    x = np.arange(b - a + 1, dtype=float)
    keep = trusted[a : b + 1] if trusted is not None else np.ones(len(x), dtype=bool)
    coef = np.polyfit(x[keep], y[keep], degree)
    residual = y[keep] - np.polyval(coef, x[keep])
    return float(np.sum(residual**2)), coef


def _piece(
    times: np.ndarray,
    downbeats: list[int],
    i: int,
    j: int,
    ramp: bool,
    trusted: np.ndarray | None = None,
) -> _Piece:
    a, b = downbeats[i], downbeats[j]
    sse, coef = _fit(times, a, b, ramp, trusted)
    return _Piece(i, j, ramp, coef, float(np.sqrt(sse / (b - a + 1))), downbeats[i + 1] - a)


def _one_meter(downbeats: list[int], i: int, j: int) -> bool:
    """Le battute da i a j hanno tutte gli stessi battiti."""
    return len(set(np.diff(downbeats[i : j + 1]).tolist())) == 1


def _penalty(times: np.ndarray) -> float:
    """La penalità per tratto in proporzione al rumore dei battiti: varianza dalle differenze
    seconde (nulle a tempo fisso e quasi nulle in rampa), stimata con la mediana così i cambi
    di tempo non contano. Con battiti netti una rampa non si confonde con dei gradini."""
    second = np.diff(times, 2)
    if not len(second):
        return PENALTY
    mad = float(np.median(np.abs(second - np.median(second))))
    variance = (1.4826 * mad) ** 2 / 6
    return float(np.clip(PENALTY_PER_NOISE * variance, PENALTY_MIN, PENALTY))


def _segment(times: np.ndarray, downbeats: list[int], min_bars: int = SHORT_BARS) -> list[_Piece]:
    """DP ottima di segmentazione sui primi di battuta: ogni tratto ha una sola metrica, è una
    retta (BPM fisso) o una parabola (rampa); costo = errore quadratico + penalità. Tratti di
    almeno `min_bars` battute; se una metrica dura meno, anche di una."""
    m = len(downbeats) - 1
    penalty = _penalty(times[downbeats[0] : downbeats[-1] + 1])
    min_bars = min(min_bars, m)
    best = np.full(m + 1, np.inf)
    best[0] = 0.0
    choice: list[tuple[int, bool]] = [(0, False)] * (m + 1)
    for j in range(1, m + 1):
        for i in range(max(0, j - MAX_PIECE_BARS), j - min_bars + 1):
            if not np.isfinite(best[i]) or not _one_meter(downbeats, i, j):
                continue
            for ramp in (False, True) if j - i >= 3 else (False,):
                sse, _ = _fit(times, downbeats[i], downbeats[j], ramp)
                cost = best[i] + sse + penalty * (2 if ramp else 1)
                if cost < best[j]:
                    best[j], choice[j] = cost, (i, ramp)
    if not np.isfinite(best[m]):
        return _segment(times, downbeats, 1)
    pieces = []
    j = m
    while j > 0:
        i, ramp = choice[j]
        pieces.append(_piece(times, downbeats, i, j, ramp))
        j = i
    return pieces[::-1]


def _bpm(piece: _Piece, at: float = 0.0) -> float:
    """BPM del tratto al battito `at` dal suo inizio."""
    slope = np.polyval(np.polyder(piece.coef), at)
    return 60.0 / float(slope)


def _seen_bpm(
    times: np.ndarray, downbeats: list[int], p: _Piece, curve: tuple[np.ndarray, np.ndarray]
) -> float:
    """Il BPM che il tempogramma vede sul tratto: dice se il tempo cambia davvero lì."""
    curve_t, curve_bpm = curve
    start, end = times[downbeats[p.first]], times[downbeats[p.last]]
    inside = (curve_t >= start - STEP_S) & (curve_t <= end + STEP_S)
    return float(np.median(curve_bpm[inside])) if inside.any() else _bpm(p)


def _noisy(
    times: np.ndarray,
    downbeats: list[int],
    pieces: list[_Piece],
    curve: tuple[np.ndarray, np.ndarray],
) -> int | None:
    """Il primo tratto corto e rumoroso tra due tratti allo stesso tempo, con il tempogramma fermo:
    un errore dei battiti, non un cambio di tempo."""
    for k in range(1, len(pieces) - 1):
        p, before, after = pieces[k], pieces[k - 1], pieces[k + 1]
        if p.last - p.first > SHORT_BARS or p.rms_s <= NOISY_S or before.ramp or after.ramp:
            continue
        seen = _seen_bpm(times, downbeats, p, curve)
        if abs(seen / _bpm(before) - 1) <= STEADY and abs(_bpm(after) / _bpm(before) - 1) <= STEADY:
            return k
    return None


def _fix_slip(
    times: np.ndarray, downbeats: list[int], pieces: list[_Piece], k: int
) -> tuple[np.ndarray, Suspect]:
    """Dopo un passaggio incerto la DP può restare in controtempo o contare un battito di più o
    di meno: a tempo fermo, i battiti dopo devono cadere sul reticolo di quelli prima. Si
    spostano sul reticolo e si ridistribuiscono quelli del passaggio."""
    before, after = pieces[k - 1], pieces[k + 1]
    a, b = downbeats[pieces[k].first], downbeats[pieces[k].last]
    origin = downbeats[before.first]
    period = 60.0 / _bpm(before, a - origin)
    start = float(np.polyval(before.coef, a - origin))
    landing = float(np.polyval(after.coef, 0))
    position = (landing - start) / period
    shift = (position - round(position)) * period
    count = max(1, round(position))
    inner = [start + (landing - shift - start) * j / count for j in range(1, count)]
    fixed = np.concatenate([times[: a + 1], inner, times[b:] - shift])
    note = (
        "Battiti incerti: il tempo resta lo stesso, la griglia è tenuta in fase "
        "con le battute prima"
    )
    return fixed, Suspect(round(float(times[a]), 3), round(float(times[b]), 3), "battiti", note)


def _clean(
    times: np.ndarray,
    downbeats: list[int],
    pieces: list[_Piece],
    curve: tuple[np.ndarray, np.ndarray],
) -> tuple[list[_Piece], list[Suspect]]:
    """Fonde i tratti corti e rumorosi dove il tempogramma non si muove (errori dei battiti: i
    loro battiti non contano più per il tempo), poi i tratti fissi vicini con lo stesso tempo."""
    suspects = []
    trusted = np.ones(len(times), dtype=bool)
    changed = True
    while changed:
        changed = False
        for k, p in enumerate(pieces):
            if len(pieces) < 2 or p.last - p.first > SHORT_BARS or p.rms_s <= NOISY_S:
                continue
            start, end = times[downbeats[p.first]], times[downbeats[p.last]]
            seen = _seen_bpm(times, downbeats, p, curve)
            k2 = k - 1 if k > 0 else k + 1
            other = pieces[k2]
            first, last = min(p.first, other.first), max(p.last, other.last)
            if not _one_meter(downbeats, first, last) or abs(seen / _bpm(other) - 1) > STEADY:
                continue
            trusted[downbeats[p.first] + 1 : downbeats[p.last]] = False
            pieces[min(k, k2)] = _piece(times, downbeats, first, last, other.ramp, trusted)
            del pieces[max(k, k2)]
            suspects.append(
                Suspect(
                    round(float(start), 3),
                    round(float(end), 3),
                    "battiti",
                    "Battiti incerti: il tempo sembra lo stesso, controlla che la griglia "
                    "segua la musica",
                )
            )
            changed = True
            break
        for k in range(len(pieces) - 1):
            p, q = pieces[k], pieces[k + 1]
            if p.ramp or q.ramp or p.beats != q.beats or abs(_bpm(q) / _bpm(p) - 1) > SAME_BPM:
                continue
            pieces[k] = _piece(times, downbeats, p.first, q.last, False, trusted)
            del pieces[k + 1]
            changed = True
            break
    return pieces, suspects


# --- 5. marcatori ---


def _bounds(times: np.ndarray, downbeats: list[int], pieces: list[_Piece]) -> list[float]:
    """Dove comincia e finisce ogni tratto: dove due tratti si toccano, la media dei due."""

    def at(p: _Piece, bar: int) -> float:
        return float(np.polyval(p.coef, downbeats[bar] - downbeats[p.first]))

    bounds = [at(pieces[0], pieces[0].first)]
    for p, q in zip(pieces, pieces[1:], strict=False):
        bounds.append((at(p, p.last) + at(q, q.first)) / 2)
    bounds.append(at(pieces[-1], pieces[-1].last))
    return bounds


def _markers(
    downbeats: list[int],
    pieces: list[_Piece],
    bounds: list[float],
    first_bar: int,
    next_bpm: float | None,
) -> list[TempoMarker]:
    """Un marcatore per tratto, con le battute esattamente sui confini. Una rampa arriva al BPM
    del marcatore dopo (`next_bpm` per l'ultimo tratto, se c'è); l'ultima rampa del brano
    finisce su un marcatore fisso al suo BPM d'arrivo."""
    markers: list[TempoMarker] = []
    following = next_bpm
    for k in range(len(pieces) - 1, -1, -1):
        p = pieces[k]
        beats = downbeats[p.last] - downbeats[p.first]
        duration = bounds[k + 1] - bounds[k]
        bar = first_bar + p.first
        if p.ramp and following is None:
            following = _bpm(p, beats)
            markers.insert(0, TempoMarker(bar=first_bar + p.last, bpm=following, beats=p.beats))
        start_bpm = 120.0 * beats / duration - following if p.ramp and following else 0.0
        if start_bpm > 0:
            marker = TempoMarker(bar=bar, bpm=start_bpm, beats=p.beats, gradual=True)
        else:
            marker = TempoMarker(bar=bar, bpm=60.0 * beats / duration, beats=p.beats)
        markers.insert(0, marker)
        following = marker.bpm
    return markers


def _changes(grid: Grid, markers: list[TempoMarker], previous: TempoMarker | None) -> list[Suspect]:
    """I cambi di tempo o di metrica tra un marcatore e quello prima."""
    out = []
    before = previous
    for k, m in enumerate(markers):
        at = round(bar_start_s(grid, m.bar), 3)
        if before is not None and m.beats != before.beats:
            note = f"La metrica cambia: da {before.beats} a {m.beats} battiti"
            out.append(Suspect(at, at, "cambio", note))
        elif m.gradual and k + 1 < len(markers):
            note = f"Il tempo cambia per gradi: da {m.bpm:.1f} a {markers[k + 1].bpm:.1f} BPM"
            out.append(Suspect(at, at, "cambio", note))
        elif before is not None and not before.gradual and abs(m.bpm / before.bpm - 1) > CHANGE:
            note = f"Il tempo cambia di colpo: da {before.bpm:.1f} a {m.bpm:.1f} BPM"
            out.append(Suspect(at, at, "cambio", note))
        before = m
    return out


def _off_bars(grid: Grid, times: np.ndarray, downbeats: list[int], first_bar: int) -> list[Suspect]:
    """Le battute dove l'«uno» trovato si scosta dalla griglia, unite in tratti."""
    out = []
    run: tuple[float, float, float] | None = None
    for k, index in enumerate(downbeats):
        found = float(times[index])
        expected = bar_start_s(grid, first_bar + k)
        beat = (bar_start_s(grid, first_bar + k + 1) - expected) / _marker_at(
            grid, first_bar + k
        ).beats
        off = abs(found - expected)
        if off > max(OFF_BAR_S, 0.12 * beat):
            run = (run[0], found, max(run[2], off)) if run else (found, found, off)
        elif run:
            out.append(_off_bar_suspect(*run))
            run = None
    if run:
        out.append(_off_bar_suspect(*run))
    return out


def _off_bar_suspect(start: float, end: float, off: float) -> Suspect:
    note = f"La griglia si scosta dalla musica fino a {round(off * 1000)} ms"
    return Suspect(round(start, 3), round(end, 3), "battuta", note)


def _snap(grid: Grid, t: float) -> int:
    """La battuta che comincia più vicino a t."""
    n = bar_index_at(grid, t)
    return n if t - bar_start_s(grid, n) <= bar_start_s(grid, n + 1) - t else n + 1


def _marker_at(grid: Grid, bar: int) -> TempoMarker:
    return next(m for m in reversed(grid.markers) if m.bar <= bar)


def _restore(reference: Grid, bar: int, new_bar: int) -> list[TempoMarker]:
    """Dopo un tratto analizzato da solo: i marcatori di prima, dalla battuta `bar` (che diventa
    `new_bar`), così le battute dopo il tratto restano dove erano."""
    shift = new_bar - bar
    own = _marker_at(reference, bar)
    if own.bar == bar:
        first = own
    else:
        length = bar_start_s(reference, bar + 1) - bar_start_s(reference, bar)
        bpm = own.bpm if not own.gradual else 60.0 * own.beats / length
        first = own.model_copy(update={"bar": bar, "bpm": bpm})
    later = [m for m in reference.markers if m.bar > bar]
    return [m.model_copy(update={"bar": m.bar + shift}) for m in [first, *later]]


@dataclass(frozen=True)
class _Beats:
    times: np.ndarray  # istanti dei battiti, in secondi dall'inizio del brano
    strengths: np.ndarray  # attacco di ogni battito
    curve: tuple[np.ndarray, np.ndarray]  # BPM locale: istanti e valori


def _beats(
    y: np.ndarray,
    start_s: float,
    end_s: float,
    ref_bpm: float,
    anchored: bool,
    envelope: np.ndarray | None = None,
) -> _Beats:
    """I battiti attorno a [start_s, end_s]. Con `anchored` la DP preferisce l'attacco vicino a
    `start_s`, l'«uno» della griglia di partenza: un tratto non comincia in controtempo. Se il
    tratto è tutto `y`, `envelope` (già calcolato, a RATE e HOP) evita di rifarlo."""
    lo = max(0, int((start_s - PAD_S) * RATE))
    hi = min(len(y), int((end_s + PAD_S) * RATE))
    whole = lo == 0 and hi == len(y)
    env = envelope if envelope is not None and whole else _onset_envelope(y[lo:hi], RATE, HOP)
    offset_s = lo / RATE
    curve_t, curve_bpm = _local_bpm(env, ref_bpm)
    period = np.interp(np.arange(len(env)) / FPS, curve_t, FPS * 60.0 / curve_bpm)
    guide = env
    if anchored:
        # rinforza gli attacchi che ci sono già vicino all'«uno» (entro un ottavo di battito):
        # sceglie il battito giusto tra battere e levare, ma non inventa un colpo dove non c'è
        distance = np.arange(len(env)) - (start_s - offset_s) * FPS
        width = ANCHOR_WIDTH * FPS * 60.0 / ref_bpm
        guide = env * (1 + ANCHOR * np.exp(-0.5 * (distance / width) ** 2))
    frames = _track_beats(guide, period)
    times = np.array([_refine(env, int(f)) for f in frames]) / FPS + offset_s
    times += _latency(y[lo:hi], times, offset_s)
    curve = (curve_t + offset_s, curve_bpm)
    times = _repair(times, curve)
    frames = np.clip(np.round((times - offset_s) * FPS).astype(int), 0, len(env) - 1)
    strengths = np.array([env[max(0, f - 2) : f + 3].max() for f in frames])
    return _Beats(times, strengths, curve)


def analyze_tempo_map(
    y: np.ndarray,
    reference: Grid,
    start_s: float | None = None,
    end_s: float | None = None,
    envelope: np.ndarray | None = None,
) -> TempoMap:
    """La mappa del tempo di `y` (mono a RATE), partendo dalla griglia `reference`. Con
    `start_s` e `end_s` cambia solo il tratto tra le battute più vicine a quei due istanti: le
    sue battute seguono la musica, e due battute di raccordo (quella prima del tratto e quella
    dopo il suo ultimo «uno») lo legano alle battute fuori, che restano dove erano. `envelope` è
    l'inviluppo di `y` a RATE e HOP (`tempo.analyze_with_envelope`): lo si riusa se il tratto è
    tutto il brano, altrimenti si ricalcola."""
    span = start_s is not None and end_s is not None
    first_bar = _snap(reference, start_s) if start_s is not None and span else 0
    last_bar = _snap(reference, end_s) if end_s is not None and span else None
    if last_bar is not None and last_bar <= first_bar:
        raise TempoMapError("il tratto deve contenere almeno una battuta")
    t_a = bar_start_s(reference, first_bar)
    t_b = bar_start_s(reference, last_bar) if last_bar is not None else len(y) / RATE
    own = _marker_at(reference, first_bar)
    ref_bpm = 60.0 * own.beats / (bar_start_s(reference, first_bar + 1) - t_a)

    found = _beats(y, t_a, t_b, ref_bpm, anchored=span, envelope=envelope)
    times = found.times
    first = int(np.argmin(np.abs(times - t_a)))

    def in_span(downbeats: list[int]) -> list[int]:
        # il tratto finisce sull'ultimo «uno» che lascia al raccordo almeno mezza battuta
        if last_bar is None:
            return downbeats
        inside = [d for d in downbeats if times[d] <= t_b]
        bar = float(np.median(np.diff(times[inside[-5:]]))) if len(inside) > 1 else 0.0
        return [d for d in inside if times[d] <= t_b - bar / 2]

    downbeats, by_accents = _downbeats(found.strengths, first, own.beats)
    downbeats = in_span(downbeats)
    if len(downbeats) < 2:
        raise TempoMapError("troppo pochi battiti per una mappa del tempo")
    pieces = _segment(times, downbeats)
    suspects = []
    for _ in range(MAX_SLIPS):
        k = None if by_accents else _noisy(times, downbeats, pieces, found.curve)
        if k is None:
            break
        times, suspect = _fix_slip(times, downbeats, pieces, k)
        suspects.append(suspect)
        downbeats = in_span(list(range(first, len(times), own.beats)))
        pieces = _segment(times, downbeats)
    pieces, merged = _clean(times, downbeats, pieces, found.curve)
    suspects += merged
    typical = float(np.median([p.rms_s for p in pieces]))
    for p in pieces:
        if p.rms_s > NOISY_S or p.rms_s > max(UNSTEADY_S, UNSTEADY_RATIO * typical):
            start, end = (round(float(times[downbeats[i]]), 3) for i in (p.first, p.last))
            note = f"Tempo incerto: i battiti si scostano in media di {round(p.rms_s * 1000)} ms"
            suspects.append(Suspect(start, end, "battiti", note))

    bounds = _bounds(times, downbeats, pieces)
    end_bar = first_bar + len(downbeats) - 1
    links: list[tuple[float, float, float]] = []  # raccordi: inizio, fine, durata attesa
    link_in: list[TempoMarker] = []
    first_bar_s = round(max(0.0, bounds[0]), 4)
    if span:
        first_bar_s = reference.first_bar_s
        if abs(bounds[0] - t_a) <= OFF_BAR_S:
            bounds[0] = t_a
        elif first_bar == 0:
            first_bar_s = round(bounds[0], 4)
        else:
            # la battuta prima del tratto si allunga o si accorcia fino al suo primo «uno»
            prev_start = bar_start_s(reference, first_bar - 1)
            meter = _marker_at(reference, first_bar - 1).beats
            bpm = 60.0 * meter / (bounds[0] - prev_start)
            link_in = [TempoMarker(bar=first_bar - 1, bpm=bpm, beats=meter)]
            links.append((prev_start, bounds[0], t_a - prev_start))
    before = [m for m in reference.markers if m.bar < first_bar - len(link_in)]
    bridge: list[TempoMarker] = []
    after: list[TempoMarker] = []
    if last_bar is not None:
        meter = pieces[-1].beats
        bridge = [TempoMarker(bar=end_bar, bpm=60.0 * meter / (t_b - bounds[-1]), beats=meter)]
        after = _restore(reference, last_bar, end_bar + 1)
        last_length = (bounds[-1] - bounds[0]) / (end_bar - first_bar)
        links.append((bounds[-1], t_b, last_length))
    analyzed = _markers(downbeats, pieces, bounds, first_bar, bridge[0].bpm if bridge else None)
    grid = Grid(
        first_bar_s=first_bar_s,
        markers=tuple(before + link_in + analyzed + bridge + after),
    )
    # il tempo del tratto si confronta con quello di prima, non con il raccordo
    suspects += _changes(grid, analyzed, before[-1] if before else None)
    suspects += _off_bars(grid, times, downbeats, first_bar)
    for start, end, expected in links:
        ratio = (end - start) / expected
        if abs(ratio - 1) > 0.05:
            note = (
                f"Battuta di raccordo lunga il {round(ratio * 100)} % del solito: "
                "tiene ferme le battute fuori dal tratto"
            )
            suspects.append(Suspect(round(start, 3), round(end, 3), "battuta", note))
    if after and abs(after[0].bpm / analyzed[-1].bpm - 1) > CHANGE:
        at = round(t_b, 3)
        note = f"Dopo il tratto il tempo torna a {after[0].bpm:.1f} BPM"
        suspects.append(Suspect(at, at, "cambio", note))
    logger.info(
        "mappa del tempo: %d marcatori, %d punti sospetti", len(grid.markers), len(suspects)
    )
    return TempoMap(grid, tuple(sorted(suspects, key=lambda s: s.start_s)))


def section_suspects(grid: Grid, sections: tuple[Section, ...]) -> list[Suspect]:
    """Le sezioni che non cominciano su un inizio di battuta."""
    out = []
    for section in sections:
        if section.start_s == 0:
            continue  # l'inizio del brano va sempre bene
        n = _snap(grid, section.start_s)
        off = section.start_s - bar_start_s(grid, n)
        if abs(off) > OFF_BAR_S:
            out.append(
                Suspect(
                    section.start_s,
                    section.start_s,
                    "sezione",
                    f"{section.name} comincia {round(abs(off) * 1000)} ms "
                    + ("dopo l'inizio" if off > 0 else "prima dell'inizio")
                    + " di una battuta",
                )
            )
    return out


def draft_with_tempo_map(track: Track, path: Path) -> tuple[Sheet, tuple[Suspect, ...]]:
    """La bozza di scheda dell'analisi, con la mappa del tempo al posto del BPM unico: le
    sezioni suggerite cominciano sulle sue battute."""
    y, y_fine = load_mono_at(path, (RATE, FINE_RATE))  # una sola decodifica
    analysis, envelope = analyze_with_envelope(y, y_fine)
    found = analyze_tempo_map(y, steady_grid(analysis), envelope=envelope)
    sheet = draft_sheet(track, analysis, found.grid)
    return sheet, found.suspects + tuple(section_suspects(found.grid, sheet.sections))

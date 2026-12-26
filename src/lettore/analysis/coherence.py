"""La mappa del tempo a tratti dalla coerenza di fase (m19.9.26).

Nessun inseguimento dei battiti (che perde o aggiunge battiti e rompe i tratti). Per ogni blocco
di una battuta e ogni periodo P candidato si somma il fasore dell'inviluppo fine
Z_b(P) = Σ e(t)·exp(2πi·t/P), con t assoluto: i fasori si sommano tra blocchi, e |Σ Z_b| è grande
solo se un'unica retta di battiti (stesso P, stessa fase) regge su tutto il tratto. Una
programmazione dinamica sui blocchi sceglie i tratti (somma delle coerenze meno una penalità per
tratto); ogni tratto si affina sul termine battiti del critico; i confini diventano battute di
raccordo che atterrano sul primo battito del tratto dopo. Sotto SLOW_BPM tutto si cerca al doppio
del tempo (più battiti, fase più stretta) e si tiene un battito su due.

Le penalità provate (`PENALTIES`) danno mappe con più o meno tratti; sceglie il critico
(`hypotheses`).
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np

from lettore.analysis.critic import FINE_FPS, LAG_S, Signals, beat_term, downbeat_salience
from lettore.analysis.phase import METER_MARGIN, METERS
from lettore.domain.sheet import Grid, TempoMarker

PENALTIES = (2.0, 4.0, 8.0)  # costo di un tratto nuovo, in battute di coerenza tipica
BAND = (0.82, 1.22)  # banda di tempi attorno a quello dell'analisi
STEP = 0.0005  # 0,05 % tra un periodo candidato e l'altro
MIN_BLOCKS = 2
H2 = 0.5  # peso della seconda armonica
CONTINUITY = 0.3  # di quanto (in battiti) la fase di un tratto può scostarsi dalla continuazione
SLOW_BPM = 90.0
TOLERANCE_S = 0.002  # battute della stessa durata (entro 2 ms) fanno un marcatore solo
ANCHOR_TOL = 0.003  # il primo tratto è «al tempo dell'analisi» se il suo periodo sta entro lo 0,3 %
HIGHPASS_S = 0.5


@dataclass(frozen=True)
class Line:
    """Una retta di battiti: dal primo al secondo `start_s`, `end_s`, ogni `period`, con un battito
    a `phase`."""

    start_s: float
    end_s: float
    period: float  # secondi per battito
    phase: float  # istante di un battito (della retta)

    def beats(self) -> np.ndarray:
        k0 = np.ceil((self.start_s - self.phase) / self.period - 0.5)
        k1 = np.floor((self.end_s - self.phase) / self.period - 0.5)
        return self.phase + np.arange(k0, k1 + 1) * self.period


def _highpass(x: np.ndarray, fps: float, window_s: float = HIGHPASS_S) -> np.ndarray:
    w = max(1, min(len(x), int(window_s * fps)))  # più corto della finestra: tutto il segnale
    return x - np.convolve(x, np.ones(w) / w, mode="same")


def _highpassed_fine(signals: Signals) -> np.ndarray:
    if "highpass" not in signals.memo:
        signals.memo["highpass"] = _highpass(signals.fine_norm.astype(float), FINE_FPS)
    return signals.memo["highpass"]


# --- i fasori e i tratti -------------------------------------------------------------------------


@dataclass(frozen=True)
class Phasors:
    """I fasori cumulati per blocco e periodo (`c1`, `c2`: (blocchi + 1) × periodi) e, per ogni
    coppia di confini (s, e), la miglior coerenza `best` e il periodo `arg` che la dà."""

    edges: np.ndarray  # confini dei blocchi, s
    periods: np.ndarray
    unit: float  # la coerenza tipica di una battuta
    best: np.ndarray  # (blocchi + 1) × (blocchi + 1)
    arg: np.ndarray
    c1: np.ndarray


def block_phasors(signals: Signals, bpm0: float, block_s: float) -> Phasors:
    """Fasori di ogni blocco di `block_s` secondi, per periodi nella banda attorno a `bpm0`. Il
    fasore di un blocco è quello a tempo 0 del blocco (una tabella sola) ruotato di
    exp(2πi·a/P): niente esponenziale per blocco."""
    key = ("phasors", round(bpm0, 9), block_s)
    if key in signals.memo:
        return signals.memo[key]
    e = _highpassed_fine(signals)
    logs = np.arange(np.log(BAND[0]), np.log(BAND[1]) + 1e-12, STEP)
    periods = 60.0 / (bpm0 * np.exp(logs))
    per_block = int(round(block_s * FINE_FPS))
    n_blocks = len(e) // per_block
    edges = np.arange(n_blocks + 1) * per_block / FINE_FPS
    inv = 2j * np.pi / periods
    table = np.exp(np.outer(inv, np.arange(per_block) / FINE_FPS))
    table2 = table * table
    blocks = e[: n_blocks * per_block].reshape(n_blocks, per_block).T  # campioni × blocchi
    rot = np.exp(np.outer(inv, np.arange(n_blocks) * per_block / FINE_FPS))  # periodi × blocchi
    z1 = (table.real @ blocks + 1j * (table.imag @ blocks)) * rot
    z2 = (table2.real @ blocks + 1j * (table2.imag @ blocks)) * rot * rot
    c1 = np.zeros((n_blocks + 1, len(periods)), complex)
    c2 = np.zeros_like(c1)
    c1[1:] = np.cumsum(z1.T, axis=0)
    c2[1:] = np.cumsum(z2.T, axis=0)
    single = np.abs(c1[1:] - c1[:-1]) + H2 * np.abs(c2[1:] - c2[:-1])
    unit = float(np.median(single.max(axis=1)))
    best = np.zeros((n_blocks + 1, n_blocks + 1))
    arg = np.zeros((n_blocks + 1, n_blocks + 1), dtype=int)
    for end in range(MIN_BLOCKS, n_blocks + 1):
        starts = slice(0, end - MIN_BLOCKS + 1)
        score = np.abs(c1[end] - c1[starts]) + H2 * np.abs(c2[end] - c2[starts])
        arg[starts, end] = np.argmax(score, axis=1)
        best[starts, end] = score[np.arange(score.shape[0]), arg[starts, end]]
    out = Phasors(edges, periods, unit, best, arg, c1)
    signals.memo[key] = out
    return out


def coherence_pieces(table: Phasors, penalty_bars: float) -> list[tuple[int, int, int]]:
    """I tratti (blocco iniziale, finale escluso, indice del periodo) che massimizzano la somma
    delle coerenze meno `penalty_bars` coerenze tipiche per tratto."""
    n = len(table.edges) - 1
    pen = penalty_bars * table.unit
    best = np.full(n + 1, -np.inf)
    best[0] = 0.0
    choice: list[tuple[int, int] | None] = [None] * (n + 1)
    for e in range(MIN_BLOCKS, n + 1):
        values = best[: e - MIN_BLOCKS + 1] + table.best[: e - MIN_BLOCKS + 1, e] - pen
        s = int(np.argmax(values))
        if values[s] > best[e]:
            best[e] = values[s]
            choice[e] = (s, int(table.arg[s, e]))
    # la coda corta (meno di MIN_BLOCKS) si attacca all'ultimo tratto
    end = n if np.isfinite(best[n]) else max(i for i in range(n + 1) if np.isfinite(best[i]))
    out: list[tuple[int, int, int]] = []
    e = end
    while e > 0:
        s, j = choice[e]  # type: ignore[misc]
        out.append((s, e, j))
        e = s
    out.reverse()
    if end < n:
        s, _, j = out[-1]
        out[-1] = (s, n, j)
    return out


# --- affinare un tratto --------------------------------------------------------------------------


def _line_value(signals: Signals, period: float, phase: float, a: float, b: float) -> float:
    times = Line(a, b, period, phase).beats()
    if len(times) < 2:
        return -1.0
    return float(beat_term(signals, times).mean())


def polish(signals: Signals, line: Line, reach: float = 0.5) -> Line:
    """Periodo e fase che massimizzano il termine battiti del critico sul tratto. La fase si cerca
    entro ±`reach` battiti dalla fase data (mezzo battito: tutta; meno: resta vicino)."""
    key = ("polish", line, reach)
    if key in signals.memo:
        return signals.memo[key]
    best = (-np.inf, line.period, line.phase)
    # prima la fase, a passi di 2 ms (la fase del fasore può stare sul levare)
    for d in np.arange(-line.period * reach, line.period * reach, 0.002):
        v = _line_value(signals, line.period, line.phase + d, line.start_s, line.end_s)
        if v > best[0]:
            best = (v, line.period, line.phase + d)
    n_beats = max(1.0, (line.end_s - line.start_s) / line.period)
    # passo di periodo: deriva di ~2 ms sull'intero tratto
    for scale_ms, steps in ((8.0, 8), (2.0, 8), (0.5, 8)):
        dp_unit = scale_ms / 1000 / n_beats
        _, p0, f0 = best
        # la fase si misura al centro del tratto, così il periodo non la sposta
        mid = (line.start_s + line.end_s) / 2
        k_mid = round((mid - f0) / p0)
        anchor = f0 + k_mid * p0
        for i in range(-steps, steps + 1):
            p = p0 + i * dp_unit
            for d in np.arange(-steps, steps + 1) * scale_ms / 1000 / 2:
                a = anchor + d
                v = _line_value(signals, p, a - k_mid * p, line.start_s, line.end_s)
                if v > best[0]:
                    best = (v, p, a - k_mid * p)
    _, p, f = best
    out = Line(line.start_s, line.end_s, p, f)
    signals.memo[key] = out
    return out


def _halve(signals: Signals, lines: list[Line], anchor: tuple[float, float] | None) -> list[Line]:
    """Le rette al doppio riportate al tempo dato: un battito su due, scelto per continuità con
    l'ancora (o col tratto prima), altrimenti dal termine battiti."""
    out: list[Line] = []
    for line in lines:
        period = 2 * line.period
        cands = (line.phase, line.phase + line.period)
        if out:
            prev = out[-1]
            k = np.floor((line.start_s - prev.phase) / prev.period) + 1
            target = prev.phase + k * prev.period
            phase = min(cands, key=lambda c: abs(((c - target) / period + 0.5) % 1 - 0.5))
        elif anchor is not None:
            phase = min(cands, key=lambda c: abs(((c - anchor[1]) / period + 0.5) % 1 - 0.5))
        else:
            phase = max(
                cands, key=lambda c: _line_value(signals, period, c, line.start_s, line.end_s)
            )
        out.append(Line(line.start_s, line.end_s, period, phase))
    return out


def _lines(
    signals: Signals, bpm0: float, penalty_bars: float, anchor: tuple[float, float] | None
) -> list[Line]:
    table = block_phasors(signals, bpm0, 4 * 60.0 / bpm0)
    lines: list[Line] = []
    for s, e, j in coherence_pieces(table, penalty_bars):
        period = float(table.periods[j])
        start, end = float(table.edges[s]), float(table.edges[e])
        if not lines:
            if anchor is not None and abs(anchor[0] / period - 1) < ANCHOR_TOL:
                # primo tratto al tempo dell'analisi: la sua fase (provata sul brano intero) decide
                # tra battere e levare
                lines.append(polish(signals, Line(start, end, anchor[0], anchor[1]), 0.25))
            else:
                z = table.c1[e, j] - table.c1[s, j]
                # il picco dell'inviluppo sta LAG_S dopo il battito
                phase = (np.angle(z) / (2 * np.pi)) * period - LAG_S
                lines.append(polish(signals, Line(start, end, period, phase)))
            continue
        # un cambio di tempo non sposta il battito: il tratto dopo continua quello prima
        prev = lines[-1]
        k = np.floor((start - prev.phase) / prev.period) + 1
        line = Line(start, end, period, prev.phase + k * prev.period)
        lines.append(polish(signals, line, CONTINUITY))
    return lines


def lines_from_audio(
    signals: Signals, bpm0: float, penalty_bars: float, anchor: tuple[float, float] | None
) -> list[Line]:
    """Le rette di battiti dell'audio, una per tratto. `anchor` è (periodo, fase) di una griglia
    già buona, che decide la fase del primo tratto se ha il suo tempo."""
    if bpm0 < SLOW_BPM:
        fast_anchor = (anchor[0] / 2, anchor[1]) if anchor is not None else None
        return _halve(signals, _lines(signals, 2 * bpm0, penalty_bars, fast_anchor), anchor)
    return _lines(signals, bpm0, penalty_bars, anchor)


# --- dalle rette alla griglia --------------------------------------------------------------------


def beats_from_lines(lines: list[Line]) -> np.ndarray:
    """Tutti i battiti: quelli di ogni retta nel suo tratto; al confine, i battiti del raccordo
    riempiono lo spazio tra l'ultimo battito di una retta e il primo della dopo."""
    out: list[float] = []
    for i, line in enumerate(lines):
        times = line.beats()
        if i > 0 and out:
            last = out[-1]
            times = times[times > last + 0.5 * line.period]
            if len(times):
                gap = times[0] - last
                n = max(1, round(gap / ((line.period + lines[i - 1].period) / 2)))
                out += [last + gap * k / n for k in range(1, n)]
        out += list(times)
    return np.asarray(out)


def choose_meter(signals: Signals, beats: np.ndarray) -> tuple[int, int]:
    """(battiti per battuta, primo «uno») dal termine «uno», su battiti qualsiasi."""
    gaps = np.diff(beats, append=beats[-1] + (beats[-1] - beats[-2]))
    salience = downbeat_salience(signals, beats, gaps)
    idx = np.arange(len(beats))
    best: dict[int, tuple[float, int]] = {}
    for meter in METERS:
        scores = [
            salience[idx % meter == k].mean() - salience[idx % meter != k].mean()
            for k in range(meter)
        ]
        best[meter] = (max(scores), int(np.argmax(scores)))
    meter = 3 if best[3][0] > best[4][0] + METER_MARGIN else 4
    return meter, best[meter][1]


def grid_from_beats(beats: np.ndarray, k: int, per_bar: int = 4) -> Grid:
    """La griglia che passa per i battiti (con «uno» al battito k): battute di durata uguale di
    seguito diventano un marcatore; una battuta diversa (raccordo) ha il suo."""
    bars = beats[k::per_bar]
    if len(bars) < 2:
        raise ValueError("servono almeno due battute")
    markers: list[TempoMarker] = []
    run_start, run_sum, run_n = 0, 0.0, 0
    for n, d in enumerate(np.diff(bars)):
        if run_n and abs(d - run_sum / run_n) > TOLERANCE_S:
            markers.append(
                TempoMarker(bar=run_start, bpm=60.0 * per_bar * run_n / run_sum, beats=per_bar)
            )
            run_start, run_sum, run_n = n, 0.0, 0
        run_sum += d
        run_n += 1
    markers.append(TempoMarker(bar=run_start, bpm=60.0 * per_bar * run_n / run_sum, beats=per_bar))
    return Grid(first_bar_s=float(bars[0]), markers=tuple(markers))


def coherence_candidates(
    signals: Signals, steady: Grid, fixed: Grid, penalties: tuple[float, ...] = PENALTIES
) -> list[tuple[str, Grid]]:
    """Il tempo fisso `fixed` e le mappe a tratti, una per ogni penalità che dà un numero diverso
    di tratti (anche un tratto solo). `steady` dà il tempo di partenza dell'analisi."""
    anchor = (60.0 / fixed.markers[0].bpm, fixed.first_bar_s)
    out = [("fisso", fixed)]
    seen: set[int] = set()
    for penalty in penalties:
        lines = lines_from_audio(signals, steady.markers[0].bpm, penalty, anchor)
        if len(lines) in seen:
            continue
        seen.add(len(lines))
        beats = beats_from_lines(lines)
        beats = beats[beats >= 0]
        meter, k = choose_meter(signals, beats)
        out.append((f"p{penalty:g}:{len(lines)}t", grid_from_beats(beats, k, meter)))
    return out

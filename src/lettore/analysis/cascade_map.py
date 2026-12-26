"""Griglia a cascata (m19.9.18.3, rotta m19.9.18.4): la griglia ritmica di un brano calcolata
sezione per sezione. È l'analisi predefinita dell'app (bozza e «Analizza il brano» con le sezioni
dell'utente); `tempo_map.draft_with_tempo_map` resta come la strada a tratti. Parte da una griglia
già buona e ne toglie la deriva.

Sull'audio vero (suoni lunghi e impastati) un attacco netto c'è sul 15 % dei battiti, e un
inseguimento battito per battito deriva. Qui si cerca l'attacco solo dove c'è quasi sempre, agli
inizi di sezione (l'utente li mette sui colpi netti), e il resto lo dà l'inviluppo.

1. Il tempo di ogni sezione dall'inviluppo degli attacchi ripiegato sul periodo (`tempo_map.Fold`,
   come `_section_map`): BPM tondo se l'allineamento perde poco. Una sezione troppo corta o
   senza un picco chiaro non ha un tempo suo: prende quello delle vicine, o è un raccordo.
2. L'attacco vero all'inizio di ogni sezione (`attack_time` cercato attorno all'istante della
   sezione, in secondi, per una scheda che sbaglia di ~±100 ms; se non c'è, attorno al battito
   previsto dalla sezione prima): l'istante dell'attacco è un ancoraggio.
3. Sezioni di seguito con lo stesso tempo sono un tratto: con almeno 3 ancoraggi la retta
   (`fit_tempo`) dà tempo e fase dai colpi veri; con meno, il tempo dall'inviluppo di tutto il
   tratto e la fase dagli ancoraggi. Un ancoraggio fuori fase di oltre 15 ms dai vicini è un salto
   di fase (altro tratto, stesso tempo). Senza ancoraggi, la fase è quella dell'inviluppo più il
   ritardo del suo picco rispetto agli attacchi, misurato sul brano stesso: il picco arriva dopo
   l'attacco, e da solo non basta.
   I battiti si numerano coi tempi stimati, non con la griglia di partenza (`_Tempos`): il primo
   ancoraggio ha il battito di partenza più vicino alla sua sezione, i successivi (e la fase
   dal solo inviluppo) contano i battiti dall'ultimo battito noto lungo i tempi stimati, con una
   rampa lineare nelle sezioni senza tempo. Dopo un cambio di tempo la griglia di partenza
   (una bozza con un tempo solo) conta male le battute, e questo conto no.
4. Tra due tratti a tempi diversi: se tra loro c'è una sezione non stimata, è il raccordo
   (`bridge`), che atterra sul primo battito del tratto dopo; se sono adiacenti, cambio netto
   con l'ultima battuta prima che si allunga o accorcia fino al primo battito dopo. Tempi
   uguali e fase diversa è un salto di fase: si segnala, il tempo non cambia.
5. Il «uno» è quello della griglia di partenza dove il conto dei battiti parte (stessi battiti per
   battuta, anche dove la metrica cambia): cambiano i secondi. Le sezioni sul nuovo inizio di
   battuta più vicino (entro SNAP_S) ci vanno; le altre tengono la loro battuta e il loro punto
   dentro la battuta; l'intro comincia sul primo «uno» e l'audio prima è la sua pre-sezione.
6. Punti sospetti: i passaggi dove gli attacchi trovati sui battiti della griglia nuova si
   staccano di oltre 20 ms per più di una battuta (un passaggio in controtempo).
"""

from __future__ import annotations

import math
from collections.abc import Callable, Collection, Sequence
from dataclasses import dataclass, replace
from functools import partial
from pathlib import Path

import numpy as np

from lettore.analysis.audio import load_mono_at
from lettore.analysis.cascade import (
    TempoFit,
    attack_time,
    bridge,
    fit_tempo,
    intro_with_pickup,
)
from lettore.analysis.sections import MIN_CONTRAST, draft_sections, propose_sections, pulse_contrast
from lettore.analysis.tempo import FINE_RATE, _onset_envelope, analyze_with_envelope, steady_grid
from lettore.analysis.tempo_map import (
    HOP,
    MIN_SECTION_BEATS,
    RATE,
    SECTION_BAND,
    SECTION_STEP_S,
    Fold,
    Suspect,
    SuspectKind,
    best_tempo,
    round_tempo,
    section_suspects,
)
from lettore.domain.grid import bar_index_at, bar_start_s, snap_to_bar
from lettore.domain.sheet import Grid, Section, Sheet, TempoMarker
from lettore.domain.track import Track

# l'attacco all'inizio di una sezione (`_start_attack`)
REACH_S = 0.15  # la griglia di partenza sbaglia al più di così: si cerca fin lì
REACH_STEP_S = 0.01  # passo dei punti da cui si cerca; un attacco vero lo trovano in tanti
CLUSTER_S = 0.004  # attacchi trovati entro 4 ms sono lo stesso
MIN_VOTES = 4  # i punti di ricerca che devono trovarlo: sotto, è il bordo di una finestra
PREDICT_MIN_S = 0.03  # il battito previsto dalla sezione prima si prova oltre 30 ms dall'inizio

# il tempo di una sezione e di un tratto (`_section_tempo`, `_runs`)
GROUP_TEMPO = 0.01  # sezioni entro l'1 % dal tempo del tratto ne fanno parte...
TEMPO_STEPS = 3.0  # ...se la differenza non supera 3 passi di ricerca (`_same_run`): una
# sezione lunga misura il tempo a una frazione di punto percentuale, e uno 0,75 % lo vede
AGREE_TEMPO = 0.0003  # la retta degli attacchi vale se sta entro lo 0,03 % dal tempo dell'inviluppo

# la fase di un tratto
LAG_MIN_BEATS = 10  # battiti con un attacco per misurare il ritardo del picco in una sezione
LAG_MAX_MAD_S = 0.004  # e lo scarto (MAD) sotto cui quel ritardo è affidabile
FIRST_BAR_TOL_S = 0.03  # una prima battuta a meno di 30 ms prima di 0 s è ancora la battuta 0

# gli attacchi fuori retta (`_jumps`)
JUMP_S = 0.020  # un attacco oltre 20 ms dalla retta è fuori: non conta per il tempo
JUMP_BEATS = 5  # attacchi di fila fuori retta (più di una battuta in 4/4) fanno un punto sospetto
MIN_INLIERS = 0.6  # con meno attacchi vicini alla retta la sezione non ha un tempo solo

# tratti
SAME_TEMPO = 0.003  # due tratti entro lo 0,3 % hanno lo stesso tempo (un salto di fase)
PHASE_JUMP_S = 0.030  # gli ancoraggi di un tratto stanno entro 30 ms dalla sua fase

# il passaggio tra due tratti (`_Builder.cross`)
MAX_BRIDGE_BARS = 4  # un raccordo dura al massimo 4 battute
ABSORB_RANGE = (0.5, 1.5)  # l'ultima battuta prima di un cambio netto: da metà a una volta e mezza
ABSORB_MIN_S = 0.002  # sotto 2 ms di scarto la battuta non ha bisogno del suo marcatore
LONG_BAR = 0.05  # una battuta di raccordo oltre il 5 % dal solito si segnala

# le sezioni sulla griglia nuova (`_move`)
SNAP_S = 0.05  # una sezione a meno di 50 ms da un inizio di battuta nuovo ci va


@dataclass(frozen=True)
class CascadeMap:
    """La griglia a cascata, le sezioni della scheda spostate su di essa e i punti sospetti."""

    grid: Grid
    sections: tuple[Section, ...]
    suspects: tuple[Suspect, ...]


@dataclass(frozen=True)
class _Beats:
    """I battiti della griglia di partenza: indice globale (dalla battuta 0, negativo prima) e
    istante."""

    index: np.ndarray
    time_s: np.ndarray


@dataclass(frozen=True)
class _Estimate:
    """Una sezione col suo tempo e i suoi ancoraggi (battito e istante dell'attacco vero)."""

    position: int
    span: tuple[float, float]
    bpm: float
    anchors: tuple[tuple[int, float], ...]
    reference_bpm: float = 0.0  # il tempo della griglia di partenza nella sezione
    dropped_bpm: float | None = None  # il tempo dell'inviluppo scartato per quello delle vicine


@dataclass(frozen=True)
class _Run:
    """Un tratto: sezioni stimate (dalla `first` alla `last`) con un tempo e una fase sola."""

    first: int
    last: int
    index: np.ndarray  # i battiti con un attacco
    attacks_s: np.ndarray
    fit: TempoFit
    unverified: bool = False  # fase dal solo inviluppo, senza un ritardo del picco misurato
    kept_bpm: float | None = None  # il tempo dell'inviluppo scartato per quello della partenza


# --- la griglia di partenza ---


def _meter(reference: Grid, bar: int) -> int:
    """I battiti della battuta `bar` (prima della 0, quelli del primo marcatore)."""
    return next((m.beats for m in reversed(reference.markers) if m.bar <= bar), 4)


def _beats_before(reference: Grid, bar: int) -> int:
    """I battiti dalla battuta 0 all'inizio di `bar`: negativi per le battute prima della 0."""
    markers = reference.markers
    if bar <= 0:
        return markers[0].beats * bar
    total = 0
    for marker, following in zip(markers, [*markers[1:], None], strict=True):
        end = bar if following is None else min(bar, following.bar)
        total += marker.beats * max(0, end - marker.bar)
    return total


def _reference_beats(reference: Grid, duration_s: float) -> _Beats:
    index: list[int] = []
    times: list[float] = []
    n = bar_index_at(reference, 0.0)
    while (start := bar_start_s(reference, n)) < duration_s:
        length = bar_start_s(reference, n + 1) - start
        beats = _meter(reference, n)
        first = _beats_before(reference, n)
        for k in range(beats):
            when = start + k * length / beats
            if 0.0 <= when < duration_s:
                index.append(first + k)
                times.append(when)
        n += 1
    return _Beats(np.array(index, dtype=np.int64), np.array(times, dtype=np.float64))


# --- 1. il tempo di ogni sezione e i suoi attacchi ---


def _spans(sections: Sequence[Section], duration_s: float) -> list[tuple[float, float]]:
    """Dove sta ogni sezione: dalla sua pre-sezione (o dal suo inizio) a quella della sezione
    dopo. La prima parte da 0: l'audio prima del suo inizio è suo."""
    if not sections:
        return [(0.0, duration_s)]
    lows = [0.0] + [min(s.start_s, s.pre_start_s) for s in sections[1:]]
    return list(zip(lows, [*lows[1:], duration_s], strict=True))


def _line(fit: TempoFit, index: float) -> float:
    """L'istante del battito `index` secondo la retta di `fit`."""
    return fit.phase_s + index * 60.0 / fit.bpm


def _circular(value: float, period: float) -> float:
    """`value` riportato in [-period/2, period/2): lo scarto tra due fasi."""
    return (value + period / 2.0) % period - period / 2.0


class _Tempos:
    """Il tempo stimato lungo il brano, per contare i battiti tra due istanti senza la griglia di
    partenza: costante nelle sezioni che hanno un tempo; nelle sezioni senza tempo una rampa
    lineare dal tempo prima a quello dopo (come una rampa della griglia, lineare in BPM nel
    tempo); prima della prima e dopo l'ultima il tempo vicino."""

    def __init__(self, spans: Sequence[tuple[float, float]], tempos: dict[int, float]) -> None:
        self._segments: list[tuple[float, float, float, float]] = []
        for i, (start, end) in enumerate(spans):
            if i in tempos:
                self._segments.append((start, end, tempos[i], tempos[i]))
                continue
            before = next((j for j in range(i - 1, -1, -1) if j in tempos), None)
            after = next((j for j in range(i + 1, len(spans)) if j in tempos), None)
            if before is None or after is None:
                bpm = tempos[after if before is None else before]
                self._segments.append((start, end, bpm, bpm))
                continue
            t0, t1 = spans[before][1], spans[after][0]

            def at(
                t: float, t0: float = t0, t1: float = t1, before: int = before, after: int = after
            ) -> float:
                return tempos[before] + (tempos[after] - tempos[before]) * (t - t0) / (t1 - t0)

            self._segments.append((start, end, at(start), at(end)))

    def beats(self, start_s: float, end_s: float) -> float:
        """I battiti tra due istanti (negativi se `end_s` viene prima)."""
        if end_s < start_s:
            return -self.beats(end_s, start_s)
        first, last = self._segments[0], self._segments[-1]
        total = max(0.0, min(end_s, first[0]) - start_s) * first[2] / 60.0
        total += max(0.0, end_s - max(start_s, last[1])) * last[3] / 60.0
        for t0, t1, b0, b1 in self._segments:
            low, high = max(start_s, t0), min(end_s, t1)
            if high > low:
                total += (
                    (b0 + (b1 - b0) * ((low + high) / 2.0 - t0) / (t1 - t0)) * (high - low) / 60.0
                )
        return total


def _section_tempo(
    env: np.ndarray, fps: float, span: tuple[float, float], ref_bpm: float
) -> float | None:
    """Il BPM di una sezione dall'inviluppo ripiegato, come `_section_map`: il migliore entro
    SECTION_BAND da `ref_bpm`, intero se l'allineamento perde poco. `None` se la sezione è
    troppo corta, se il tempo sta ai margini della ricerca o se l'allineamento al tempo scelto
    non si stacca dalla mediana (nessun picco chiaro: una sezione di pochi battiti o un fruscio)."""
    if (span[1] - span[0]) * ref_bpm * (1 - SECTION_BAND) / 60.0 < MIN_SECTION_BEATS:
        return None
    fold = Fold(env, 0.0, span[0], span[1], fps)
    found = best_tempo(fold, ref_bpm, span[1] - span[0])
    if found is None:
        return None
    bpm = round_tempo(fold, found)
    return bpm if pulse_contrast(fold, bpm) >= MIN_CONTRAST else None


def _start_attack(y: np.ndarray, rate: int, near_s: float) -> float | None:
    """L'attacco netto vicino a `near_s`, anche con la griglia di partenza sbagliata di REACH_S.
    `attack_time` cerca da ogni punto in una finestra di -80/+140 ms: un attacco vero lo trovano
    molti punti di ricerca (stesso istante), il bordo di una finestra in mezzo a una nota lunga
    uno solo. Vince l'istante trovato da più punti (a parità, il più vicino); sotto MIN_VOTES
    punti, nessun attacco."""
    found = sorted(
        a
        for d in np.arange(-REACH_S, REACH_S + 1e-9, REACH_STEP_S)
        if (a := attack_time(y, rate, near_s + float(d))) is not None
    )
    clusters: list[list[float]] = []
    for a in found:
        if clusters and a - clusters[-1][-1] <= CLUSTER_S:
            clusters[-1].append(a)
        else:
            clusters.append([a])
    if not clusters:
        return None
    best = max(clusters, key=lambda c: (len(c), -abs(float(np.median(c)) - near_s)))
    return float(np.median(best)) if len(best) >= MIN_VOTES else None


def _confirmed_attack(y: np.ndarray, rate: int, near_s: float) -> float | None:
    """L'attacco vicino a `near_s` solo se è vero: un attacco si ritrova cercando da lui stesso,
    il bordo di una finestra dentro una nota lunga no."""
    attack = attack_time(y, rate, near_s)
    if attack is None:
        return None
    again = attack_time(y, rate, attack)
    return attack if again is not None and abs(again - attack) <= CLUSTER_S else None


def _predicted_beat(near_s: float, last: tuple[float, float] | None, bpm: float) -> float:
    """Dove cade il battito vicino a `near_s` secondo l'ultimo attacco trovato (istante e tempo
    della sua sezione): la sua retta, se il tempo è lo stesso. Altrimenti `near_s`."""
    if last is None or abs(bpm / last[1] - 1) > GROUP_TEMPO:
        return near_s
    return last[0] + round((near_s - last[0]) * bpm / 60.0) * 60.0 / bpm


def _anchors(
    y: np.ndarray,
    rate: int,
    beats: _Beats,
    section: Section,
    predict: Callable[[float], float] | None = None,
) -> tuple[tuple[int, float], ...]:
    """Gli attacchi veri agli inizi della sezione (la sua pre-sezione e il suo inizio, in secondi):
    per ognuno il battito della griglia di partenza più vicino e l'istante dell'attacco. Il
    battito è solo un'ipotesi per il primo ancoraggio del brano: gli altri si numerano coi tempi
    stimati (`_runs`). Senza un attacco vicino al punto, una seconda ipotesi: dove `predict` dice
    che cade il battito (la retta della sezione prima), per le sezioni che non stanno sui colpi."""
    points = [section.start_s] if section.pre_s is None else [section.pre_s, section.start_s]
    out = []
    for near in points:
        attack = _start_attack(y, rate, near)
        target = near
        if attack is None and predict is not None:
            guess = predict(near)
            if abs(guess - near) > PREDICT_MIN_S:
                attack = _start_attack(y, rate, guess)
                target = attack if attack is not None else near
        if attack is not None:
            out.append((int(beats.index[int(np.argmin(np.abs(beats.time_s - target)))]), attack))
    return tuple(out)


def _own_or_neighbor(
    env: np.ndarray, fps: float, span: tuple[float, float], bpm: float, others: Sequence[float]
) -> tuple[float, float | None]:
    """Il tempo di una sezione: `bpm` solo se spiega gli attacchi della sezione almeno MIN_CONTRAST
    volte meglio del tempo di una delle `others` (le vicine, il brano intero); altrimenti il tempo
    di quella che li spiega meglio, e `bpm` come tempo scartato. Una sezione corta o rarefatta ha
    un picco casuale a un tempo qualunque (119,8 dentro un brano a 130), e un tempo che il resto
    del brano spiega quasi altrettanto bene non è un cambio di tempo."""
    if any(abs(other / bpm - 1) <= AGREE_TEMPO for other in others):
        return bpm, None
    fold = Fold(env, 0.0, span[0], span[1], fps)
    best = max(others, key=lambda other: fold.align(other)[0], default=None)
    if best is not None and fold.align(bpm)[0] < MIN_CONTRAST * fold.align(best)[0]:
        return best, bpm
    return bpm, None


def _estimates(
    y: np.ndarray,
    rate: int,
    env: np.ndarray,
    fps: float,
    beats: _Beats,
    sections: Sequence[Section],
    spans: list[tuple[float, float]],
    bridges: Collection[int] = (),
) -> list[_Estimate]:
    """Le sezioni che hanno un tempo, ognuna con i suoi ancoraggi. Un raccordo (`bridges`: le sue
    posizioni) non ne ha uno suo, qualunque sia la sua durata. Il tempo di una sezione che il
    resto del brano spiega quasi altrettanto bene non vale (`_own_or_neighbor`)."""
    found: list[tuple[int, tuple[float, float], float, float]] = []
    for position, span in enumerate(spans):
        if position in bridges:
            continue
        inside = (beats.time_s >= span[0]) & (beats.time_s < span[1])
        if inside.sum() < 2:
            continue
        ref_bpm = 60.0 / float(np.median(np.diff(beats.time_s[inside])))
        bpm = _section_tempo(env, fps, span, ref_bpm)
        if bpm is not None:
            found.append((position, span, bpm, ref_bpm))
    if not found:
        return []
    overall = _group_bpm([_Estimate(p, span, bpm, ()) for p, span, bpm, _ in found])
    out: list[_Estimate] = []
    last: tuple[float, float] | None = None  # l'ultimo attacco trovato e il tempo della sua sezione
    for i, (position, span, own, reference_bpm) in enumerate(found):
        before = [out[-1].bpm] if out else []
        after = [found[i + 1][2]] if i + 1 < len(found) else []
        others = [overall, *before, *after]
        bpm, dropped = _own_or_neighbor(env, fps, span, own, others)

        def predict(
            near: float, bpm: float = bpm, last: tuple[float, float] | None = last
        ) -> float:
            """Il battito dopo `near` previsto dall'ultimo attacco, se il tempo è lo stesso."""
            if last is None or abs(bpm / last[1] - 1) > GROUP_TEMPO:
                return near
            return last[0] + round((near - last[0]) * bpm / 60.0) * 60.0 / bpm

        anchors = (
            _anchors(y, rate, beats, sections[position], predict)
            if position < len(sections)
            else ()
        )
        out.append(
            _Estimate(position, span, bpm, anchors, reference_bpm, None if anchors else dropped)
        )
        if anchors:
            last = (anchors[-1][1], bpm)
    return out


# --- 2. i tratti ---


def _masked_fold(env: np.ndarray, fps: float, group: Sequence[_Estimate]) -> Fold:
    """L'inviluppo delle sole sezioni di `group`, ripiegabile su un periodo."""
    keep = np.zeros(len(env), dtype=bool)
    for e in group:
        keep[max(0, int(e.span[0] * fps)) : int(e.span[1] * fps) + 1] = True
    return Fold(np.where(keep, env, 0.0), 0.0, group[0].span[0], group[-1].span[1], fps)


def _fit_line(index: np.ndarray, attacks_s: np.ndarray) -> TempoFit:
    """La retta di `fit_tempo` sugli attacchi vicini a una retta robusta (mediana delle
    pendenze tra coppie di battiti): un attacco sbagliato non storce il tempo, come invece fa il
    primo passo ai minimi quadrati."""
    beats = index.astype(np.float64)
    first, second = np.triu_indices(len(beats), 1)
    slopes = (attacks_s[second] - attacks_s[first]) / (beats[second] - beats[first])
    slope = float(np.median(slopes))
    phase = float(np.median(attacks_s - slope * beats))
    near = np.abs(attacks_s - (phase + slope * beats)) <= JUMP_S
    if near.sum() < 2 or np.ptp(beats[near]) == 0:
        near = np.ones(len(beats), dtype=bool)
    return fit_tempo(index[near], attacks_s[near])


def _whole_line(line: TempoFit, bpm: float, index: np.ndarray, attacks_s: np.ndarray) -> TempoFit:
    """La retta degli attacchi con il tempo tondo del tratto (`bpm`, intero o x,5 se l'inviluppo
    lo ha scelto così), se nessun attacco sta oltre JUMP_S da essa: con pochi colpi su suoni lunghi
    un attacco sbagliato di una decina di millisecondi storce il tempo libero (67,992 invece di 68:
    30 ms in cinque minuti), e un tempo tondo che i colpi reggono è la scelta più probabile."""
    if line.bpm == bpm or bpm * 2 != round(bpm * 2):
        return line
    period = 60.0 / bpm
    phase = float(np.median(attacks_s - index * period))
    off = attacks_s - (phase + index * period)
    if float(np.max(np.abs(off))) > JUMP_S:
        return line
    return TempoFit(bpm, phase, float(np.sqrt(np.mean(off**2))), (), True)


def _section_phase(group: Sequence[_Estimate], period: float) -> list[float | None]:
    """La fase di ogni sezione dei suoi ancoraggi (istante del battito 0 al tempo `period`), o
    `None` senza ancoraggi. Un ancoraggio solo in mezzo a due che concordano, e lui no, è un
    attacco sbagliato: si butta."""
    phases: list[float | None] = [
        float(np.median([a - k * period for k, a in e.anchors])) if e.anchors else None
        for e in group
    ]
    known = [(i, p) for i, p in enumerate(phases) if p is not None]
    for (_, before), (here, p), (_, after) in zip(known, known[1:], known[2:], strict=False):
        if (
            abs(p - before) > PHASE_JUMP_S
            and abs(p - after) > PHASE_JUMP_S
            and abs(before - after) <= PHASE_JUMP_S
        ):
            phases[here] = None
    return phases


def _phase_cuts(phases: Sequence[float | None]) -> list[int]:
    """Dove la fase salta di oltre PHASE_JUMP_S tra una sezione con ancoraggi e quelle del suo
    pezzo (la mediana delle fasi del pezzo): gli indici delle sezioni da cui comincia un pezzo
    nuovo (sempre incluso lo 0). Gli ancoraggi sui suoni lunghi sbagliano di una decina di
    millisecondi, un salto vero di più."""
    cuts = [0]
    piece: list[float] = []
    for i, p in enumerate(phases):
        if p is None:
            continue
        if piece and abs(p - float(np.median(piece))) > PHASE_JUMP_S:
            cuts.append(i)
            piece = []
        piece.append(p)
    return cuts


def _envelope_phase(
    fold: Fold, bpm: float, lag_s: float, around_s: float, locate: Callable[[float], int]
) -> tuple[float, float, int]:
    """L'istante del battito 0 secondo l'inviluppo ripiegato più il suo ritardo `lag_s` (negativo:
    il picco segue l'attacco), partendo dal battito vicino a `around_s`; `locate` dà il numero di
    un battito dal suo istante. Restituisce anche quel battito: istante e numero."""
    period = 60.0 / bpm
    peak = fold.align(bpm)[1] + lag_s
    when = peak + round((around_s - peak) / period) * period
    index = locate(when)
    return when - index * period, when, index


def _measure_lag(
    y: np.ndarray,
    rate: int,
    env: np.ndarray,
    fps: float,
    estimates: Sequence[_Estimate],
    tempos: dict[int, float],
    beats: _Beats,
) -> float | None:
    """Di quanto il picco dell'inviluppo segue l'attacco in questo brano (di solito negativo,
    in secondi): la mediana, sulle sezioni che hanno un attacco all'inizio, di (attacco meno la
    fase dell'inviluppo). Senza nessuna, la mediana degli scarti battito per battito, sulle sezioni
    dove sono pochi e uguali (MAD sotto LAG_MAX_MAD_S). Senza nulla, `None`."""
    anchored = []
    for e in estimates:
        if not e.anchors:
            continue
        bpm = tempos[e.position]
        period = 60.0 / bpm
        phase = Fold(env, 0.0, e.span[0], e.span[1], fps).align(bpm)[1]
        anchored.append(_circular(e.anchors[0][1] - phase, period))
    if anchored:
        return float(np.median(anchored))
    lags = []
    for e in estimates:
        bpm = tempos[e.position]
        period = 60.0 / bpm
        phase = Fold(env, 0.0, e.span[0], e.span[1], fps).align(bpm)[1]
        first = int(np.ceil((e.span[0] - phase) / period))
        times = phase + np.arange(first, int((e.span[1] - phase) / period) + 1) * period
        found = [a - t for t in times if (a := _confirmed_attack(y, rate, float(t))) is not None]
        if len(found) >= LAG_MIN_BEATS:
            med = float(np.median(found))
            if float(np.median(np.abs(np.asarray(found) - med))) <= LAG_MAX_MAD_S:
                lags.append(med)
    return float(np.median(lags)) if lags else None


def _group_bpm(group: Sequence[_Estimate]) -> float:
    """Il tempo di un tratto dalle sue sezioni: la mediana pesata sulla loro durata, così una
    sezione corta e incerta non lo sposta."""
    order = sorted(group, key=lambda e: e.bpm)
    lengths = np.cumsum([e.span[1] - e.span[0] for e in order])
    return order[int(np.searchsorted(lengths, lengths[-1] / 2.0))].bpm


def _numbered(
    group: Sequence[_Estimate], known: tuple[float, int] | None, tempos: _Tempos
) -> tuple[list[_Estimate], tuple[float, int] | None]:
    """Le sezioni di `group` con gli ancoraggi numerati coi tempi stimati: ogni attacco ha il
    numero dell'ultimo battito noto (`known`: istante e numero) più i battiti contati fin lì.
    Senza un battito noto il primo ancoraggio tiene il numero della griglia di partenza. Torna
    anche l'ultimo battito noto."""
    out = []
    for e in group:
        anchors = []
        for hint, attack in e.anchors:
            index = hint if known is None else known[1] + round(tempos.beats(known[0], attack))
            anchors.append((index, attack))
            known = (attack, index)
        out.append(replace(e, anchors=tuple(anchors)))
    return out, known


def _beat_number(
    when_s: float, known: tuple[float, int] | None, tempos: _Tempos, beats: _Beats
) -> int:
    """Il numero del battito a `when_s`: dall'ultimo battito noto coi tempi stimati, o (se non ce
    n'è uno) quello della griglia di partenza più vicino."""
    if known is None:
        return int(beats.index[int(np.argmin(np.abs(beats.time_s - when_s)))])
    return known[1] + round(tempos.beats(known[0], when_s))


def _group_tempo(
    env: np.ndarray, fps: float, group: Sequence[_Estimate]
) -> tuple[float, float | None]:
    """Il tempo di un tratto: quello delle sue sezioni (`_group_bpm`). Se il tratto ha meno di 3
    attacchi (nessuna retta lo verifica), il tempo non è tondo e dista meno di GROUP_TEMPO dalla
    griglia di partenza, vale solo se spiega l'inviluppo del tratto MIN_CONTRAST volte meglio del
    tempo della partenza; altrimenti resta quello della partenza (suoni morbidi e un polso
    irregolare hanno un picco largo: 110,1 invece di 110,0 sposta le battute di decine di
    millisecondi senza una prova). Con il tempo scartato, per segnalarlo."""
    bpm = _group_bpm(group)
    known = [e.reference_bpm for e in group if e.reference_bpm]
    if sum(len(e.anchors) for e in group) >= 3 or bpm * 2 == round(bpm * 2) or not known:
        return bpm, None
    reference = float(np.median(known))
    if abs(bpm / reference - 1) > GROUP_TEMPO:
        return bpm, None
    fold = _masked_fold(env, fps, group)
    if fold.align(bpm)[0] >= MIN_CONTRAST * fold.align(reference)[0]:
        return bpm, None
    return reference, bpm


def _same_run(group: Sequence[_Estimate], e: _Estimate) -> bool:
    """`e` sta nel tratto `group`: il suo tempo è entro GROUP_TEMPO da quello del tratto, e la
    differenza non supera TEMPO_STEPS passi di ricerca del tempo, quanto sa misurare la più corta
    tra la sezione e la più lunga del tratto (`best_tempo`: un passo sposta di SECTION_STEP_S
    l'ultimo battito, cioè SECTION_STEP_S / durata del tempo). Una sezione corta ha un tempo
    impreciso e si fonde col tratto; due lunghe che differiscono dello 0,75 % no."""
    center = _group_bpm(group)
    difference = abs(e.bpm / center - 1)
    if difference > GROUP_TEMPO:
        return False
    longest = max(m.span[1] - m.span[0] for m in group)
    step = SECTION_STEP_S * (1 / (e.span[1] - e.span[0]) + 1 / longest)
    return difference <= max(TEMPO_STEPS * step, AGREE_TEMPO)


def _runs(
    y: np.ndarray,
    rate: int,
    env: np.ndarray,
    fps: float,
    beats: _Beats,
    estimates: list[_Estimate],
    spans: list[tuple[float, float]],
) -> list[_Run]:
    """I tratti: sezioni di seguito con lo stesso tempo (entro GROUP_TEMPO), ognuno spezzato
    dove la fase salta. Tempo: la retta degli ancoraggi se sono almeno 3, regge e concorda con
    l'inviluppo; altrimenti l'inviluppo di tutto il tratto. Fase: quella degli ancoraggi, o
    dell'inviluppo col ritardo del picco per un pezzo che non ne ha. I battiti si numerano di
    tratto in tratto coi tempi stimati: da un battito noto (l'ultimo ancoraggio, o il battito
    della fase dall'inviluppo) si contano quelli fino al successivo."""
    if not estimates:
        return []
    groups: list[list[_Estimate]] = []
    for e in estimates:
        if groups and _same_run(groups[-1], e):
            groups[-1].append(e)
        else:
            groups.append([e])

    checked = [_group_tempo(env, fps, g) for g in groups]
    group_tempos = [t for t, _ in checked]
    tempos = {e.position: t for g, t in zip(groups, group_tempos, strict=True) for e in g}
    counter = _Tempos(spans, tempos)
    lag: list[float | None] = []  # il ritardo del picco, misurato la prima volta che serve
    known: tuple[float, int] | None = None  # un battito noto: istante e numero
    runs: list[_Run] = []
    for group, (bpm, kept) in zip(groups, checked, strict=True):
        group, known = _numbered(group, known, counter)
        anchors = [a for e in group for a in e.anchors]
        index = np.array([k for k, _ in anchors], dtype=np.int64)
        attacks = np.array([a for _, a in anchors], dtype=np.float64)
        line: TempoFit | None = None
        if len(anchors) >= 3:
            line = _fit_line(index, attacks)
            inside = np.abs(attacks - (line.phase_s + index * 60.0 / line.bpm)) <= JUMP_S
            if abs(line.bpm / bpm - 1) <= AGREE_TEMPO and float(np.mean(inside)) >= MIN_INLIERS:
                line = _whole_line(line, bpm, index, attacks)
                bpm = line.bpm
            else:
                line = None
        period = 60.0 / bpm
        phases = _section_phase(group, period)
        cuts = _phase_cuts(phases)
        if len(cuts) > 1:
            line = None  # un salto di fase: ogni pezzo ha la sua fase, col tempo di tutti
        for start, end in zip(cuts, [*cuts[1:], len(group)], strict=True):
            piece = group[start:end]
            keep = [
                (k, a)
                for e, p in zip(piece, phases[start:end], strict=True)
                if p is not None
                for k, a in e.anchors
            ]
            p_index = np.array([k for k, _ in keep], dtype=np.int64)
            p_attacks = np.array([a for _, a in keep], dtype=np.float64)
            unverified = False
            if line is not None:
                fit = line
            elif keep:
                phase = float(np.median(p_attacks - p_index * period))
                rms = float(np.sqrt(np.mean((p_attacks - (phase + p_index * period)) ** 2)))
                fit = TempoFit(bpm, phase, rms, (), False)
            else:
                if not lag:
                    lag.append(_measure_lag(y, rate, env, fps, estimates, tempos, beats))
                fold = _masked_fold(env, fps, piece)
                middle = (piece[0].span[0] + piece[-1].span[1]) / 2.0

                locate = partial(_beat_number, known=known, tempos=counter, beats=beats)
                phase, when, number = _envelope_phase(fold, bpm, lag[0] or 0.0, middle, locate)
                fit = TempoFit(bpm, phase, 0.0, (), False)
                unverified = lag[0] is None
                if not anchors:
                    known = (when, number)
            runs.append(
                _Run(
                    piece[0].position, piece[-1].position, p_index, p_attacks, fit, unverified, kept
                )
            )
    return runs


def _off_line(run: _Run) -> np.ndarray:
    """Di quanto ogni attacco del tratto sta dalla sua retta."""
    return run.attacks_s - (run.fit.phase_s + run.index * 60.0 / run.fit.bpm)


def _predicted_attacks(y: np.ndarray, rate: int, run: _Run, span: tuple[float, float]) -> _Run:
    """Il tratto con per attacchi quelli trovati sui battiti che la sua retta predice (dove ce
    n'è uno): non un inseguimento, ogni battito si guarda da solo, vicino a dove la retta dice."""
    index, attacks = [], []
    period = 60.0 / run.fit.bpm
    first = math.ceil((span[0] - run.fit.phase_s) / period)
    last = math.floor((span[1] - run.fit.phase_s) / period)
    for k in range(first, last + 1):
        attack = _confirmed_attack(y, rate, _line(run.fit, k))
        if attack is not None:
            index.append(k)
            attacks.append(attack)
    return _Run(
        run.first,
        run.last,
        np.array(index, dtype=np.int64),
        np.array(attacks, dtype=np.float64),
        run.fit,
    )


def _jumps(run: _Run) -> list[Suspect]:
    """I passaggi dove gli attacchi si staccano dalla retta del tratto di oltre JUMP_S per più
    battute di fila (un passaggio in controtempo): il tempo non cambia, ma si controlla."""
    off = _off_line(run)
    bad = np.abs(off) > JUMP_S
    out: list[Suspect] = []
    k = 0
    while k < len(off):
        if not bad[k]:
            k += 1
            continue
        end = k
        while end + 1 < len(off) and bad[end + 1] and run.index[end + 1] - run.index[end] <= 2:
            end += 1
        if end - k + 1 >= JUMP_BEATS:
            worst = round(float(np.max(np.abs(off[k : end + 1]))) * 1000)
            start_s, end_s = (round(float(run.attacks_s[i]), 3) for i in (k, end))
            note = f"Battiti fuori dalla griglia fino a {worst} ms per {end - k + 1} battiti"
            out.append(Suspect(start_s, end_s, "battiti", note))
        k = end + 1
    return out


# --- 3. la griglia ---


class _Builder:
    """La griglia mentre cresce, tratto dopo tratto. Le battute sono quelle della griglia di
    partenza meno `shift` (le prime battute che cadrebbero prima di 0 s si tolgono): i tempi
    si leggono sui battiti, così una metrica diversa non cambia il tempo."""

    def __init__(self, reference: Grid, shift: int, fit: TempoFit) -> None:
        self.reference = reference
        self.shift = shift
        self.first_bar_s = max(0.0, _line(fit, _beats_before(reference, shift)))
        self.markers = [TempoMarker(bar=0, bpm=fit.bpm, beats=_meter(reference, shift))]
        self.suspects: list[Suspect] = []
        self._anchor = (0, self.first_bar_s)  # l'ultimo marcatore: battuta e istante

    def _beats(self, bar: int) -> int:
        return _beats_before(self.reference, bar + self.shift)

    def _time_at(self, bar: int) -> float:
        """L'istante della battuta `bar` (dall'ultimo marcatore in poi) secondo la griglia."""
        anchor_bar, anchor_s = self._anchor
        beats = self._beats(bar) - self._beats(anchor_bar)
        return anchor_s + beats * 60.0 / self.markers[-1].bpm

    def _suspect(self, start_s: float, end_s: float, kind: SuspectKind, note: str) -> None:
        self.suspects.append(Suspect(round(start_s, 3), round(end_s, 3), kind, note))

    def cross(self, fit: TempoFit, bar_ref: int, gap_bars: int) -> None:
        """Il passaggio al tratto che comincia alla battuta `bar_ref` della griglia di partenza,
        con `gap_bars` battute di sezioni non stimate in mezzo. A tempo uguale è un salto di fase
        (si segnala, il tempo non cambia); a tempo diverso con sezioni in mezzo è un raccordo
        che atterra sul primo battito dopo; altrimenti un cambio netto."""
        bar = bar_ref - self.shift
        current = self.markers[-1]
        if bar <= self._anchor[0]:
            note = f"Il tempo cambia a {fit.bpm:.1f} BPM ma il tratto prima non ha battute"
            self._suspect(self._time_at(bar), self._time_at(bar), "cambio", note)
            return
        land_s = _line(fit, _beats_before(self.reference, bar_ref))
        if abs(fit.bpm / current.bpm - 1) <= SAME_TEMPO:
            off = land_s - self._time_at(bar)
            note = (
                f"Salto di fase: da qui i battiti sono {round(abs(off) * 1000)} ms "
                f"{'dopo' if off > 0 else 'prima'} la griglia; il tempo resta {current.bpm:.1f} BPM"
            )
            self._suspect(land_s, land_s, "battuta", note)
        elif not (gap_bars > 0 and self._bridge(fit, bar, land_s, gap_bars)):
            self._sharp(fit, bar, land_s)

    def _bridge(self, fit: TempoFit, bar: int, land_s: float, gap_bars: int) -> bool:
        """Il raccordo di tante battute quante ne servono (le più vicine a quelle delle sezioni
        non stimate), col tempo del tratto prima fino alla sua partenza."""
        current = self.markers[-1]
        for bars in sorted(range(1, MAX_BRIDGE_BARS + 1), key=lambda b: (abs(b - gap_bars), b)):
            start_bar = bar - bars
            if start_bar < self._anchor[0]:
                continue
            start_s = self._time_at(start_bar)
            beats = _meter(self.reference, start_bar + self.shift)
            found = bridge(start_s, current.bpm, land_s, fit.bpm, beats, max_bars=bars)
            if found is None or found.bars != bars:
                continue
            if start_bar == self._anchor[0]:
                self.markers.pop()
            for m in found.markers:
                self.markers.append(m.model_copy(update={"bar": start_bar + m.bar}))
            self._anchor = (bar, land_s + found.landing_error_s)
            note = (
                f"Il tempo cambia in {bars} battute: da {current.bpm:.1f} a {fit.bpm:.1f} BPM, "
                "il raccordo atterra sul primo battito dopo"
            )
            self._suspect(start_s, land_s, "cambio", note)
            return True
        return False

    def _sharp(self, fit: TempoFit, bar: int, land_s: float) -> None:
        """Cambio netto sul confine: l'ultima battuta prima si allunga o accorcia fino al primo
        battito dopo (come nell'analisi attuale), poi il tempo nuovo."""
        current = self.markers[-1]
        last = bar - 1
        beats = _meter(self.reference, last + self.shift)
        anchor_s = self._time_at(bar)
        if last > self._anchor[0]:
            start_s = self._time_at(last)
            length = land_s - start_s
            normal = beats * 60.0 / current.bpm
            if ABSORB_RANGE[0] * normal < length < ABSORB_RANGE[1] * normal:
                if abs(length - normal) > ABSORB_MIN_S:
                    bpm = 60.0 * beats / length
                    self.markers.append(TempoMarker(bar=last, bpm=bpm, beats=beats))
                anchor_s = land_s
                if abs(length / normal - 1) > LONG_BAR:
                    note = (
                        f"Battuta di raccordo lunga il {round(length / normal * 100)} % del "
                        "solito: tiene ferme le battute dopo il cambio"
                    )
                    self._suspect(start_s, land_s, "battuta", note)
            else:
                note = "Il tratto dopo non cade sulle battute della griglia: da controllare"
                self._suspect(anchor_s, land_s, "battuta", note)
        beats = _meter(self.reference, bar + self.shift)
        self.markers.append(TempoMarker(bar=bar, bpm=fit.bpm, beats=beats))
        self._anchor = (bar, anchor_s)
        note = f"Il tempo cambia di colpo: da {current.bpm:.1f} a {fit.bpm:.1f} BPM"
        self._suspect(land_s, land_s, "cambio", note)

    def grid(self) -> Grid:
        """La griglia coi battiti di ogni battuta presi dalla griglia di partenza: dove là la
        metrica cambia (una battuta da 2 in mezzo al 4/4) cambia anche qui, col tempo in corso."""
        changes = [
            (m.bar - self.shift, m.beats)
            for before, m in zip(self.reference.markers, self.reference.markers[1:], strict=False)
            if m.beats != before.beats and m.bar > self.shift
        ]
        markers: list[TempoMarker] = []
        for marker, following in zip(self.markers, [*self.markers[1:], None], strict=True):
            beats = _meter(self.reference, marker.bar + self.shift)
            markers.append(marker.model_copy(update={"beats": beats}))
            if marker.gradual:
                continue
            end = following.bar if following is not None else None
            for bar, new_beats in changes:
                if bar > marker.bar and (end is None or bar < end):
                    markers.append(TempoMarker(bar=bar, bpm=marker.bpm, beats=new_beats))
        return Grid(first_bar_s=self.first_bar_s, markers=tuple(markers))


def _bar_of_beat(reference: Grid, index: int) -> int:
    """La battuta della griglia di partenza che comincia più vicino al battito `index`."""
    bar = index // _meter(reference, 0)
    while _beats_before(reference, bar + 1) <= index:
        bar += 1
    while _beats_before(reference, bar) > index:
        bar -= 1
    before, after = _beats_before(reference, bar), _beats_before(reference, bar + 1)
    return bar if index - before <= after - index else bar + 1


def _beat_at(run: _Run, when_s: float) -> int:
    """Il battito della retta del tratto più vicino a `when_s`."""
    return round((when_s - run.fit.phase_s) * run.fit.bpm / 60.0)


def _first_shift(reference: Grid, fit: TempoFit) -> int:
    """Le battute da togliere perché la prima non cada prima di 0 s. Una prima battuta a pochi
    millisecondi prima di 0 s (la stima sbaglia di quanto) è ancora la battuta 0: toglierla
    rinumererebbe tutte le altre."""
    shift = 0
    while _line(fit, _beats_before(reference, shift)) < -FIRST_BAR_TOL_S:
        shift += 1
    return shift


# --- 4. le sezioni ---


def _move(reference: Grid, grid: Grid, shift: int, when_s: float) -> float:
    """Dove va un punto della scheda sulla griglia nuova: sull'inizio di battuta nuovo se ce n'è
    uno entro SNAP_S (la scheda sta sui colpi veri, la griglia di partenza no); altrimenti lo
    stesso punto della stessa battuta."""
    snapped = snap_to_bar(grid, when_s)
    if abs(snapped - when_s) <= SNAP_S:
        return snapped
    n = bar_index_at(reference, when_s)
    start = bar_start_s(reference, n)
    fraction = (when_s - start) / (bar_start_s(reference, n + 1) - start)
    new_start = bar_start_s(grid, n - shift)
    return max(0.0, new_start + fraction * (bar_start_s(grid, n - shift + 1) - new_start))


def _move_sections(
    reference: Grid, grid: Grid, shift: int, sections: Sequence[Section]
) -> tuple[Section, ...]:
    picked = intro_with_pickup(sections, grid.first_bar_s)
    moved = []
    for original, section in zip(sections, picked, strict=True):
        if section != original:  # l'intro comincia già sul primo «uno»
            moved.append(section)
            continue
        update: dict[str, float] = {"start_s": _move(reference, grid, shift, section.start_s)}
        if section.pre_s is not None:
            update["pre_s"] = _move(reference, grid, shift, section.pre_s)
        moved.append(section.model_copy(update=update))
    return tuple(moved)


def analyze_cascade(
    y: np.ndarray,
    reference: Grid,
    sections: Sequence[Section],
    rate: int = RATE,
    bridges: Collection[int] = (),
) -> CascadeMap:
    """La griglia a cascata di `y` (mono a `rate`, di norma RATE), partendo da `reference` e
    dalle `sections` della scheda (in ordine di inizio). `reference` dà la numerazione delle
    battute, i battiti per battuta, il «uno» e il tempo attorno a cui cercare. Restituisce la
    griglia nuova, le sezioni sulle sue battute e i punti da controllare a orecchio. `bridges` sono
    le posizioni delle sezioni che sono un raccordo tra due tempi (una transizione): non hanno un
    tempo loro, e si legano alle vicine."""
    duration_s = len(y) / rate
    beats = _reference_beats(reference, duration_s)
    hop = max(1, round(HOP * rate / RATE))
    fps = rate / hop
    env = _onset_envelope(y, rate, hop)
    spans = _spans(sections, duration_s)
    estimates = _estimates(y, rate, env, fps, beats, sections, spans, bridges)
    runs = _runs(y, rate, env, fps, beats, estimates, spans)
    suspects: list[Suspect] = []
    if not runs:
        note = "Nessuna sezione con un tempo chiaro: la griglia di partenza resta com'è"
        suspects.append(Suspect(0.0, round(duration_s, 3), "battiti", note))
        return CascadeMap(reference, tuple(sections), tuple(suspects))
    for e in estimates:
        # solo dove nessun colpo del tratto ha verificato il tempo
        verified = any(len(r.index) and r.first <= e.position <= r.last for r in runs)
        if e.dropped_bpm is not None and not verified:
            note = (
                "Tempo delle vicine tenuto: l'inviluppo trova "
                f"{e.dropped_bpm:.2f} BPM ma, senza un colpo netto, non lo distingue da quello"
            )
            suspects.append(Suspect(round(e.span[0], 3), round(e.span[1], 3), "battiti", note))
    for run in runs:
        span = (spans[run.first][0], spans[run.last][1])
        suspects += _jumps(_predicted_attacks(y, rate, run, span))
        if run.kept_bpm is not None:
            note = (
                f"Tempo della griglia di partenza tenuto: l'inviluppo trova {run.kept_bpm:.2f} "
                "BPM, non tondo, ma senza colpi netti che lo verifichino non lo distingue da quello"
            )
            suspects.append(Suspect(round(span[0], 3), round(span[1], 3), "battiti", note))
        if run.unverified:
            note = (
                "Fase dal solo inviluppo degli attacchi, senza un attacco netto che ne misuri "
                "il ritardo: da controllare a orecchio"
            )
            suspects.append(Suspect(round(span[0], 3), round(span[1], 3), "battiti", note))

    shift = _first_shift(reference, runs[0].fit)
    builder = _Builder(reference, shift, runs[0].fit)
    for before, run in zip(runs, runs[1:], strict=False):
        # le battute si contano sui battiti dei tratti (coi tempi stimati), non sulla griglia di
        # partenza: dopo un cambio di tempo quella conta male
        bar = _bar_of_beat(reference, _beat_at(run, sections[run.first].start_s))
        gap = 0
        if run.first > before.last + 1:
            after = _bar_of_beat(reference, _beat_at(before, sections[before.last + 1].start_s))
            gap = bar - after
        builder.cross(run.fit, bar, gap)
    suspects += builder.suspects
    grid = builder.grid()
    moved = _move_sections(reference, grid, shift, sections)
    return CascadeMap(grid, moved, tuple(sorted(suspects, key=lambda s: s.start_s)))


def draft_with_cascade(track: Track, path: Path) -> tuple[Sheet, tuple[Suspect, ...]]:
    """La bozza di scheda da zero con la griglia a cascata: la bozza a tempo fisso dell'analisi,
    le sezioni proposte (`sections.propose_sections`: energia, impronta, tempo, accelerando) e
    `analyze_cascade` su di esse. Non è più la bozza predefinita dell'app (m19.9.26): lo è
    `hypotheses.draft_with_hypotheses`."""
    y, y_fine = load_mono_at(path, (RATE, FINE_RATE))  # una sola decodifica
    analysis, envelope = analyze_with_envelope(y, y_fine)
    reference = steady_grid(analysis)
    cues = propose_sections(y, reference, envelope)
    sections, bridges = draft_sections(cues, track.duration_s)
    found = analyze_cascade(y, reference, sections, RATE, bridges)
    sheet = Sheet(
        file=track.path,
        title=track.title,
        duration_s=track.duration_s,
        end_s=track.duration_s,
        grid=found.grid,
        sections=found.sections,
        note=(
            "Bozza automatica a cascata; "
            f"sicurezza del primo battito x{analysis.downbeat_confidence}."
        ),
    )
    return sheet, found.suspects + tuple(section_suspects(found.grid, sheet.sections))

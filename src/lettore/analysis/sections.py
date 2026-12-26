"""Sezioni proposte da zero (m19.9.18.7): dove cambia la musica, senza una scheda dell'utente.

Quattro segnali, tutti letti sulle battute della griglia di partenza:

1. cambio di energia (RMS in dB);
2. cambio dell'impronta in frequenza: entrano o escono strumenti (log-mel medio per battuta, senza
   il livello, così un cambio di volume non lo muove);
3. cambio di tempo: la curva del BPM locale (`tempo_map._local_bpm`, tempogramma e Viterbi) fa un
   gradino tra due tratti fermi;
4. accelerando o rallentando: la stessa curva si muove, senza cambio di energia, tra due tratti
   fermi: è una transizione, un raccordo tra due sezioni (una sezione corta, senza un tempo suo).

Energia e impronta si sommano in un punteggio per confine di battuta; il confine vale se supera la
soglia, sta a qualche battuta da ogni altro e non è nella sfumatura finale. Il tempo ha il suo
percorso: un cambio di tempo è sempre un confine, anche senza energia.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Literal

import numpy as np

from lettore.analysis.onset import _apply_mel, _power_blocks
from lettore.analysis.tempo import _onset_envelope
from lettore.analysis.tempo_map import CHANGE, FPS, HOP, RATE, SECTION_BAND, Fold, _local_bpm
from lettore.domain.grid import bar_index_at, bar_start_s, snap_to_bar
from lettore.domain.sheet import Grid, Section

CueKind = Literal["energy", "timbre", "tempo", "bridge"]

# i profili per battuta (`_bar_profiles`)
FRAME_HOP = 512  # un frame di log-mel ogni 23 ms a 22050 Hz
BANDS = 32  # le 128 bande mel si riuniscono a gruppi di 4: basta per vedere entrare uno strumento
SILENCE_DB = -120.0  # il silenzio digitale non dà -inf

# i confini per energia e impronta (`_boundary_scores`, `_pick`)
WINDOW_BARS = 4  # si confrontano le mediane delle 4 battute prima e delle 4 dopo (ignorano un fill)
ENERGY_UNIT_DB = 3.0  # un salto di volume di 3 dB vale 1
TIMBRE_UNIT_DB = 3.0  # e uno scarto medio di 3 dB tra le bande dell'impronta vale 1
LOCAL_WEIGHT = 0.5  # metà dello stesso salto con la battuta prima sceglie il confine esatto
THRESHOLD = 2.5  # il punteggio sopra cui un confine vale
MIN_GAP_BARS = 8  # due sezioni proposte distano almeno 8 battute (32 battiti in 4/4)
FIRST_ALLOWED_BARS = 4  # niente confini nelle prime battute: l'intro non si taglia
MIN_AFTER_BARS = 4  # e ne servono almeno 4 dopo, per confrontarle
FADE_BELOW_LOUDEST_DB = 20.0  # 20 dB sotto la battuta più forte è la sfumatura finale

# il polso di un tratto (`pulse_contrast`)
MIN_CONTRAST = 1.4  # allineamento al tempo scelto su quello mediano: sotto, nessun tempo chiaro
CONTRAST_STEP = 0.002  # passo della mediana dell'allineamento, in quota del BPM

# le transizioni di tempo (`tempo_transitions`)
PLATEAU_TOL = 0.005  # un tratto fermo resta entro lo 0,5 % dal suo tempo
MIN_PLATEAU = 3  # e dura almeno 3 campioni della curva (3 s): sotto, il tempo si sta muovendo
PULSE_SPAN_S = 20.0  # un tempo vale se prima e dopo la transizione l'inviluppo ha un polso chiaro


@dataclass(frozen=True)
class SectionCue:
    """Dove comincia una sezione proposta. `bridge` dice che la sezione che comincia qui è un
    raccordo (una transizione tra due tempi): non ha un tempo suo."""

    start_s: float
    kind: CueKind
    bridge: bool = False


@dataclass(frozen=True)
class TempoTransition:
    """Il tempo passa da `bpm_from` a `bpm_to` tra `start_s` (l'ultimo istante fermo prima) e
    `end_s` (il primo fermo dopo)."""

    start_s: float
    end_s: float
    bpm_from: float
    bpm_to: float


# --- 1. energia e impronta per battuta ---


def _bar_starts(grid: Grid, duration_s: float) -> np.ndarray:
    """Gli inizi delle battute della griglia, dalla 0, che lasciano almeno un secondo di audio."""
    out = []
    n = 0
    while (start := bar_start_s(grid, n)) < duration_s - 1.0:
        out.append(start)
        n += 1
    return np.array(out)


def _bar_profiles(
    y: np.ndarray, rate: int, starts: np.ndarray, duration_s: float
) -> tuple[np.ndarray, np.ndarray]:
    """Per battuta: il volume (RMS in dB) e l'impronta in frequenza (log-mel medio a BANDS bande,
    in dB, senza il suo livello medio: un cambio di volume non la muove)."""
    ends = np.r_[starts[1:], duration_s]
    mel = np.empty((1 + len(y) // FRAME_HOP, BANDS), dtype=np.float32)
    for first, power in _power_blocks(y, FRAME_HOP):
        db = 10.0 * np.log10(np.maximum(1e-10, _apply_mel(power, rate)))
        mel[first : first + len(db)] = db.reshape(len(db), BANDS, -1).mean(axis=2)
    frame_times = np.arange(len(mel)) * FRAME_HOP / rate
    first = np.searchsorted(frame_times, starts, side="left")
    last = np.maximum(np.searchsorted(frame_times, ends, side="left"), first + 1)
    rms_db = np.empty(len(starts))
    shape = np.empty((len(starts), BANDS))
    for i, (a, b) in enumerate(zip(first, last, strict=True)):
        part = y[round(starts[i] * rate) : round(ends[i] * rate)].astype(np.float64)
        rms = float(np.sqrt(np.mean(part**2))) if len(part) else 0.0
        rms_db[i] = max(SILENCE_DB, 20.0 * np.log10(rms + 1e-12))
        profile = mel[a : min(b, len(mel))].mean(axis=0)
        shape[i] = profile - profile.mean()
    return rms_db, shape


def _boundary_scores(rms_db: np.ndarray, shape: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """Per ogni confine di battuta (l'inizio della battuta n): il punteggio di energia e quello
    di impronta, ognuno nella sua unità. La parte larga confronta le mediane delle WINDOW_BARS
    battute prima e dopo; quella locale la battuta con quella prima."""
    n = len(rms_db)
    energy, timbre = np.zeros(n), np.zeros(n)
    for i in range(1, n):
        before, after = slice(max(0, i - WINDOW_BARS), i), slice(i, i + WINDOW_BARS)
        wide_e = abs(float(np.median(rms_db[after]) - np.median(rms_db[before])))
        local_e = abs(float(rms_db[i] - rms_db[i - 1]))
        wide_t = float(
            np.mean(np.abs(np.median(shape[after], axis=0) - np.median(shape[before], axis=0)))
        )
        local_t = float(np.mean(np.abs(shape[i] - shape[i - 1])))
        energy[i] = (wide_e + LOCAL_WEIGHT * local_e) / ENERGY_UNIT_DB
        timbre[i] = (wide_t + LOCAL_WEIGHT * local_t) / TIMBRE_UNIT_DB
    return energy, timbre


def _pick(
    rms_db: np.ndarray, energy: np.ndarray, timbre: np.ndarray, taken: list[int]
) -> list[tuple[int, CueKind]]:
    """I confini sopra soglia, dal più forte, a MIN_GAP_BARS da ogni altro (anche dai già `taken`),
    non nelle prime battute, con abbastanza battute dopo e non nella sfumatura finale."""
    n = len(rms_db)
    score = energy + timbre
    fade_level = float(rms_db.max()) - FADE_BELOW_LOUDEST_DB
    allowed = [
        i
        for i in range(FIRST_ALLOWED_BARS, n - MIN_AFTER_BARS + 1)
        if score[i] >= THRESHOLD and rms_db[i : i + WINDOW_BARS].min() >= fade_level
    ]
    chosen: list[int] = []
    for i in sorted(allowed, key=lambda i: score[i], reverse=True):
        if all(abs(i - c) >= MIN_GAP_BARS for c in [*chosen, *taken]):
            chosen.append(i)
    return [(i, "energy" if energy[i] >= timbre[i] else "timbre") for i in sorted(chosen)]


# --- 2. il tempo ---


def pulse_contrast(fold: Fold, bpm: float) -> float:
    """Quanto l'allineamento dell'inviluppo ripiegato a `bpm` supera quello mediano nella banda
    SECTION_BAND attorno a `bpm`: attorno a 1 dove non c'è un picco chiaro (suoni sostenuti, un
    fruscio), sopra MIN_CONTRAST dove gli attacchi cadono sul periodo."""
    axis = np.arange(bpm * (1 - SECTION_BAND), bpm * (1 + SECTION_BAND), bpm * CONTRAST_STEP)
    median = float(np.median([fold.align(b)[0] for b in axis]))
    return fold.align(bpm)[0] / median


def tempo_transitions(times_s: np.ndarray, bpm: np.ndarray) -> tuple[TempoTransition, ...]:
    """Le transizioni della curva del BPM locale: il passaggio tra due tratti fermi (tutti i
    campioni entro PLATEAU_TOL dal tempo del tratto, per almeno MIN_PLATEAU campioni) che
    differiscono di oltre CHANGE. Un gradino secco è una transizione corta; un accelerando o un
    rallentando (la curva si muove per più campioni) una più lunga. Una deriva lenta no: i tratti
    che ne escono differiscono di meno."""
    runs: list[tuple[int, int]] = []
    start = 0
    for i in range(1, len(bpm)):
        if abs(bpm[i] / float(np.median(bpm[start:i])) - 1.0) > PLATEAU_TOL:
            runs.append((start, i))
            start = i
    runs.append((start, len(bpm)))
    steady = [(a, b) for a, b in runs if b - a >= MIN_PLATEAU]
    out = []
    for (a, b), (c, d) in zip(steady, steady[1:], strict=False):
        before, after = float(np.median(bpm[a:b])), float(np.median(bpm[c:d]))
        if abs(after / before - 1.0) > CHANGE:
            out.append(TempoTransition(float(times_s[b - 1]), float(times_s[c]), before, after))
    return tuple(out)


# --- 3. le sezioni ---


def _pulsed(env: np.ndarray, move: TempoTransition) -> bool:
    """Gli attacchi cadono sul tempo di prima e su quello di dopo: senza polso (suoni sostenuti)
    la curva del BPM è rumore e le sue transizioni non esistono."""
    before = Fold(env, 0.0, max(0.0, move.start_s - PULSE_SPAN_S), move.start_s, FPS)
    after = Fold(env, 0.0, move.end_s, move.end_s + PULSE_SPAN_S, FPS)
    return (
        pulse_contrast(before, move.bpm_from) >= MIN_CONTRAST
        and pulse_contrast(after, move.bpm_to) >= MIN_CONTRAST
    )


def _bar_of(grid: Grid, when_s: float) -> int:
    """L'indice della battuta che comincia più vicino a `when_s`."""
    return bar_index_at(grid, snap_to_bar(grid, when_s) + 1e-6)


def propose_sections(
    y: np.ndarray, grid: Grid, envelope: np.ndarray | None = None
) -> tuple[SectionCue, ...]:
    """Le sezioni proposte di `y` (mono a RATE), sulle battute di `grid` (di norma la bozza a tempo
    fisso). `envelope` è l'inviluppo di `y` a RATE e HOP (`tempo.analyze_with_envelope`): se manca
    si calcola. In ordine di inizio, senza lo 0 (la prima sezione comincia sempre lì)."""
    duration_s = len(y) / RATE
    starts = _bar_starts(grid, duration_s)
    if len(starts) < FIRST_ALLOWED_BARS + MIN_AFTER_BARS:
        return ()
    env = envelope if envelope is not None else _onset_envelope(y, RATE, HOP)
    ref_bpm = grid.markers[0].bpm
    curve_t, curve_bpm = _local_bpm(env, ref_bpm)

    cues: dict[int, SectionCue] = {}
    for move in tempo_transitions(curve_t, curve_bpm):
        if not _pulsed(env, move):
            continue
        first, last = _bar_of(grid, move.start_s), _bar_of(grid, move.end_s)
        if last > first:
            cues[first] = SectionCue(bar_start_s(grid, first), "bridge", bridge=True)
        cues[last] = SectionCue(bar_start_s(grid, last), "tempo")
    rms_db, shape = _bar_profiles(y, RATE, starts, duration_s)
    energy, timbre = _boundary_scores(rms_db, shape)
    for bar, kind in _pick(rms_db, energy, timbre, list(cues)):
        cues[bar] = SectionCue(bar_start_s(grid, bar), kind)
    return tuple(cue for bar, cue in sorted(cues.items()) if bar > 0)


def draft_sections(
    cues: tuple[SectionCue, ...], duration_s: float
) -> tuple[tuple[Section, ...], frozenset[int]]:
    """Le sezioni della bozza dalle sezioni proposte: INTRO, A, B... e la CODA in `prosegui`,
    come `tempo.draft_sheet`. Insieme, le posizioni di quelle che sono un raccordo."""
    kept = [c for c in sorted(cues, key=lambda c: c.start_s) if 0.0 < c.start_s < duration_s]
    sections = []
    for i, start in enumerate([0.0, *(c.start_s for c in kept)]):
        if i == 0:
            name, on_end = "INTRO", "prosegui" if kept else "loop"
        elif i == len(kept):
            name, on_end = "CODA", "prosegui"
        else:
            name, on_end = chr(ord("A") + i - 1), "loop"
        sections.append(Section(name=name, start_s=start, on_end=on_end))
    return tuple(sections), frozenset(i for i, c in enumerate(kept, start=1) if c.bridge)

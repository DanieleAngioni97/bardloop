"""La griglia delle battute: la battuta 0 comincia a `prima_battuta`; ogni marcatore di tempo
fissa BPM e battiti dalla sua battuta in poi (architettura §5.1). Prima della battuta 0 le
battute continuano all'indietro con la durata del primo tratto, come nel motore."""

from __future__ import annotations

import bisect
import math
from typing import NamedTuple

from lettore.domain.sheet import Grid


def bar_length_s(bpm: float, beats: int) -> float:
    return beats * 60.0 / bpm


class Segment(NamedTuple):
    """Un tratto a battute uguali: il motore ne suona uno alla volta."""

    bar: int  # la sua prima battuta
    start_s: float
    bar_s: float  # durata di una battuta
    end_bar: int | None  # la battuta dove finisce, None per l'ultimo
    beats: int


# le schede salvano i tempi al millesimo: un inizio può cadere un soffio prima del confine
TOLERANCE_S = 0.005


def ramp_offset_s(bpm_from: float, bpm_to: float, beats: float, beat: float) -> float:
    """Secondi dall'inizio di una rampa di `beats` battiti, lineare in BPM rispetto al tempo come
    in Reaper, al battito `beat`. Dura T = 120·beats / (b0 + b1); con k = (b1 − b0) / T i
    battiti passati dopo τ secondi sono (b0·τ + k·τ²/2) / 60, quindi
    τ = 120·beat / (b0 + √(b0² + 120·k·beat)): la forma senza sottrazioni regge anche k = 0."""
    total = 120.0 * beats / (bpm_from + bpm_to)
    k = (bpm_to - bpm_from) / total
    return 120.0 * beat / (bpm_from + math.sqrt(bpm_from * bpm_from + 120.0 * k * beat))


def segments(grid: Grid) -> list[Segment]:
    """I tratti a battute uguali: uno per marcatore fisso, uno per battuta in una rampa."""
    pieces: list[Segment] = []
    start = grid.first_bar_s
    for marker, following in zip(grid.markers, [*grid.markers[1:], None], strict=True):
        if following is None or not marker.gradual:
            length = bar_length_s(marker.bpm, marker.beats)
            end = following.bar if following is not None else None
            pieces.append(Segment(marker.bar, start, length, end, marker.beats))
            if end is not None:
                start += (end - marker.bar) * length
            continue
        bars = following.bar - marker.bar
        offsets = [
            ramp_offset_s(marker.bpm, following.bpm, bars * marker.beats, j * marker.beats)
            for j in range(bars + 1)
        ]
        for j in range(bars):
            bar = marker.bar + j
            length = offsets[j + 1] - offsets[j]
            pieces.append(Segment(bar, start + offsets[j], length, bar + 1, marker.beats))
        start += offsets[-1]
    return pieces


def _segment_for_bar(grid: Grid, index: int) -> Segment:
    pieces = segments(grid)
    return pieces[max(0, bisect.bisect_right([p[0] for p in pieces], index) - 1)]


def piece_at(grid: Grid, t: float) -> Segment:
    """Il tratto in cui cade t; prima della prima battuta, il primo."""
    pieces = segments(grid)
    return pieces[max(0, bisect.bisect_right([p[1] for p in pieces], t + TOLERANCE_S) - 1)]


def bar_start_s(grid: Grid, index: int) -> float:
    bar, start, length, _, _ = _segment_for_bar(grid, index)
    return start + (index - bar) * length


def bar_index_at(grid: Grid, t: float) -> int:
    """La battuta in cui cade t (le battute prima della prima hanno indice negativo)."""
    bar, start, length, end, _ = piece_at(grid, t)
    index = bar + math.floor((t - start + TOLERANCE_S) / length)
    return index if end is None else min(index, end - 1)


def snap_to_bar(grid: Grid, t: float) -> float:
    """L'inizio di battuta più vicino a t (R5.3), mai prima dell'inizio del brano."""
    index = bar_index_at(grid, t)
    before, after = bar_start_s(grid, index), bar_start_s(grid, index + 1)
    return max(0.0, before if t - before <= after - t else after)


def to_samples(seconds: float, rate: int) -> int:
    return round(seconds * rate)

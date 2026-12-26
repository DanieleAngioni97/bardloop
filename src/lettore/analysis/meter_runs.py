"""La metrica per tratto di tempo (filone E del secondo giro, m19.9.26).

La mappa a tratti dà i battiti con il tempo giusto, ma la metrica (3 o 4 battiti) e il «uno» li
sceglie una volta sola per tutto il brano. Qui si tagliano i battiti dove il tempo locale salta,
si sceglie la metrica di ogni tratto (`choose_meter`) e si ricostruisce la griglia dagli inizi di
battuta. Il critico decide poi se la griglia nuova vale più di quella di partenza.
"""

from __future__ import annotations

import numpy as np

from lettore.analysis.critic import Signals, beat_grid
from lettore.analysis.phase import choose_meter
from lettore.domain.sheet import Grid, TempoMarker

TOL_S = 0.002  # battute uguali (stessi battiti) con durata entro tanto: stesso marcatore
SAME_TEMPO = 0.015  # il tempo locale entro l'1,5 % dalla media del tratto: stesso tratto
MIN_RUN_BEATS = 32  # un tratto di tempo ha almeno tanti battiti


def grid_from_downbeats(beats: np.ndarray, starts: list[int]) -> Grid:
    """La griglia dagli indici dei battiti che aprono una battuta: per battuta, battiti e durata;
    battute uguali di seguito (stessi battiti, durata entro `TOL_S`) stanno sotto un marcatore."""
    markers: list[TempoMarker] = []
    run_dur: list[float] = []
    for n in range(len(starts) - 1):
        a, b = starts[n], starts[n + 1]
        count, dur = b - a, float(beats[b] - beats[a])
        if markers and markers[-1].beats == count and abs(dur - np.mean(run_dur)) <= TOL_S:
            run_dur.append(dur)
            bpm = 60.0 * count / float(np.mean(run_dur))
            markers[-1] = markers[-1].model_copy(update={"bpm": bpm})
            continue
        markers.append(TempoMarker(bar=n, bpm=60.0 * count / dur, beats=count))
        run_dur = [dur]
    return Grid(first_bar_s=float(beats[starts[0]]), markers=tuple(markers))


def _runs(times: np.ndarray) -> list[tuple[int, int]]:
    """I tratti di battiti (inizio, fine esclusa) dove il tempo locale resta entro `SAME_TEMPO`."""
    gaps = np.diff(times)
    local = 60.0 / np.r_[gaps, gaps[-1]]
    cuts = [0]
    ref = local[0]
    for i in range(1, len(times)):
        if abs(local[i] / ref - 1) > SAME_TEMPO and i - cuts[-1] >= MIN_RUN_BEATS:
            cuts.append(i)
            ref = local[i]
        elif abs(local[i] / ref - 1) <= SAME_TEMPO:
            ref = 0.95 * ref + 0.05 * local[i]
    cuts.append(len(times))
    return list(zip(cuts[:-1], cuts[1:], strict=True))


def meter_runs(signals: Signals, grid: Grid) -> Grid | None:
    """`grid` con metrica e «uno» scelti per tratto di tempo (un cambio di tempo netto apre un
    tratto nuovo). `None` se c'è un solo tratto o i battiti sono pochi."""
    times, _ = beat_grid(grid, signals.duration_s)
    if len(times) < 2 * MIN_RUN_BEATS:
        return None
    runs = _runs(times)
    if len(runs) < 2:
        return None
    starts: list[int] = []
    previous = 0
    for a, b in runs:
        meter, k = choose_meter(signals, times[a:b])
        if starts and meter == previous:
            # stessa metrica: l'«uno» prosegue, perché sceglierlo per tratto è inaffidabile (1
            # contro 3 alla pari) e un salto sbagliato sposta tutto il resto del brano
            first = starts[-1] + meter
        else:
            first = a + k
            if starts and first - starts[-1] < 2:
                first += meter
        starts += range(first, b, meter)
        previous = meter
    starts = [s for s in starts if s < len(times)]
    if len(starts) < 4:
        return None
    return grid_from_downbeats(times, starts)

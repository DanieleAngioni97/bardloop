"""Le scale di marcatori diventano rampe (filone E del secondo giro, m19.9.26).

La mappa a tratti, dove il tempo sale o scende un po' a ogni battuta, scrive un marcatore per
battuta. La persona in Reaper scrive una rampa sola, dal BPM del tratto prima a quello del tratto
dopo. Qui la scala diventa rampa, ma solo se la rampa sposta gli inizi di battuta di meno di
`RAMP_TOL_S`: la griglia suona uguale, con meno marcatori.
"""

from __future__ import annotations

import numpy as np

from lettore.analysis.critic import bar_starts
from lettore.domain.grid import ramp_offset_s
from lettore.domain.sheet import Grid, TempoMarker

RAMP_TOL_S = 0.005  # una scala diventa rampa se la rampa sposta le battute di meno
TAIL_S = 60.0  # le battute si contano oltre la fine, per l'ultimo tratto


def _ramp_error(bars: np.ndarray, start: int, end: int, b0: float, b1: float, beats: int) -> float:
    """Scarto massimo delle battute `start`..`end` (incluse) da una rampa `b0`→`b1` su
    `end` − `start` battute."""
    n = end - start
    offsets = np.array([ramp_offset_s(b0, b1, n * beats, j * beats) for j in range(n + 1)])
    return float(np.max(np.abs(bars[start] + offsets - bars[start : end + 1])))


def _ramps(markers: list[TempoMarker], bars: np.ndarray) -> list[TempoMarker]:
    """Una scala di k ≥ 1 marcatori da una battuta l'uno, fra il tratto A prima e il tratto B
    dopo, diventa una rampa: parte dal BPM di A e arriva a quello di B in k battute. Solo se la
    rampa sposta le battute di meno di `RAMP_TOL_S`."""
    out: list[TempoMarker] = []
    i = 0
    while i < len(markers):
        m = markers[i]
        j = i
        while j + 1 < len(markers) and markers[j + 1].bar - markers[j].bar == 1:
            j += 1
        # markers[i..j-1] durano una battuta ciascuno; markers[j] è il tratto B (se j > i)
        if out and j > i:
            a, b = out[-1], markers[j]
            end = b.bar
            if (
                end < len(bars)
                and _ramp_error(bars, m.bar, end, a.bpm, b.bpm, m.beats) < RAMP_TOL_S
            ):
                out.append(m.model_copy(update={"bpm": a.bpm, "gradual": True}))
                i = j
                continue
        out.append(m)
        i += 1
    return out


def compress(grid: Grid, duration_s: float) -> Grid:
    """Le scale di marcatori da una battuta che salgono o scendono diventano rampe (`gradual`)
    se la rampa sposta le battute di meno di `RAMP_TOL_S`: stessa griglia, meno marcatori. Una
    griglia con metriche diverse resta com'è."""
    if len({m.beats for m in grid.markers}) != 1:
        return grid
    bars = bar_starts(grid, duration_s + TAIL_S)
    return grid.model_copy(update={"markers": tuple(_ramps(list(grid.markers), bars))})

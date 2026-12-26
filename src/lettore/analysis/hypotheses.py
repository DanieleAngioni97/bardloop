"""La bozza da zero «per ipotesi» (m19.9.26): più generatori propongono una griglia, il critico
sceglie. È il «campione» della ricerca sulla griglia (docs/ricerche/griglia-automatica.md), al
posto della cascata per la bozza senza una griglia dell'utente.

Due ipotesi per brano, a partire dal tempo fisso dell'analisi:

1. **copie**: fase sul battere (cassa) e «uno» (`phase`), poi il tempo dal righello delle copie dei
   loop (`copies`): per i brani a tempo unico fatti in una DAW;
2. **mappa**: la mappa a tratti dalla coerenza di fase (`coherence`), tra il tempo fisso e mappe
   con più o meno tratti, scelta col critico (con un costo in più per marcatore).

Secondo giro (m19.9.26), sulle ipotesi di sopra:

3. **metrica per tratto** (`meter_runs`): ognuna delle due ha anche una versione con la metrica e
   il «uno» scelti per tratto di tempo; il critico le giudica tutte con lo stesso costo per
   marcatore;
4. **rampe** (`ramps`): alla fine le scale di marcatori diventano rampe, se la griglia non cambia
   di oltre 5 ms.

Vince il punteggio del critico (`critic`). Le sezioni sono quelle proposte da `sections` sul
tempo fisso, ognuna agganciata all'inizio di battuta più vicino della griglia scelta.
"""

from __future__ import annotations

import logging
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import numpy as np

from lettore.analysis.audio import load_mono_at
from lettore.analysis.coherence import coherence_candidates
from lettore.analysis.copies import ruler_grid
from lettore.analysis.critic import Signals, Vote, score
from lettore.analysis.meter_runs import meter_runs
from lettore.analysis.phase import refine_steady
from lettore.analysis.ramps import compress
from lettore.analysis.sections import SectionCue, draft_sections, propose_sections
from lettore.analysis.tempo import FINE_RATE, analyze_with_envelopes, steady_grid
from lettore.analysis.tempo_map import RATE, Suspect, section_suspects
from lettore.domain.grid import snap_to_bar
from lettore.domain.sheet import Grid, Section, Sheet, TempoMarker
from lettore.domain.track import Track

logger = logging.getLogger(__name__)

MARKER_COST = 0.01  # tra le mappe a tratti, in più del critico, per ogni marcatore oltre il primo


_Choice = tuple[str, Grid, Vote]
_FAILURES = (ValueError, IndexError, ZeroDivisionError, np.linalg.LinAlgError)
# la griglia di un brano troppo corto per l'analisi (meno di un secondo): 120 BPM in 4/4 da 0
FALLBACK = Grid(first_bar_s=0.0, markers=(TempoMarker(bar=0, bpm=120.0, beats=4),))


def _best(
    signals: Signals, candidates: list[tuple[str, Grid]], marker_cost: float = 0.0
) -> _Choice:
    """(nome, griglia, voto) col punteggio più alto, meno `marker_cost` per marcatore oltre il
    primo; a parità, il primo."""
    scored = [(name, grid, score(signals, grid)) for name, grid in candidates]
    return max(scored, key=lambda c: c[2].total - marker_cost * (len(c[1].markers) - 1))


def choose_grid(signals: Signals, steady: Grid) -> Grid:
    """La griglia scelta tra le ipotesi: `copies` e la miglior `mappa`, ognuna anche con la metrica
    per tratto, col critico (stesso costo per marcatore per tutte); poi le rampe. Un'ipotesi che
    si rompe (un brano troppo corto, un segnale strano) non vota; senza ipotesi, `steady`."""
    found: list[_Choice] = []
    try:
        ruled = ruler_grid(signals, refine_steady(signals, steady, on_kick=True))
        found.append(_best(signals, [("copie", ruled)]))
    except _FAILURES as error:
        logger.info("ipotesi delle copie scartata: %s", error)
    try:
        fixed = refine_steady(signals, steady, on_kick=False)
        found.append(_best(signals, coherence_candidates(signals, steady, fixed), MARKER_COST))
    except _FAILURES as error:
        logger.info("ipotesi della mappa scartata: %s", error)
    if not found:
        return steady
    for name, grid, _ in list(found):
        try:
            runs = meter_runs(signals, grid)
        except _FAILURES as error:
            logger.info("metrica per tratto di «%s» scartata: %s", name, error)
            continue
        if runs is not None:
            found.append((f"{name}+metrica", runs, score(signals, runs)))
    name, grid, _ = max(found, key=lambda c: c[2].total - MARKER_COST * (len(c[1].markers) - 1))
    logger.debug("griglia per ipotesi: %s, %d marcatori", name, len(grid.markers))
    return compress(grid, signals.duration_s)


def sections_on_bars(
    cues: tuple[SectionCue, ...], grid: Grid, duration_s: float
) -> tuple[Section, ...]:
    """Le sezioni della bozza dalle sezioni proposte, ognuna sull'inizio di battuta più vicino di
    `grid`. Due proposte sulla stessa battuta sono una sezione sola (vale l'ultima); una che cade
    sull'inizio o sulla fine del brano non conta."""
    snapped: dict[float, SectionCue] = {}
    for cue in sorted(cues, key=lambda c: c.start_s):
        start = round(snap_to_bar(grid, cue.start_s), 3)
        snapped[start] = SectionCue(start, cue.kind, cue.bridge)
    return draft_sections(tuple(snapped.values()), duration_s)[0]


def hypotheses_grid(
    y: np.ndarray, y_fine: np.ndarray, duration_s: float | None = None
) -> tuple[Grid, tuple[Section, ...]]:
    """La griglia e le sezioni della bozza per ipotesi di un brano (`y` mono a RATE, `y_fine` a
    FINE_RATE). `duration_s` è la durata della scheda (i metadati del file): le sezioni stanno
    prima di lì anche se la decodifica dura qualche ms in più; se manca, quella decodificata.
    Un brano troppo corto per l'analisi ha la griglia di ripiego (`FALLBACK`)."""
    duration = len(y) / RATE if duration_s is None else duration_s
    try:
        analysis, envelope, fine = analyze_with_envelopes(y, y_fine)
    except _FAILURES:
        logger.info("brano troppo corto per l'analisi (%.1f s): griglia di ripiego", duration)
        return FALLBACK, draft_sections((), duration)[0]
    steady = steady_grid(analysis)
    signals = Signals(y, y_fine, fine.astype(np.float32, copy=False))
    # le sezioni non dipendono dalla griglia scelta, solo dal tempo fisso: corrono insieme
    with ThreadPoolExecutor(max_workers=1) as pool:
        cues_job = pool.submit(propose_sections, y, steady, envelope)
        grid = choose_grid(signals, steady)
        cues = cues_job.result()
    return grid, sections_on_bars(cues, grid, duration)


def draft_with_hypotheses(track: Track, path: Path) -> tuple[Sheet, tuple[Suspect, ...]]:
    """La bozza di scheda da zero con la griglia per ipotesi (`hypotheses_grid`). È la bozza
    predefinita dell'app (`/api/schede/{id}/analizza`); la cascata resta per «Analizza» sulla
    griglia dell'utente."""
    y, y_fine = load_mono_at(path, (RATE, FINE_RATE))  # una sola decodifica
    grid, sections = hypotheses_grid(y, y_fine, track.duration_s)
    sheet = Sheet(
        file=track.path,
        title=track.title,
        duration_s=track.duration_s,
        end_s=track.duration_s,
        grid=grid,
        sections=sections,
        note="Bozza automatica per ipotesi: il critico sceglie tra copie e mappa a tratti.",
    )
    return sheet, tuple(section_suspects(grid, sections))

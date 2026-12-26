"""Bozza con la mappa del tempo: i cambi di sezione restano dove li ha trovati l'analisi."""

from __future__ import annotations

import pytest

from lettore.analysis.tempo import Analysis, draft_sheet
from lettore.domain.sheet import Grid, TempoMarker
from lettore.domain.track import Track


def analysis_at_120(changes: tuple[int, ...]) -> Analysis:
    """120 BPM in 4/4: una battuta ogni 2 s, prima battuta a 0."""
    return Analysis(
        duration_s=100.0,
        bpm=120.0,
        first_bar_s=0.0,
        beats_per_bar=4,
        downbeat_confidence=1.0,
        bars=(),
        changes=changes,
    )


def test_draft_sheet_with_a_slower_tempo_map_keeps_the_change_times() -> None:
    """La mappa del tempo a 90 BPM ha battute di 2,667 s: la battuta 31 dell'analisi (62 s)
    non è la battuta 31 della mappa (82,7 s), ma quella che comincia più vicino a 62 s."""
    track = Track("x", "Album/x.mp3", "X", "Autore", "OST", 100.0)
    tempo_map = Grid(first_bar_s=0.0, markers=(TempoMarker(bar=0, bpm=90.0, beats=4),))

    sheet = draft_sheet(track, analysis_at_120((9, 31)), tempo_map)

    assert [s.start_s for s in sheet.sections] == pytest.approx([0.0, 18.667, 61.333])


def test_draft_sheet_drops_a_change_past_the_end_of_the_track() -> None:
    """Un cambio che con la mappa cade oltre la fine del brano non diventa una sezione."""
    track = Track("x", "Album/x.mp3", "X", "Autore", "OST", 100.0)
    tempo_map = Grid(first_bar_s=0.0, markers=(TempoMarker(bar=0, bpm=90.0, beats=4),))

    sheet = draft_sheet(track, analysis_at_120((9, 50)), tempo_map)

    assert [s.start_s for s in sheet.sections] == pytest.approx([0.0, 18.667])
    assert sheet.sections[-1].name == "CODA"

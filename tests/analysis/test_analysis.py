"""Analisi sui due brani di prova (R6.3): deve ritrovare le misure di docs/brani.md."""

from __future__ import annotations

import math

import pytest

from lettore.analysis.tempo import Analysis, analyze_file, draft_sheet
from lettore.domain.sections import derive_sections
from lettore.domain.track import Track
from tests.brani_locali import require_local_track

# brano locale (tests/brani-locali.toml), BPM, prima battuta, battute dove cambia la sezione.
# "a" (brano K): docs/brani.md dice 2,095 s, ma il «uno» per posizione nella battuta e il
# maestro neurale (nei primi 90 s) lo mettono un battito dopo: 2,095 + 240/108/4 = 2,651 s
# (docs/decisioni.md, 2026-12-22). Le battute dei cambi di sezione restano quelle di brani.md.
CASES = {
    "b": (
        140.0,
        0.013,
        [9, 33, 41, 81, 113],
    ),
    "a": (
        108.0,
        2.651,
        [7, 23, 39, 107],
    ),
}


@pytest.fixture(scope="module", params=list(CASES))
def case(request: pytest.FixtureRequest) -> tuple[Analysis, float, float, list[int]]:
    bpm, first_bar, changes = CASES[request.param]
    return analyze_file(require_local_track(request.param).path), bpm, first_bar, changes


def test_analysis_finds_tempo(case: tuple[Analysis, float, float, list[int]]) -> None:
    analysis, bpm, _, _ = case

    assert analysis.bpm == pytest.approx(bpm, abs=0.1)
    assert analysis.beats_per_bar == 4


def test_analysis_finds_first_bar_up_to_whole_bars(
    case: tuple[Analysis, float, float, list[int]],
) -> None:
    analysis, bpm, first_bar, _ = case
    bar = 240 / bpm

    offset = (analysis.first_bar_s - first_bar) / bar
    assert abs(offset - round(offset)) * bar < 0.025, analysis.first_bar_s


def test_analysis_suggests_only_real_section_changes(
    case: tuple[Analysis, float, float, list[int]],
) -> None:
    """Ogni sezione suggerita è un cambio vero; ne può mancare uno (vedi docs/decisioni.md).

    Alcuni cambi di docs/brani.md vengono dall'ascolto e non si vedono in volume e attacchi
    (brano A, battuta 7: stesso volume e stessi attacchi prima e dopo).
    """
    analysis, bpm, first_bar, changes = case
    shift = round((analysis.first_bar_s - first_bar) / (240 / bpm))
    suggested = [n + shift for n in analysis.changes]

    assert all(any(abs(s - c) <= 1 for c in changes) for s in suggested), suggested
    assert len(suggested) >= len(changes) - 1, suggested


def test_analysis_bar_stats_cover_the_track(case: tuple[Analysis, float, float, list[int]]) -> None:
    analysis, _, _, _ = case

    assert len(analysis.bars) >= 100
    assert all(math.isfinite(b.db) and b.onset >= 0 for b in analysis.bars)


def test_draft_sheet_is_a_valid_editable_sheet(
    case: tuple[Analysis, float, float, list[int]],
) -> None:
    analysis, _, _, _ = case
    track = Track("x", "Album/x.mp3", "X", "Autore", "OST", analysis.duration_s)

    sheet = draft_sheet(track, analysis)

    assert sheet.grid is not None and sheet.grid.markers[0].bpm == pytest.approx(
        analysis.bpm, abs=0.001
    )
    assert sheet.sections[0].name == "INTRO" and sheet.sections[0].start_s == 0.0
    assert len(sheet.sections) == len(analysis.changes) + 1
    assert all(s.pre_s is None for s in sheet.sections)  # le pre-sezioni le aggiunge l'utente
    assert sheet.sections[-1].on_end == "prosegui"
    assert not any(d.empty for d in derive_sections(sheet))

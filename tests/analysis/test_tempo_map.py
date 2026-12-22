"""Mappa del tempo (m8.3): click sintetici con tempo fisso, cambio netto, rampa e cambio
di metrica; un tratto analizzato da solo; i brani E ed F se ci sono (ricerca m8.2)."""

from __future__ import annotations

import numpy as np
import pytest

from lettore.analysis.audio import load_mono
from lettore.analysis.tempo_map import (
    RATE,
    TempoMap,
    analyze_tempo_map,
    section_suspects,
)
from lettore.domain.grid import bar_index_at, bar_start_s
from lettore.domain.sheet import Grid, Section, TempoMarker
from tests.brani_locali import require_local_track


def marker(bar: int, bpm: float, beats: int = 4, gradual: bool = False) -> TempoMarker:
    return TempoMarker(bar=bar, bpm=bpm, beats=beats, gradual=gradual)


def steady(bpm: float, first: float, beats: int = 4) -> Grid:
    return Grid(first_bar_s=first, markers=(marker(0, bpm, beats),))


def beats_of(grid: Grid, duration_s: float) -> list[tuple[float, bool]]:
    """Ogni battito della griglia fino a `duration_s`: (istante, è il primo della battuta)."""
    out = []
    n = 0
    while (start := bar_start_s(grid, n)) < duration_s:
        length = bar_start_s(grid, n + 1) - start
        beats = next(m.beats for m in reversed(grid.markers) if m.bar <= n)
        out += [(start + k * length / beats, k == 0) for k in range(beats)]
        n += 1
    return out


def click_track(grid: Grid, duration_s: float, jitter_s: float = 0.0) -> np.ndarray:
    """Un clic di 15 ms a ogni battito, più forte sul primo della battuta, su un fruscio leggero;
    con `jitter_s` ogni clic si sposta a caso, come un batterista impreciso."""
    rng = np.random.default_rng(7)
    y = 0.005 * rng.standard_normal(int(duration_s * RATE))
    t = np.arange(int(0.015 * RATE)) / RATE
    click = np.sin(2 * np.pi * 1000 * t) * np.exp(-t / 0.004)
    for when, first in beats_of(grid, duration_s):
        i = max(0, int(round((when + rng.normal(0, jitter_s)) * RATE)))
        part = y[i : i + len(click)]
        part += (1.0 if first else 0.4) * click[: len(part)]
    return y.astype(np.float32)


def assert_bars_follow(result: Grid, truth: Grid, bars: range, tolerance_s: float = 0.02) -> None:
    for n in bars:
        expected = bar_start_s(truth, n)
        found = bar_start_s(result, bar_index_at(result, expected + 0.1))
        assert abs(found - expected) <= tolerance_s, (n, found, expected)


def kinds(result: TempoMap) -> list[str]:
    return [s.kind for s in result.suspects]


def test_steady_click_gives_one_marker_at_the_true_tempo() -> None:
    truth = steady(120, 0.5)
    result = analyze_tempo_map(click_track(truth, 40), steady(118.5, 0.5))

    assert len(result.grid.markers) == 1
    assert result.grid.markers[0].bpm == pytest.approx(120, abs=0.1)
    assert result.grid.first_bar_s == pytest.approx(0.5, abs=0.01)
    assert "cambio" not in kinds(result)
    assert_bars_follow(result.grid, truth, range(19))


def test_sharp_tempo_change_becomes_a_marker_and_a_suspect() -> None:
    truth = Grid(first_bar_s=0.5, markers=(marker(0, 120), marker(16, 132)))
    result = analyze_tempo_map(click_track(truth, 50), steady(120, 0.5))

    markers = result.grid.markers
    assert [m.bar for m in markers] == [0, 16]
    assert [m.bpm for m in markers] == [pytest.approx(120, abs=0.2), pytest.approx(132, abs=0.3)]
    assert not any(m.gradual for m in markers)
    change = [s for s in result.suspects if s.kind == "cambio"]
    assert len(change) == 1 and change[0].start_s == pytest.approx(32.5, abs=0.1)
    assert_bars_follow(result.grid, truth, range(26))


def test_ramp_becomes_a_gradual_marker() -> None:
    truth = Grid(
        first_bar_s=0.5,
        markers=(marker(0, 120), marker(8, 120, gradual=True), marker(16, 132)),
    )
    result = analyze_tempo_map(click_track(truth, 50), steady(120, 0.5))

    ramps = [m for m in result.grid.markers if m.gradual]
    assert len(ramps) == 1 and 7 <= ramps[0].bar <= 9
    assert result.grid.markers[-1].bpm == pytest.approx(132, abs=0.5)
    assert_bars_follow(result.grid, truth, range(24), tolerance_s=0.025)


def test_meter_change_from_four_to_three_follows_the_accents() -> None:
    truth = Grid(first_bar_s=0.5, markers=(marker(0, 120), marker(8, 120, beats=3)))
    result = analyze_tempo_map(click_track(truth, 40), steady(120, 0.5))

    assert [(m.bar, m.beats) for m in result.grid.markers] == [(0, 4), (8, 3)]
    assert_bars_follow(result.grid, truth, range(20))


def test_a_span_changes_only_its_bars() -> None:
    # il brano passa a 132 BPM alla battuta 16 (32,5 s); la griglia di partenza resta a 120
    truth = Grid(first_bar_s=0.5, markers=(marker(0, 120), marker(16, 132)))
    reference = steady(120, 0.5)
    y = click_track(truth, 60)

    result = analyze_tempo_map(y, reference, start_s=26.0, end_s=44.0)

    grid = result.grid
    # prima del tratto nulla cambia
    for n in range(13):
        assert bar_start_s(grid, n) == bar_start_s(reference, n)
    # nel tratto la griglia segue la musica
    assert any(m.bpm == pytest.approx(132, abs=0.5) for m in grid.markers)
    assert_bars_follow(grid, truth, range(13, 21), tolerance_s=0.025)
    # dopo il tratto le battute restano dove erano, rinumerate
    after = [bar_start_s(reference, n) for n in range(23, 29)]
    for t in after:
        assert bar_start_s(grid, bar_index_at(grid, t)) == pytest.approx(t, abs=1e-6)


def test_a_span_on_a_drifting_grid_follows_the_music_between_two_links() -> None:
    # la griglia di partenza è lenta: alla battuta 5 è già 170 ms in ritardo
    truth = steady(120, 0.25)
    reference = steady(118, 0.25)

    result = analyze_tempo_map(click_track(truth, 40), reference, start_s=10.0, end_s=30.0)

    grid = result.grid
    for n in range(5):
        assert bar_start_s(grid, n) == bar_start_s(reference, n)
    assert_bars_follow(grid, truth, range(5, 14))
    links = [s for s in result.suspects if s.kind == "battuta" and "raccordo" in s.note]
    assert [round(s.start_s, 1) for s in links] == [8.4, 28.2]


def test_unsteady_beats_are_a_suspect_not_a_tempo_change() -> None:
    truth = steady(120, 0.5)
    result = analyze_tempo_map(click_track(truth, 40, jitter_s=0.03), truth)

    assert result.grid.markers[0].bpm == pytest.approx(120, abs=0.5)
    assert "battiti" in kinds(result)


def test_section_off_the_bars_is_a_suspect() -> None:
    grid = steady(120, 0.0)
    sections = (Section(name="A", start_s=4.0), Section(name="B", start_s=10.3))

    found = section_suspects(grid, sections)

    assert [(s.kind, s.start_s) for s in found] == [("sezione", 10.3)]
    assert "B" in found[0].note


# --- brani veri della ricerca, se ci sono ---

REAL = {
    # brano locale (tests/brani-locali.toml): scheda di oggi, cambio misurato dalla ricerca
    # (s, BPM prima, BPM dopo)
    "e": (steady(179.981, 1.8733, 8), (45.5, 180.0, 188.0)),
    "f": (steady(110.025, 2.1993, 4), (78.3, 110.0, 116.0)),
}


@pytest.mark.parametrize("name", list(REAL))
def test_real_track_tempo_change_is_found(name: str) -> None:
    reference, (when, before, after) = REAL[name]
    path = require_local_track(name).path

    result = analyze_tempo_map(load_mono(path, RATE), reference)

    markers = result.grid.markers
    assert markers[0].bpm == pytest.approx(before, abs=0.6)
    changed = [m for m in markers if m.bpm == pytest.approx(after, abs=0.6)]
    assert changed, markers
    assert bar_start_s(result.grid, changed[0].bar) == pytest.approx(when, abs=2.5)
    assert any(s.kind == "cambio" and abs(s.start_s - when) < 2.5 for s in result.suspects)


def test_track_e_coda_is_marked_uncertain() -> None:
    # la ricerca: nella CODA (da 129,8 s) il BPM oscilla tra 189 e 195, scarto 22 ms
    reference, _ = REAL["e"]
    path = require_local_track("e").path

    result = analyze_tempo_map(load_mono(path, RATE), reference)

    uncertain = [s for s in result.suspects if s.kind == "battiti"]
    assert [s.start_s > 125 for s in uncertain] == [True]


def test_track_f_bars_stay_in_phase_through_the_uncertain_passage() -> None:
    # in A (fino alla battuta 33) la griglia dell'utente è giusta; a 58,9 s la DP passa in
    # controtempo per due battute: le battute dopo devono restare in fase
    reference, _ = REAL["f"]
    path = require_local_track("f").path
    user = Grid.model_validate(
        {
            "bpm": 110.025,
            "prima_battuta_s": 2.1993,
            "battiti_per_battuta": 4,
            "ancore": [{"battuta": 33, "s": 74.1829}, {"battuta": 34, "s": 76.4676}],
        }
    )

    result = analyze_tempo_map(load_mono(path, RATE), reference)

    assert_bars_follow(result.grid, user, range(15, 34), tolerance_s=0.04)


def test_track_f_span_starts_on_the_beat_of_the_grid() -> None:
    # la griglia del brano è giusta fino alla battuta 33: un tratto che comincia lì non deve
    # partire in controtempo (raccordo lungo mezzo battito di più)
    y = load_mono(require_local_track("f").path, RATE)
    reference = analyze_tempo_map(y, REAL["f"][0]).grid

    result = analyze_tempo_map(y, reference, start_s=70.0, end_s=90.0)

    links = [s for s in result.suspects if "raccordo" in s.note and s.start_s < 75]
    assert links == []

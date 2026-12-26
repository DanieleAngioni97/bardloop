"""Analisi di una sezione (m19.9.16.1): la sezione si analizza come un brano a sé, a tempo
costante, con la fase sugli attacchi; le battute fuori restano dove sono e due battute di
raccordo (una per lato) le legano. Click sintetici con tempo e fase noti."""

from __future__ import annotations

import pytest

from lettore.analysis.tempo_map import analyze_tempo_map
from lettore.domain.grid import bar_index_at, bar_start_s
from lettore.domain.sheet import Grid, TempoMarker
from tests.analysis.test_tempo_map import click_track, marker

PHASE_S = 0.005  # la fase entro 5 ms dal clic vero
SCALE = 0.15  # una battuta di raccordo resta entro il 15 % del tempo vicino


def bar_bpm(grid: Grid, bar: int) -> float:
    meter = next(m.beats for m in reversed(grid.markers) if m.bar <= bar)
    return 60.0 * meter / (bar_start_s(grid, bar + 1) - bar_start_s(grid, bar))


def assert_scale(grid: Grid, bar: int, near_bpm: float) -> None:
    assert abs(bar_bpm(grid, bar) / near_bpm - 1) <= SCALE, (bar, bar_bpm(grid, bar))


def assert_still(result: Grid, reference: Grid, bars: range) -> None:
    for n in bars:
        assert bar_start_s(result, n) == pytest.approx(bar_start_s(reference, n), abs=1e-3), n


def assert_after_still(result: Grid, reference: Grid, bars: range) -> None:
    """Le battute di `reference` restano agli stessi secondi, con l'indice che hanno ora."""
    for n in bars:
        t = bar_start_s(reference, n)
        found = bar_start_s(result, bar_index_at(result, t + 0.1))
        assert found == pytest.approx(t, abs=1e-3), (n, found, t)


def marker_at(grid: Grid, bar: int) -> TempoMarker:
    return next(m for m in grid.markers if m.bar == bar)


def test_section_after_a_slower_stretch_gets_the_exact_tempo_and_the_phase_of_the_music() -> None:
    # il brano passa da 110 a 116 BPM alla battuta 8 (17,9545 s); la griglia di partenza ha la
    # battuta 7 lunga 20 ms di più, quindi il suo «uno» sulla 8 è in ritardo, e dentro il tratto
    # il tempo è sbagliato (115). Le battute 0-6 e dopo la 14 sono giuste
    truth = Grid(first_bar_s=0.5, markers=(marker(0, 110), marker(8, 116)))
    reference = Grid(
        first_bar_s=0.5,
        markers=(marker(0, 110), marker(7, 109), marker(8, 115), marker(14, 116)),
    )
    y = click_track(truth, 45)

    result = analyze_tempo_map(y, reference, start_s=18.0413, end_s=30.4112)

    grid = result.grid
    assert marker_at(grid, 8).bpm == 116.0
    assert not marker_at(grid, 8).gradual
    for n in range(8, 13):
        assert bar_start_s(grid, n) == pytest.approx(bar_start_s(truth, n), abs=PHASE_S), n
    assert_still(grid, reference, range(0, 8))
    assert_scale(grid, 7, 110)
    assert_scale(grid, 13, 116)
    assert_after_still(grid, reference, range(14, 18))
    assert all(60 < m.bpm < 240 for m in grid.markers)


def test_a_tempo_that_is_not_round_stays_as_it_is() -> None:
    truth = Grid(first_bar_s=0.5, markers=(marker(0, 110), marker(8, 115.7)))
    reference = Grid(
        first_bar_s=0.5,
        markers=(marker(0, 110), marker(7, 109), marker(8, 115), marker(18, 115.7)),
    )
    y = click_track(truth, 60)

    result = analyze_tempo_map(y, reference, start_s=18.0413, end_s=39.0)

    grid = result.grid
    assert marker_at(grid, 8).bpm == pytest.approx(115.7, abs=0.03)
    for n in range(8, 16):
        assert bar_start_s(grid, n) == pytest.approx(bar_start_s(truth, n), abs=PHASE_S), n


def test_a_section_with_more_bars_than_before_renumbers_the_markers_after() -> None:
    # 12 battute a 106 BPM nella griglia di partenza, ma la musica va a 116: ne entrano 13
    truth = Grid(first_bar_s=0.5, markers=(marker(0, 110), marker(8, 116), marker(22, 110)))
    reference = Grid(first_bar_s=0.5, markers=(marker(0, 110), marker(8, 106), marker(20, 110)))
    y = click_track(truth, 60)

    result = analyze_tempo_map(y, reference, start_s=18.0, end_s=45.1)

    grid = result.grid
    assert marker_at(grid, 8).bpm == 116.0
    assert marker_at(grid, 21).bpm == pytest.approx(110)
    assert bar_start_s(grid, 21) == pytest.approx(bar_start_s(reference, 20), abs=1e-3)
    assert_still(grid, reference, range(0, 8))
    assert_after_still(grid, reference, range(20, 24))
    for n in range(8, 20):
        assert bar_start_s(grid, n) == pytest.approx(bar_start_s(truth, n), abs=PHASE_S), n


def test_section_past_two_to_the_23_samples_at_48k_keeps_tempo_and_phase() -> None:
    # 2^23 campioni a 48 kHz sono 174,76 s: la sezione comincia a 186 s, confini non tondi
    truth = Grid(first_bar_s=0.2731, markers=(marker(0, 116),))
    reference = Grid(first_bar_s=0.2731, markers=(marker(0, 116), marker(90, 114), marker(96, 116)))
    y = click_track(truth, 215)

    result = analyze_tempo_map(y, reference, start_s=186.6173, end_s=199.0211)

    grid = result.grid
    assert marker_at(grid, 90).bpm == 116.0
    for n in range(90, 95):
        assert bar_start_s(grid, n) == pytest.approx(bar_start_s(truth, n), abs=PHASE_S), n
    assert_still(grid, reference, range(0, 90))
    assert_scale(grid, 89, 116)
    assert_after_still(grid, reference, range(96, 100))


def test_a_section_with_a_tempo_change_inside_is_not_forced_to_one_tempo() -> None:
    # 120 BPM fino alla battuta 8 (16,5 s), poi 132: un tempo solo lascia metà dei battiti fuori
    truth = Grid(first_bar_s=0.5, markers=(marker(0, 120), marker(8, 132)))
    y = click_track(truth, 40)

    reference = Grid(first_bar_s=0.5, markers=(marker(0, 120),))

    result = analyze_tempo_map(y, reference, start_s=9.0, end_s=22.0)

    assert any(m.bpm == pytest.approx(132, abs=1) for m in result.grid.markers)

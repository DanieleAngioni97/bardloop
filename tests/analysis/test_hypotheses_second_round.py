"""Il secondo giro della bozza per ipotesi (m19.9.26), su segnali sintetici in numpy: la metrica per
tratto di tempo e le rampe al posto delle scale di marcatori. Gli ingredienti (cassa, rullante,
hi-hat) sono quelli di `test_hypotheses`."""

from __future__ import annotations

import numpy as np
import pytest

from lettore.analysis.critic import Signals, bar_starts
from lettore.analysis.hypotheses import hypotheses_grid
from lettore.analysis.meter_runs import meter_runs
from lettore.analysis.ramps import compress
from lettore.domain.grid import bar_start_s
from lettore.domain.sheet import Grid, TempoMarker
from tests.analysis.test_hypotheses import (
    Event,
    crash,
    hat,
    kick,
    signals_of,
    snare,
    steady,
)


def loop_bars(grid: Grid, bars: range):  # noqa: ANN201
    """Ogni battuta, di qualunque lunghezza: cassa e piatto sul «uno», rullante sugli altri
    battiti, hi-hat sul levare. Le battute sono tutte copie l'una dell'altra (un loop)."""

    def events(rate: int) -> list[Event]:
        out: list[Event] = []
        for n in bars:
            beats = next((m.beats for m in reversed(grid.markers) if m.bar <= n), 4)
            start = bar_start_s(grid, n)
            beat = (bar_start_s(grid, n + 1) - start) / beats
            for k in range(beats):
                out += [(start + k * beat, kick(rate) if k == 0 else snare(rate))]
                out += [(start, crash(rate))] if k == 0 else []
                out += [(start + (k + 0.5) * beat, hat(rate, 0.2))]
        return out

    return events


# --- la metrica per tratto di tempo ----------------------------------------------------------


def four_then_three_grid() -> Grid:
    """4/4 a 100 BPM per 16 battute, poi 3/4 a 120 BPM: cambio di tempo e di metrica insieme."""
    return Grid(
        first_bar_s=0.5,
        markers=(
            TempoMarker(bar=0, bpm=100.0, beats=4),
            TempoMarker(bar=16, bpm=120.0, beats=3),
        ),
    )


def four_then_three_signals() -> Signals:
    truth = four_then_three_grid()
    return signals_of(loop_bars(truth, range(0, 42)), bar_start_s(truth, 42))


def test_meter_runs_gives_each_tempo_run_its_own_meter() -> None:
    signals = four_then_three_signals()
    # una mappa a tratti sul tempo giusto ma tutta in 4/4: la metrica del secondo tratto è da dare
    flat_meter = Grid(
        first_bar_s=0.5,
        markers=(
            TempoMarker(bar=0, bpm=100.0, beats=4),
            TempoMarker(bar=16, bpm=120.0, beats=4),
        ),
    )

    found = meter_runs(signals, flat_meter)

    assert found is not None
    assert [m.beats for m in found.markers] == [4, 3]
    assert [round(m.bpm) for m in found.markers] == [100, 120]
    assert found.markers[1].bar == pytest.approx(16, abs=1)


def test_meter_runs_keeps_the_downbeat_going_across_a_tempo_change_in_the_same_meter() -> None:
    """4/4 a 100 BPM, poi 4/4 a 120 BPM, con l'audio che riparte due battiti prima (una battuta
    da 2 nel mezzo). Con la stessa metrica nei due tratti l'«uno» non salta: decidere l'«uno» per
    tratto è inaffidabile (1 contro 3 alla pari, filone F), e un salto sbagliato sposta tutto il
    resto del brano (m200 del banco)."""
    truth = Grid(
        first_bar_s=0.5,
        markers=(
            TempoMarker(bar=0, bpm=100.0, beats=4),
            TempoMarker(bar=16, bpm=100.0, beats=2),
            TempoMarker(bar=17, bpm=120.0, beats=4),
        ),
    )
    signals = signals_of(loop_bars(truth, range(0, 42)), bar_start_s(truth, 42))

    found = meter_runs(signals, truth)

    assert found is not None
    assert {m.beats for m in found.markers} == {4}, found.markers


def test_meter_runs_gives_none_for_a_single_tempo() -> None:
    truth = steady(120.0, 0.5)
    signals = signals_of(loop_bars(truth, range(0, 30)), bar_start_s(truth, 30))

    assert meter_runs(signals, truth) is None


def test_the_hypotheses_grid_has_both_meters_after_a_tempo_change_from_four_to_three() -> None:
    signals = four_then_three_signals()

    grid, _ = hypotheses_grid(signals.y, signals.y_fine)

    assert {m.beats for m in grid.markers} == {4, 3}, grid.markers
    three = next(m for m in grid.markers if m.beats == 3)
    assert three.bpm == pytest.approx(120.0, abs=1.0)
    assert three.bar == pytest.approx(16, abs=1)


def test_the_hypotheses_grid_of_a_regular_loop_has_no_irregular_bar() -> None:
    """Le battute irregolari dalle copie sono rimaste nella ricerca (spurie sul maestro): un loop
    regolare resta in 4/4 con un marcatore solo."""
    truth = steady(120.0, 0.5)
    signals = signals_of(loop_bars(truth, range(0, 41)), bar_start_s(truth, 41))

    grid, _ = hypotheses_grid(signals.y, signals.y_fine)

    assert {m.beats for m in grid.markers} == {4}
    assert len(grid.markers) == 1


# --- le rampe --------------------------------------------------------------------------------


def test_compress_turns_a_staircase_of_markers_into_a_ramp_within_five_milliseconds() -> None:
    """Una rampa vera da 100 a 110 BPM in 6 battute, scritta come scala (una battuta per
    marcatore, durata uguale a quella della rampa): `compress` la riporta a una rampa sola."""
    ramp = Grid(
        first_bar_s=0.5,
        markers=(
            TempoMarker(bar=0, bpm=100.0, beats=4),
            TempoMarker(bar=10, bpm=100.0, beats=4, gradual=True),
            TempoMarker(bar=16, bpm=110.0, beats=4),
        ),
    )
    duration_s = bar_start_s(ramp, 30)
    starts = bar_starts(ramp, duration_s)
    stairs = [TempoMarker(bar=0, bpm=100.0, beats=4)]
    for n in range(10, 16):
        length = float(starts[n + 1] - starts[n])
        stairs.append(TempoMarker(bar=n, bpm=4 * 60.0 / length, beats=4))
    stairs.append(TempoMarker(bar=16, bpm=110.0, beats=4))
    staircase = Grid(first_bar_s=0.5, markers=tuple(stairs))

    compressed = compress(staircase, duration_s)

    assert len(compressed.markers) < len(staircase.markers)
    assert any(m.gradual for m in compressed.markers)
    before = bar_starts(staircase, duration_s)
    after = bar_starts(compressed, duration_s)
    assert len(after) == len(before)
    assert np.max(np.abs(after - before)) < 0.005


def test_compress_keeps_a_staircase_that_a_ramp_would_move_by_more_than_five_milliseconds() -> None:
    """Gradini che non seguono una rampa lineare in BPM (un salto di tempo ogni battuta, poi
    uno strappo) restano marcatori fissi."""
    markers = [
        TempoMarker(bar=0, bpm=100.0, beats=4),
        TempoMarker(bar=10, bpm=125.0, beats=4),
        TempoMarker(bar=11, bpm=100.0, beats=4),
        TempoMarker(bar=12, bpm=125.0, beats=4),
        TempoMarker(bar=13, bpm=110.0, beats=4),
    ]
    grid = Grid(first_bar_s=0.5, markers=tuple(markers))

    compressed = compress(grid, bar_start_s(grid, 30))

    assert not any(m.gradual for m in compressed.markers)
    assert len(compressed.markers) == len(markers)

from __future__ import annotations

import json
from pathlib import Path

import pytest
from pydantic import ValidationError

from lettore.domain.grid import bar_index_at, bar_start_s, segments, snap_to_bar, to_samples
from lettore.domain.sheet import Grid, TempoMarker

# 120 BPM in 4/4: battuta di 2 s, prima battuta a 1 s
PLAIN = Grid(bpm=120, first_bar_s=1.0, beats_per_bar=4)
# la battuta 10 spostata avanti di 0,5 s (le successive con lei); la 20 rimessa a tempo
ANCHORED = Grid(
    bpm=120,
    first_bar_s=1.0,
    beats_per_bar=4,
    anchors=({"battuta": 9, "s": 19.0}, {"battuta": 10, "s": 21.5}),
)


def test_grid_without_anchors_is_uniform() -> None:
    assert [bar_start_s(PLAIN, n) for n in (-1, 0, 1, 10)] == [-1.0, 1.0, 3.0, 21.0]
    assert bar_index_at(PLAIN, 20.99) == 9
    assert bar_index_at(PLAIN, 21.0) == 10
    assert bar_index_at(PLAIN, 0.5) == -1


def test_anchor_moves_its_bar_and_every_bar_after_it() -> None:
    assert bar_start_s(ANCHORED, 9) == 19.0  # come prima: fissata
    assert bar_start_s(ANCHORED, 10) == 21.5  # spostata
    assert bar_start_s(ANCHORED, 11) == 23.5  # dopo l'ultima ancora, al BPM di base
    assert bar_start_s(ANCHORED, 5) == 11.0  # prima delle ancore nulla cambia


def test_bars_between_two_anchors_share_the_time_evenly() -> None:
    grid = Grid(bpm=120, first_bar_s=1.0, beats_per_bar=4, anchors=({"battuta": 4, "s": 10.0},))
    # da 1 s a 10 s in 4 battute: 2,25 s l'una
    assert [bar_start_s(grid, n) for n in range(5)] == [1.0, 3.25, 5.5, 7.75, 10.0]
    assert bar_start_s(grid, 5) == 12.0


def test_bar_index_and_snap_follow_the_anchors() -> None:
    assert bar_index_at(ANCHORED, 21.4) == 9  # la battuta 9 ora dura 2,5 s
    assert bar_index_at(ANCHORED, 21.5) == 10
    assert bar_index_at(ANCHORED, 21.497) == 10  # tolleranza dei tempi al millesimo
    assert snap_to_bar(ANCHORED, 21.2) == 21.5
    assert snap_to_bar(ANCHORED, 20.0) == 19.0


def test_segments_are_uniform_pieces_for_the_engine() -> None:
    assert segments(PLAIN) == [(0, 1.0, 2.0, None, 4)]
    assert segments(ANCHORED) == [
        (0, 1.0, 2.0, 9, 4),
        (9, 19.0, 2.5, 10, 4),
        (10, 21.5, 2.0, None, 4),
    ]


def test_real_numbers_at_48k_beyond_2_23_samples() -> None:
    # confini non tondi come nelle schede vere, oltre 2^23 campioni a 48 kHz (circa 175 s)
    grid = Grid(
        bpm=108,
        first_bar_s=2.095,
        beats_per_bar=4,
        anchors=({"battuta": 90, "s": 202.0504},),
    )
    t = bar_start_s(grid, 91)
    assert t == pytest.approx(202.0504 + 4 * 60 / 108)
    assert to_samples(t, 48000) > 2**23
    assert bar_index_at(grid, t) == 91
    assert bar_index_at(grid, t - 0.01) == 90


@pytest.mark.parametrize(
    "anchors",
    [
        [{"battuta": 4, "s": 10.0}, {"battuta": 4, "s": 12.0}],  # stessa battuta due volte
        [{"battuta": 4, "s": 12.0}, {"battuta": 6, "s": 11.0}],  # tempo che torna indietro
        [{"battuta": 0, "s": 3.0}],  # la battuta 0 è la prima battuta
        [{"battuta": 2, "s": 0.5}],  # prima della prima battuta
    ],
)
def test_anchors_out_of_order_are_refused(anchors: list[dict[str, float]]) -> None:
    with pytest.raises(ValidationError):
        Grid.model_validate(
            {"bpm": 120, "prima_battuta_s": 1.0, "battiti_per_battuta": 4, "ancore": anchors}
        )


def test_bars_before_the_first_continue_the_first_piece_like_the_engine() -> None:
    # dalla 0 a 5 s alla 4 a 14 s: battute di 2,25 s, anche all'indietro
    grid = Grid(bpm=120, first_bar_s=5.0, beats_per_bar=4, anchors=({"battuta": 4, "s": 14.0},))
    assert bar_start_s(grid, -1) == 2.75
    assert bar_index_at(grid, 3.5) == -1
    assert bar_index_at(grid, 0.5) == -2


# --- formato 2: marcatori di tempo (m8.3) ---

# le griglie con ancore di due schede vere (brani F e G), in formato 1
TRACK_F_1 = {
    "bpm": 110.025,
    "prima_battuta_s": 2.1993,
    "battiti_per_battuta": 4,
    "ancore": [{"battuta": 33, "s": 74.1829}, {"battuta": 34, "s": 76.4676}],
}
TRACK_G_1 = {
    "bpm": 100.014,
    "prima_battuta_s": 0.03,
    "battiti_per_battuta": 4,
    "ancore": [{"battuta": 32, "s": 76.8192}, {"battuta": 33, "s": 79.7799}],
}


def format_1_bar_start(grid: dict, n: int) -> float:
    """La regola del formato 1, scritta qui a parte: tra due ancore le battute si dividono il
    tempo; dopo l'ultima vanno al BPM di base; prima della 0 continua il primo tratto."""
    points = [(0, grid["prima_battuta_s"])] + [(a["battuta"], a["s"]) for a in grid["ancore"]]
    base = grid["battiti_per_battuta"] * 60 / grid["bpm"]
    for (bar, start), (next_bar, next_start) in zip(points, points[1:], strict=False):
        if n < next_bar:
            return start + (n - bar) * (next_start - start) / (next_bar - bar)
    bar, start = points[-1]
    return start + (n - bar) * base


@pytest.mark.parametrize("old", [TRACK_F_1, TRACK_G_1], ids=["brano-f", "brano-g"])
def test_format_1_anchors_become_markers_without_moving_any_bar(old: dict) -> None:
    grid = Grid.model_validate(old)

    assert [m.bar for m in grid.markers] == [0, *(a["battuta"] for a in old["ancore"])]
    assert all(not m.gradual and m.beats == 4 for m in grid.markers)
    for n in range(-3, 200):
        assert bar_start_s(grid, n) == pytest.approx(format_1_bar_start(old, n), abs=1e-9)


def test_format_1_grid_without_anchors_becomes_one_marker() -> None:
    grid = Grid.model_validate({"bpm": 108.0, "prima_battuta_s": 2.095, "battiti_per_battuta": 3})

    assert grid.first_bar_s == 2.095
    assert grid.markers == (TempoMarker(bar=0, bpm=108.0, beats=3),)


def test_format_2_grid_round_trips_with_italian_fields() -> None:
    data = {
        "prima_battuta_s": 1.0,
        "marcatori": [
            {"battuta": 0, "bpm": 120.0, "battiti": 4, "graduale": False},
            {"battuta": 8, "bpm": 90.0, "battiti": 3, "graduale": False},
        ],
    }

    grid = Grid.model_validate(data)

    assert grid.model_dump(mode="json") == data
    # battute di 2 s fino alla 8, poi 3/4 a 90 BPM: battute di 2 s anche loro
    assert bar_start_s(grid, 8) == 17.0
    assert bar_start_s(grid, 9) == 19.0


def test_segments_carry_the_beats_of_their_marker() -> None:
    grid = Grid(
        first_bar_s=1.0,
        markers=(TempoMarker(bar=0, bpm=120, beats=4), TempoMarker(bar=8, bpm=90, beats=3)),
    )

    assert segments(grid) == [(0, 1.0, 2.0, 8, 4), (8, 17.0, 2.0, None, 3)]


@pytest.mark.parametrize(
    "markers",
    [
        [],  # serve almeno un marcatore
        [{"battuta": 1, "bpm": 120, "battiti": 4}],  # il primo sta sulla battuta 0
        [{"battuta": 0, "bpm": 120, "battiti": 4}, {"battuta": 0, "bpm": 90, "battiti": 4}],
        [{"battuta": 0, "bpm": 120, "battiti": 4}, {"battuta": -2, "bpm": 90, "battiti": 4}],
        [{"battuta": 0, "bpm": 0, "battiti": 4}],
        [{"battuta": 0, "bpm": 120, "battiti": 17}],
    ],
)
def test_markers_out_of_order_or_invalid_are_refused(markers: list[dict[str, float]]) -> None:
    with pytest.raises(ValidationError):
        Grid.model_validate({"prima_battuta_s": 1.0, "marcatori": markers})


# --- rampe (graduale, come Reaper) e casi comuni con lib/tempo.ts ---

CASES = json.loads(
    (Path(__file__).resolve().parents[2] / "frontend/src/lib/casi-griglia.json").read_text()
)["casi"]


@pytest.mark.parametrize("case", CASES, ids=[c["nome"] for c in CASES])
def test_shared_cases_with_the_frontend(case: dict) -> None:
    grid = Grid.model_validate(case["griglia"])
    for n, s in case["battute"]:
        assert bar_start_s(grid, n) == pytest.approx(s, abs=1e-7)
        assert bar_index_at(grid, s + 0.01) == n


RAMP = Grid(
    first_bar_s=0.5,
    markers=(
        TempoMarker(bar=0, bpm=120, beats=4, gradual=True),
        TempoMarker(bar=8, bpm=132, beats=4),
    ),
)


def test_a_ramp_is_one_segment_per_bar_for_the_engine() -> None:
    pieces = segments(RAMP)

    assert [p.bar for p in pieces] == list(range(9))
    assert all(p.end_bar == p.bar + 1 and p.beats == 4 for p in pieces[:8])
    # ogni tratto finisce dove comincia il successivo, senza buchi
    for before, after in zip(pieces, pieces[1:], strict=False):
        assert before.start_s + before.bar_s == pytest.approx(after.start_s, abs=1e-12)
    assert pieces[8].bar_s == pytest.approx(240 / 132)
    assert pieces[8].start_s == pytest.approx(0.5 + 120 * 32 / (120 + 132))


def test_ramp_bars_end_where_the_beat_integral_says() -> None:
    # battiti passati dopo τ secondi: (b0·τ + k·τ²/2) / 60, con k = (b1 − b0) / T
    total = 120 * 32 / (120 + 132)
    k = (132 - 120) / total
    for n in range(9):
        tau = bar_start_s(RAMP, n) - 0.5
        assert (120 * tau + k * tau * tau / 2) / 60 == pytest.approx(4 * n, abs=1e-9)


def test_ramp_at_48k_beyond_2_23_samples_lands_on_whole_bars() -> None:
    grid = Grid(
        first_bar_s=2.095,
        markers=(
            TempoMarker(bar=0, bpm=108, beats=4),
            TempoMarker(bar=90, bpm=108, beats=4, gradual=True),
            TempoMarker(bar=98, bpm=116.5, beats=4),
        ),
    )
    for n in range(90, 100):
        start = bar_start_s(grid, n)
        assert to_samples(start, 48000) > 2**23
        assert bar_index_at(grid, start) == n
        assert bar_index_at(grid, start - 0.01) == n - 1
        assert snap_to_bar(grid, start + 0.1) == pytest.approx(start)


def test_gradual_last_marker_stays_steady() -> None:
    grid = Grid(first_bar_s=0, markers=(TempoMarker(bar=0, bpm=120, beats=4, gradual=True),))

    assert segments(grid) == [(0, 0.0, 2.0, None, 4)]

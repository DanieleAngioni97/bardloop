"""Cascata prudente (m19.9.18.10): la griglia di una scheda già confermata a orecchio cambia solo
dove le prove sono forti. Tracce sintetiche con un colpo a ogni battito (`track_of`), e griglie di
partenza giuste, sfasate o con marcatori fatti a mano."""

from __future__ import annotations

import numpy as np

from lettore.analysis.cascade_map import CascadeMap
from lettore.analysis.cascade_refine import refine_cascade
from lettore.domain.grid import bar_start_s
from lettore.domain.sheet import Grid, Section
from tests.analysis.test_cascade_map import (
    BAR_TOLERANCE_S,
    marker,
    sections_on_bars,
    steady,
    sustained_of,
    track_of,
    worst_bar_error,
)


def sections_at(truth: Grid, bars: list[int]) -> list[Section]:
    """Le sezioni dell'utente sui colpi veri: le battute della griglia giusta."""
    return [
        Section(name="ABCDEFGHIJ"[k], start_s=bar_start_s(truth, n)) for k, n in enumerate(bars)
    ]


def silent_in(y: np.ndarray, start_s: float, end_s: float, rate: int) -> np.ndarray:
    """La stessa traccia con un fruscio al posto dei colpi tra `start_s` e `end_s`."""
    out = y.copy()
    rng = np.random.default_rng(3)
    first, last = round(start_s * rate), round(end_s * rate)
    out[first:last] = rng.normal(0.0, 0.01, last - first).astype(np.float32)
    return out


def test_a_grid_that_is_right_comes_back_untouched() -> None:
    truth = steady(130.0, 0.5)
    y = track_of(truth, 200.0)
    sections = sections_on_bars(truth, [0, 20, 40, 60])

    result = refine_cascade(y, truth, sections)

    assert result.grid == truth
    assert result.sections == tuple(sections)
    assert result.suspects == ()


def test_a_late_drifting_grid_with_clear_hits_is_corrected_and_the_sections_follow_their_bars() -> (
    None
):
    """La scheda dice 130,019 BPM e comincia 50 ms in ritardo, il brano è a 130: i colpi su ogni
    battito lo mostrano per tutto il brano; le sezioni stanno sulle loro battute."""
    truth = steady(130.0, 0.5)
    y = track_of(truth, 300.0)
    reference = steady(130.019, 0.55)
    bars = [0, 20, 40, 60, 80, 100]
    sections = sections_on_bars(reference, bars)

    result = refine_cascade(y, reference, sections)

    assert len(result.grid.markers) == 1
    assert worst_bar_error(result, truth, range(0, 150)) < BAR_TOLERANCE_S
    for section, bar in zip(result.sections, bars, strict=True):
        assert abs(section.start_s - bar_start_s(truth, bar)) < BAR_TOLERANCE_S
    assert result.suspects == ()


def test_hand_made_markers_in_a_stretch_without_hits_stay_as_they_are() -> None:
    """Quattro marcatori a mano (una rampa, una battuta l'uno) tra due tratti fermi: nel tratto
    non ci sono colpi, e la griglia giusta non cambia nemmeno di un marcatore."""
    truth = Grid(
        first_bar_s=0.5,
        markers=(
            marker(0, 120.0),
            marker(24, 124.0),
            marker(25, 128.0),
            marker(26, 132.0),
            marker(27, 136.0),
            marker(28, 140.0),
        ),
    )
    duration_s = bar_start_s(truth, 60)
    y = silent_in(
        track_of(truth, duration_s), bar_start_s(truth, 24), bar_start_s(truth, 28), 22050
    )

    result = refine_cascade(y, truth, sections_on_bars(truth, [0, 28]), rate=22050)

    assert result.grid == truth


def test_a_late_stretch_before_a_hand_made_ramp_is_corrected_and_the_ramp_keeps_its_markers() -> (
    None
):
    """Il primo tratto è sfasato di 50 ms: si corregge, e la rampa fatta a mano dopo di lui
    conserva battute e tempi (si sposta con le battute che la precedono)."""
    truth = Grid(
        first_bar_s=0.5,
        markers=(
            marker(0, 120.0),
            marker(24, 124.0),
            marker(25, 128.0),
            marker(26, 132.0),
            marker(27, 136.0),
            marker(28, 140.0),
        ),
    )
    duration_s = bar_start_s(truth, 60)
    y = track_of(truth, duration_s)
    reference = truth.model_copy(update={"first_bar_s": 0.55})

    result = refine_cascade(y, reference, sections_on_bars(reference, [0, 28]))

    assert [(m.bar, m.bpm) for m in result.grid.markers[1:5]] == [
        (m.bar, m.bpm) for m in truth.markers[1:5]
    ]
    assert worst_bar_error(result, truth, range(0, 24)) < BAR_TOLERANCE_S


def test_a_shift_of_more_than_a_quarter_beat_is_only_a_suspect() -> None:
    """A 160 BPM un quarto di battito sono 94 ms: la griglia in anticipo di 110 ms resta com'è."""
    truth = steady(160.0, 0.5)
    y = track_of(truth, 120.0)
    reference = steady(160.0, 0.5 - 0.11)

    result = refine_cascade(y, reference, sections_on_bars(reference, [0, 20]))

    assert result.grid == reference
    assert [s.kind for s in result.suspects] == ["battiti"]


def test_the_intro_before_the_first_downbeat_does_not_move() -> None:
    """L'intro dell'utente comincia a 0,3 s, prima del primo «uno» (1,0 s): resta lì anche se la
    griglia cambia; la sezione dopo segue la sua battuta."""
    truth = steady(130.0, 1.0)
    y = track_of(truth, 200.0)
    reference = steady(130.0, 1.05)
    sections = [Section(name="INTRO", start_s=0.3), *sections_on_bars(reference, [20], "A")]

    result = refine_cascade(y, reference, sections)

    assert result.sections[0].start_s == 0.3
    assert abs(result.grid.first_bar_s - 1.0) < BAR_TOLERANCE_S
    assert abs(result.sections[1].start_s - bar_start_s(truth, 20)) < BAR_TOLERANCE_S


def test_a_grid_with_no_hits_to_check_it_against_comes_back_untouched() -> None:
    truth = steady(130.0, 0.5)
    rng = np.random.default_rng(5)
    y = rng.normal(0.0, 0.01, 200 * 22050).astype(np.float32)
    reference = steady(130.019, 0.55)

    result: CascadeMap = refine_cascade(y, reference, sections_on_bars(truth, [0, 20]), rate=22050)

    assert result.grid == reference


def test_a_user_nudge_between_two_markers_at_almost_the_same_tempo_is_one_stretch() -> None:
    """Due marcatori a 130,004 e 130,000 sono un ritocco dell'utente, non due tratti: la retta si
    fa su tutti e due, e il ritocco (la differenza tra i tempi) resta."""
    truth = Grid(first_bar_s=0.5, markers=(marker(0, 130.004), marker(6, 130.0)))
    y = track_of(truth, 250.0)
    reference = Grid(first_bar_s=0.55, markers=(marker(0, 130.023), marker(6, 130.019)))

    result = refine_cascade(y, reference, sections_on_bars(reference, [0, 30, 60, 90]))

    assert [m.bar for m in result.grid.markers] == [0, 6]
    assert abs(result.grid.markers[0].bpm - result.grid.markers[1].bpm - 0.004) < 0.002
    assert worst_bar_error(result, truth, range(0, 120)) < BAR_TOLERANCE_S


def test_a_stretch_after_a_hand_made_intro_is_corrected_and_the_intro_bars_stay() -> None:
    """Il tratto dopo l'introduzione è in ritardo di 40 ms: la battuta prima di lui (l'ultima
    dell'introduzione) si accorcia per portarlo sul posto, e le altre dell'introduzione restano."""
    truth = Grid(first_bar_s=0.5, markers=(marker(0, 110.0), marker(4, 114.0), marker(5, 110.0)))
    y = track_of(truth, 200.0)
    late = bar_start_s(truth, 5) - bar_start_s(truth, 4) + 0.04
    reference = truth.model_copy(
        update={"markers": (marker(0, 110.0), marker(4, 4 * 60.0 / late), marker(5, 110.0))}
    )

    result = refine_cascade(y, reference, sections_on_bars(reference, [0, 5, 40]))

    assert worst_bar_error(result, truth, range(0, 5)) < BAR_TOLERANCE_S
    assert worst_bar_error(result, truth, range(5, 80)) < BAR_TOLERANCE_S
    assert [m.bar for m in result.grid.markers] == [0, 4, 5]


def test_a_short_hand_made_intro_is_not_a_stretch_even_when_the_hits_disagree() -> None:
    """Quattro battute di introduzione a un tempo loro, prima di un tratto lungo: anche se i colpi
    le dicono in ritardo di 50 ms, sono fatte a mano e restano come sono."""
    truth = Grid(first_bar_s=0.5, markers=(marker(0, 110.0), marker(4, 114.0), marker(5, 110.0)))
    y = track_of(truth, 200.0)
    reference = truth.model_copy(update={"first_bar_s": 0.55})

    result = refine_cascade(y, reference, sections_on_bars(reference, [0, 5]))

    assert result.grid.first_bar_s == reference.first_bar_s
    assert result.grid.markers[0] == reference.markers[0]


def test_sections_with_hits_only_at_their_starts_correct_a_late_drifting_grid() -> None:
    """Musica a suoni lunghi: i colpi netti ci sono solo agli inizi di sezione, e bastano (otto
    ancoraggi sulla stessa retta) se la griglia dell'utente sbaglia di 60 ms."""
    truth = steady(100.0, 0.5)
    bars = list(range(0, 80, 10))
    y = sustained_of(truth, bars, 200.0)
    reference = steady(100.015, 0.56)

    result = refine_cascade(y, reference, sections_at(truth, bars))

    assert worst_bar_error(result, truth, range(0, 80)) < BAR_TOLERANCE_S
    assert result.suspects == ()


def test_three_hits_are_not_enough_to_move_a_confirmed_grid() -> None:
    """Con tre soli ancoraggi la retta passa per tutti i punti e non prova nulla."""
    truth = steady(100.0, 0.5)
    y = sustained_of(truth, [0, 20, 40], 200.0)
    reference = steady(100.0, 0.56)

    result = refine_cascade(y, reference, sections_at(truth, [0, 20, 40]))

    assert result.grid == reference

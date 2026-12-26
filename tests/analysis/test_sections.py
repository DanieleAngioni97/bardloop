"""Sezioni proposte da zero (m19.9.18.7): segnali sintetici «musicali» (suoni sostenuti che
cambiano di volume o di strumenti, un accelerando senza cambio di energia) sulle battute di una
griglia di partenza."""

from __future__ import annotations

import numpy as np

from lettore.analysis.sections import (
    MIN_CONTRAST,
    SectionCue,
    draft_sections,
    propose_sections,
    pulse_contrast,
    tempo_transitions,
)
from lettore.analysis.tempo import _onset_envelope
from lettore.analysis.tempo_map import FPS, HOP, RATE, Fold
from lettore.domain.grid import bar_start_s
from lettore.domain.sheet import Grid, TempoMarker
from tests.analysis.test_cascade_map import burst_track, crow_truth, steady
from tests.analysis.test_tempo_map import beats_of

BAR_S = 2.0  # 120 BPM in 4/4


def sustained_music(
    gains_db: list[float],
    entrances: dict[int, float] | None = None,
    bar_s: float = BAR_S,
    seed: int = 0,
) -> np.ndarray:
    """Un accordo che non si ferma (110, 165 e 220 Hz) con un volume per battuta, in dB; da una
    battuta in poi (`entrances`: battuta → ampiezza di ogni armonica) entra uno strumento con le
    armoniche di 400 Hz fino a 4,8 kHz, che cambia l'impronta senza cambiare il volume in modo che
    si senta (meno di mezzo dB)."""
    n = round(len(gains_db) * bar_s * RATE)
    t = np.arange(n) / RATE
    bass = sum(np.sin(2 * np.pi * f * t) for f in (110.0, 165.0, 220.0)) * 0.1
    bar_of = np.minimum(t // bar_s, len(gains_db) - 1).astype(int)
    gain = 10.0 ** (np.asarray(gains_db)[bar_of] / 20.0)
    smooth = np.convolve(gain, np.ones(441) / 441, mode="same")  # niente clic ai confini
    y = bass * smooth
    for bar, amplitude in (entrances or {}).items():
        on = (bar_of >= bar).astype(float)
        on = np.convolve(on, np.ones(441) / 441, mode="same")
        voice = sum(np.sin(2 * np.pi * 400.0 * k * t) for k in range(1, 13))
        y = y + amplitude * on * voice
    y = y + np.random.default_rng(seed).normal(0.0, 0.001, n)
    return y.astype(np.float32)


def grid_120() -> Grid:
    return steady(120.0, 0.0)


def starts_of(cues: tuple[SectionCue, ...]) -> list[float]:
    return [cue.start_s for cue in cues]


def test_a_jump_in_volume_proposes_the_bar_where_it_happens() -> None:
    y = sustained_music([0.0] * 16 + [6.0] * 16)

    cues = propose_sections(y, grid_120())

    assert starts_of(cues) == [bar_start_s(grid_120(), 16)]
    assert cues[0].kind == "energy"
    assert not cues[0].bridge


def test_an_instrument_entering_on_the_mid_bands_proposes_its_bar_without_a_change_of_volume() -> (
    None
):
    y = sustained_music([0.0] * 32, entrances={16: 0.01})
    half = round(16 * BAR_S * RATE)
    assert abs(20 * np.log10(np.std(y[half:]) / np.std(y[:half]))) < 0.5  # il volume non cambia

    cues = propose_sections(y, grid_120())

    assert starts_of(cues) == [bar_start_s(grid_120(), 16)]
    assert cues[0].kind == "timbre"


def test_frequent_changes_of_volume_in_a_steady_piece_do_not_make_sections() -> None:
    rng = np.random.default_rng(3)
    gains = list(rng.uniform(-2.5, 2.5, 64))
    y = sustained_music(gains)

    assert propose_sections(y, grid_120()) == ()


def test_a_quiet_stretch_at_the_end_is_a_fade_and_not_a_section() -> None:
    y = sustained_music([0.0] * 28 + [-30.0] * 4)

    assert propose_sections(y, grid_120()) == ()


def test_two_changes_closer_than_the_minimum_gap_leave_the_stronger_one() -> None:
    y = sustained_music([0.0] * 12 + [4.0] * 3 + [10.0] * 17)

    cues = propose_sections(y, grid_120())

    assert len(cues) == 1


def test_a_flat_tempo_curve_has_no_transitions() -> None:
    times = np.arange(4.0, 120.0)
    bpm = np.full(len(times), 110.0)
    bpm[40:] += 0.2  # lo scarto di una quantizzazione, non un cambio

    assert tempo_transitions(times, bpm) == ()


def test_a_tempo_curve_that_climbs_between_two_steady_tracts_is_a_transition() -> None:
    times = np.arange(4.0, 120.0)
    bpm = np.interp(times, [0.0, 75.0, 80.0, 200.0], [110.0, 110.0, 116.0, 116.0])

    found = tempo_transitions(times, bpm)

    assert len(found) == 1
    assert abs(found[0].start_s - 75.0) <= 1.0
    assert abs(found[0].end_s - 80.0) <= 1.0
    assert found[0].bpm_from == 110.0
    assert found[0].bpm_to == 116.0


def test_a_slow_drift_of_the_tempo_is_not_a_transition() -> None:
    times = np.arange(4.0, 400.0)
    bpm = 110.0 * (1.0 + 0.00002 * times)  # 0,8 % in tutto il brano

    assert tempo_transitions(times, bpm) == ()


def test_two_transitions_in_a_row_come_out_in_order() -> None:
    times = np.arange(4.0, 200.0)
    bpm = np.interp(times, [0.0, 50.0, 55.0, 100.0, 105.0, 300.0], [100, 100, 108, 108, 100, 100])

    found = tempo_transitions(times, bpm)

    assert [round(t.bpm_to) for t in found] == [108, 100]
    assert found[0].end_s < found[1].start_s


def test_the_acceleration_of_crow_is_a_bridge_between_two_sections_without_a_change_of_energy() -> (
    None
):
    """A a 110, due battute di accelerazione, C a 116: nessun cambio di volume né di timbro. La
    griglia di partenza ha il tempo di A per tutto il brano: il raccordo comincia sulla sua
    battuta più vicina all'inizio dell'accelerazione (76,4 s) e C su quella più vicina alla fine."""
    truth = crow_truth()
    end_s = bar_start_s(truth, 62)
    y = burst_track([when for when, _ in beats_of(truth, end_s)], end_s)
    reference = steady(110.0, 0.5)
    envelope = _onset_envelope(y, RATE, HOP)

    cues = propose_sections(y, reference, envelope)

    ramp_start, ramp_end = bar_start_s(truth, 30), bar_start_s(truth, 32)
    bar_s = 4 * 60.0 / 110.0
    assert [c.bridge for c in cues] == [True, False]
    assert [c.kind for c in cues] == ["bridge", "tempo"]
    assert abs(cues[0].start_s - ramp_start) <= bar_s / 2
    assert abs(cues[1].start_s - ramp_end) <= bar_s
    assert cues[1].start_s > cues[0].start_s


def test_a_steady_tempo_with_the_marker_of_the_grid_gives_no_bridge() -> None:
    truth = Grid(first_bar_s=0.5, markers=(TempoMarker(bar=0, bpm=120.0, beats=4),))
    end_s = bar_start_s(truth, 40)
    y = burst_track([when for when, _ in beats_of(truth, end_s)], end_s)

    assert propose_sections(y, truth, _onset_envelope(y, RATE, HOP)) == ()


def test_bursts_on_the_beat_have_a_pulse_and_sustained_music_has_none() -> None:
    truth = steady(120.0, 0.5)
    end_s = 60.0
    bursts = burst_track([when for when, _ in beats_of(truth, end_s)], end_s)
    sustained = sustained_music([0.0] * 30)

    on_beat = Fold(_onset_envelope(bursts, RATE, HOP), 0.0, 0.0, end_s, FPS)
    flat = Fold(_onset_envelope(sustained, RATE, HOP), 0.0, 0.0, end_s, FPS)

    assert pulse_contrast(on_beat, 120.0) > MIN_CONTRAST
    assert pulse_contrast(flat, 120.0) < MIN_CONTRAST


def test_sections_of_a_draft_are_named_like_the_draft_and_the_bridge_is_marked() -> None:
    cues = (
        SectionCue(10.0, "timbre"),
        SectionCue(76.0, "bridge", bridge=True),
        SectionCue(80.0, "tempo"),
    )

    sections, bridges = draft_sections(cues, 120.0)

    assert [(s.name, s.start_s, s.on_end) for s in sections] == [
        ("INTRO", 0.0, "prosegui"),
        ("A", 10.0, "loop"),
        ("B", 76.0, "loop"),
        ("CODA", 80.0, "prosegui"),
    ]
    assert bridges == {2}


def test_a_draft_without_cues_is_one_looping_section() -> None:
    sections, bridges = draft_sections((), 120.0)

    assert [(s.name, s.start_s, s.on_end) for s in sections] == [("INTRO", 0.0, "loop")]
    assert bridges == frozenset()


def test_a_cue_past_the_end_of_the_track_is_dropped() -> None:
    sections, _ = draft_sections((SectionCue(10.0, "energy"), SectionCue(130.0, "energy")), 120.0)

    assert [s.start_s for s in sections] == [0.0, 10.0]
    assert sections[-1].name == "CODA"

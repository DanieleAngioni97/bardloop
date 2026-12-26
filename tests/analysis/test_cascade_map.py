"""Griglia a cascata (m19.9.18.3): tracce sintetiche da una griglia nota, una scheda di partenza
sbagliata (tempo di poco diverso, in anticipo) e gli inizi di battuta risultanti confrontati con
quelli veri. Casi veri: brano W (130 fisso) e brano C (raccordo tra 110 e 116)."""

from __future__ import annotations

from collections.abc import Iterable, Sequence
from pathlib import Path

import numpy as np
import pytest

from lettore.analysis import cascade_map
from lettore.analysis.cascade import TempoFit
from lettore.analysis.cascade_map import (
    CascadeMap,
    _anchors,
    _bar_of_beat,
    _Beats,
    _Estimate,
    _first_shift,
    _group_bpm,
    _move,
    _phase_cuts,
    _predicted_beat,
    _section_phase,
    _start_attack,
    _Tempos,
    analyze_cascade,
    draft_with_cascade,
)
from lettore.analysis.tempo_map import RATE
from lettore.domain.grid import bar_start_s
from lettore.domain.sheet import Grid, Section, TempoMarker
from lettore.domain.track import Track
from tests.analysis.test_tempo_map import beats_of

BAR_TOLERANCE_S = 0.005  # gli inizi di battuta risultanti entro 5 ms da quelli veri


def marker(bar: int, bpm: float, beats: int = 4, gradual: bool = False) -> TempoMarker:
    return TempoMarker(bar=bar, bpm=bpm, beats=beats, gradual=gradual)


def steady(bpm: float, first: float, beats: int = 4) -> Grid:
    return Grid(first_bar_s=first, markers=(marker(0, bpm, beats),))


def burst_track(
    beat_times: Iterable[float], duration_s: float, rate: int = RATE, seed: int = 0
) -> np.ndarray:
    """Uno scoppio che decade (un colpo di cassa) a ogni istante, su un fruscio: gli attacchi che
    `attack_time` cerca, che non sono i clic di 15 ms di `click_track`."""
    rng = np.random.default_rng(seed)
    y = rng.normal(0.0, 0.01, int(duration_s * rate)).astype(np.float32)
    t = np.arange(int(0.3 * rate)) / rate
    burst = (0.5 * np.exp(-t / 0.08) * np.sin(2 * np.pi * 900 * t)).astype(np.float32)
    for when in beat_times:
        start = round(when * rate)
        if 0 <= start < len(y):
            part = y[start : start + len(burst)]
            part += burst[: len(part)]
    return y


def sustained_track(
    tick_times: Iterable[float],
    hit_times: Iterable[float],
    duration_s: float,
    rate: int = RATE,
    seed: int = 0,
) -> np.ndarray:
    """Musica a suoni lunghi e impastati, non clic: un accordo che non si ferma, un tic debole
    (alti, sotto la soglia di un attacco) a ogni battito, e un colpo netto solo agli istanti di
    `hit_times` (gli inizi di sezione, dove l'utente mette i confini). Il tic si vede
    nell'inviluppo degli attacchi, il colpo anche nel segnale."""
    rng = np.random.default_rng(seed)
    n = int(duration_s * rate)
    t = np.arange(n) / rate
    y = sum(0.1 * np.sin(2 * np.pi * f * t) for f in (220.0, 277.2, 330.0))
    y = (y + rng.normal(0.0, 0.005, n)).astype(np.float32)
    tick = (0.05 * rng.normal(0.0, 1.0, int(0.012 * rate))).astype(np.float32)
    s = np.arange(int(0.3 * rate)) / rate
    hit = (0.5 * np.exp(-s / 0.08) * np.sin(2 * np.pi * 900 * s)).astype(np.float32)
    for when, burst in [(w, tick) for w in tick_times] + [(w, hit) for w in hit_times]:
        start = round(when * rate)
        if 0 <= start < n:
            part = y[start : start + len(burst)]
            part += burst[: len(part)]
    return y


def sustained_of(grid: Grid, hit_bars: Iterable[int], duration_s: float, rate: int = RATE):
    ticks = (when for when, _ in beats_of(grid, duration_s))
    return sustained_track(ticks, (bar_start_s(grid, n) for n in hit_bars), duration_s, rate)


def track_of(grid: Grid, duration_s: float, rate: int = RATE) -> np.ndarray:
    return burst_track((when for when, _ in beats_of(grid, duration_s)), duration_s, rate)


def sections_on_bars(reference: Grid, bars: list[int], names: str = "ABCDEFGHIJKLMNOP") -> list:
    """Le sezioni della scheda: ognuna sull'inizio di una battuta della griglia di partenza."""
    return [
        Section(name=names[k], start_s=bar_start_s(reference, bar)) for k, bar in enumerate(bars)
    ]


def worst_bar_error(result: CascadeMap, truth: Grid, bars: Iterable[int]) -> float:
    return max(abs(bar_start_s(result.grid, n) - bar_start_s(truth, n)) for n in bars)


def test_steady_130_for_eight_minutes_is_one_marker_with_a_late_reference() -> None:
    """Brano W: la griglia dell'utente è 130,019 e deriva di 70 ms in 8 minuti, e
    comincia 50 ms in anticipo; dieci sezioni stimate insieme danno 130 fisso."""
    truth = steady(130.0, 0.5)
    duration_s = 480.0
    y = track_of(truth, duration_s)
    assert len(y) > 2**23  # oltre 2^23 campioni
    reference = steady(130.019, 0.45)
    bars = list(range(0, 260, 26))
    sections = sections_on_bars(reference, bars)

    result = analyze_cascade(y, reference, sections)

    assert len(result.grid.markers) == 1
    assert result.grid.markers[0].bpm == 130.0
    assert worst_bar_error(result, truth, range(0, 260, 26)) < BAR_TOLERANCE_S
    assert worst_bar_error(result, truth, range(0, 260)) < BAR_TOLERANCE_S
    # la prima sezione comincia sul primo «uno»; le altre sulle battute giuste
    starts = [s.start_s for s in result.sections]
    assert starts[0] == result.grid.first_bar_s
    for section, bar in zip(result.sections[1:], bars[1:], strict=True):
        assert abs(section.start_s - bar_start_s(truth, bar)) < BAR_TOLERANCE_S
    assert result.suspects == ()


def test_a_section_without_clicks_between_two_at_the_same_tempo_inherits() -> None:
    truth = steady(120.0, 0.5)
    duration_s = 62.0
    silent = (bar_start_s(truth, 10), bar_start_s(truth, 20))
    beat_times = [w for w, _ in beats_of(truth, duration_s) if not silent[0] <= w < silent[1]]
    y = burst_track(beat_times, duration_s)
    reference = steady(120.4, 0.46)
    sections = sections_on_bars(reference, [0, 10, 20])

    result = analyze_cascade(y, reference, sections)

    assert len(result.grid.markers) == 1
    assert result.grid.markers[0].bpm == 120.0
    assert worst_bar_error(result, truth, range(0, 30)) < BAR_TOLERANCE_S
    assert result.suspects == ()


def test_intro_starts_on_the_first_downbeat_with_the_audio_before_as_its_pre() -> None:
    truth = steady(120.0, 1.5)
    y = track_of(truth, 45.0)
    reference = steady(119.7, 1.46)
    sections = [
        Section(name="Intro", start_s=0.0),
        Section(name="Verse", start_s=bar_start_s(reference, 8)),
        Section(name="Chorus", start_s=bar_start_s(reference, 16)),
    ]

    result = analyze_cascade(y, reference, sections)

    intro, verse, chorus = result.sections
    assert abs(result.grid.first_bar_s - 1.5) < BAR_TOLERANCE_S
    assert intro.start_s == result.grid.first_bar_s
    assert intro.pre_s == 0.0
    assert abs(verse.start_s - bar_start_s(truth, 8)) < BAR_TOLERANCE_S
    assert abs(chorus.start_s - bar_start_s(truth, 16)) < BAR_TOLERANCE_S
    assert verse.pre_s is None


def test_a_signal_at_48000_hz_gives_the_same_grid() -> None:
    rate = 48000
    truth = steady(124.0, 0.7)
    y = track_of(truth, 70.0, rate)
    reference = steady(124.3, 0.66)
    sections = sections_on_bars(reference, [0, 16, 32])

    result = analyze_cascade(y, reference, sections, rate=rate)

    assert len(result.grid.markers) == 1
    assert result.grid.markers[0].bpm == 124.0
    assert worst_bar_error(result, truth, range(0, 36)) < BAR_TOLERANCE_S


def test_a_short_bar_in_the_middle_is_kept_and_counted_right() -> None:
    """Brano P: 68,0065 BPM in 4/4 con una battuta da 2 battiti (la 75)."""
    metre = (marker(0, 68.0065, 4), marker(75, 68.0065, 2), marker(76, 68.0065, 4))
    truth = Grid(first_bar_s=0.8, markers=metre)
    duration_s = bar_start_s(truth, 100)
    y = track_of(truth, duration_s)
    reference = Grid(
        first_bar_s=0.75,
        markers=(marker(0, 68.0, 4), marker(75, 68.0, 2), marker(76, 68.0, 4)),
    )
    sections = sections_on_bars(reference, [0, 40, 75, 76, 90])

    result = analyze_cascade(y, reference, sections)

    assert [(m.bar, m.beats) for m in result.grid.markers] == [(0, 4), (75, 2), (76, 4)]
    assert all(abs(m.bpm - 68.0065) < 0.01 for m in result.grid.markers)
    assert worst_bar_error(result, truth, range(0, 100)) < BAR_TOLERANCE_S
    assert result.suspects == ()
    for section, bar in zip(result.sections[1:], [40, 75, 76, 90], strict=True):
        assert abs(section.start_s - bar_start_s(truth, bar)) < BAR_TOLERANCE_S


def test_crow_bridges_from_110_to_the_first_beat_of_116() -> None:
    """Brano C: A a 110, B due battute dove la musica accelera (più all'inizio), C a 116. A e C si
    stimano da sole; B è il raccordo, che parte a 110 e atterra sul primo battito di C."""
    truth = Grid(
        first_bar_s=0.5,
        markers=(
            marker(0, 110.0),
            marker(30, 110.0, gradual=True),
            marker(31, 115.067, gradual=True),
            marker(32, 116.0),
        ),
    )
    y = track_of(truth, bar_start_s(truth, 62))
    reference = Grid(first_bar_s=0.46, markers=(marker(0, 110.3), marker(32, 115.8)))
    sections = sections_on_bars(reference, [0, 30, 32])

    result = analyze_cascade(y, reference, sections)

    markers = result.grid.markers
    assert markers[0].bpm == 110.0
    assert [(m.bar, m.gradual) for m in markers[1:]] == [(30, True), (31, True), (32, False)]
    assert markers[-1].bpm == 116.0
    assert abs(markers[2].bpm - 115.067) < 0.1
    assert worst_bar_error(result, truth, range(0, 62)) < BAR_TOLERANCE_S
    assert abs(result.sections[1].start_s - bar_start_s(truth, 30)) < BAR_TOLERANCE_S
    assert abs(result.sections[2].start_s - bar_start_s(truth, 32)) < BAR_TOLERANCE_S
    assert [s.kind for s in result.suspects] == ["cambio"]


def test_a_phase_jump_at_the_same_speed_is_a_suspect_and_not_a_tempo_change() -> None:
    truth = steady(120.0, 0.5)
    duration_s = 125.0
    jump_at = bar_start_s(truth, 30)
    beat_times = [w + (0.04 if w >= jump_at else 0.0) for w, _ in beats_of(truth, duration_s)]
    y = burst_track(beat_times, duration_s)
    reference = steady(120.2, 0.48)
    sections = sections_on_bars(reference, [0, 15, 30, 45])

    result = analyze_cascade(y, reference, sections)

    assert len(result.grid.markers) == 1
    assert result.grid.markers[0].bpm == 120.0
    assert [s.kind for s in result.suspects] == ["battuta"]
    assert abs(result.suspects[0].start_s - jump_at) < 1.0
    assert "fase" in result.suspects[0].note
    assert worst_bar_error(result, truth, range(0, 30)) < BAR_TOLERANCE_S


def test_a_sharp_change_between_adjacent_sections_lands_on_the_first_beat_after() -> None:
    truth = Grid(first_bar_s=0.5, markers=(marker(0, 120.0), marker(20, 132.0)))
    y = track_of(truth, bar_start_s(truth, 50))
    reference = Grid(first_bar_s=0.46, markers=(marker(0, 119.7), marker(20, 131.4)))
    sections = sections_on_bars(reference, [0, 20])

    result = analyze_cascade(y, reference, sections)

    assert result.grid.markers[0].bpm == 120.0
    assert result.grid.markers[-1].bpm == 132.0
    assert result.grid.markers[-1].bar == 20
    assert worst_bar_error(result, truth, range(0, 50)) < BAR_TOLERANCE_S
    assert [s.kind for s in result.suspects] == ["cambio"]


def test_beats_that_jump_off_the_line_for_several_bars_are_a_suspect() -> None:
    """Un passaggio in controtempo dentro un tratto: il tempo non cambia, ma il punto si segnala."""
    truth = steady(120.0, 0.5)
    duration_s = 85.0
    start_s, end_s = bar_start_s(truth, 20), bar_start_s(truth, 28)
    beat_times = [
        w + (0.08 if start_s <= w < end_s else 0.0) for w, _ in beats_of(truth, duration_s)
    ]
    y = burst_track(beat_times, duration_s)
    reference = steady(120.2, 0.48)
    sections = sections_on_bars(reference, [0, 30])

    result = analyze_cascade(y, reference, sections)

    assert len(result.grid.markers) == 1
    assert result.grid.markers[0].bpm == 120.0
    assert [s.kind for s in result.suspects] == ["battiti"]
    suspect = result.suspects[0]
    assert abs(suspect.start_s - start_s) < 0.6
    assert abs(suspect.end_s - end_s) < 2.5
    assert worst_bar_error(result, truth, range(0, 20)) < BAR_TOLERANCE_S
    assert worst_bar_error(result, truth, range(28, 40)) < BAR_TOLERANCE_S


def test_sustained_music_with_hits_only_at_section_starts_gives_65_exact() -> None:
    """Brano W: suoni lunghi, attacchi netti solo agli inizi di sezione. Il tempo
    viene dalla retta su quegli attacchi e dal tic nell'inviluppo, non da un inseguimento
    battito per battito (che sul 15 % dei battiti con un attacco deriva)."""
    truth = steady(65.0, 0.0166)
    bars = list(range(0, 136, 16))
    y = sustained_of(truth, bars, 480.0)
    reference = Grid(first_bar_s=0.0666, markers=(marker(0, 65.013),))
    sections = sections_on_bars(reference, bars)

    result = analyze_cascade(y, reference, sections)

    assert len(result.grid.markers) == 1
    assert abs(result.grid.markers[0].bpm - 65.0) < 0.003
    assert worst_bar_error(result, truth, range(0, 135)) < 0.010
    assert result.grid.first_bar_s >= 0.0
    assert result.suspects == ()


def test_a_section_without_a_hit_takes_its_phase_from_the_envelope_and_the_track_delay() -> None:
    """Una sezione a un altro tempo senza colpo netto all'inizio: la fase viene dall'inviluppo
    ripiegato, più il ritardo del picco misurato sulle sezioni che il colpo ce l'hanno."""
    truth = Grid(first_bar_s=0.5, markers=(marker(0, 120.0), marker(40, 128.0)))
    y = sustained_of(truth, [0, 20], bar_start_s(truth, 80))
    reference = Grid(first_bar_s=0.45, markers=(marker(0, 120.02), marker(40, 128.03)))
    sections = sections_on_bars(reference, [0, 20, 40])

    result = analyze_cascade(y, reference, sections)

    assert result.grid.markers[0].bpm == 120.0
    assert result.grid.markers[-1].bpm == 128.0
    assert result.grid.markers[-1].bar == 40
    assert worst_bar_error(result, truth, range(0, 80)) < 0.015


def test_crow_on_sustained_music_bridges_with_hits_only_on_the_stable_sections() -> None:
    truth = Grid(
        first_bar_s=0.5,
        markers=(
            marker(0, 110.0),
            marker(30, 110.0, gradual=True),
            marker(31, 115.067, gradual=True),
            marker(32, 116.0),
        ),
    )
    y = sustained_of(truth, [0, 30, 32], bar_start_s(truth, 62))
    reference = Grid(first_bar_s=0.46, markers=(marker(0, 110.3), marker(32, 115.8)))
    sections = sections_on_bars(reference, [0, 30, 32])

    result = analyze_cascade(y, reference, sections)

    markers = result.grid.markers
    assert markers[0].bpm == 110.0
    assert [(m.bar, m.gradual) for m in markers[1:]] == [(30, True), (31, True), (32, False)]
    assert markers[-1].bpm == 116.0
    assert worst_bar_error(result, truth, range(0, 62)) < 0.010


def test_pearl_on_sustained_music_keeps_the_two_beat_bar_on_bar_75() -> None:
    metre = (marker(0, 68.0065, 4), marker(75, 68.0065, 2), marker(76, 68.0065, 4))
    truth = Grid(first_bar_s=0.3495, markers=metre)
    y = sustained_of(truth, [0, 4, 12, 25, 40], bar_start_s(truth, 100))
    reference = Grid(
        first_bar_s=0.3995,
        markers=(marker(0, 68.02, 4), marker(75, 68.02, 2), marker(76, 68.02, 4)),
    )
    sections = sections_on_bars(reference, [0, 4, 12, 25, 40])

    result = analyze_cascade(y, reference, sections)

    assert [(m.bar, m.beats) for m in result.grid.markers] == [(0, 4), (75, 2), (76, 4)]
    assert abs(result.grid.markers[0].bpm - 68.0065) < 0.003
    assert worst_bar_error(result, truth, range(0, 100)) < 0.010


def test_a_first_bar_a_few_milliseconds_before_zero_does_not_drop_a_bar() -> None:
    """Una prima battuta stimata a -4 ms è ancora la battuta 0: togliere la prima battuta
    sposterebbe di una tutti gli indici (la battuta da 2 finirebbe alla 74, non alla 75)."""
    reference = Grid(
        first_bar_s=0.0,
        markers=(marker(0, 68.0, 4), marker(75, 68.0, 2), marker(76, 68.0, 4)),
    )
    early = TempoFit(bpm=68.0, phase_s=-0.004, rms_s=0.001, residuals_s=(), rounded=False)
    late = TempoFit(bpm=68.0, phase_s=-0.2, rms_s=0.001, residuals_s=(), rounded=False)

    assert _first_shift(reference, early) == 0
    assert _first_shift(reference, late) == 1


def test_start_attack_finds_the_hit_from_a_reference_off_by_a_hundred_milliseconds() -> None:
    hit_s = 20.0
    y = sustained_track([], [hit_s], 40.0)

    for off in (-0.1, -0.05, 0.0, 0.07, 0.1):
        found = _start_attack(y, RATE, hit_s + off)
        assert found is not None
        assert abs(found - hit_s) < 0.004


def test_start_attack_is_none_where_the_music_has_no_hit() -> None:
    y = sustained_track([], [20.0], 40.0)

    assert _start_attack(y, RATE, 30.0) is None


def test_the_tempo_of_a_group_follows_the_long_section_and_not_the_short_one() -> None:
    short = _Estimate(0, (0.0, 11.0), 109.5, ())
    long = _Estimate(1, (11.0, 76.0), 110.0, ())

    assert _group_bpm([short, long]) == 110.0
    assert _group_bpm([long, short]) == 110.0


def test_a_lone_anchor_off_the_line_between_two_that_agree_is_dropped() -> None:
    def estimate(position: int, when: float) -> _Estimate:
        return _Estimate(position, (position * 10.0, position * 10.0 + 10.0), 120.0, ((0, when),))

    group = [estimate(0, 0.5), estimate(1, 0.5), estimate(2, 0.62), estimate(3, 0.5)]

    assert _section_phase(group, 0.5) == [0.5, 0.5, None, 0.5]


def test_phase_cuts_ignore_the_jitter_of_the_attacks_and_split_on_a_real_jump() -> None:
    assert _phase_cuts([0.5, 0.512, 0.489, None, 0.51]) == [0]
    assert _phase_cuts([0.5, 0.51, None, 0.56, 0.565]) == [0, 3]


def test_a_phase_from_the_envelope_alone_is_a_suspect_to_check_by_ear() -> None:
    """Senza nessun attacco netto il ritardo del picco non si misura: il tempo si stima lo stesso,
    ma la fase si segnala."""
    truth = steady(120.0, 0.5)
    y = sustained_of(truth, [], 60.0)
    reference = steady(120.2, 0.47)

    result = analyze_cascade(y, reference, [])

    assert result.grid.markers[0].bpm == 120.0
    assert [s.kind for s in result.suspects] == ["battiti"]
    assert "inviluppo" in result.suspects[0].note


def test_a_clip_too_short_for_any_tempo_leaves_the_reference() -> None:
    reference = steady(120.0, 0.5)
    y = sustained_track([], [], 1.5)

    result = analyze_cascade(y, reference, [])

    assert result.grid == reference
    assert [s.kind for s in result.suspects] == ["battiti"]


def crow_truth() -> Grid:
    """Brano C: A a 110, due battute di raccordo (la musica accelera, più all'inizio), C a 116."""
    return Grid(
        first_bar_s=0.5,
        markers=(
            marker(0, 110.0),
            marker(30, 110.0, gradual=True),
            marker(31, 115.067, gradual=True),
            marker(32, 116.0),
        ),
    )


def crow_sections() -> list[Section]:
    """Le sezioni di brano C in secondi, sulla musica vera (A e il raccordo B a 110, C a 116)."""
    truth = crow_truth()
    return [
        Section(name=name, start_s=bar_start_s(truth, bar))
        for name, bar in (("A", 0), ("B", 30), ("C", 32))
    ]


def test_crow_from_a_draft_with_one_tempo_counts_the_bars_with_the_estimated_tempos() -> None:
    """La bozza ha un tempo solo (110 per tutto il brano), le sezioni stanno in secondi sulla
    musica vera. Senza un colpo netto agli inizi (come su brano C) la fase viene dall'inviluppo: il
    tratto a 116 si numera coi tempi stimati, non coi battiti della bozza, che da C in poi sono
    5 battiti indietro."""
    truth = crow_truth()
    sections = crow_sections()
    beat_times = [
        w
        for w, _ in beats_of(truth, bar_start_s(truth, 62))
        if all(abs(w - s.start_s) > 0.4 for s in sections)
    ]
    y = burst_track(beat_times, bar_start_s(truth, 62))
    reference = steady(110.026, 0.56)

    result = analyze_cascade(y, reference, sections)

    markers = result.grid.markers
    assert markers[0].bpm == 110.0
    assert [(m.bar, m.gradual) for m in markers[1:]] == [(30, True), (31, True), (32, False)]
    assert markers[-1].bpm == 116.0
    assert worst_bar_error(result, truth, range(0, 62)) < BAR_TOLERANCE_S
    assert abs(result.sections[1].start_s - bar_start_s(truth, 30)) < BAR_TOLERANCE_S
    assert abs(result.sections[2].start_s - bar_start_s(truth, 32)) < BAR_TOLERANCE_S
    assert [s.kind for s in result.suspects] == ["cambio"]


def test_crow_from_a_draft_on_sustained_music_with_hits_at_the_section_starts() -> None:
    """Come sopra con suoni lunghi e un colpo netto solo agli inizi di sezione. La battuta della
    bozza più vicina all'inizio di C sta a quasi mezzo battito: il battito di C si numera partendo
    da A coi tempi stimati."""
    truth = crow_truth()
    y = sustained_of(truth, [0, 30, 32], bar_start_s(truth, 62))
    reference = steady(110.026, 0.7)

    result = analyze_cascade(y, reference, crow_sections())

    markers = result.grid.markers
    assert markers[0].bpm == 110.0
    assert [(m.bar, m.gradual) for m in markers[1:]] == [(30, True), (31, True), (32, False)]
    assert markers[-1].bpm == 116.0
    assert worst_bar_error(result, truth, range(0, 62)) < 0.010
    assert abs(result.sections[2].start_s - bar_start_s(truth, 32)) < 0.010


def test_beats_between_two_instants_follow_the_estimated_tempos_and_ramp_where_there_is_none() -> (
    None
):
    spans = [(0.0, 10.0), (10.0, 20.0), (20.0, 30.0)]
    tempos = _Tempos(spans, {0: 120.0, 2: 60.0})

    assert tempos.beats(0.0, 10.0) == 20.0
    assert tempos.beats(10.0, 20.0) == 15.0  # la rampa da 120 a 60 vale la media, 90
    assert tempos.beats(0.0, 30.0) == 45.0
    assert tempos.beats(25.0, 5.0) == -30.0  # all'indietro: 10 + 15 + 5, col segno
    assert tempos.beats(-1.0, 0.0) == 2.0  # prima della prima sezione il suo tempo
    assert tempos.beats(30.0, 32.0) == 2.0  # dopo l'ultima il suo tempo


def test_the_bar_of_a_beat_follows_the_metre_of_the_reference() -> None:
    reference = Grid(first_bar_s=0.0, markers=(marker(0, 120.0, 4), marker(2, 120.0, 2)))

    # le battute 0 e 1 hanno 4 battiti, dalla 2 in poi 2: gli inizi di battuta sono 0, 4, 8, 10, 12
    assert [_bar_of_beat(reference, k) for k in (0, 1, 2, 3, 4, 7, 8, 9, 10, 11, 13)] == [
        0, 0, 0, 1, 1, 2, 2, 2, 3, 3, 4
    ]  # fmt: skip
    assert _bar_of_beat(reference, -4) == -1


def test_the_beat_expected_by_the_section_before_follows_its_line_at_the_same_tempo() -> None:
    last = (10.0, 120.0)

    assert _predicted_beat(20.24, last, 120.0) == 20.0
    assert _predicted_beat(20.3, last, 120.0) == 20.5
    assert _predicted_beat(20.24, last, 116.0) == 20.24  # un altro tempo: nessuna previsione
    assert _predicted_beat(20.24, None, 120.0) == 20.24


def test_a_section_off_the_hits_finds_its_attack_where_the_line_of_the_section_before_says() -> (
    None
):
    """Una sezione che non sta sul colpo (viene dall'energia, 240 ms dopo): la ricerca attorno al
    suo inizio non lo trova, la previsione dalla sezione prima sì."""
    y = sustained_track([], [10.0, 20.0], 40.0)
    beats = _Beats(np.arange(0, 80, dtype=np.int64), np.arange(0, 80) * 0.5)
    section = Section(name="B", start_s=20.24)
    assert _start_attack(y, RATE, 20.24) is None

    without = _anchors(y, RATE, beats, section)
    predicted = _anchors(
        y, RATE, beats, section, lambda near: _predicted_beat(near, (10.0, 120.0), 120.0)
    )

    assert without == ()
    assert [k for k, _ in predicted] == [40]
    assert abs(predicted[0][1] - 20.0) < 0.004


def test_a_section_start_goes_on_the_new_bar_it_sits_on_and_the_others_keep_their_place() -> None:
    reference = steady(120.0, 0.0)
    grid = steady(120.0, 0.3)

    # sulla battuta nuova 3 (6,3 s): la griglia di partenza ne dista 300 ms, non basta per tenerla
    assert _move(reference, grid, 0, 6.32) == 6.3
    # a mezza battuta (6,0 + 0,5 battute = 6,5 s): non cade su una battuta, tiene il suo punto
    assert abs(_move(reference, grid, 0, 7.0) - 7.3) < 1e-9


def test_a_bridge_section_is_a_ramp_even_when_it_is_long_enough_for_a_tempo_of_its_own() -> None:
    """Quattro battute di accelerazione da 110 a 116: la sezione è abbastanza lunga perché
    l'inviluppo le dia un tempo di mezzo (113), e senza dirlo diventa un tratto a sé, con 57 ms
    di scarto. Segnata come raccordo non ha un tempo suo e si lega ai due vicini."""
    truth = Grid(
        first_bar_s=0.5,
        markers=(
            marker(0, 110.0),
            marker(30, 110.0, gradual=True),
            marker(32, 113.0, gradual=True),
            marker(34, 116.0),
        ),
    )
    end_s = bar_start_s(truth, 64)
    y = burst_track([when for when, _ in beats_of(truth, end_s)], end_s)
    sections = [
        Section(name=name, start_s=bar_start_s(truth, bar))
        for name, bar in (("A", 0), ("B", 30), ("C", 34))
    ]

    result = analyze_cascade(y, steady(110.026, 0.56), sections, bridges={1})

    assert result.grid.markers[0].bpm == 110.0
    assert result.grid.markers[-1].bpm == 116.0
    assert all(m.gradual for m in result.grid.markers[1:-1])
    assert worst_bar_error(result, truth, range(0, 64)) < BAR_TOLERANCE_S


def test_the_draft_from_nothing_finds_the_bridge_of_crow_and_lands_on_the_new_tempo(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Senza una scheda: la bozza a 110 per tutto il brano, le sezioni proposte (il raccordo e
    C) e la cascata; la griglia sale a 116 e le battute di C cadono sulla musica."""
    truth = crow_truth()
    end_s = bar_start_s(truth, 62)
    times = [when for when, _ in beats_of(truth, end_s)]

    def fake_load(path: Path, rates: Sequence[int]) -> list[np.ndarray]:
        return [burst_track(times, end_s, rate) for rate in rates]

    monkeypatch.setattr(cascade_map, "load_mono_at", fake_load)
    track = Track("t", "c.wav", "Brano C", "A", "B", end_s)

    sheet, suspects = draft_with_cascade(track, Path("c.wav"))

    assert sheet.grid is not None
    assert sheet.grid.markers[0].bpm == pytest.approx(110.0, abs=0.05)
    assert sheet.grid.markers[-1].bpm == pytest.approx(116.0, abs=0.05)
    # i colpi sono tutti uguali: il «uno» può cadere su un altro battito, ma sempre su un colpo
    for n in (10, 40, 50):
        assert min(abs(bar_start_s(sheet.grid, n) - when) for when in times) < 0.010
    assert [s.name for s in sheet.sections] == ["INTRO", "A", "CODA"]
    assert "cambio" in {s.kind for s in suspects}


def test_a_whole_tempo_holds_when_the_few_hits_of_a_run_allow_it_within_their_own_noise() -> None:
    """Pearl da zero: quattro colpi veri in 130 s e l'ultimo 12 ms in ritardo. La retta passa
    per tutti e quattro con 67,992 BPM, che in cinque minuti sposta le battute di 30 ms; il tempo
    delle sezioni è 68, tondo, e i colpi lo reggono entro il loro scarto."""
    truth = steady(68.0, 0.33)
    duration_s = 330.0
    bars = [4, 12, 25, 37, 60]
    hits = [bar_start_s(truth, n) + (0.012 if n == 37 else 0.0) for n in bars[:-1]]
    ticks = (when for when, _ in beats_of(truth, duration_s))
    y = sustained_track(ticks, hits, duration_s)
    sections = [Section(name="INTRO", start_s=0.33)] + sections_on_bars(truth, bars)
    sections = [s.model_copy(update={"name": f"S{i}"}) for i, s in enumerate(sections)]

    result = analyze_cascade(y, steady(68.005, 0.38), sections)

    assert [m.bpm for m in result.grid.markers] == [68.0]
    assert worst_bar_error(result, truth, range(0, 90)) < 0.005


def test_a_short_section_with_a_chance_tempo_is_explained_by_the_tempo_of_the_others() -> None:
    """130 fisso con una sezione di 8 battute senza polso (colpi a caso): la sua migliore
    allineata sta a 124,6 BPM, ma il tempo di tutte le altre la spiega quasi altrettanto bene:
    non è un cambio di tempo (senza questo la griglia sbaglia di mezzo secondo)."""
    truth = steady(130.0, 0.5)
    duration_s = 300.0
    bars = [0, 10, 20, 28, 40, 60, 80]
    weak = (bar_start_s(truth, 20), bar_start_s(truth, 28))
    chance = np.random.default_rng(6).uniform(weak[0], weak[1], 30)
    ticks = [w for w, _ in beats_of(truth, duration_s) if not weak[0] <= w < weak[1]]
    y = sustained_track([*ticks, *chance], [bar_start_s(truth, n) for n in bars[1:]], duration_s)
    reference = steady(130.019, 0.45)

    result = analyze_cascade(y, reference, sections_on_bars(reference, bars))

    assert [m.bpm for m in result.grid.markers] == [130.0]
    assert worst_bar_error(result, truth, range(0, 130)) < BAR_TOLERANCE_S


def test_a_change_of_tempo_below_one_percent_splits_the_run_when_the_sections_can_tell() -> None:
    """120 e dopo 40 battute 120,9 (lo 0,75 %): entro l'1 % di tolleranza dei gruppi, ma sezioni
    di una quarantina di secondi misurano il tempo a un decimo di punto percentuale, e la retta
    unica sbaglia di mezzo secondo alla fine."""
    truth = Grid(first_bar_s=0.5, markers=(marker(0, 120.0), marker(40, 120.9)))
    end_s = bar_start_s(truth, 100)
    bars = [0, 20, 40, 60, 80]
    y = sustained_of(truth, bars, end_s)

    result = analyze_cascade(y, steady(120.0, 0.55), sections_on_bars(truth, bars))

    assert [m.bpm for m in result.grid.markers][0] == 120.0
    assert result.grid.markers[-1].bpm == pytest.approx(120.9, abs=0.01)
    assert worst_bar_error(result, truth, range(0, 100)) < 0.010


def test_a_tempo_from_the_envelope_alone_that_the_reference_explains_as_well_is_not_taken() -> None:
    """Brano M: nessun colpo netto, un polso morbido e irregolare. L'inviluppo preferisce
    110,1 BPM, non tondo, ma 110,0 della griglia di partenza lo spiega quasi altrettanto bene
    (meno di MIN_CONTRAST volte peggio): senza una prova si tiene il tempo della partenza e si
    segnala, invece di spostare le battute di decine di millisecondi."""
    truth = steady(110.1, 0.6)
    duration_s = 130.0
    rng = np.random.default_rng(2)
    ticks = [when + rng.normal(0.0, 0.04) for when, _ in beats_of(truth, duration_s)]
    y = sustained_track(ticks, [], duration_s, seed=2)
    reference = steady(110.0, 0.6)
    sections = [Section(name="INTRO", start_s=0.6, pre_s=0.0)] + [
        Section(name=name, start_s=bar_start_s(reference, bar))
        for name, bar in (("A", 6), ("B", 30), ("CODA", 45))
    ]

    result = analyze_cascade(y, reference, sections)

    assert [m.bpm for m in result.grid.markers] == [110.0]
    assert any("tenuto" in s.note for s in result.suspects)

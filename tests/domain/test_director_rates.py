"""Il regista conta i campioni alla frequenza scelta in Impostazioni (44,1 e 48 kHz), con i
confini non tondi delle schede vere (90,5504 s) e posizioni oltre 2^23 campioni."""

from __future__ import annotations

from pathlib import Path

import pytest

from lettore.domain.director import (
    PlayerState,
    PlayTrack,
    PlayTrackAt,
    PlayTrackSection,
    ResumeAt,
    Seek,
    SelectSection,
    TrackRef,
)
from lettore.engine import protocol as p
from tests.domain.test_director import run, sheet

RATES = [44_100, 48_000]
SECTION_START = 90.5504166

REAL = sheet(
    durata_s=300.0,
    fine_s=300.0,
    griglia={"bpm": 108.0, "prima_battuta_s": 2.095, "battiti_per_battuta": 4},
    sezioni=[
        {"nome": "INTRO", "inizio_s": 0.0, "a_fine": "loop"},
        {"nome": "TARDA", "inizio_s": SECTION_START, "pre_s": 80.1234567, "a_fine": "loop"},
        {"nome": "FINE", "inizio_s": 260.0, "a_fine": "loop"},
    ],
)
TRACK = TrackRef("reale", Path("/c/reale.wav"), REAL, 300.0)

# la scheda dei test oltre 2^23 campioni: TARDA comincia nella battuta 84 di un giro da 4
LATE = sheet(
    durata_s=300.0,
    fine_s=300.0,
    griglia={"bpm": 108.0, "prima_battuta_s": 2.095, "battiti_per_battuta": 4},
    giro_battute=4,
    sezioni=[
        {"nome": "INTRO", "inizio_s": 0.0, "a_fine": "loop"},
        {"nome": "TARDA", "inizio_s": 190.5504166, "pre_s": 180.1234567, "a_fine": "loop"},
        {"nome": "FINE", "inizio_s": 260.0, "a_fine": "loop"},
    ],
)
LATE_TRACK = TrackRef("tarda", Path("/c/tarda.wav"), LATE, 300.0)


@pytest.mark.parametrize("rate", RATES)
def test_section_entry_and_loop_are_counted_at_the_rate_of_the_engine(rate: int) -> None:
    other = TrackRef("altro", Path("/c/altro.wav"), sheet(), 100.0)
    state, _ = run(
        PlayerState(rate=rate, mode="adaptive"), PlayTrack(other), p.Loaded(0, 100 * rate, rate)
    )

    state, _ = run(state, PlayTrackSection(TRACK, 1), p.Loaded(1, round(300.0 * rate), rate))
    state, commands = run(state, p.Bar(0, 1))

    assert commands[0] == p.SetLoop(1, round(SECTION_START * rate), round(260.0 * rate))
    assert commands[-1] == p.Play(1, round(80.1234567 * rate), 3000)
    assert state.section == 1


@pytest.mark.parametrize("rate", RATES)
def test_play_from_a_point_is_counted_at_the_rate_and_state_follows_the_samples(rate: int) -> None:
    state, commands = run(
        PlayerState(rate=rate),
        PlayTrackAt(TRACK, 191.5000123),
        p.Loaded(0, round(300.0 * rate), rate),
    )

    start = round(191.5000123 * rate)
    assert start > 2**23
    assert [c for c in commands if isinstance(c, p.Play)][-1].position == start

    state, _ = run(state, p.Position(0, start + rate))  # un secondo dopo
    assert state.position_s == pytest.approx(192.5000123, abs=1 / rate)


@pytest.mark.parametrize("rate", RATES)
def test_jump_on_the_bar_uses_boundaries_counted_at_the_rate(rate: int) -> None:
    state, _ = run(
        PlayerState(rate=rate, mode="adaptive"),
        PlayTrack(LATE_TRACK),
        p.Loaded(0, round(300.0 * rate), rate),
    )
    position = round(200.0 * rate)  # battuta 89 della griglia a 108 BPM
    state, _ = run(state, Seek(200.0), p.Position(0, position))

    _, commands = run(state, SelectSection(2))

    bar = 240 / 108
    boundary = round((2.095 + 92 * bar) * rate)
    assert position > 2**23 and boundary % rate != 0  # non su un secondo tondo
    assert commands == [
        p.JumpOnBar(
            0, round(260.0 * rate), 1000, round(260.0 * rate), round(300.0 * rate), boundary
        )
    ]


@pytest.mark.parametrize("rate", RATES)
def test_resume_at_a_position_keeps_the_samples_it_is_given(rate: int) -> None:
    state, commands = run(PlayerState(rate=rate), ResumeAt(TRACK, 0, round(95.25 * rate)))

    assert state.rate == rate
    assert commands[0] == p.Load(0, Path("/c/reale.wav"))

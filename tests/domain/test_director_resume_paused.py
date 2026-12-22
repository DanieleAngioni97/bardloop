"""La ripresa all'avvio: il brano si ricarica e resta in pausa nel campione salvato, con la coda
com'era. Numeri veri: 48000 Hz, oltre 2^23 campioni, confini non tondi delle schede vere."""

from __future__ import annotations

from pathlib import Path

import pytest

from lettore.domain.director import (
    Pause,
    Play,
    PlayerState,
    PlayTrack,
    ResumeAt,
    Seek,
    Stop,
    TrackRef,
    Transport,
)
from lettore.engine import protocol as p
from tests.domain.test_director import run, sheet
from tests.domain.test_director_rates import LATE_TRACK, RATES, TRACK

OTHER = TrackRef("altro", Path("/c/altro.wav"), sheet(), 100.0)
# 195,25 s: oltre 2^23 campioni a 48000 Hz, dentro la sezione TARDA di LATE (da 190,5504166 s)
SAVED_S = 195.2500123


def saved(rate: int) -> int:
    return round(SAVED_S * rate)


@pytest.mark.parametrize("rate", RATES)
def test_paused_resume_waits_in_pause_at_the_saved_sample_without_playing(rate: int) -> None:
    position = saved(rate)
    queue = (OTHER, LATE_TRACK)

    state, commands = run(
        PlayerState(rate=rate), ResumeAt(LATE_TRACK, 1, position, queue=queue, paused=True)
    )
    assert state.queue == queue and state.queue_index == 1
    assert state.transport is Transport.LOADING
    assert commands[0] == p.Load(0, Path("/c/tarda.wav"))
    assert p.Prepare(0, position) in commands  # la finestra del punto è già in memoria

    state, commands = run(state, p.Loaded(0, round(300.0 * rate), rate))

    assert not any(isinstance(c, p.Play) for c in commands)
    assert state.transport is Transport.PAUSED and state.position == position
    assert state.queue == queue and state.queue_index == 1
    assert rate != 48_000 or position > 2**23


@pytest.mark.parametrize("rate", RATES)
def test_play_after_a_paused_resume_starts_from_the_saved_sample(rate: int) -> None:
    position = saved(rate)
    state, _ = run(
        PlayerState(rate=rate),
        ResumeAt(TRACK, 0, position, queue=(TRACK,), paused=True),
        p.Loaded(0, round(300.0 * rate), rate),
    )

    state, commands = run(state, Play())

    assert commands == [p.Play(0, position, 20)]
    assert state.transport is Transport.PLAYING and state.position == position


@pytest.mark.parametrize("rate", RATES)
def test_paused_resume_in_adaptive_sits_in_the_section_of_the_position(rate: int) -> None:
    position = saved(rate)
    state, _ = run(
        PlayerState(rate=rate, mode="adaptive"),
        ResumeAt(LATE_TRACK, 0, position, queue=(LATE_TRACK,), paused=True),
    )

    state, commands = run(state, p.Loaded(0, round(300.0 * rate), rate))

    assert state.transport is Transport.PAUSED and state.section == 1
    assert commands == [p.SetLoop(0, round(190.5504166 * rate), round(260.0 * rate))]
    state, commands = run(state, Play())
    assert commands == [p.Play(0, position, 20)]
    assert state.section == 1


def test_play_while_the_paused_resume_is_loading_starts_when_it_is_ready() -> None:
    rate = 48_000
    position = saved(rate)
    state, _ = run(
        PlayerState(rate=rate), ResumeAt(TRACK, 0, position, queue=(TRACK,), paused=True)
    )

    state, commands = run(state, Play())
    assert commands == [] and state.transport is Transport.LOADING

    state, commands = run(state, p.Loaded(0, round(300.0 * rate), rate))
    assert commands[-1] == p.Play(0, position, 20)
    assert state.transport is Transport.PLAYING


def test_choosing_another_track_while_the_paused_resume_loads_plays_that_one() -> None:
    rate = 48_000
    state, _ = run(
        PlayerState(rate=rate),
        ResumeAt(TRACK, 0, saved(rate), queue=(TRACK,), paused=True),
        PlayTrack(OTHER),
    )

    state, commands = run(state, p.Loaded(0, 100 * rate, rate))

    assert commands[-1] == p.Play(0, 0, 20) and state.transport is Transport.PLAYING


def test_seek_stop_and_pause_after_a_paused_resume_behave_like_in_any_pause() -> None:
    rate = 48_000
    state, _ = run(
        PlayerState(rate=rate),
        ResumeAt(TRACK, 0, saved(rate), queue=(TRACK,), paused=True),
        p.Loaded(0, round(300.0 * rate), rate),
    )

    moved, commands = run(state, Seek(10.0))
    assert commands == [] and moved.position == 10 * rate and moved.transport is Transport.PAUSED
    moved, commands = run(moved, Play())
    assert commands == [p.Play(0, 10 * rate, 20)]

    assert run(state, Pause())[0].transport is Transport.PAUSED
    stopped, _ = run(state, Stop())
    assert stopped.transport is Transport.STOPPED and stopped.position == 0


def test_resume_without_paused_still_plays_as_after_an_engine_restart() -> None:
    rate = 48_000
    state, _ = run(PlayerState(rate=rate), ResumeAt(TRACK, 0, saved(rate)))

    state, commands = run(state, p.Loaded(0, round(300.0 * rate), rate))

    assert commands[-1] == p.Play(0, saved(rate), 20)
    assert state.transport is Transport.PLAYING

"""La ripetizione a tre stati (come Spotify e Tidal): spenta, ripeti coda, ripeti brano.

Conta l'effetto visibile: cosa suona dopo la fine di un brano e dopo «Avanti», in ogni stato del
trasporto, con la coda di un solo brano, con la coda vuota e alle frequenze vere (48 kHz).
"""

from __future__ import annotations

from dataclasses import replace
from pathlib import Path

import pytest

from lettore.domain.director import (
    NextTrack,
    PlayerState,
    PlayQueue,
    PreviousTrack,
    RepeatMode,
    Seek,
    SetRepeat,
    TrackRef,
    Transport,
)
from lettore.domain.grid import to_samples
from lettore.engine import protocol as p
from tests.domain.test_director import RATE, T1, T2, T3, playing, run
from tests.domain.test_director_rates import LATE_TRACK, RATES, TRACK

BEYOND_2_POW_23 = 9_000_000  # campioni: 187,5 s a 48 kHz, oltre il limite dei float a 32 bit


def queue_playing(
    tracks: tuple[TrackRef, ...],
    index: int = 0,
    repeat: RepeatMode = "off",
    mode: str = "plain",
    rate: int = RATE,
) -> PlayerState:
    """La coda `tracks` suona dal brano `index` sul deck 0, con la ripetizione scelta."""
    state, _ = run(
        PlayerState(rate=rate, mode=mode, repeat=repeat),  # type: ignore[arg-type]
        PlayQueue(tracks, index),
        p.Loaded(0, round(tracks[index].duration_s * rate), rate),
    )
    return state


# --- la scelta -------------------------------------------------------------------------


@pytest.mark.parametrize("repeat", ["off", "queue", "track"])
def test_set_repeat_stores_the_mode_without_commands(repeat: RepeatMode) -> None:
    state, commands = run(PlayerState(rate=RATE), SetRepeat(repeat))

    assert state.repeat == repeat and commands == []


@pytest.mark.parametrize("transport", list(Transport))
def test_set_repeat_in_every_transport_state_leaves_the_playback_alone(
    transport: Transport,
) -> None:
    state = replace(playing(position=5_000), transport=transport)

    after, commands = run(state, SetRepeat("track"))

    assert commands == [] and after == replace(state, repeat="track")


def test_repeat_is_off_by_default() -> None:
    assert PlayerState().repeat == "off"


# --- fine del brano --------------------------------------------------------------------


def test_off_end_of_last_track_stops() -> None:
    state, commands = run(queue_playing((T1, T2), 1), p.Ended(0))

    assert commands == [] and state.transport is Transport.STOPPED and state.position == 0


def test_track_end_restarts_the_same_track_without_reloading_it() -> None:
    state = queue_playing((T1, T2), 0, "track")

    state, commands = run(state, p.Ended(0))

    assert commands == [p.Play(0, 0, 20)]
    assert state.transport is Transport.PLAYING and state.position == 0
    assert state.current_track == T1 and state.queue_index == 0


def test_track_end_of_a_middle_track_does_not_go_to_the_next_one() -> None:
    state, commands = run(queue_playing((T1, T2, T3), 1, "track"), p.Ended(0))

    assert commands == [p.Play(0, 0, 20)]
    assert state.current_track == T2 and state.queue_index == 1


def test_track_end_with_a_single_track_queue_restarts_it() -> None:
    state, commands = run(playing(), SetRepeat("track"), p.Ended(0))

    assert commands == [p.Play(0, 0, 20)] and state.transport is Transport.PLAYING


def test_track_end_without_a_queue_restarts_the_current_track() -> None:
    state = replace(playing(), queue=(), queue_index=-1)

    state, commands = run(state, SetRepeat("track"), p.Ended(0))

    assert commands == [p.Play(0, 0, 20)] and state.current_track == T1


def test_queue_end_of_a_middle_track_goes_to_the_next_one() -> None:
    state, commands = run(queue_playing((T1, T2, T3), 0, "queue"), p.Ended(0))

    assert commands[0] == p.Load(0, Path("/c/t2.wav")) and state.queue_index == 1


def test_queue_end_of_the_last_track_starts_over_from_the_first() -> None:
    state, commands = run(queue_playing((T1, T2), 1, "queue"), p.Ended(0))

    assert commands[0] == p.Load(0, Path("/c/t1.wav"))
    assert state.transport is Transport.LOADING and state.queue_index == 0
    assert state.current_track == T1 and state.position == 0

    state, commands = run(state, p.Loaded(0, 100_000, RATE))
    assert commands[-1] == p.Play(0, 0, 20) and state.transport is Transport.PLAYING


def test_queue_end_with_a_single_track_restarts_it_without_reloading() -> None:
    state, commands = run(playing(), SetRepeat("queue"), p.Ended(0))

    assert commands == [p.Play(0, 0, 20)]
    assert state.transport is Transport.PLAYING and state.queue_index == 0


def test_queue_end_with_an_empty_queue_stops() -> None:
    state = replace(playing(), queue=(), queue_index=-1)

    state, commands = run(state, SetRepeat("queue"), p.Ended(0))

    assert commands == [] and state.transport is Transport.STOPPED


@pytest.mark.parametrize("repeat", ["queue", "track"])
@pytest.mark.parametrize("transport", [Transport.PAUSED, Transport.LOADING, Transport.STOPPED])
def test_a_stray_end_in_another_transport_state_does_nothing(
    repeat: RepeatMode, transport: Transport
) -> None:
    state = replace(queue_playing((T1, T2), 1, repeat), transport=transport)

    after, commands = run(state, p.Ended(0))

    assert commands == [] and after == state


@pytest.mark.parametrize("repeat", ["queue", "track"])
def test_end_during_a_loaded_handover_goes_on_with_the_handover(repeat: RepeatMode) -> None:
    state = queue_playing((T1, T3), 0, repeat, mode="adaptive")
    # in adaptive il passaggio caricato aspetta la battuta: il brano finisce prima
    state, _ = run(state, NextTrack(), p.Loaded(1, 100_000, RATE))
    assert state.transition is not None and state.transition.loaded

    state, commands = run(state, p.Ended(0))

    # il brano dopo parte dall'inizio, anche in adaptive (m19.24)
    assert commands[-2:] == [p.Stop(0, 3000), p.Play(1, 0, 3000)]
    assert state.current_track == T3 and state.queue_index == 1


# --- «Avanti» e «Indietro» -------------------------------------------------------------


def test_off_next_on_the_last_track_does_nothing() -> None:
    assert run(queue_playing((T1, T2), 1), NextTrack())[1] == []


def test_queue_next_on_the_last_track_goes_to_the_first() -> None:
    state, commands = run(queue_playing((T1, T2), 1, "queue"), NextTrack())

    assert commands[0] == p.Load(1, Path("/c/t1.wav"))
    assert state.transition is not None and state.transition.queue_index == 0

    state, commands = run(state, p.Loaded(1, 100_000, RATE))
    assert commands == [p.Stop(0, 3000), p.Play(1, 0, 3000)]
    assert state.current_track == T1 and state.queue_index == 0 and state.repeat == "queue"


def test_queue_next_with_a_single_track_queue_plays_it_again() -> None:
    state, commands = run(playing(), SetRepeat("queue"), NextTrack())

    assert commands[0] == p.Load(1, Path("/c/t1.wav"))
    assert state.transition is not None and state.transition.queue_index == 0


def test_queue_next_with_an_empty_queue_does_nothing() -> None:
    state = replace(playing(), queue=(), queue_index=-1)

    assert run(state, SetRepeat("queue"), NextTrack())[1] == []


def test_track_next_goes_to_the_next_track_and_keeps_repeating_the_track() -> None:
    state, commands = run(queue_playing((T1, T2), 0, "track"), NextTrack())

    assert commands[0] == p.Load(1, Path("/c/t2.wav"))
    state, _ = run(state, p.Loaded(1, 80_000, RATE))
    assert state.current_track == T2 and state.queue_index == 1 and state.repeat == "track"

    # il brano nuovo si ripete: la sua fine lo fa ripartire dal deck su cui suona
    state, commands = run(state, p.Ended(1))
    assert commands == [p.Play(1, 0, 20)] and state.current_track == T2


def test_track_next_on_the_last_track_does_nothing() -> None:
    assert run(queue_playing((T1, T2), 1, "track"), NextTrack())[1] == []


@pytest.mark.parametrize("repeat", ["queue", "track"])
def test_previous_after_three_seconds_restarts_the_track_whatever_the_repeat(
    repeat: RepeatMode,
) -> None:
    state, commands = run(queue_playing((T1, T2), 1, repeat), p.Position(0, 5_000), PreviousTrack())

    assert commands == [p.Play(0, 0, 30)] and state.current_track == T2


@pytest.mark.parametrize("transport", [Transport.STOPPED, Transport.PAUSED, Transport.LOADING])
def test_queue_next_on_the_last_track_in_any_transport_state_starts_the_first(
    transport: Transport,
) -> None:
    state = replace(queue_playing((T1, T2), 1, "queue"), transport=transport)

    after, commands = run(state, NextTrack())

    assert Transport.LOADING is after.transport and after.queue_index == 0
    assert p.Load(0, Path("/c/t1.wav")) in commands


# --- adaptive (R4 non cambia) ----------------------------------------------------------


def test_track_end_in_adaptive_restarts_in_the_loop_of_the_first_section() -> None:
    state = queue_playing((T1, T2), 0, "track", mode="adaptive")
    state, _ = run(state, p.Position(0, 99_000))

    state, commands = run(state, p.Ended(0))

    assert commands[-1] == p.Play(0, 0, 20)
    assert state.section == 0 and state.position == 0 and state.pending is None


def test_positions_inside_a_looping_section_never_restart_the_track() -> None:
    state = queue_playing((T1, T2), 0, "track", mode="adaptive", rate=RATE)
    state, _ = run(state, p.Position(0, 12_000))  # nel loop della sezione A

    state, commands = run(state, p.Position(0, 17_900), p.Position(0, 10_050))

    assert commands == [] and state.section == 1 and state.transport is Transport.PLAYING


# --- frequenze vere --------------------------------------------------------------------


@pytest.mark.parametrize("rate", RATES)
def test_track_end_restarts_at_zero_after_a_position_beyond_2_pow_23(rate: int) -> None:
    state = queue_playing((LATE_TRACK,), 0, "track", mode="adaptive", rate=rate)
    state, _ = run(state, Seek(195.0))  # in TARDA, a 8,6 milioni di campioni a 44,1 kHz
    assert state.section == 1 and state.position > 2**23

    state, commands = run(state, p.Ended(0))

    assert commands[-1] == p.Play(0, 0, 20)
    assert state.position == 0 and state.section == 0 and state.transport is Transport.PLAYING
    # INTRO ha il suo loop, contato alla frequenza di Pd
    assert state.loop == (0, to_samples(180.1234567, rate))
    assert p.SetLoop(0, *state.loop) in commands


@pytest.mark.parametrize("rate", RATES)
def test_queue_end_with_real_boundaries_starts_the_first_track_over(rate: int) -> None:
    other = TrackRef("altro", Path("/c/altro.wav"), None, 100.0)
    state = queue_playing((TRACK, other), 1, "queue", rate=rate)
    state, _ = run(state, p.Position(0, BEYOND_2_POW_23))

    state, commands = run(state, p.Ended(0), p.Loaded(0, round(300.0 * rate), rate))

    assert state.current_track == TRACK and state.queue_index == 0
    assert state.position == 0 and state.transport is Transport.PLAYING
    assert commands[-1] == p.Play(0, 0, 20)

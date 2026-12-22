"""La coda modificabile (come Spotify e Tidal): «Riproduci dopo», «Togli dalla coda» e il
trascinamento dei prossimi. Il brano che suona non si toglie né si sposta, e il passaggio già
iniziato al brano dopo segue le modifiche.

Conta l'effetto visibile: cosa suona dopo, in ogni stato del trasporto, con la coda di un solo
brano, con la coda vuota, con il casuale e con la ripetizione.
"""

from __future__ import annotations

from dataclasses import replace
from pathlib import Path

import pytest

from lettore.domain.director import (
    MoveInQueue,
    NextTrack,
    Play,
    PlayerState,
    PlayFromQueue,
    PlayNext,
    RemoveFromQueue,
    SetRepeat,
    SetShuffle,
    TrackRef,
    Transport,
)
from lettore.engine import protocol as p
from tests.domain.test_director import RATE, run
from tests.domain.test_director_repeat import queue_playing

A, B, C, D, E = (TrackRef(n, Path(f"/c/{n}.wav"), None, 60.0) for n in "abcde")
X = TrackRef("x", Path("/c/x.wav"), None, 30.0)


def ids(state: PlayerState) -> str:
    return "".join(t.id for t in state.queue)


def after_end(state: PlayerState) -> str | None:
    """Il brano che suona quando quello in corso finisce (None se la coda finisce)."""
    state, _ = run(state, p.Ended(state.active))
    return state.current_track.id if state.transport is Transport.LOADING else None


# --- Riproduci dopo --------------------------------------------------------------------


def test_play_next_puts_the_track_right_after_the_playing_one() -> None:
    state, commands = run(queue_playing((A, B, C), 0), PlayNext(X))

    assert commands == [] and ids(state) == "axbc" and state.queue_index == 0
    assert after_end(state) == "x"


def test_play_next_from_the_middle_of_the_queue() -> None:
    state, _ = run(queue_playing((A, B, C), 1), PlayNext(X))

    assert ids(state) == "abxc" and state.queue_index == 1 and after_end(state) == "x"


def test_play_next_twice_puts_the_newer_track_first() -> None:
    state, _ = run(queue_playing((A, B), 0), PlayNext(X), PlayNext(E))

    assert ids(state) == "aexb"


def test_play_next_on_the_last_track_adds_one_more() -> None:
    state, _ = run(queue_playing((A, B), 1), PlayNext(X))

    assert ids(state) == "abx" and after_end(state) == "x"


def test_play_next_with_a_single_track_queue() -> None:
    state, _ = run(queue_playing((A,), 0), PlayNext(X))

    assert ids(state) == "ax" and after_end(state) == "x"


def test_play_next_with_an_empty_queue_starts_it_from_the_play_button() -> None:
    state, commands = run(PlayerState(rate=RATE), PlayNext(X))

    assert commands == [] and ids(state) == "x" and state.queue_index == -1
    state, commands = run(state, Play())
    assert commands[0] == p.Load(0, X.wav) and state.current_track == X


@pytest.mark.parametrize("transport", list(Transport))
def test_play_next_in_every_transport_state_leaves_the_playback_alone(
    transport: Transport,
) -> None:
    state = replace(queue_playing((A, B), 0), transport=transport)

    after, commands = run(state, PlayNext(X))

    assert commands == [] and ids(after) == "axb"
    assert after.transport is transport and after.current_track == A and after.position == 0


def test_play_next_during_a_handover_goes_after_the_track_that_is_coming() -> None:
    state, _ = run(queue_playing((A, B, C), 0), NextTrack())
    assert state.transition is not None and state.transition.track == B

    state, _ = run(state, PlayNext(X))

    assert ids(state) == "abxc" and state.transition is not None
    assert state.queue[state.transition.queue_index] == B
    state, _ = run(state, p.Loaded(1, 60_000, RATE))
    assert state.current_track == B and after_end(state) == "x"


def test_play_next_with_repeat_queue_keeps_the_round() -> None:
    state, _ = run(queue_playing((A, B), 1, "queue"), PlayNext(X))

    assert after_end(state) == "x"
    state, _ = run(state, p.Ended(0), p.Loaded(0, 30_000, RATE))
    assert after_end(state) == "a"


def test_play_next_with_repeat_track_keeps_repeating_the_track() -> None:
    state, _ = run(queue_playing((A, B), 0, "track"), PlayNext(X))

    assert run(state, p.Ended(0))[1] == [p.Play(0, 0, 20)]


# --- Togli dalla coda ------------------------------------------------------------------


def test_remove_takes_the_voice_out() -> None:
    state, commands = run(queue_playing((A, B, C, D), 0), RemoveFromQueue(2))

    assert commands == [] and ids(state) == "abd" and state.queue_index == 0


def test_remove_the_track_right_after_the_playing_one_makes_the_next_one_next() -> None:
    state, _ = run(queue_playing((A, B, C), 0), RemoveFromQueue(1))

    assert ids(state) == "ac" and after_end(state) == "c"


def test_remove_the_last_voice_ends_the_queue_after_the_playing_track() -> None:
    state, _ = run(queue_playing((A, B), 0), RemoveFromQueue(1))

    assert ids(state) == "a" and after_end(state) is None


def test_remove_a_voice_before_the_playing_one_moves_the_index() -> None:
    state, _ = run(queue_playing((A, B, C), 2), RemoveFromQueue(0))

    assert ids(state) == "bc" and state.queue_index == 1
    assert state.queue[state.queue_index] == C


@pytest.mark.parametrize("transport", list(Transport))
def test_remove_in_every_transport_state_leaves_the_playback_alone(
    transport: Transport,
) -> None:
    state = replace(queue_playing((A, B, C), 0), transport=transport)

    after, commands = run(state, RemoveFromQueue(1))

    assert commands == [] and ids(after) == "ac" and after.transport is transport
    assert after.current_track == A


def test_remove_the_playing_voice_does_nothing() -> None:
    state = queue_playing((A, B, C), 1)

    assert run(state, RemoveFromQueue(1)) == (state, [])


@pytest.mark.parametrize("index", [-1, 3, 99])
def test_remove_out_of_range_does_nothing(index: int) -> None:
    state = queue_playing((A, B, C), 0)

    assert run(state, RemoveFromQueue(index)) == (state, [])


def test_remove_from_an_empty_queue_does_nothing() -> None:
    state = PlayerState(rate=RATE)

    assert run(state, RemoveFromQueue(0)) == (state, [])


def test_remove_with_nothing_playing_takes_any_voice() -> None:
    state, _ = run(PlayerState(rate=RATE, queue=(A, B, C)), RemoveFromQueue(0))

    assert ids(state) == "bc" and state.queue_index == -1


def test_remove_the_track_that_is_coming_cancels_the_handover() -> None:
    state, _ = run(queue_playing((A, B, C), 0), NextTrack())
    assert state.transition is not None and state.transition.deck == 1

    state, commands = run(state, RemoveFromQueue(1))

    assert commands == [p.Stop(1, 0)] and state.transition is None
    assert ids(state) == "ac" and state.current_track == A and state.transport is Transport.PLAYING
    # il brano caricato in ritardo sul deck libero non parte
    state, commands = run(state, p.Loaded(1, 60_000, RATE))
    assert commands == [] and state.current_track == A


def test_remove_another_voice_during_a_handover_keeps_it() -> None:
    state, _ = run(queue_playing((A, B, C, D), 1), NextTrack())
    assert state.transition is not None and state.transition.track == C

    state, commands = run(state, RemoveFromQueue(0))

    assert commands == [] and ids(state) == "bcd"
    assert state.queue[state.transition.queue_index] == C  # type: ignore[union-attr]
    state, _ = run(state, p.Loaded(1, 60_000, RATE))
    assert state.current_track == C and state.queue_index == 1


def test_remove_after_the_handover_target_does_not_touch_it() -> None:
    state, _ = run(queue_playing((A, B, C, D), 0), NextTrack(), RemoveFromQueue(3))

    assert ids(state) == "abc" and state.transition is not None
    assert state.transition.queue_index == 1


def test_remove_with_repeat_queue_wraps_over_the_shorter_queue() -> None:
    state, _ = run(queue_playing((A, B, C), 1, "queue"), RemoveFromQueue(2))

    assert after_end(state) == "a"


# --- trascinare i prossimi -------------------------------------------------------------


def test_move_a_voice_down_the_queue() -> None:
    state, commands = run(queue_playing((A, B, C, D), 0), MoveInQueue(1, 3))

    assert commands == [] and ids(state) == "acdb" and state.queue_index == 0
    assert after_end(state) == "c"


def test_move_a_voice_up_the_queue() -> None:
    state, _ = run(queue_playing((A, B, C, D), 0), MoveInQueue(3, 1))

    assert ids(state) == "adbc" and after_end(state) == "d"


def test_move_right_after_the_playing_track_makes_it_the_next_one() -> None:
    state, _ = run(queue_playing((A, B, C, D), 1), MoveInQueue(3, 2))
    assert ids(state) == "abdc" and after_end(state) == "d"


@pytest.mark.parametrize("transport", list(Transport))
def test_move_in_every_transport_state_leaves_the_playback_alone(
    transport: Transport,
) -> None:
    state = replace(queue_playing((A, B, C), 0), transport=transport)

    after, commands = run(state, MoveInQueue(1, 2))

    assert commands == [] and ids(after) == "acb"
    assert after.transport is transport and after.current_track == A and after.queue_index == 0


def test_move_the_playing_voice_does_nothing() -> None:
    state = queue_playing((A, B, C), 0)

    assert run(state, MoveInQueue(0, 2)) == (state, [])


def test_move_a_voice_before_or_onto_the_playing_one_does_nothing() -> None:
    state = queue_playing((A, B, C, D), 1)

    assert run(state, MoveInQueue(3, 1)) == (state, [])
    assert run(state, MoveInQueue(3, 0)) == (state, [])
    assert run(state, MoveInQueue(0, 3)) == (state, [])


@pytest.mark.parametrize(("source", "target"), [(-1, 1), (1, 9), (7, 1), (1, -2), (2, 2)])
def test_move_out_of_range_or_to_the_same_place_does_nothing(source: int, target: int) -> None:
    state = queue_playing((A, B, C), 0)

    assert run(state, MoveInQueue(source, target)) == (state, [])


def test_move_with_a_single_track_or_empty_queue_does_nothing() -> None:
    single = queue_playing((A,), 0)
    empty = PlayerState(rate=RATE)

    assert run(single, MoveInQueue(0, 0)) == (single, [])
    assert run(empty, MoveInQueue(0, 1)) == (empty, [])


def test_move_with_nothing_playing_takes_any_voice() -> None:
    state, _ = run(PlayerState(rate=RATE, queue=(A, B, C)), MoveInQueue(0, 2))

    assert ids(state) == "bca" and state.queue_index == -1


def test_move_the_track_that_is_coming_or_before_it_does_nothing() -> None:
    state, _ = run(queue_playing((A, B, C, D), 0), NextTrack())
    assert state.transition is not None and state.transition.queue_index == 1

    assert run(state, MoveInQueue(1, 3)) == (state, [])  # il brano in arrivo
    assert run(state, MoveInQueue(3, 1)) == (state, [])  # davanti a lui
    moved, _ = run(state, MoveInQueue(2, 3))
    assert ids(moved) == "abdc" and moved.transition == state.transition


# --- insieme al casuale ----------------------------------------------------------------


@pytest.mark.parametrize("seed", range(15))
def test_edits_while_shuffled_are_undone_in_the_original_order_when_shuffle_is_off(
    seed: int,
) -> None:
    state = run(queue_playing((A, B, C, D, E), 0), SetShuffle(True, seed))[0]
    state, _ = run(state, PlayNext(X), MoveInQueue(1, 3))
    last = state.queue[-1]
    state, _ = run(state, RemoveFromQueue(len(state.queue) - 1))
    middle = state.queue[2]
    state, _ = run(state, RemoveFromQueue(2))

    after, _ = run(state, SetShuffle(False))

    expected = [t.id for t in (A, X, B, C, D, E) if t not in (last, middle)]
    assert [t.id for t in after.queue] == expected
    assert after.queue[after.queue_index] == A


def test_play_next_while_shuffled_is_the_next_to_play() -> None:
    state = run(queue_playing((A, B, C, D), 0), SetShuffle(True, 3), PlayNext(X))[0]

    assert after_end(state) == "x"


def test_remove_while_shuffled_takes_the_track_out_of_the_round() -> None:
    state = run(queue_playing((A, B, C, D), 0), SetShuffle(True, 3))[0]
    gone = state.queue[2]

    state, _ = run(state, RemoveFromQueue(2))

    assert gone not in state.queue and len(state.queue) == 3
    assert gone not in run(state, SetShuffle(False))[0].queue


def test_move_while_shuffled_changes_what_plays_next() -> None:
    state = run(queue_playing((A, B, C, D), 0), SetShuffle(True, 3))[0]
    last = state.queue[3]

    state, _ = run(state, MoveInQueue(3, 1))

    assert state.queue[1] == last and after_end(state) == last.id


def test_edits_with_repeat_track_do_not_stop_the_repeat() -> None:
    state = run(queue_playing((A, B, C), 0), SetRepeat("track"), RemoveFromQueue(1))[0]

    assert run(state, p.Ended(0))[1] == [p.Play(0, 0, 20)]


# --- suonare una voce della coda --------------------------------------------------------


def test_play_from_queue_jumps_to_the_voice_without_touching_the_order() -> None:
    state = run(queue_playing((A, B, C, D), 0), SetShuffle(True, 3))[0]
    order = state.queue

    state, commands = run(state, PlayFromQueue(2), p.Loaded(1, 60_000, RATE))

    assert state.queue == order and state.queue_index == 2
    assert state.current_track == order[2] and commands[-1] == p.Play(1, 0, 3000)


def test_play_from_queue_when_stopped_loads_the_voice() -> None:
    state, commands = run(PlayerState(rate=RATE, queue=(A, B, C)), PlayFromQueue(1))

    assert commands[0] == p.Load(0, B.wav) and state.queue_index == 1
    assert state.transport is Transport.LOADING


@pytest.mark.parametrize("index", [-1, 3, 99])
def test_play_from_queue_out_of_range_does_nothing(index: int) -> None:
    state = queue_playing((A, B, C), 0)

    assert run(state, PlayFromQueue(index)) == (state, [])

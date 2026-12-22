"""La riproduzione casuale (come Spotify e Tidal): il resto della coda si mescola, il brano che
suona resta e resta primo, nessun brano si ripete prima di averli sentiti tutti, con «ripeti coda»
a fine giro si rimescola, spenta si torna all'ordine di prima continuando dal brano in corso.

Conta l'effetto visibile: cosa suona dopo, in ogni stato del trasporto, con la coda di un solo
brano, con la coda vuota, con la ripetizione e alle frequenze vere (48 kHz).
"""

from __future__ import annotations

from dataclasses import replace
from pathlib import Path

import pytest

from lettore.domain.director import (
    Enqueue,
    NextTrack,
    PlayerState,
    PlayQueue,
    PlayTrack,
    PreviousTrack,
    SetRepeat,
    SetShuffle,
    TrackRef,
    Transport,
)
from lettore.engine import protocol as p
from tests.domain.test_director import RATE, T1, T2, T3, playing, run
from tests.domain.test_director_repeat import BEYOND_2_POW_23, queue_playing

TRACKS = tuple(TrackRef(f"s{i}", Path(f"/c/s{i}.wav"), None, 60.0) for i in range(6))
SEEDS = range(25)


def ids(state: PlayerState) -> list[str]:
    return [t.id for t in state.queue]


def listen(state: PlayerState, tracks: int) -> list[str]:
    """Lascia finire `tracks` brani uno dopo l'altro e dice cosa ha suonato, da quello in corso."""
    heard = [state.current_track.id] if state.current_track else []
    for _ in range(tracks - 1):
        state, _ = run(state, p.Ended(0 if state.active == 0 else 1))
        state, _ = run(state, p.Loaded(state.active, 60_000, RATE))
        assert state.transport is Transport.PLAYING and state.current_track is not None
        heard.append(state.current_track.id)
    return heard


def shuffled(seed: int, index: int = 0, repeat: str = "off", tracks: int = 6) -> PlayerState:
    state = queue_playing(TRACKS[:tracks], index, repeat)  # type: ignore[arg-type]
    return run(state, SetShuffle(True, seed))[0]


# --- la scelta -------------------------------------------------------------------------


def test_shuffle_is_off_by_default() -> None:
    assert PlayerState().shuffle is False


@pytest.mark.parametrize("transport", list(Transport))
def test_set_shuffle_in_every_transport_state_leaves_the_playback_alone(
    transport: Transport,
) -> None:
    state = replace(queue_playing(TRACKS, 2), transport=transport)

    after, commands = run(state, SetShuffle(True, 7))

    assert commands == []
    assert after.shuffle and after.transport is transport
    assert after.current_track == TRACKS[2] and after.position == state.position


def test_set_shuffle_twice_changes_nothing() -> None:
    once = shuffled(3)

    assert run(once, SetShuffle(True, 99)) == (once, [])
    assert run(PlayerState(), SetShuffle(False)) == (PlayerState(), [])


# --- il mescolamento -------------------------------------------------------------------


@pytest.mark.parametrize("index", [0, 2, 5])
def test_shuffle_keeps_the_playing_track_first_and_every_track_once(index: int) -> None:
    state = shuffled(1, index)

    assert state.queue[0] == TRACKS[index] and state.queue_index == 0
    assert state.current_track == TRACKS[index]
    assert sorted(ids(state)) == sorted(t.id for t in TRACKS)


def test_shuffle_actually_mixes_the_rest_of_the_queue() -> None:
    orders = {tuple(ids(shuffled(seed))) for seed in SEEDS}

    assert len(orders) > 10
    assert all(order[0] == "s0" for order in orders)


def test_shuffle_with_the_same_seed_gives_the_same_order() -> None:
    assert ids(shuffled(42)) == ids(shuffled(42))
    assert shuffled(42).shuffle_seed == shuffled(42).shuffle_seed


def test_shuffle_without_a_seed_follows_the_seed_of_the_state() -> None:
    base = replace(queue_playing(TRACKS, 0), shuffle_seed=5)

    assert ids(run(base, SetShuffle(True))[0]) == ids(run(base, SetShuffle(True, 5))[0])


def test_shuffle_with_nothing_playing_mixes_the_whole_queue() -> None:
    state = PlayerState(rate=RATE, queue=TRACKS)

    after, commands = run(state, SetShuffle(True, 4))

    assert commands == [] and after.queue_index == -1
    assert sorted(ids(after)) == sorted(ids(state)) and ids(after) != ids(state)
    after, _ = run(after, p.Ended(0))  # un `Ended` a motore fermo non fa niente
    assert after.transport is Transport.STOPPED


def test_shuffle_with_an_empty_queue_only_remembers_the_choice() -> None:
    state, commands = run(PlayerState(rate=RATE), SetShuffle(True, 1))

    assert commands == [] and state.shuffle and state.queue == ()


def test_shuffle_with_a_single_track_queue_changes_nothing_visible() -> None:
    state = shuffled(1, 0, tracks=1)

    assert ids(state) == ["s0"] and state.queue_index == 0 and state.transport is Transport.PLAYING


def test_next_goes_to_the_next_track_of_the_shuffled_order() -> None:
    state = shuffled(8)
    expected = state.queue[1]

    state, commands = run(state, NextTrack(), p.Loaded(1, 60_000, RATE))

    assert state.current_track == expected and state.queue_index == 1
    assert commands[-2:] == [p.Stop(0, 3000), p.Play(1, 0, 3000)]


def test_previous_goes_back_in_the_shuffled_order() -> None:
    state = shuffled(8)
    first = state.queue[0]
    state, _ = run(state, NextTrack(), p.Loaded(1, 60_000, RATE), p.Position(1, 1_000))

    state, _ = run(state, PreviousTrack(), p.Loaded(0, 60_000, RATE))

    assert state.current_track == first and state.queue_index == 0


# --- nessun brano si ripete prima di averli sentiti tutti ------------------------------


@pytest.mark.parametrize("seed", SEEDS)
def test_shuffle_plays_every_track_exactly_once_then_stops(seed: int) -> None:
    state = shuffled(seed, 2)
    order = ids(state)

    heard = listen(state, len(TRACKS))

    assert heard == order and sorted(heard) == sorted(t.id for t in TRACKS)
    assert heard[0] == "s2"
    last, _ = run(state, *[x for _ in TRACKS[1:] for x in (p.Ended(0), p.Loaded(0, 60_000, RATE))])
    assert run(last, p.Ended(0))[0].transport is Transport.STOPPED


@pytest.mark.parametrize("seed", SEEDS)
def test_shuffle_with_repeat_queue_mixes_again_for_every_round(seed: int) -> None:
    state = shuffled(seed, 0, "queue")

    heard = listen(state, len(TRACKS) * 3)

    rounds = [heard[i : i + len(TRACKS)] for i in range(0, len(heard), len(TRACKS))]
    assert all(sorted(r) == sorted(t.id for t in TRACKS) for r in rounds)
    # un brano non suona due volte di fila al giro di boa
    assert all(a[-1] != b[0] for a, b in zip(rounds, rounds[1:], strict=False))


def test_shuffle_with_repeat_queue_does_not_repeat_the_same_order_every_round() -> None:
    heard = listen(shuffled(3, 0, "queue"), len(TRACKS) * 6)

    rounds = {tuple(heard[i : i + len(TRACKS)]) for i in range(0, len(heard), len(TRACKS))}
    assert len(rounds) > 2


def test_shuffle_with_repeat_queue_is_deterministic_for_a_seed() -> None:
    assert listen(shuffled(11, 0, "queue"), 20) == listen(shuffled(11, 0, "queue"), 20)


def test_shuffle_with_repeat_queue_and_a_two_track_queue_alternates() -> None:
    heard = listen(shuffled(2, 0, "queue", tracks=2), 6)

    assert heard == ["s0", "s1"] * 3


def test_shuffle_with_repeat_queue_and_a_single_track_restarts_it() -> None:
    state, commands = run(shuffled(1, 0, "queue", tracks=1), p.Ended(0))

    assert commands == [p.Play(0, 0, 20)] and state.transport is Transport.PLAYING


def test_next_on_the_last_shuffled_track_with_repeat_queue_mixes_again() -> None:
    state = shuffled(6, 0, "queue")
    for _ in TRACKS[1:]:
        state, _ = run(state, NextTrack(), p.Loaded(1 - state.active, 60_000, RATE))
    last = state.current_track
    assert state.queue_index == len(TRACKS) - 1

    state, commands = run(state, NextTrack())

    # chi suona resta quello dello stato finché il passaggio non finisce: la coda nuova lo mostra
    assert state.current_track == last and state.queue[state.queue_index] == last
    assert state.transition is not None and state.transition.queue_index == 0
    assert state.transition.track != last and commands[0] == p.Load(
        state.transition.deck, state.transition.track.wav
    )
    new_first = state.transition.track
    state, _ = run(state, p.Loaded(state.transition.deck, 60_000, RATE))
    assert state.current_track == new_first and state.queue_index == 0
    assert sorted(ids(state)) == sorted(t.id for t in TRACKS)


def test_next_on_the_last_shuffled_track_without_repeat_does_nothing() -> None:
    state = shuffled(6)
    for _ in TRACKS[1:]:
        state, _ = run(state, NextTrack(), p.Loaded(1 - state.active, 60_000, RATE))

    assert run(state, NextTrack())[1] == []


def test_repeat_track_wins_over_shuffle() -> None:
    state = run(shuffled(5), SetRepeat("track"))[0]
    before = ids(state)

    state, commands = run(state, p.Ended(0))

    assert commands == [p.Play(0, 0, 20)] and state.current_track == TRACKS[0]
    assert ids(state) == before


# --- numeri veri -----------------------------------------------------------------------


@pytest.mark.parametrize("rate", [44100, 48000])
def test_shuffle_next_after_a_position_beyond_2_pow_23_samples(rate: int) -> None:
    state = run(queue_playing(TRACKS, 0, "off", rate=rate), SetShuffle(True, 9))[0]
    expected = state.queue[1]

    state, _ = run(state, p.Position(0, BEYOND_2_POW_23), p.Ended(0))

    assert state.current_track == expected and state.queue_index == 1
    assert state.transport is Transport.LOADING


# --- spenta: l'ordine di prima ---------------------------------------------------------


def test_turning_shuffle_off_restores_the_order_and_goes_on_from_the_playing_track() -> None:
    original = queue_playing(TRACKS, 1)
    state = run(original, SetShuffle(True, 12))[0]
    state, _ = run(state, NextTrack(), p.Loaded(1, 60_000, RATE))
    playing_now = state.current_track
    assert ids(state) != ids(original)

    state, commands = run(state, SetShuffle(False))

    assert commands == [] and not state.shuffle and state.queue_rank == ()
    assert state.queue == original.queue
    assert state.current_track == playing_now == state.queue[state.queue_index]


def test_turning_shuffle_off_continues_with_the_track_after_the_playing_one() -> None:
    state = run(queue_playing(TRACKS, 2), SetShuffle(True, 3))[0]
    state, _ = run(state, NextTrack(), p.Loaded(1, 60_000, RATE))
    here = TRACKS.index(state.current_track)  # type: ignore[arg-type]

    state, _ = run(state, SetShuffle(False))
    state, _ = run(state, p.Ended(1))

    if here < len(TRACKS) - 1:
        assert state.current_track == TRACKS[here + 1]
    else:
        assert state.transport is Transport.STOPPED


@pytest.mark.parametrize("transport", list(Transport))
def test_turning_shuffle_off_in_every_transport_state_leaves_the_playback_alone(
    transport: Transport,
) -> None:
    state = replace(shuffled(4), transport=transport)

    after, commands = run(state, SetShuffle(False))

    assert commands == [] and after.transport is transport
    assert after.current_track == state.current_track and not after.shuffle


def test_shuffle_off_and_on_again_mixes_with_the_seed_of_the_moment() -> None:
    state = shuffled(1)
    state, _ = run(state, SetShuffle(False), SetShuffle(True, 2))

    assert ids(state) == ids(shuffled(2))


# --- la coda cambia mentre è mescolata -------------------------------------------------


@pytest.mark.parametrize("seed", SEEDS)
def test_a_track_enqueued_while_shuffled_goes_last_and_back_to_the_end_when_shuffle_is_off(
    seed: int,
) -> None:
    extra = TrackRef("extra", Path("/c/extra.wav"), None, 30.0)
    state = run(queue_playing(TRACKS, 0), SetShuffle(True, seed), Enqueue(extra))[0]
    assert state.queue[-1] == extra

    state, _ = run(state, SetShuffle(False))

    assert state.queue == (*TRACKS, extra)


@pytest.mark.parametrize("seed", SEEDS)
def test_a_track_played_from_the_library_while_shuffled_follows_the_playing_one(
    seed: int,
) -> None:
    state = run(queue_playing(TRACKS, 1), SetShuffle(True, seed))[0]
    state, _ = run(state, PlayTrack(T3), p.Loaded(1, 60_000, RATE))
    assert state.current_track == T3

    state, _ = run(state, SetShuffle(False))

    assert state.queue == (TRACKS[0], TRACKS[1], T3, *TRACKS[2:])
    assert state.queue[state.queue_index] == T3


def test_play_queue_with_shuffle_on_starts_with_the_chosen_track_and_mixes_the_rest() -> None:
    state = run(PlayerState(rate=RATE, shuffle=True, shuffle_seed=7), PlayQueue(TRACKS, 3))[0]

    assert state.queue[0] == TRACKS[3] and state.queue_index == 0
    assert sorted(ids(state)) == sorted(t.id for t in TRACKS) and ids(state) != ids(
        replace(state, queue=TRACKS)
    )
    assert state.current_track == TRACKS[3] and state.transport is Transport.LOADING
    state, _ = run(state, SetShuffle(False))
    assert state.queue == TRACKS and state.queue_index == 3


def test_a_playlist_played_again_with_shuffle_on_is_mixed_again() -> None:
    state = PlayerState(rate=RATE, shuffle=True, shuffle_seed=1)
    first = run(state, PlayQueue(TRACKS, 0))[0]
    second = run(first, PlayQueue(TRACKS, 0))[0]

    assert ids(first) != ids(second)


def test_turning_shuffle_on_during_a_handover_keeps_the_track_that_is_coming() -> None:
    state, _ = run(queue_playing((T1, T2, T3), 0), NextTrack())
    assert state.transition is not None and state.transition.track == T2

    state, _ = run(state, SetShuffle(True, 9))

    assert state.transition is not None and state.queue[state.transition.queue_index] == T2
    state, _ = run(state, p.Loaded(1, 60_000, RATE))
    assert state.current_track == T2 and state.queue[state.queue_index] == T2


def test_shuffle_survives_a_sheet_update_of_a_queued_track() -> None:
    from lettore.domain.director import SheetUpdated

    state = shuffled(2)
    sheet = T1.sheet
    assert sheet is not None
    after, _ = run(state, SheetUpdated("s3", sheet))

    assert ids(after) == ids(state) and after.queue_rank == state.queue_rank


def test_shuffle_state_is_lost_without_ranks_without_breaking_the_queue() -> None:
    # un riavvio che porta la coda ma non l'ordine di prima: si torna all'ordine che c'è
    state = replace(shuffled(2), queue_rank=())

    after, _ = run(state, SetShuffle(False))

    assert ids(after) == ids(state) and after.queue_index == 0


def test_shuffle_with_a_track_played_from_the_library_keeps_it_alone() -> None:
    state = run(playing(), SetShuffle(True, 1))[0]

    assert state.queue == (T1,) and state.shuffle

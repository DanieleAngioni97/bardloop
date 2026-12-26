"""Il regista: una regola per test. Frequenza 1000 Hz, quindi un campione = 1 ms."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import replace
from pathlib import Path
from typing import Any

import pytest

from lettore.domain.director import (
    Click,
    Enqueue,
    NextSection,
    NextTrack,
    Pause,
    Play,
    PlayerState,
    PlayFromQueue,
    PlayQueue,
    PlayTrack,
    PlayTrackAt,
    PlayTrackSection,
    PreviewGrid,
    PreviousSection,
    PreviousTrack,
    ResumeAt,
    Seek,
    SelectSection,
    SetClick,
    SetFadeMode,
    SetMode,
    SetMuted,
    SetVolume,
    SheetUpdated,
    Stop,
    TrackRef,
    Transport,
    click_commands,
    decide,
)
from lettore.domain.sheet import Grid, Sheet
from lettore.engine import protocol as p

RATE = 1000


def sheet(**changes: Any) -> Sheet:
    data: dict[str, Any] = {
        "file": "t.mp3",
        "titolo": "T",
        "durata_s": 100.0,
        "fine_s": 100.0,
        "griglia": {"bpm": 120.0, "prima_battuta_s": 0.0, "battiti_per_battuta": 4},
        "sezioni": [
            {"nome": "INTRO", "inizio_s": 0.0, "a_fine": "prosegui"},
            {"nome": "A", "inizio_s": 10.0, "a_fine": "loop"},
            {"nome": "B", "inizio_s": 20.0, "pre_s": 18.0, "a_fine": "loop"},
            {"nome": "C", "inizio_s": 40.0, "a_fine": "prosegui"},
        ],
    }
    data.update(changes)
    return Sheet.model_validate(data)


T1 = TrackRef("t1", Path("/c/t1.wav"), sheet(), 100.0)
T2 = TrackRef("t2", Path("/c/t2.wav"), None, 80.0)
T3 = TrackRef("t3", Path("/c/t3.wav"), sheet(titolo="T3"), 100.0)
LOAD_T1 = [
    p.Load(0, Path("/c/t1.wav")),
    p.SetGrid(0, 0, 2000, 4),
    p.LoopFade(0, 30),
    p.SetLoop(0, 0, 0),
]


def run(state: PlayerState, *actions: object) -> tuple[PlayerState, list[p.Command]]:
    commands: list[p.Command] = []
    for action in actions:
        state, out = decide(state, action)  # type: ignore[arg-type]
        commands += out
    return state, commands


def playing(track: TrackRef = T1, mode: str = "plain", position: int = 0) -> PlayerState:
    """Brano già caricato sul deck 0 e in riproduzione."""
    state, _ = run(PlayerState(rate=RATE, mode=mode), PlayTrack(track), p.Loaded(0, 100_000, RATE))
    if position:
        state, _ = run(state, p.Position(0, position))
    return state


# --- caricamento e avvio ---------------------------------------------------------------


def test_play_track_from_stopped_loads_then_plays_when_loaded() -> None:
    state, commands = run(PlayerState(rate=RATE), PlayTrack(T1))

    assert commands == LOAD_T1
    assert state.transport is Transport.LOADING

    state, commands = run(state, p.Loaded(0, 100_000, RATE))
    assert commands == [p.Play(0, 0, 20)]
    assert state.transport is Transport.PLAYING and state.current_track == T1


def test_play_track_without_grid_sends_empty_grid() -> None:
    _, commands = run(PlayerState(rate=RATE), PlayTrack(T2))

    assert p.SetGrid(0, 0, 0) in commands


def test_adaptive_start_in_prosegui_intro_sets_no_loop() -> None:
    state = playing(mode="adaptive")

    assert state.section == 0 and state.loop == (0, 0)


def test_adaptive_without_sheet_behaves_plain() -> None:
    state = playing(T2, mode="adaptive")

    _, commands = run(state, SelectSection(1))
    assert commands == []
    assert state.section is None


def test_load_failed_stops_and_reports_error() -> None:
    state, _ = run(PlayerState(rate=RATE), PlayTrack(T1), p.LoadFailed(0))

    assert state.transport is Transport.STOPPED and state.error


# --- clic sulle sezioni (R4.3, R4.4) ---------------------------------------------------


def test_select_section_jumps_on_next_bar_to_pre_section_with_loop() -> None:
    state = playing(mode="adaptive", position=12_000)

    state, commands = run(state, SelectSection(2))

    assert commands == [p.JumpOnBar(0, 18_000, 1000, 20_000, 40_000)]
    assert state.pending == 2


def test_pending_then_jumped_moves_to_target_section() -> None:
    state = playing(mode="adaptive", position=12_000)
    state, _ = run(state, SelectSection(2), p.Pending(0, 14_000))
    assert state.pending_boundary == 14_000

    state, commands = run(state, p.Jumped(0, 14_000, 18_000))

    assert commands == []
    assert (state.section, state.pending, state.pending_boundary) == (2, None, None)
    assert state.loop == (20_000, 40_000)


def test_jumped_to_start_between_samples_enters_that_section() -> None:
    # 20.0004 s cade tra due campioni: il salto arriva a 20_000, un soffio prima dell'inizio
    sections = [
        {"nome": "INTRO", "inizio_s": 0.0, "a_fine": "loop"},
        {"nome": "A", "inizio_s": 20.0004, "a_fine": "loop"},
    ]
    track = TrackRef("t1", Path("/c/t1.wav"), sheet(griglia=None, sezioni=sections), 100.0)
    state = playing(track, mode="adaptive", position=5_000)
    state, _ = run(state, SelectSection(1), p.Jumped(0, 5_000, 20_000))
    assert state.section == 1

    _, commands = run(state, SelectSection(0))

    assert commands == [p.JumpOnBar(0, 0, 1000, 0, 20_000)]


def test_jumped_one_sample_off_is_still_the_requested_jump() -> None:
    # oltre 2^23 campioni Pd arrotonda int(x+0.5) al pari: 10351361 arriva come 10351362
    state = playing(mode="adaptive", position=12_000)
    state, _ = run(state, SelectSection(2), p.Jumped(0, 14_000, 18_001))

    assert (state.section, state.pending) == (2, None)


def test_jumped_one_sample_early_lands_in_the_requested_section() -> None:
    # l'arrotondamento può dare anche un campione in meno: l'entrata 18000 arriva come 17999,
    # che cade ancora nel corpo di A; la sezione resterebbe A per tutto il loop di B
    state = playing(mode="adaptive", position=12_000)
    state, _ = run(state, SelectSection(2), p.Jumped(0, 14_000, 17_999))

    assert (state.section, state.pending) == (2, None)


def test_loop_wrap_while_pending_is_not_the_requested_jump() -> None:
    state = playing(mode="adaptive", position=12_000)
    state, _ = run(state, SelectSection(2))

    state, commands = run(state, p.Jumped(0, 18_000, 10_000))

    assert commands == [] and (state.section, state.pending) == (1, 2)


def test_select_prosegui_section_jumps_without_loop() -> None:
    state = playing(mode="adaptive", position=12_000)

    _, commands = run(state, SelectSection(3))

    assert commands == [p.JumpOnBar(0, 40_000, 1000, 0, 0)]


def test_select_current_section_cancels_pending_request() -> None:
    state = playing(mode="adaptive", position=12_000)
    state, _ = run(state, p.Position(0, 10_500))
    assert state.section == 1

    state, commands = run(state, SelectSection(1))
    assert commands == []

    state, _ = run(state, SelectSection(2))
    state, commands = run(state, SelectSection(1))
    assert commands == [p.CancelJump(0)] and state.pending is None


def test_new_request_replaces_pending_one() -> None:
    state = playing(mode="adaptive", position=12_000)

    state, commands = run(state, SelectSection(2), SelectSection(3))

    assert commands[-1] == p.JumpOnBar(0, 40_000, 1000, 0, 0) and state.pending == 3


def test_next_section_shortcut_selects_following_section() -> None:
    state = playing(mode="adaptive", position=12_000)

    _, commands = run(state, NextSection())

    assert commands == [p.JumpOnBar(0, 18_000, 1000, 20_000, 40_000)]


def test_next_section_on_last_section_does_nothing() -> None:
    state = playing(mode="adaptive", position=50_000)

    assert run(state, NextSection())[1] == []


def test_select_section_while_paused_starts_from_its_entry() -> None:
    state, _ = run(playing(mode="adaptive", position=5_000), Pause())

    state, commands = run(state, SelectSection(2))

    assert commands == [p.SetLoop(0, 20_000, 40_000), p.Play(0, 18_000, 20)]
    assert state.transport is Transport.PLAYING and state.section == 2


def test_select_section_with_empty_body_jumps_without_loop() -> None:
    sections = [
        {"nome": "INTRO", "inizio_s": 0.0, "a_fine": "prosegui"},
        {"nome": "A", "inizio_s": 10.0, "a_fine": "loop"},
        {"nome": "B", "inizio_s": 20.0, "pre_s": 10.0, "a_fine": "loop"},
    ]
    track = TrackRef("e", Path("/c/e.wav"), sheet(sezioni=sections), 100.0)
    state = playing(track, mode="adaptive", position=5_000)

    _, commands = run(state, SelectSection(1))

    assert commands == [p.JumpOnBar(0, 10_000, 1000, 0, 0)]


# --- barra di posizione (R4.5) ---------------------------------------------------------


def test_seek_into_section_body_loops_on_that_section() -> None:
    state = playing(mode="adaptive")

    state, commands = run(state, Seek(12.0))

    assert commands == [p.SetLoop(0, 10_000, 18_000), p.Play(0, 12_000, 30)]
    assert state.section == 1


def test_seek_into_pre_section_enters_next_section() -> None:
    state = playing(mode="adaptive")

    state, commands = run(state, Seek(19.0))

    assert commands == [p.SetLoop(0, 20_000, 40_000), p.Play(0, 19_000, 30)]
    assert state.section == 2


def test_seek_clears_pending_request() -> None:
    state = playing(mode="adaptive", position=12_000)
    state, _ = run(state, SelectSection(2))

    state, _ = run(state, Seek(30.0))

    assert state.pending is None


def test_seek_plain_just_plays_from_there() -> None:
    _, commands = run(playing(), Seek(12.0))

    assert commands == [p.Play(0, 12_000, 30)]


def test_seek_while_paused_is_remembered_for_resume() -> None:
    state, _ = run(playing(mode="adaptive", position=5_000), Pause())

    state, commands = run(state, Seek(12.0))
    assert commands == []
    assert state.position == 12_000  # la testina si sposta subito, come in Reaper

    state, commands = run(state, Play())
    assert commands == [p.SetLoop(0, 10_000, 18_000), p.Play(0, 12_000, 20)]


# --- modalità (R3.3) -------------------------------------------------------------------


def test_switch_to_adaptive_while_playing_sets_section_loop() -> None:
    state = playing(position=12_000)

    state, commands = run(state, SetMode("adaptive"))

    assert commands == [p.SetLoop(0, 10_000, 18_000)]
    assert state.section == 1


def test_switch_to_plain_removes_loop_and_pending() -> None:
    state = playing(mode="adaptive", position=12_000)
    state, _ = run(state, SetMode("adaptive"), SelectSection(2))

    state, commands = run(state, SetMode("plain"))

    assert commands == [p.CancelJump(0), p.SetLoop(0, 0, 0)]
    assert (state.section, state.pending, state.loop) == (None, None, (0, 0))


# --- flusso naturale (R4.2) ------------------------------------------------------------


def test_flow_from_prosegui_section_sets_loop_of_next() -> None:
    state = playing(mode="adaptive", position=9_000)

    state, commands = run(state, p.Position(0, 10_050))

    assert commands == [p.SetLoop(0, 10_000, 18_000)]
    assert state.section == 1


def test_position_on_loop_point_does_not_change_section() -> None:
    state = playing(mode="adaptive", position=12_000)
    state, _ = run(state, p.Position(0, 10_500))

    state, commands = run(state, p.Position(0, 18_000))

    assert commands == [] and state.section == 1


def test_flow_into_prosegui_section_keeps_no_loop() -> None:
    state = playing(mode="adaptive", position=12_000)
    state, _ = run(state, SelectSection(3), p.Jumped(0, 14_000, 40_000))

    state, commands = run(state, p.Position(0, 41_000))

    assert commands == [] and state.section == 3


def test_position_updates_current_position_in_plain() -> None:
    state = playing(position=12_345)

    assert state.position == 12_345 and state.position_s == pytest.approx(12.345)


def test_events_from_inactive_deck_are_ignored() -> None:
    state = playing(mode="adaptive", position=12_000)

    after, commands = run(state, p.Position(1, 50_000), p.Ended(1), p.Jumped(1, 0, 40_000))

    assert commands == [] and after == state


# --- trasporto -------------------------------------------------------------------------


def test_pause_and_resume_use_engine_pause() -> None:
    state, commands = run(playing(), Pause())
    assert commands == [p.Pause(0)] and state.transport is Transport.PAUSED

    state, commands = run(state, Play())
    assert commands == [p.Resume(0)] and state.transport is Transport.PLAYING


def test_stop_fades_out_and_next_play_starts_from_the_beginning() -> None:
    state, commands = run(playing(position=30_000), Stop())
    assert commands == [p.Stop(0, 300)] and state.transport is Transport.STOPPED

    _, commands = run(state, Play())
    assert commands == [p.Play(0, 0, 20)]


def test_play_when_stopped_with_queue_and_nothing_loaded_starts_queue() -> None:
    state, _ = run(PlayerState(rate=RATE), Enqueue(T2))

    state, commands = run(state, Play())

    assert commands[0] == p.Load(0, Path("/c/t2.wav")) and state.queue_index == 0


def test_volume_is_squared_and_mute_forwarded() -> None:
    state, commands = run(playing(), SetVolume(0.5), SetMuted(True))

    assert commands == [p.MasterVolume(0.25), p.Mute(True)]
    assert (state.volume, state.muted) == (0.5, True)


def test_volume_is_clamped() -> None:
    _, commands = run(playing(), SetVolume(1.7))

    assert commands == [p.MasterVolume(1.0)]


# --- coda e cambio di brano (R2.3, §4.3) -----------------------------------------------


def test_end_of_track_loads_next_in_queue_on_same_deck() -> None:
    state, _ = run(PlayerState(rate=RATE), PlayQueue((T1, T2), 0), p.Loaded(0, 100_000, RATE))

    state, commands = run(state, p.Ended(0))

    assert commands[0] == p.Load(0, Path("/c/t2.wav"))
    assert state.transport is Transport.LOADING and state.queue_index == 1


def test_end_of_last_track_stops() -> None:
    state, commands = run(playing(), p.Ended(0))

    assert commands == [] and state.transport is Transport.STOPPED and state.position == 0


def test_next_track_plain_crossfades_to_free_deck_when_loaded() -> None:
    state, _ = run(PlayerState(rate=RATE), PlayQueue((T1, T2), 0), p.Loaded(0, 100_000, RATE))

    state, commands = run(state, NextTrack())
    assert commands[0] == p.Load(1, Path("/c/t2.wav"))
    assert state.active == 0 and state.transition is not None

    state, commands = run(state, p.Loaded(1, 80_000, RATE))
    assert commands == [p.Stop(0, 3000), p.Play(1, 0, 3000)]
    assert state.active == 1 and state.current_track == T2 and state.queue_index == 1
    assert state.transition is None


def test_next_track_adaptive_waits_for_bar_and_starts_from_the_beginning() -> None:
    state, _ = run(
        PlayerState(rate=RATE, mode="adaptive"),
        PlayQueue((T1, T3), 0),
        p.Loaded(0, 100_000, RATE),
        p.Position(0, 12_000),
    )

    state, _ = run(state, NextTrack())
    state, commands = run(state, p.Loaded(1, 100_000, RATE))
    assert commands == []

    # T3 apre con un INTRO che prosegue: anche «Avanti» non lo salta
    state, commands = run(state, p.Bar(0, 6))
    assert commands[-2:] == [p.Stop(0, 3000), p.Play(1, 0, 3000)]
    assert state.active == 1 and state.section == 0


def test_next_track_at_end_of_queue_does_nothing() -> None:
    assert run(playing(), NextTrack())[1] == []


def test_previous_track_within_three_seconds_goes_back() -> None:
    state, _ = run(
        PlayerState(rate=RATE),
        PlayQueue((T1, T2), 1),
        p.Loaded(0, 80_000, RATE),
        p.Position(0, 2_000),
    )

    state, commands = run(state, PreviousTrack())

    assert commands[0] == p.Load(1, Path("/c/t1.wav"))
    assert state.transition is not None and state.transition.queue_index == 0


def test_previous_track_after_three_seconds_restarts_track() -> None:
    state, _ = run(
        PlayerState(rate=RATE),
        PlayQueue((T1, T2), 1),
        p.Loaded(0, 80_000, RATE),
        p.Position(0, 5_000),
    )

    _, commands = run(state, PreviousTrack())

    assert commands == [p.Play(0, 0, 30)]


def test_play_track_while_paused_replaces_current_track() -> None:
    state, _ = run(playing(), Pause())

    state, commands = run(state, PlayTrack(T2))

    assert commands[0] == p.Stop(0, 0)
    assert p.Load(0, Path("/c/t2.wav")) in commands and state.transport is Transport.LOADING


def test_pause_during_transition_drops_the_incoming_track() -> None:
    state, _ = run(PlayerState(rate=RATE), PlayQueue((T1, T2), 0), p.Loaded(0, 100_000, RATE))
    state, _ = run(state, NextTrack())

    state, commands = run(state, Pause())

    assert commands == [p.Stop(1, 0), p.Pause(0)] and state.transition is None


# --- scheda modificata nell'editor (R5) ------------------------------------------------


def test_sheet_updated_for_current_track_reapplies_grid_and_loop() -> None:
    state = playing(mode="adaptive", position=12_000)
    state, _ = run(state, p.Position(0, 10_500))
    new = sheet(
        griglia={"bpm": 100.0, "prima_battuta_s": 0.5, "battiti_per_battuta": 4},
        sezioni=[
            {"nome": "INTRO", "inizio_s": 0.0, "a_fine": "prosegui"},
            {"nome": "A", "inizio_s": 10.0, "a_fine": "loop"},
            {"nome": "B", "inizio_s": 24.0, "a_fine": "loop"},
        ],
    )

    state, commands = run(state, SheetUpdated("t1", new))

    assert commands == [p.SetGrid(0, 500, 2400, 4), p.LoopFade(0, 30), p.SetLoop(0, 10_000, 24_000)]
    assert state.current_track is not None and state.current_track.sheet == new


def test_sheet_updated_for_other_track_updates_queue_only() -> None:
    state, _ = run(PlayerState(rate=RATE), PlayQueue((T1, T3), 0), p.Loaded(0, 100_000, RATE))
    new = sheet(titolo="nuova")

    state, commands = run(state, SheetUpdated("t3", new))

    assert commands == [] and state.queue[1] == replace(T3, sheet=new)


def test_audio_lost_recovered_and_actual_rate_do_not_touch_the_player() -> None:
    state = playing(mode="adaptive", position=12_000)

    after, commands = run(
        state, p.AudioLost("closing audio"), p.AudioRecovered("reopened"), p.ActualRate(44100)
    )

    assert commands == [] and after == state


# --- passaggio a una sezione di un altro brano (m5.2) ----------------------------------


def test_track_section_while_adaptive_waits_for_bar_then_enters_that_section() -> None:
    state = playing(mode="adaptive", position=12_000)

    state, commands = run(state, PlayTrackSection(T3, 2))
    assert commands[0] == p.Load(1, Path("/c/t3.wav"))
    assert state.transition is not None and state.transition.section == 2

    state, commands = run(state, p.Loaded(1, 100_000, RATE))
    assert commands == [] and state.active == 0

    state, commands = run(state, p.Bar(0, 7))
    assert commands == [p.SetLoop(1, 20_000, 40_000), p.Stop(0, 3000), p.Play(1, 18_000, 3000)]
    assert state.active == 1 and state.current_track == T3
    assert state.section == 2 and state.loop == (20_000, 40_000) and state.transition is None


def test_track_section_goes_into_queue_after_current_track() -> None:
    state = playing(mode="adaptive", position=12_000)

    state, _ = run(state, PlayTrackSection(T3, 2), p.Loaded(1, 100_000, RATE), p.Bar(0, 7))

    assert state.queue == (T1, T3) and state.queue_index == 1


def test_track_section_while_plain_switches_to_adaptive_and_holds_current_section() -> None:
    state = playing(position=12_000)

    state, commands = run(state, PlayTrackSection(T3, 2))

    assert state.mode == "adaptive" and state.section == 1
    assert commands[0] == p.SetLoop(0, 10_000, 18_000) and p.Load(1, Path("/c/t3.wav")) in commands
    assert state.transition is not None and state.transition.wait_bar


def test_track_section_from_track_without_sheet_crossfades_when_loaded() -> None:
    state = playing(T2, position=5_000)

    state, _ = run(state, PlayTrackSection(T3, 1))
    state, commands = run(state, p.Loaded(1, 100_000, RATE))

    assert commands == [p.SetLoop(1, 10_000, 18_000), p.Stop(0, 3000), p.Play(1, 10_000, 3000)]
    assert state.active == 1 and state.section == 1


def test_track_section_while_stopped_loads_and_starts_at_section_entry() -> None:
    state, commands = run(PlayerState(rate=RATE), PlayTrackSection(T3, 2))

    assert commands[0] == p.Load(0, Path("/c/t3.wav")) and state.mode == "adaptive"

    state, commands = run(state, p.Loaded(0, 100_000, RATE))
    assert commands == [p.SetLoop(0, 20_000, 40_000), p.Play(0, 18_000, 20)]
    assert state.transport is Transport.PLAYING and state.section == 2


def test_track_section_while_paused_stops_old_deck_and_starts_at_section_entry() -> None:
    state, _ = run(playing(mode="adaptive", position=12_000), Pause())

    state, commands = run(state, PlayTrackSection(T3, 2))
    assert commands[0] == p.Stop(0, 0)

    state, commands = run(state, p.Loaded(0, 100_000, RATE))
    assert commands == [p.SetLoop(0, 20_000, 40_000), p.Play(0, 18_000, 20)]


def test_track_section_of_current_track_is_a_section_click() -> None:
    state = playing(mode="adaptive", position=12_000)

    state, commands = run(state, PlayTrackSection(T1, 2))

    assert commands == [p.JumpOnBar(0, 18_000, 1000, 20_000, 40_000)] and state.pending == 2


@pytest.mark.parametrize(("track", "index"), [(T2, 0), (T3, 4), (T3, -1)])
def test_track_section_without_that_section_does_nothing(track: TrackRef, index: int) -> None:
    state = playing(mode="adaptive", position=12_000)

    after, commands = run(state, PlayTrackSection(track, index))

    assert commands == [] and after == state


def test_new_track_section_choice_replaces_waiting_one_without_reloading() -> None:
    state = playing(mode="adaptive", position=12_000)
    state, _ = run(state, PlayTrackSection(T3, 1), p.Loaded(1, 100_000, RATE))

    state, commands = run(state, PlayTrackSection(T3, 2))
    assert commands == []

    state, commands = run(state, p.Bar(0, 7))
    assert p.Play(1, 18_000, 3000) in commands and state.section == 2


def test_track_section_cancels_pending_jump_on_old_deck() -> None:
    state = playing(mode="adaptive", position=12_000)
    state, _ = run(state, SelectSection(2), PlayTrackSection(T3, 1), p.Loaded(1, 100_000, RATE))

    state, commands = run(state, p.Bar(0, 7))

    # annullato già al clic: alla battuta il deck vecchio non ha più salti armati
    assert p.CancelJump(0) not in commands and commands[0] == p.SetLoop(1, 10_000, 18_000)
    assert state.pending is None


def test_track_section_at_48k_beyond_2_pow_23_enters_section_with_odd_boundary() -> None:
    rate = 48_000
    late = sheet(
        durata_s=300.0,
        fine_s=300.0,
        sezioni=[
            {"nome": "INTRO", "inizio_s": 0.0, "a_fine": "loop"},
            {"nome": "TARDA", "inizio_s": 190.5504166, "pre_s": 180.1234567, "a_fine": "loop"},
        ],
    )
    target = TrackRef("t4", Path("/c/t4.wav"), late, 300.0)
    state, _ = run(
        PlayerState(rate=rate, mode="adaptive"), PlayTrack(T1), p.Loaded(0, 4_800_000, rate)
    )

    state, _ = run(state, PlayTrackSection(target, 1), p.Loaded(1, 14_400_000, rate))
    state, commands = run(state, p.Bar(0, 1))

    entry = round(180.1234567 * rate)
    assert entry > 2**23
    assert commands[-1] == p.Play(1, entry, 3000)
    assert commands[0] == p.SetLoop(1, round(190.5504166 * rate), round(300.0 * rate))
    assert state.section == 1


def test_late_position_event_while_loading_keeps_section_entry() -> None:
    state, _ = run(playing(mode="adaptive", position=12_000), Pause(), PlayTrackSection(T3, 2))

    state, commands = run(state, p.Position(0, 12_050), p.Loaded(0, 100_000, RATE))

    assert commands[-1] == p.Play(0, 18_000, 20)


# --- passaggio a un altro brano: stesso confine del salto nel brano, o subito -----------------

# il brano che suona cambia ogni 4 battute (8 s), contate dall'inizio della sezione
T4 = TrackRef("t4", Path("/c/t4.wav"), sheet(giro_battute=4), 100.0)


def test_track_section_waits_for_the_turn_of_the_section_that_plays() -> None:
    # in B (20-40 s, loop, dalla battuta 10), a 24 s: il giro dopo cade sulla battuta 14, a 28 s
    state = playing(T4, mode="adaptive", position=24_000)
    state, _ = run(state, PlayTrackSection(T3, 2), p.Loaded(1, 100_000, RATE))
    assert state.transition is not None and state.transition.boundary == 28_000

    state, commands = run(state, p.Bar(0, 12), p.Position(0, 25_000), p.Bar(0, 13))
    assert commands == [] and state.active == 0

    state, commands = run(state, p.Bar(0, 14))
    assert commands[-1] == p.Play(1, 18_000, 3000) and state.active == 1


def test_track_section_at_end_waits_for_the_loop_to_come_round() -> None:
    state = playing(T4, mode="adaptive", position=24_000)
    state, _ = run(state, PlayTrackSection(T3, 2, at_end=True), p.Loaded(1, 100_000, RATE))
    assert state.transition is not None and state.transition.boundary == 40_000

    state, commands = run(state, *(p.Bar(0, n) for n in range(13, 20)))
    assert commands == [] and state.active == 0

    # il loop torna all'inizio: è la fine della sezione, il confine scelto
    state, commands = run(state, p.Jumped(0, 40_000, 20_000))
    assert commands[-1] == p.Play(1, 18_000, 3000) and state.active == 1


def test_track_section_without_a_turn_waits_for_the_next_bar_not_the_one_already_begun() -> None:
    state = playing(mode="adaptive", position=12_500)
    state, _ = run(state, PlayTrackSection(T3, 2), p.Loaded(1, 100_000, RATE))
    assert state.transition is not None and state.transition.boundary == 14_000

    state, commands = run(state, p.Bar(0, 6))
    assert commands == []

    state, commands = run(state, p.Bar(0, 7))
    assert commands[-1] == p.Play(1, 18_000, 3000)


def test_track_section_still_loading_at_the_boundary_crosses_at_the_bar_after_loading() -> None:
    state = playing(T4, mode="adaptive", position=24_000)
    state, _ = run(state, PlayTrackSection(T3, 2), p.Bar(0, 14), p.Loaded(1, 100_000, RATE))
    assert state.active == 0

    state, commands = run(state, p.Bar(0, 15))
    assert commands[-1] == p.Play(1, 18_000, 3000)


def test_new_choice_for_the_coming_track_takes_its_own_boundary() -> None:
    state = playing(T4, mode="adaptive", position=24_000)
    state, _ = run(state, PlayTrackSection(T3, 1), p.Loaded(1, 100_000, RATE))

    state, _ = run(state, PlayTrackSection(T3, 2, at_end=True))

    assert state.transition is not None and state.transition.boundary == 40_000


@pytest.mark.parametrize("at_end", [False, True])
def test_track_section_now_crosses_as_soon_as_loaded(at_end: bool) -> None:
    state = playing(T4, mode="adaptive", position=12_000)
    state, _ = run(state, PlayTrackSection(T3, 2, at_end=at_end, now=True))

    state, commands = run(state, p.Loaded(1, 100_000, RATE))

    assert commands == [p.SetLoop(1, 20_000, 40_000), p.Stop(0, 3000), p.Play(1, 18_000, 3000)]


def test_track_section_now_on_the_coming_track_already_loaded_crosses_at_once() -> None:
    state = playing(T4, mode="adaptive", position=12_000)
    state, _ = run(state, PlayTrackSection(T3, 1), p.Loaded(1, 100_000, RATE))

    state, commands = run(state, PlayTrackSection(T3, 2, now=True))

    assert commands[-1] == p.Play(1, 18_000, 3000) and state.active == 1


def test_track_section_now_with_fade_mode_netto_is_sharp() -> None:
    state = playing(mode="adaptive", position=12_000)
    state, _ = run(state, SetFadeMode("netto"), PlayTrackSection(T3, 2, now=True))

    _, commands = run(state, p.Loaded(1, 100_000, RATE))

    assert commands[-2:] == [p.Stop(0, 10), p.Play(1, 18_000, 10)]


def test_section_now_jumps_at_once_with_the_jump_fade_of_the_sheet() -> None:
    state = playing(mode="adaptive", position=12_000)

    state, commands = run(state, SelectSection(2, now=True))

    assert commands == [p.SetLoop(0, 20_000, 40_000), p.Play(0, 18_000, 1000)]
    assert state.section == 2 and state.pending is None and state.position == 18_000


def test_section_now_cancels_a_pending_jump() -> None:
    state = playing(mode="adaptive", position=12_000)
    state, _ = run(state, SelectSection(3))

    state, commands = run(state, SelectSection(2, now=True))

    assert commands[0] == p.CancelJump(0) and state.pending is None and state.section == 2


@pytest.mark.parametrize(("mode", "fade"), [("netto", 10), ("dissolvenza", 1000)])
def test_section_now_follows_the_fade_mode_of_the_player(mode: str, fade: int) -> None:
    state = playing(mode="adaptive", position=12_000)
    state, _ = run(state, SetFadeMode(mode))  # type: ignore[arg-type]

    _, commands = run(state, NextSection(now=True))

    assert commands[-1] == p.Play(0, 18_000, fade)


def test_section_now_ignores_a_late_position_from_before_the_jump() -> None:
    # INTRO non ha loop: una posizione partita dal motore prima del salto la riporterebbe in B
    state = playing(mode="adaptive", position=24_000)
    state, _ = run(state, SelectSection(0, now=True))

    state, commands = run(state, p.Position(0, 24_050))
    assert commands == [] and state.section == 0 and state.loop == (0, 0)

    # la prima posizione dopo il punto di arrivo chiude l'attesa: le altre contano di nuovo
    state, commands = run(state, p.Position(0, 50), p.Position(0, 10_100))
    assert state.section == 1 and state.position == 10_100


def test_seek_in_adaptive_ignores_a_late_position_from_before_it() -> None:
    state = playing(mode="adaptive", position=24_000)
    state, _ = run(state, Seek(5.0))

    state, commands = run(state, p.Position(0, 24_050))

    assert commands == [] and state.section == 0


def test_a_play_the_engine_never_follows_stops_holding_positions_back() -> None:
    state = playing(mode="adaptive", position=24_000)
    state, _ = run(state, SelectSection(0, now=True))

    state, _ = run(state, *(p.Position(0, 24_000 + 50 * n) for n in range(1, 60)))

    assert state.section == 2


def test_section_now_on_the_section_that_plays_only_cancels_the_pending_jump() -> None:
    # come il clic: la sezione che suona non riparte (un doppio clic distratto non la tronca)
    state = playing(mode="adaptive", position=24_000)
    state, _ = run(state, SelectSection(3))

    state, commands = run(state, SelectSection(2, now=True))

    assert commands == [p.CancelJump(0)] and state.section == 2 and state.pending is None


# --- correzioni dalla review (m5) --------------------------------------------------------


def test_section_click_on_track_already_loading_for_plain_handover_switches_to_adaptive() -> None:
    state, _ = run(playing(position=12_000), PlayTrack(T3))

    state, commands = run(state, PlayTrackSection(T3, 2))
    assert state.mode == "adaptive" and commands == [p.SetLoop(0, 10_000, 18_000)]
    assert state.transition is not None and state.transition.wait_bar

    state, commands = run(state, p.Loaded(1, 100_000, RATE), p.Bar(0, 7))
    assert p.Play(1, 18_000, 3000) in commands and state.section == 2


def test_section_of_current_track_cancels_waiting_handover() -> None:
    state = playing(mode="adaptive", position=12_000)
    state, _ = run(state, PlayTrackSection(T3, 2), p.Loaded(1, 100_000, RATE))

    state, commands = run(state, PlayTrackSection(T1, 2))

    assert commands == [p.Stop(1, 0), p.JumpOnBar(0, 18_000, 1000, 20_000, 40_000)]
    assert state.transition is None and state.queue == (T1,)
    state, commands = run(state, p.Bar(0, 6))
    assert commands == [] and state.active == 0


def test_player_bar_section_click_also_cancels_waiting_handover() -> None:
    state = playing(mode="adaptive", position=12_000)
    state, _ = run(state, PlayTrackSection(T3, 2))

    state, commands = run(state, SelectSection(2))

    assert commands[0] == p.Stop(1, 0) and state.transition is None and state.queue == (T1,)


def test_handover_cancels_pending_jump_right_away_not_at_the_bar() -> None:
    state = playing(mode="adaptive", position=12_000)
    state, _ = run(state, SelectSection(2))

    state, commands = run(state, PlayTrackSection(T3, 1))

    assert commands[0] == p.CancelJump(0) and state.pending is None


def test_second_section_choice_while_loading_wins() -> None:
    state, _ = run(PlayerState(rate=RATE), PlayTrackSection(T3, 1))

    state, commands = run(state, PlayTrackSection(T3, 2))
    assert commands == []

    state, commands = run(state, p.Loaded(0, 100_000, RATE))
    assert commands[-1] == p.Play(0, 18_000, 20)


def test_late_jump_event_while_loading_keeps_section_entry() -> None:
    state, _ = run(playing(mode="adaptive", position=12_000), Pause(), PlayTrackSection(T3, 2))

    state, commands = run(state, p.Jumped(0, 12_000, 10_000), p.Loaded(0, 100_000, RATE))

    assert commands[-1] == p.Play(0, 18_000, 20)


@pytest.mark.parametrize("action", [Pause(), Stop()])
def test_pause_or_stop_drops_waiting_handover_from_queue(action: object) -> None:
    state = playing(mode="adaptive", position=12_000)
    state, _ = run(state, PlayTrackSection(T3, 2))

    state, _ = run(state, action)

    assert state.transition is None and state.queue == (T1,)


# --- clic del metronomo ------------------------------------------------------------------


def test_set_click_sends_all_click_settings_with_perceptual_volume() -> None:
    state, commands = run(PlayerState(rate=RATE), SetClick(Click(True, 0.5, "hihat")))

    assert state.click == Click(True, 0.5, "hihat")
    assert commands == [p.ClickOn(True), p.ClickVolume(0.25), p.ClickSound("hihat")]


def test_set_click_clamps_volume() -> None:
    state, commands = run(PlayerState(rate=RATE), SetClick(Click(True, 1.7, "bip")))

    assert state.click.volume == 1.0
    assert p.ClickVolume(1.0) in commands


def test_click_defaults_off_wood_half_volume() -> None:
    assert PlayerState().click == Click(False, 0.5, "legno")
    assert click_commands(Click()) == [p.ClickOn(False), p.ClickVolume(0.25), p.ClickSound("legno")]


# --- griglia della bozza (editor) --------------------------------------------------------


def draft_grid(bpm: float, first_s: float, beats: int) -> Grid:
    return Grid.model_validate(
        {"bpm": bpm, "prima_battuta_s": first_s, "battiti_per_battuta": beats}
    )


def test_preview_grid_sends_the_draft_grid_to_the_playing_deck() -> None:
    state = playing()

    new_state, commands = run(state, PreviewGrid("t1", draft_grid(100.0, 0.5, 3)))

    assert commands == [p.SetGrid(0, 500, 1800, 3)]
    # la bozza resta ricordata (la segue anche chi cambia posizione), il resto non cambia
    assert replace(new_state, grid_preview=None, grid_sent=state.grid_sent) == state


def test_preview_grid_without_grid_turns_the_click_grid_off() -> None:
    _, commands = run(playing(), PreviewGrid("t1", None))

    assert commands == [p.SetGrid(0, 0, 0)]


def test_preview_grid_for_a_track_not_playing_does_nothing() -> None:
    _, commands = run(playing(), PreviewGrid("t3", draft_grid(100.0, 0.5, 3)))

    assert commands == []
    _, commands = run(PlayerState(rate=RATE), PreviewGrid("t1", draft_grid(100.0, 0.5, 3)))
    assert commands == []


# --- netto o dissolvenza al volo (barra del lettore) ---------------------------------------


def test_fade_mode_netto_makes_section_jumps_sharp() -> None:
    state, _ = run(playing(mode="adaptive", position=12_000), SetFadeMode("netto"))

    _, commands = run(state, SelectSection(2))

    assert commands == [p.JumpOnBar(0, 18_000, 10, 20_000, 40_000)]


def test_fade_mode_dissolvenza_overrides_a_sharp_sheet() -> None:
    sharp = replace(T1, sheet=sheet(dissolvenze_ms={"salto": 10, "loop": 30}))
    state, _ = run(playing(sharp, mode="adaptive", position=12_000), SetFadeMode("dissolvenza"))

    _, commands = run(state, SelectSection(2))

    assert commands == [p.JumpOnBar(0, 18_000, 1000, 20_000, 40_000)]


def test_fade_mode_brano_follows_the_sheet() -> None:
    state, _ = run(playing(mode="adaptive", position=12_000), SetFadeMode("netto"))
    state, _ = run(state, SetFadeMode("brano"))

    _, commands = run(state, SelectSection(2))

    assert state.fade_mode == "brano"
    assert commands == [p.JumpOnBar(0, 18_000, 1000, 20_000, 40_000)]


def test_fade_mode_netto_makes_the_handover_to_another_track_sharp() -> None:
    state = playing(mode="adaptive", position=12_000)
    state, _ = run(state, SetFadeMode("netto"), PlayTrackSection(T3, 2), p.Loaded(1, 100_000, RATE))

    state, commands = run(state, p.Bar(0, 7))

    assert commands == [p.SetLoop(1, 20_000, 40_000), p.Stop(0, 10), p.Play(1, 18_000, 10)]


# --- griglia con ancore: il motore suona un tratto uniforme alla volta (m6.14) ---------------

# 120 BPM, battuta 2 s (2000 campioni a 1000 Hz); la battuta 10 spostata avanti di 0,5 s
ANCHORED_GRID = {
    "bpm": 120.0,
    "prima_battuta_s": 0.0,
    "battiti_per_battuta": 4,
    "ancore": [{"battuta": 9, "s": 18.0}, {"battuta": 10, "s": 20.5}],
}
T_ANCHORED = TrackRef("ta", Path("/c/ta.wav"), sheet(griglia=ANCHORED_GRID), 100.0)


def test_anchored_grid_starts_with_the_piece_of_the_start_position() -> None:
    _, commands = run(PlayerState(rate=RATE), PlayTrack(T_ANCHORED), p.Loaded(0, 100_000, RATE))
    assert [c for c in commands if isinstance(c, p.SetGrid)] == [p.SetGrid(0, 0, 2000, 4)]


def test_crossing_an_anchor_sends_the_next_piece_once() -> None:
    state = playing(T_ANCHORED, position=17_000)

    state, at_boundary = run(state, p.Position(0, 18_000))
    _, later = run(state, p.Position(0, 18_050), p.Position(0, 19_000))

    # dalla battuta 9 alla 10: 2,5 s; poi di nuovo battute di 2 s dalla 10
    assert at_boundary == [p.SetGrid(0, 18_000, 2500, 4)]
    assert later == []
    _, after = run(state, p.Position(0, 20_500))
    assert after == [p.SetGrid(0, 20_500, 2000, 4)]


def test_seek_and_jump_send_the_piece_of_the_new_position() -> None:
    state = playing(T_ANCHORED, position=1000)
    _, commands = run(state, Seek(30.0))
    assert p.SetGrid(0, 20_500, 2000, 4) in commands

    state = playing(T_ANCHORED, position=30_000)
    _, commands = run(state, p.Jumped(0, 30_000, 1000))
    assert commands == [p.SetGrid(0, 0, 2000, 4)]


def test_grid_without_anchors_is_sent_once_as_before() -> None:
    state = playing(T1, position=1000)
    _, commands = run(state, p.Position(0, 30_000), p.Position(0, 90_000))
    assert commands == []


def test_preview_grid_with_anchors_is_followed_while_playing() -> None:
    state = playing(T1, position=1000)
    draft = Grid.model_validate(ANCHORED_GRID)

    state, commands = run(state, PreviewGrid("t1", draft))
    assert commands == [p.SetGrid(0, 0, 2000, 4)]
    _, commands = run(state, p.Position(0, 18_100))
    assert commands == [p.SetGrid(0, 18_000, 2500, 4)]


# --- ripresa dopo un riavvio del motore (cambio dell'uscita audio) --------------------------


def test_resume_reloads_the_track_and_plays_from_where_it_was() -> None:
    state, commands = run(PlayerState(rate=RATE), ResumeAt(T1, 0, 30_000))
    assert commands[0] == p.Load(0, Path("/c/t1.wav"))
    assert state.transport is Transport.LOADING

    state, commands = run(state, p.Loaded(0, 100_000, RATE))
    assert commands[-1] == p.Play(0, 30_000, 20)
    assert state.transport is Transport.PLAYING and state.position == 30_000


def test_resume_in_adaptive_takes_the_loop_of_its_section() -> None:
    state, commands = run(PlayerState(rate=RATE, mode="adaptive"), ResumeAt(T1, 0, 12_000))
    _, commands = run(state, p.Loaded(0, 100_000, RATE))
    assert commands[-2:] == [p.SetLoop(0, 10_000, 18_000), p.Play(0, 12_000, 20)]


# --- giro e transizione per sezione (m8.4) -----------------------------------------------
# griglia di sheet(): 120 BPM in 4/4, battuta di 2000 campioni; A va da 10_000 (battuta 5)
# a 18_000 (P di B), con loop.


def with_sections(**overrides: dict[str, Any]) -> list[dict[str, Any]]:
    sections = [
        {"nome": "INTRO", "inizio_s": 0.0, "a_fine": "prosegui"},
        {"nome": "A", "inizio_s": 10.0, "a_fine": "loop"},
        {"nome": "B", "inizio_s": 20.0, "pre_s": 18.0, "a_fine": "loop"},
        {"nome": "C", "inizio_s": 40.0, "a_fine": "prosegui"},
    ]
    return [s | overrides.get(s["nome"], {}) for s in sections]


def track(**changes: Any) -> TrackRef:
    return TrackRef("t1", Path("/c/t1.wav"), sheet(**changes), 100.0)


def test_track_turn_waits_for_the_next_turn_counted_from_the_section_start() -> None:
    state = playing(track(giro_battute=2), mode="adaptive", position=12_500)

    _, commands = run(state, SelectSection(2))

    # A comincia alla battuta 5: giri alle battute 5, 7, 9… → la 7, a 14_000
    assert commands == [p.JumpOnBar(0, 18_000, 1000, 20_000, 40_000, 14_000)]


def test_track_turn_counts_from_the_nearest_bar_when_the_section_starts_just_before_it() -> None:
    # A 30 ms prima della battuta 5, come dopo una griglia corretta che sposta le battute
    sections = with_sections(A={"inizio_s": 9.97})
    state = playing(track(giro_battute=2, sezioni=sections), mode="adaptive", position=12_500)

    _, commands = run(state, SelectSection(2))

    # i giri contano ancora dalla battuta 5 (5, 7, 9…), non dalla 4 → la 7, a 14_000
    assert commands == [p.JumpOnBar(0, 18_000, 1000, 20_000, 40_000, 14_000)]


def test_turn_of_one_bar_leaves_the_engine_on_its_next_bar() -> None:
    state = playing(track(giro_battute=1), mode="adaptive", position=12_500)

    _, commands = run(state, SelectSection(2))

    assert commands == [p.JumpOnBar(0, 18_000, 1000, 20_000, 40_000, 0)]


def test_turn_longer_than_the_section_stops_at_the_section_end() -> None:
    state = playing(track(giro_battute=8), mode="adaptive", position=12_500)

    _, commands = run(state, SelectSection(2))

    assert commands == [p.JumpOnBar(0, 18_000, 1000, 20_000, 40_000, 18_000)]


def test_turn_of_the_section_left_wins_over_track_and_target() -> None:
    sections = with_sections(A={"giro_battute": 2}, B={"giro_battute": 4})
    state = playing(track(giro_battute=1, sezioni=sections), mode="adaptive", position=12_500)

    _, commands = run(state, SelectSection(2))

    assert commands == [p.JumpOnBar(0, 18_000, 1000, 20_000, 40_000, 14_000)]


def test_turn_counts_bars_across_a_tempo_change_inside_the_section() -> None:
    # dalla battuta 6 (12 s) il tempo scende a 60 BPM: battute da 4 s, la 7 comincia a 16 s
    grid = {
        "prima_battuta_s": 0.0,
        "marcatori": [
            {"battuta": 0, "bpm": 120.0, "battiti": 4},
            {"battuta": 6, "bpm": 60.0, "battiti": 4},
        ],
    }
    state = playing(track(griglia=grid, giro_battute=2), mode="adaptive", position=12_500)

    _, commands = run(state, SelectSection(2))

    assert commands == [p.JumpOnBar(0, 18_000, 1000, 20_000, 40_000, 16_000)]


def test_next_section_at_end_waits_for_the_end_of_the_loop() -> None:
    state = playing(track(giro_battute=2), mode="adaptive", position=12_500)

    _, commands = run(state, NextSection(at_end=True))

    assert commands == [p.JumpOnBar(0, 18_000, 1000, 20_000, 40_000, 18_000)]


def test_next_section_at_end_of_a_prosegui_section_waits_for_its_end() -> None:
    state = playing(T1, mode="adaptive", position=3_000)

    _, commands = run(state, NextSection(at_end=True))

    assert commands == [p.JumpOnBar(0, 10_000, 1000, 10_000, 18_000, 10_000)]


def test_previous_section_goes_back_one_and_not_before_the_first() -> None:
    state = playing(T1, mode="adaptive", position=21_000)

    _, commands = run(state, PreviousSection())
    assert commands == [p.JumpOnBar(0, 10_000, 1000, 10_000, 18_000, 0)]

    first = playing(T1, mode="adaptive", position=3_000)
    assert run(first, PreviousSection())[1] == []


def test_without_grid_a_turn_jumps_now_and_at_end_waits_for_the_loop() -> None:
    state = playing(track(griglia=None, giro_battute=4), mode="adaptive", position=12_500)

    assert run(state, SelectSection(2))[1] == [p.JumpOnBar(0, 18_000, 1000, 20_000, 40_000, 0)]
    assert run(state, NextSection(at_end=True))[1] == [
        p.JumpOnBar(0, 18_000, 1000, 20_000, 40_000, 18_000)
    ]


def test_arrows_while_paused_start_from_the_entry_like_a_click() -> None:
    state, _ = run(playing(T1, mode="adaptive", position=12_500), Pause())

    _, commands = run(state, NextSection(at_end=True))

    assert commands[-1] == p.Play(0, 18_000, 20)


@pytest.mark.parametrize(
    ("fade_mode", "fade_ms", "expected"),
    [
        ("brano", 250, 250),
        ("brano", 0, 10),  # netta: la dissolvenza più corta senza click
        ("netto", 250, 10),
        ("dissolvenza", 0, 1000),
        ("dissolvenza", 250, 250),
    ],
)
def test_entry_fade_comes_from_the_section_entered(
    fade_mode: str, fade_ms: int, expected: int
) -> None:
    sections = with_sections(A={"dissolvenza_ms": 5000}, B={"dissolvenza_ms": fade_ms})
    state = playing(track(sezioni=sections), mode="adaptive", position=12_500)
    state, _ = run(state, SetFadeMode(fade_mode))  # type: ignore[arg-type]

    _, commands = run(state, SelectSection(2))

    assert commands == [p.JumpOnBar(0, 18_000, expected, 20_000, 40_000, 0)]


def test_section_loop_fade_is_sent_when_entering_and_restored_when_leaving() -> None:
    sections = with_sections(B={"dissolvenza_ms": 250})
    state = playing(track(sezioni=sections), mode="adaptive", position=12_500)

    state, commands = run(state, SelectSection(2), p.Jumped(0, 14_000, 18_000))
    assert p.LoopFade(0, 250) in commands and state.section == 2

    state, commands = run(state, SelectSection(1), p.Jumped(0, 22_000, 10_000))
    assert p.LoopFade(0, 30) in commands and state.section == 1


def test_sharp_section_loop_fade_is_the_shortest_without_click() -> None:
    sections = with_sections(B={"dissolvenza_ms": 0})
    state = playing(track(sezioni=sections), mode="adaptive", position=12_500)

    _, commands = run(state, SelectSection(2), p.Jumped(0, 14_000, 18_000))

    assert p.LoopFade(0, 10) in commands


def test_flowing_into_a_section_with_its_own_fade_sends_its_loop_fade() -> None:
    sections = with_sections(A={"dissolvenza_ms": 400})
    state = playing(track(sezioni=sections), mode="adaptive", position=9_000)

    state, commands = run(state, p.Position(0, 10_050))

    assert state.section == 1 and p.LoopFade(0, 400) in commands


def test_turn_at_48k_with_real_grid_and_section_beyond_2_pow_23() -> None:
    rate = 48_000
    real = sheet(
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
    late = TrackRef("t4", Path("/c/t4.wav"), real, 300.0)
    state, _ = run(
        PlayerState(rate=rate, mode="adaptive"), PlayTrack(late), p.Loaded(0, 14_400_000, rate)
    )
    bar = 240 / 108
    # TARDA comincia nella battuta 84 (2.095 + 84·2.2222 = 188.76 s ≤ 190.55 < 190.98)
    position = round(200.0 * rate)  # battuta 89: il prossimo giro da 84 è la 92
    state, _ = run(state, Seek(200.0), p.Position(0, position))
    assert state.section == 1

    _, commands = run(state, SelectSection(2))

    boundary = round((2.095 + 92 * bar) * rate)
    assert position > 2**23 and boundary % 2 == 1
    assert commands == [
        p.JumpOnBar(
            0, round(260.0 * rate), 1000, round(260.0 * rate), round(300.0 * rate), boundary
        )
    ]


# --- suona da un punto in adaptive: il doppio clic sull'onda dell'editor ----------------

AT_S = 25.5  # nella sezione B (entra da 18 s, loop 20-40 s)
B_LOOP = (20_000, 40_000)


def test_play_track_at_from_stopped_loads_then_starts_at_the_point_in_adaptive() -> None:
    state, commands = run(PlayerState(rate=RATE), PlayTrackAt(T3, AT_S))

    assert commands[0] == p.Load(0, Path("/c/t3.wav")) and state.mode == "adaptive"

    state, commands = run(state, p.Loaded(0, 100_000, RATE))
    assert commands == [p.SetLoop(0, *B_LOOP), p.Play(0, 25_500, 20)]
    assert state.transport is Transport.PLAYING and state.section == 2


def test_play_track_at_with_another_track_paused_stops_it_and_starts_at_the_point() -> None:
    state, _ = run(playing(mode="adaptive", position=12_000), Pause())

    state, commands = run(state, PlayTrackAt(T3, AT_S))
    assert commands[0] == p.Stop(0, 0)

    state, commands = run(state, p.Loaded(0, 100_000, RATE))
    assert commands == [p.SetLoop(0, *B_LOOP), p.Play(0, 25_500, 20)]


def test_play_track_at_with_another_track_playing_crossfades_at_once_at_the_point() -> None:
    state = playing(T2, position=5_000)

    state, commands = run(state, PlayTrackAt(T3, AT_S))
    assert commands[0] == p.Load(1, Path("/c/t3.wav"))
    assert state.transition is not None and not state.transition.wait_bar

    state, commands = run(state, p.Loaded(1, 100_000, RATE))
    assert commands == [p.SetLoop(1, *B_LOOP), p.Stop(0, 3000), p.Play(1, 25_500, 3000)]
    assert state.active == 1 and state.mode == "adaptive" and state.section == 2


def test_play_track_at_does_not_leave_the_old_track_in_adaptive_while_loading() -> None:
    state = playing(T1, position=5_000)

    state, _ = run(state, PlayTrackAt(T3, AT_S))

    assert state.mode == "plain" and state.section is None


def test_play_track_at_cancels_pending_jump_on_the_old_deck() -> None:
    state = playing(mode="adaptive", position=12_000)
    state, _ = run(state, SelectSection(2))

    state, commands = run(state, PlayTrackAt(T3, AT_S))

    assert commands[0] == p.CancelJump(0) and state.pending is None


def test_play_track_at_second_click_while_the_track_is_loading_wins() -> None:
    state, _ = run(playing(position=12_000), PlayTrackAt(T3, AT_S))

    state, commands = run(state, PlayTrackAt(T3, 45.0))
    assert commands == []

    state, commands = run(state, p.Loaded(1, 100_000, RATE))
    assert commands[-1] == p.Play(1, 45_000, 3000) and state.section == 3


def test_play_track_at_on_the_playing_track_switches_to_adaptive_and_seeks_there() -> None:
    state = playing(position=12_000)

    state, commands = run(state, PlayTrackAt(T1, AT_S))

    assert state.mode == "adaptive" and state.section == 2 and state.loop == B_LOOP
    assert commands == [p.SetLoop(0, *B_LOOP), p.Play(0, 25_500, 30)]
    assert state.transport is Transport.PLAYING


def test_play_track_at_on_the_playing_adaptive_track_just_moves_there() -> None:
    state = playing(mode="adaptive", position=12_000)

    state, commands = run(state, PlayTrackAt(T1, AT_S))

    assert commands == [p.SetLoop(0, *B_LOOP), p.Play(0, 25_500, 30)]


def test_play_track_at_on_the_paused_track_starts_playing_from_the_point() -> None:
    state, _ = run(playing(position=12_000), Pause())

    state, commands = run(state, PlayTrackAt(T1, AT_S))

    assert commands == [p.SetLoop(0, *B_LOOP), p.Play(0, 25_500, 20)]
    assert state.transport is Transport.PLAYING and state.mode == "adaptive"


def test_play_track_at_on_the_stopped_track_starts_playing_from_the_point() -> None:
    state, _ = run(playing(position=12_000), Stop())
    assert state.transport is Transport.STOPPED

    state, commands = run(state, PlayTrackAt(T1, AT_S))

    assert commands == [p.SetLoop(0, *B_LOOP), p.Play(0, 25_500, 20)]
    assert state.transport is Transport.PLAYING and state.mode == "adaptive"


def test_play_track_at_on_the_track_still_loading_starts_there_when_loaded() -> None:
    state, _ = run(PlayerState(rate=RATE), PlayTrack(T1))

    state, commands = run(state, PlayTrackAt(T1, AT_S))
    assert commands == [] and state.mode == "adaptive" and state.transport is Transport.LOADING

    state, commands = run(state, p.Loaded(0, 100_000, RATE))
    assert commands == [p.SetLoop(0, *B_LOOP), p.Play(0, 25_500, 20)]


def test_play_track_at_on_the_current_track_drops_a_waiting_handover() -> None:
    state = playing(mode="adaptive", position=12_000)
    state, _ = run(state, PlayTrackSection(T3, 2), p.Loaded(1, 100_000, RATE))

    state, commands = run(state, PlayTrackAt(T1, AT_S))

    assert commands[0] == p.Stop(1, 0) and state.transition is None and state.queue == (T1,)


def test_play_track_at_goes_into_the_queue_after_the_current_track() -> None:
    state = playing(position=12_000)

    state, _ = run(state, PlayTrackAt(T3, AT_S), p.Loaded(1, 100_000, RATE))

    assert state.queue == (T1, T3) and state.queue_index == 1


def test_play_track_at_without_sheet_starts_at_the_point_in_plain() -> None:
    state, _ = run(PlayerState(rate=RATE), PlayTrackAt(T2, 30.0))

    state, commands = run(state, p.Loaded(0, 80_000, RATE))

    assert commands == [p.Play(0, 30_000, 20)] and state.section is None


@pytest.mark.parametrize(("seconds", "sample"), [(-3.0, 0), (250.0, 100_000)])
def test_play_track_at_clamps_the_point_to_the_track(seconds: float, sample: int) -> None:
    state, _ = run(PlayerState(rate=RATE), PlayTrackAt(T1, seconds), p.Loaded(0, 100_000, RATE))

    assert state.position == sample


LATE_AT_48K = sheet(
    durata_s=300.0,
    fine_s=300.0,
    sezioni=[
        {"nome": "INTRO", "inizio_s": 0.0, "a_fine": "loop"},
        {"nome": "TARDA", "inizio_s": 190.5504166, "pre_s": 180.1234567, "a_fine": "loop"},
    ],
)


@pytest.mark.parametrize("seconds", [185.2500123, 190.5504166])
def test_play_track_at_48k_beyond_2_pow_23_uses_the_rounded_sample_and_section(
    seconds: float,
) -> None:
    rate = 48_000
    target = TrackRef("t4", Path("/c/t4.wav"), LATE_AT_48K, 300.0)
    state, _ = run(PlayerState(rate=rate), PlayTrackAt(target, seconds))

    state, commands = run(state, p.Loaded(0, 14_400_000, rate))

    sample = round(seconds * rate)
    assert sample > 2**23
    assert commands == [
        p.SetLoop(0, round(190.5504166 * rate), round(300.0 * rate)),
        p.Play(0, sample, 20),
    ]
    assert state.section == 1


def test_play_track_at_48k_on_the_playing_track_seeks_to_the_rounded_sample() -> None:
    rate = 48_000
    target = TrackRef("t4", Path("/c/t4.wav"), LATE_AT_48K, 300.0)
    state, _ = run(
        PlayerState(rate=rate, mode="adaptive"), PlayTrack(target), p.Loaded(0, 14_400_000, rate)
    )

    state, commands = run(state, PlayTrackAt(target, 190.5504166))

    assert commands[-1] == p.Play(0, round(190.5504166 * rate), 30) and state.section == 1


def _adaptive_on_t1_with_t3_waiting(rate: int, loaded: bool) -> PlayerState:
    """T1 suona in adaptive con griglia; PlayTrack(T3) ha armato un passaggio alla battuta."""
    state, _ = run(
        PlayerState(rate=rate, mode="adaptive"),
        PlayTrack(T1),
        p.Loaded(0, 100 * rate, rate),
        p.Position(0, 12 * rate),
        PlayTrack(T3),
    )
    assert state.transition is not None and state.transition.wait_bar
    if loaded:
        state, commands = run(state, p.Loaded(1, 100 * rate, rate))
        assert commands == [] and state.transition is not None and state.transition.loaded
    return state


@pytest.mark.parametrize("rate", [RATE, 48_000])
def test_play_track_at_on_the_track_loading_for_a_bar_handover_enters_at_once(rate: int) -> None:
    state = _adaptive_on_t1_with_t3_waiting(rate, loaded=False)

    state, commands = run(state, PlayTrackAt(T3, 25.5000123))
    assert commands == [] and state.transition is not None and not state.transition.wait_bar

    state, commands = run(state, p.Loaded(1, 100 * rate, rate))
    assert state.active == 1 and state.transition is None
    assert commands[-1] == p.Play(1, round(25.5000123 * rate), 3000)


@pytest.mark.parametrize("rate", [RATE, 48_000])
def test_play_track_at_on_the_track_already_loaded_for_a_bar_handover_crossfades_now(
    rate: int,
) -> None:
    state = _adaptive_on_t1_with_t3_waiting(rate, loaded=True)

    state, commands = run(state, PlayTrackAt(T3, 25.5000123))

    assert state.active == 1 and state.transition is None
    assert commands[-2:] == [p.Stop(0, 3000), p.Play(1, round(25.5000123 * rate), 3000)]


# --- prepara: il punto d'ingresso arriva a Pd subito dopo il caricamento ----------------


def test_a_track_that_starts_from_zero_is_not_prepared() -> None:
    _, commands = run(PlayerState(rate=RATE), PlayTrack(T1))

    assert not [c for c in commands if isinstance(c, p.Prepare)]


def test_a_section_entered_from_stopped_is_prepared_right_after_the_load() -> None:
    # la sezione B entra dalla sua pre-sezione, a 18 s
    state, commands = run(PlayerState(rate=RATE, mode="adaptive"), PlayTrackSection(T1, 2))

    assert commands[:2] == [p.Load(0, Path("/c/t1.wav")), p.Prepare(0, 18_000)]
    assert state.position == 18_000


@pytest.mark.parametrize(
    "choose",
    [
        lambda: PlayTrack(T3),
        lambda: PlayQueue((T1, T3), 1),
        lambda: PlayFromQueue(1),
        lambda: NextTrack(),
    ],
    ids=["libreria", "elenco", "coda", "avanti"],
)
def test_the_next_track_while_another_plays_in_adaptive_starts_from_the_beginning(
    choose: Callable[[], object],
) -> None:
    # T3 apre con un INTRO che prosegue: il brano dopo non lo salta (m19.24)
    state, _ = run(
        PlayerState(rate=RATE, mode="adaptive"),
        PlayQueue((T1, T3), 0),
        p.Loaded(0, 100_000, RATE),
        p.Position(0, 12_000),
    )

    state, commands = run(state, choose(), p.Loaded(1, 100_000, RATE), p.Bar(0, 6))

    assert p.Play(1, 0, 3000) in commands
    assert not [c for c in commands if isinstance(c, p.Prepare) and c.deck == 1]
    assert state.active == 1 and state.current_track == T3 and state.section == 0


def test_a_crossfade_in_plain_mode_starts_from_zero_and_prepares_nothing() -> None:
    _, commands = run(playing(T1, "plain"), PlayTrack(T3))

    assert p.Load(1, Path("/c/t3.wav")) in commands
    assert not [c for c in commands if isinstance(c, p.Prepare)]


def test_a_crossfade_into_a_section_prepares_its_entry_on_the_free_deck() -> None:
    _, commands = run(playing(T1, "adaptive"), PlayTrackSection(T3, 2))

    assert commands[:2] == [p.Load(1, Path("/c/t3.wav")), p.Prepare(1, 18_000)]


def test_a_track_without_sheet_in_adaptive_mode_is_not_prepared() -> None:
    _, commands = run(playing(T1, "adaptive"), PlayTrack(T2))

    assert not [c for c in commands if isinstance(c, p.Prepare)]


def test_play_track_at_prepares_the_chosen_second_not_the_default_entry() -> None:
    _, commands = run(playing(T1, "adaptive"), PlayTrackAt(T3, 30.0))

    assert [c for c in commands if isinstance(c, p.Prepare)] == [p.Prepare(1, 30_000)]
    assert commands[:2] == [p.Load(1, Path("/c/t3.wav")), p.Prepare(1, 30_000)]


def test_play_track_at_from_stopped_prepares_the_chosen_second() -> None:
    _, commands = run(PlayerState(rate=RATE), PlayTrackAt(T3, 30.0))

    assert commands[:2] == [p.Load(0, Path("/c/t3.wav")), p.Prepare(0, 30_000)]


def test_play_track_at_zero_prepares_nothing() -> None:
    _, commands = run(playing(T1, "adaptive"), PlayTrackAt(T3, 0.0))

    assert not [c for c in commands if isinstance(c, p.Prepare)]

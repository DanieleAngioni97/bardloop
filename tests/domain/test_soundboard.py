"""Il regista della soundboard: una regola per test. Tempo in ms, caso iniettato."""

from __future__ import annotations

from collections.abc import Callable, Iterable
from pathlib import PurePath

import pytest

from lettore.domain.soundboard import (
    DUCK_DOWN,
    DUCK_UP,
    FADE_ALL_MS,
    STOP_NOW_MS,
    ApplyScene,
    Board,
    BoardDeleted,
    BoardSaved,
    Close,
    Preload,
    Press,
    Scene,
    SetBusVolume,
    SetSoundVolume,
    Sound,
    SoundboardState,
    StopAll,
    Tick,
    Variant,
    decide,
    next_variant,
    next_wakeup,
    view,
)
from lettore.engine import protocol as p


def rand_seq(*values: float) -> Callable[[], float]:
    it = iter(values)
    return lambda: next(it, 0.0)


def sound(
    sid: str,
    kind: str = "colpo",
    files: Iterable[str] = (),
    volume: float = 1.0,
    fade_ms: float = 0,
    interval: tuple[float, float] | None = None,
) -> Sound:
    names = list(files) or [f"{sid}.wav"]
    return Sound(
        id=sid,
        nome=sid,
        tipo=kind,
        gruppo="Suoni",
        varianti=[Variant(file=f, durata_s=1.0) for f in names],
        volume=volume,
        dissolvenza_ms=fade_ms,
        intervallo_s=interval,
    )


def board(bid: str = "taverna", sounds: Iterable[Sound] = (), ducking: bool = True) -> Board:
    items = list(sounds)
    return Board(
        id=bid,
        nome=bid,
        gruppi=["Suoni"],
        suoni=items,
        scene=[],
        ducking=ducking,
    )


def run(
    state: SoundboardState, *actions: object, rand: Callable[[], float] = lambda: 0.0
) -> tuple[SoundboardState, list[p.Command]]:
    commands: list[p.Command] = []
    for action in actions:
        state, out = decide(state, action, rand)  # type: ignore[arg-type]
        commands += out
    return state, commands


def loaded(state: SoundboardState, b: Board) -> tuple[SoundboardState, list[p.Command]]:
    """Precarica la soundboard e risponde a ogni `sb carica` come farebbe il motore."""
    state, commands = run(state, Preload(b, 0))
    all_commands = list(commands)
    while loads := [c for c in commands if isinstance(c, p.SbLoad)]:
        state, commands = run(state, p.SbLoaded(loads[0].slot, 48000))
        all_commands += commands
    return state, all_commands


def plays(commands: list[p.Command]) -> list[p.SbPlay]:
    return [c for c in commands if isinstance(c, p.SbPlay)]


def slot_of(state: SoundboardState, file: str) -> int:
    return next(i for i, s in enumerate(state.slots) if s is not None and s.file == file)


# --- varianti ----------------------------------------------------------------------------


def test_next_variant_single_is_always_zero() -> None:
    assert next_variant(1, 0, lambda: 0.99) == 0


def test_next_variant_without_history_is_uniform() -> None:
    assert next_variant(3, None, lambda: 0.0) == 0
    assert next_variant(3, None, lambda: 0.99) == 2


@pytest.mark.parametrize("last", [0, 1, 2])
def test_next_variant_never_repeats_the_last(last: int) -> None:
    picks = {next_variant(3, last, lambda v=v: v) for v in (0.0, 0.3, 0.6, 0.99)}
    assert last not in picks
    assert picks == {0, 1, 2} - {last}


# --- caricamento -------------------------------------------------------------------------


def test_preload_sends_one_load_at_a_time_in_grid_order() -> None:
    b = board(sounds=[sound("a"), sound("b"), sound("c", files=["c1.wav", "c2.wav"])])
    state, commands = run(SoundboardState(), Preload(b, 0))

    assert commands == [p.SbLoad(0, PurePath("a.wav"))]
    state, commands = run(state, p.SbLoaded(0, 48000))
    assert commands == [p.SbLoad(1, PurePath("b.wav"))]
    state, commands = run(state, p.SbLoadFailed(1))
    assert commands == [p.SbLoad(2, PurePath("c1.wav"))]
    assert view(state, 0).file["b.wav"] == "errore"
    assert view(state, 0).file["c1.wav"] == "caricamento"


def test_preload_of_a_loaded_board_sends_nothing() -> None:
    b = board(sounds=[sound("a")])
    state, _ = loaded(SoundboardState(), b)

    _, commands = run(state, Preload(b, 10))
    assert commands == []
    assert set(view(state, 0).file.values()) == {"pronto"}


def test_a_file_shared_by_two_sounds_uses_one_slot() -> None:
    b = board(sounds=[sound("a", files=["x.wav"]), sound("b", files=["x.wav"])])
    _, commands = loaded(SoundboardState(), b)

    assert [c for c in commands if isinstance(c, p.SbLoad)] == [p.SbLoad(0, PurePath("x.wav"))]


def test_slots_are_reused_least_recently_used_first_outside_the_active_board() -> None:
    first = board("prima", [sound(f"p{i}") for i in range(40)])
    second = board("seconda", [sound(f"s{i}") for i in range(40)])
    state, _ = loaded(SoundboardState(), first)
    state, _ = run(state, Preload(board("solo-p0", [sound("p0")]), 1))  # p0 usato più tardi
    state, _ = loaded(state, second)

    files = {s.file for s in state.slots if s is not None}
    assert {f"s{i}.wav" for i in range(40)} <= files
    assert "p0.wav" in files  # usato più di recente: resta
    assert len(files) == 64


# --- colpi -------------------------------------------------------------------------------


def test_colpo_plays_once_on_a_free_voice_and_ducks_the_music() -> None:
    b = board(sounds=[sound("sparo", volume=0.5)])
    state, _ = loaded(SoundboardState(), b)

    state, commands = run(state, Press(b, "sparo", 100))
    assert commands == [
        p.SbPlay(0, slot_of(state, "sparo.wav"), 0.25, 0, loop=False),
        p.SbDucking(*DUCK_DOWN),
    ]
    assert [c.suono for c in view(state, 100).colpi] == ["sparo"]


def test_colpo_ducks_the_music_to_the_level_chosen_in_the_settings() -> None:
    b = board(sounds=[sound("sparo")])
    state, _ = loaded(SoundboardState(duck_gain=0.2), b)

    _, commands = run(state, Press(b, "sparo", 100))

    assert p.SbDucking(0.2, DUCK_DOWN[1]) in commands


def test_colpo_not_loaded_yet_is_dropped() -> None:
    b = board(sounds=[sound("sparo")])
    state, _ = run(SoundboardState(), Preload(b, 0))

    _, commands = run(state, Press(b, "sparo", 10))
    assert plays(commands) == []


def test_colpi_overlap_and_the_music_rises_after_the_last() -> None:
    b = board(sounds=[sound("sparo")])
    state, _ = loaded(SoundboardState(), b)

    state, first = run(state, Press(b, "sparo", 100))
    state, second = run(state, Press(b, "sparo", 200))
    assert [c.voice for c in plays(first + second)] == [0, 1]
    assert second.count(p.SbDucking(*DUCK_DOWN)) == 0

    state, commands = run(state, p.SbVoiceEnded(0, plays(first)[0].gen))
    assert commands == []
    state, commands = run(state, p.SbVoiceEnded(1, plays(second)[0].gen))
    assert commands == [p.SbDucking(*DUCK_UP)]
    assert view(state, 300).musica_abbassata is False


def test_colpo_without_ducking_leaves_the_music_alone() -> None:
    b = board(sounds=[sound("sparo")], ducking=False)
    state, _ = loaded(SoundboardState(), b)

    _, commands = run(state, Press(b, "sparo", 100))
    assert not [c for c in commands if isinstance(c, p.SbDucking)]


def test_variants_alternate_between_presses() -> None:
    b = board(sounds=[sound("sparo", files=["s1.wav", "s2.wav"])])
    state, _ = loaded(SoundboardState(), b)

    state, commands = run(state, Press(b, "sparo", 1), Press(b, "sparo", 2), rand=lambda: 0.0)
    slots = [c.slot for c in plays(commands)]
    assert slots == [slot_of(state, "s1.wav"), slot_of(state, "s2.wav")]


def test_all_voices_busy_steals_the_oldest_colpo() -> None:
    b = board(sounds=[sound("loop", "loop"), sound("sparo")])
    state, _ = loaded(SoundboardState(), b)
    state, _ = run(state, Press(b, "loop", 0))
    state, _ = run(state, *(Press(b, "sparo", t) for t in range(1, 16)))

    state, commands = run(state, Press(b, "sparo", 100))
    assert [c.voice for c in plays(commands)] == [1]  # la voce 0 è il loop


# --- loop --------------------------------------------------------------------------------


def test_loop_toggles_with_its_fade() -> None:
    b = board(sounds=[sound("pioggia", "loop", volume=0.8, fade_ms=1500)])
    state, _ = loaded(SoundboardState(), b)

    state, commands = run(state, Press(b, "pioggia", 100))
    assert commands == [
        p.SbPlay(0, slot_of(state, "pioggia.wav"), pytest.approx(0.64), 1500, loop=True)
    ]
    assert view(state, 100).accesi == ["pioggia"]

    state, commands = run(state, Press(b, "pioggia", 200))
    assert commands == [p.SbFade(0, 1500)]
    assert view(state, 200).accesi == []


def test_loop_pressed_while_loading_starts_when_loaded() -> None:
    b = board(sounds=[sound("pioggia", "loop")])
    state, _ = run(SoundboardState(), Preload(b, 0))
    state, commands = run(state, Press(b, "pioggia", 10))
    assert plays(commands) == []

    state, commands = run(state, p.SbLoaded(0, 48000))
    assert plays(commands) == [p.SbPlay(0, 0, 1, 0, loop=True)]


def test_loops_do_not_duck_the_music() -> None:
    b = board(sounds=[sound("pioggia", "loop")])
    state, _ = loaded(SoundboardState(), b)

    _, commands = run(state, Press(b, "pioggia", 10))
    assert not [c for c in commands if isinstance(c, p.SbDucking)]


def test_a_fading_voice_is_freed_by_the_engine_event() -> None:
    b = board(sounds=[sound("pioggia", "loop")])
    state, _ = loaded(SoundboardState(), b)
    state, _ = run(state, Press(b, "pioggia", 0), Press(b, "pioggia", 10))
    assert state.voices[0] is not None

    voice = state.voices[0]
    assert voice is not None
    state, _ = run(state, p.SbVoiceEnded(0, voice.gen))
    assert state.voices[0] is None


# --- scene e cambio di soundboard ---------------------------------------------------------


def test_scene_lights_its_sounds_fades_the_others_and_sets_volumes() -> None:
    sounds = [sound("pioggia", "loop"), sound("brusio", "loop"), sound("vento", "loop")]
    b = board(sounds=sounds)
    b = b.model_copy(
        update={"scenes": [Scene(id="rissa", nome="Rissa", suoni={"brusio": 0.5, "vento": 1})]}
    )
    state, _ = loaded(SoundboardState(), b)
    state, _ = run(state, Press(b, "pioggia", 0), Press(b, "vento", 1))

    state, commands = run(state, ApplyScene(b, "rissa", 10))
    assert p.SbFade(0, 0) in commands
    assert p.SbPlay(2, slot_of(state, "brusio.wav"), 0.25, 0, loop=True) in commands
    assert not [
        c for c in commands if isinstance(c, p.SbPlay) and c.slot == slot_of(state, "vento.wav")
    ]
    v = view(state, 10)
    assert sorted(v.accesi) == ["brusio", "vento"]
    assert v.scena == "rissa"


def test_scene_changes_the_volume_of_a_loop_already_playing() -> None:
    b = board(sounds=[sound("vento", "loop")])
    b = b.model_copy(update={"scenes": [Scene(id="calma", nome="Calma", suoni={"vento": 0.5})]})
    state, _ = loaded(SoundboardState(), b)
    state, _ = run(state, Press(b, "vento", 0))

    _, commands = run(state, ApplyScene(b, "calma", 10))
    assert commands == [p.SbVoiceVolume(0, 0.25, 1000)]


def test_pressing_after_a_scene_clears_the_scene() -> None:
    b = board(sounds=[sound("vento", "loop"), sound("pioggia", "loop")])
    b = b.model_copy(update={"scenes": [Scene(id="calma", nome="Calma", suoni={"vento": 1})]})
    state, _ = loaded(SoundboardState(), b)
    state, _ = run(state, ApplyScene(b, "calma", 0), Press(b, "pioggia", 1))

    assert view(state, 1).scena is None


def test_pressing_a_sound_of_another_board_fades_the_first_board() -> None:
    first = board("prima", [sound("pioggia", "loop", fade_ms=800)])
    second = board("seconda", [sound("sparo")])
    state, _ = loaded(SoundboardState(), first)
    state, _ = loaded(state, second)
    state, _ = run(state, Press(first, "pioggia", 0))

    state, commands = run(state, Press(second, "sparo", 10))
    assert p.SbFade(0, 800) in commands
    assert [c.voice for c in plays(commands)] == [1]
    assert state.board is not None and state.board.id == "seconda"
    assert view(state, 10).accesi == []


# --- fermare -----------------------------------------------------------------------------


@pytest.mark.parametrize(("immediate", "ms"), [(False, FADE_ALL_MS), (True, STOP_NOW_MS)])
def test_stop_all_fades_every_voice_and_switches_everything_off(immediate: bool, ms: float) -> None:
    b = board(sounds=[sound("pioggia", "loop"), sound("lupo", "sparso", interval=(5, 10))])
    state, _ = loaded(SoundboardState(), b)
    state, _ = run(state, Press(b, "pioggia", 0), Press(b, "lupo", 0))

    state, commands = run(state, StopAll(10, immediate))
    assert commands == [p.SbFadeAll(ms)]
    v = view(state, 10)
    assert v.accesi == []
    assert v.sfuma_fino_ms == 10 + ms
    assert next_wakeup(state) is None


def test_close_stops_and_deactivates() -> None:
    b = board(sounds=[sound("pioggia", "loop")])
    state, _ = loaded(SoundboardState(), b)
    state, _ = run(state, Press(b, "pioggia", 0))

    state, commands = run(state, Close(10))
    assert commands == [p.SbFadeAll(FADE_ALL_MS)]
    assert state.board is None


def test_deleting_the_active_board_closes_it() -> None:
    b = board(sounds=[sound("pioggia", "loop")])
    state, _ = loaded(SoundboardState(), b)
    state, _ = run(state, Press(b, "pioggia", 0))

    state, commands = run(state, BoardDeleted("taverna", 10))
    assert commands == [p.SbFadeAll(FADE_ALL_MS)]
    assert state.board is None


# --- sparsi ------------------------------------------------------------------------------


def test_sparse_plays_soon_then_at_random_intervals() -> None:
    b = board(sounds=[sound("lupo", "sparso", interval=(10, 30))])
    state, _ = loaded(SoundboardState(), b)

    state, commands = run(state, Press(b, "lupo", 1000), rand=lambda: 0.5)
    assert plays(commands) == []
    assert next_wakeup(state) == 1000 + 800 + 0.5 * 1500

    state, commands = run(state, Tick(2550), rand=lambda: 0.25)
    assert plays(commands) == [p.SbPlay(0, 0, 1, 0, loop=False)]
    assert next_wakeup(state) == 2550 + (10 + 0.25 * 20) * 1000
    assert view(state, 2550).accesi == ["lupo"]


def test_tick_before_the_time_plays_nothing() -> None:
    b = board(sounds=[sound("lupo", "sparso", interval=(10, 30))])
    state, _ = loaded(SoundboardState(), b)
    state, _ = run(state, Press(b, "lupo", 1000), rand=lambda: 0.5)

    _, commands = run(state, Tick(2000))
    assert commands == []


def test_sparse_switched_off_stops_scheduling_but_lets_the_hit_finish() -> None:
    b = board(sounds=[sound("lupo", "sparso", interval=(10, 30))])
    state, _ = loaded(SoundboardState(), b)
    state, _ = run(state, Press(b, "lupo", 0), Tick(5000))

    state, commands = run(state, Press(b, "lupo", 5100))
    assert commands == []
    assert next_wakeup(state) is None


# --- volumi e modifiche ------------------------------------------------------------------


def test_bus_volume_is_squared_like_the_music_volume() -> None:
    state, commands = run(SoundboardState(), SetBusVolume(0.5))

    assert commands == [p.SbVolume(0.25, 50)]
    assert state.volume == 0.5


def test_sound_volume_while_playing_ramps_its_voice() -> None:
    b = board(sounds=[sound("pioggia", "loop")])
    state, _ = loaded(SoundboardState(), b)
    state, _ = run(state, Press(b, "pioggia", 0))

    _, commands = run(state, SetSoundVolume("taverna", "pioggia", 0.5))
    assert commands == [p.SbVoiceVolume(0, 0.25, 50)]


def test_saving_the_board_without_a_lit_loop_fades_it() -> None:
    b = board(sounds=[sound("pioggia", "loop", fade_ms=300), sound("sparo")])
    state, _ = loaded(SoundboardState(), b)
    state, _ = run(state, Press(b, "pioggia", 0))

    smaller = replace_sounds(b, [sound("sparo")])
    state, commands = run(state, BoardSaved(smaller, 10))
    assert commands == [p.SbFade(0, 300)]
    assert view(state, 10).accesi == []


def test_saving_the_board_with_ducking_off_raises_the_music() -> None:
    b = board(sounds=[sound("sparo")])
    state, _ = loaded(SoundboardState(), b)
    state, _ = run(state, Press(b, "sparo", 0))

    _, commands = run(state, BoardSaved(b.model_copy(update={"ducking": False}), 10))
    assert commands == [p.SbDucking(*DUCK_UP)]


def test_saving_the_board_with_a_new_file_loads_it() -> None:
    b = board(sounds=[sound("sparo")])
    state, _ = loaded(SoundboardState(), b)
    state, _ = run(state, Press(b, "sparo", 0))

    bigger = replace_sounds(b, [sound("sparo"), sound("urlo")])
    _, commands = run(state, BoardSaved(bigger, 10))
    assert commands == [p.SbLoad(1, PurePath("urlo.wav"))]


def replace_sounds(b: Board, sounds: list[Sound]) -> Board:
    return b.model_copy(update={"sounds": sounds})


def test_board_json_round_trip_uses_italian_names() -> None:
    b = board(sounds=[sound("lupo", "sparso", interval=(10, 30))])
    data = b.model_dump(mode="json")

    assert data["versione"] == 2
    assert data["suoni"][0]["intervallo_s"] == [10, 30]
    assert Board.model_validate(data) == b


@pytest.mark.parametrize("file", ["../x.wav", "a/b.wav", ".nascosto.wav", ""])
def test_variant_file_must_be_a_plain_name(file: str) -> None:
    with pytest.raises(ValueError):
        Variant(file=file, durata_s=1)


# --- aspetto del riquadro: icona, colore, immagine --------------------------------------


def sound_json(**extra: object) -> dict[str, object]:
    return {
        "id": "sparo",
        "nome": "Sparo",
        "tipo": "colpo",
        "gruppo": "Suoni",
        "varianti": [{"file": "Sparo.wav", "durata_s": 0.5}],
        **extra,
    }


def test_sound_without_look_fields_is_still_valid() -> None:
    s = Sound.model_validate(sound_json())

    assert (s.icon, s.color, s.image) == (None, None, None)


def test_sound_look_fields_round_trip_with_italian_names() -> None:
    data = sound_json(icona="cannon", colore="rosso", immagine="Cannone.png")

    s = Sound.model_validate(data)
    dumped = s.model_dump(mode="json")

    assert (s.icon, s.color, s.image) == ("cannon", "rosso", "Cannone.png")
    assert (dumped["icona"], dumped["colore"], dumped["immagine"]) == (
        "cannon",
        "rosso",
        "Cannone.png",
    )
    assert Sound.model_validate(dumped) == s


@pytest.mark.parametrize("icon", ["", "../cannon", "Cannon", "can non", "a" * 65, "<svg>"])
def test_sound_icon_must_be_an_icon_id(icon: str) -> None:
    with pytest.raises(ValueError):
        Sound.model_validate(sound_json(icona=icon))


def test_sound_color_comes_from_the_palette() -> None:
    for key in ("rosso", "arancio", "giallo", "verde", "azzurro", "blu", "viola", "rosa"):
        assert Sound.model_validate(sound_json(colore=key)).color == key
    with pytest.raises(ValueError):
        Sound.model_validate(sound_json(colore="#ff0000"))


@pytest.mark.parametrize("image", ["Bosco.png", "bosco.JPG", "bosco 2.jpeg", "nebbia.webp"])
def test_sound_image_accepts_png_jpg_webp(image: str) -> None:
    assert Sound.model_validate(sound_json(immagine=image)).image == image


@pytest.mark.parametrize(
    "image", ["logo.svg", "anim.gif", "../x.png", "a/b.png", ".nascosta.png", "png", ""]
)
def test_sound_image_must_be_a_plain_raster_name(image: str) -> None:
    with pytest.raises(ValueError):
        Sound.model_validate(sound_json(immagine=image))


def test_a_failed_file_is_retried_on_preload_not_on_every_press() -> None:
    b = board(sounds=[sound("sparo")])
    state, _ = run(SoundboardState(), Preload(b, 0), p.SbLoadFailed(0))

    _, commands = run(state, Press(b, "sparo", 10))
    assert commands == []
    _, commands = run(state, Preload(b, 20))
    assert commands == [p.SbLoad(0, PurePath("sparo.wav"))]


def test_a_late_end_of_a_stolen_voice_does_not_free_the_new_sound() -> None:
    b = board(sounds=[sound("loop", "loop"), sound("sparo")])
    state, _ = loaded(SoundboardState(), b)
    state, first = run(state, Press(b, "loop", 0), *(Press(b, "sparo", t) for t in range(1, 16)))
    old_gen = next(c.gen for c in plays(first) if c.voice == 1)

    state, commands = run(state, Press(b, "sparo", 100))
    [stolen] = plays(commands)
    assert stolen.voice == 1 and stolen.gen != old_gen
    # la fine della suonata vecchia arriva dopo il furto: la voce resta al colpo nuovo
    state, _ = run(state, p.SbVoiceEnded(1, old_gen))
    assert state.voices[1] is not None and state.voices[1].started_ms == 100
    state, _ = run(state, p.SbVoiceEnded(1, stolen.gen))
    assert state.voices[1] is None


def test_a_sparse_sound_changed_to_loop_stops_its_random_hits() -> None:
    b = board(sounds=[sound("lupo", "sparso", interval=(10, 30))])
    state, _ = loaded(SoundboardState(), b)
    state, _ = run(state, Press(b, "lupo", 0))
    assert next_wakeup(state) is not None

    as_loop = replace_sounds(b, [sound("lupo", "loop")])
    state, commands = run(state, BoardSaved(as_loop, 10))
    assert next_wakeup(state) is None
    assert [c.loop for c in plays(commands)] == [True]


def test_the_music_rises_when_a_loop_steals_the_last_hit() -> None:
    b = board(sounds=[sound("sparo")] + [sound(f"l{i}", "loop") for i in range(16)])
    state, _ = loaded(SoundboardState(), b)
    state, _ = run(state, *(Press(b, f"l{i}", i) for i in range(15)), Press(b, "sparo", 20))
    assert state.ducked

    state, commands = run(state, Press(b, "l15", 30))
    assert p.SbDucking(*DUCK_UP) in commands
    assert not state.ducked


def test_files_of_the_active_board_are_never_evicted() -> None:
    first = board("prima", [sound(f"p{i}", "sparso", interval=(5, 9)) for i in range(40)])
    second = board("seconda", [sound(f"s{i}") for i in range(40)])
    state, _ = loaded(SoundboardState(), first)
    state, _ = run(
        state, Press(first, "p0", 1)
    )  # attiva, con uno sparso acceso tra un colpo e l'altro
    state, _ = loaded(state, second)

    files = {s.file for s in state.slots if s is not None}
    assert {f"p{i}.wav" for i in range(40)} <= files


def test_saving_a_board_that_is_not_active_loads_its_new_files() -> None:
    b = board(sounds=[sound("sparo")])
    state, _ = loaded(SoundboardState(), b)
    assert state.board is None  # aperta, non attiva

    bigger = replace_sounds(b, [sound("sparo"), sound("urlo")])
    state, commands = run(state, BoardSaved(bigger, 10))
    assert commands == [p.SbLoad(1, PurePath("urlo.wav"))]
    assert state.board is None

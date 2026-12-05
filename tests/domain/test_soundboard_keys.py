"""I tasti stabili della soundboard (schema 2): il tasto appartiene al suono, non alla posizione."""

from __future__ import annotations

import json
from typing import Any

import pytest
from pydantic import ValidationError

from lettore.domain.soundboard import (
    NO_GROUP,
    TILE_KEYS,
    Board,
    Preload,
    Sound,
    SoundboardState,
    decide,
)
from lettore.engine import protocol as p


def raw_sound(sid: str, group: str = "Suoni", **extra: Any) -> dict[str, Any]:
    return {
        "id": sid,
        "nome": sid,
        "tipo": "colpo",
        "gruppo": group,
        "varianti": [{"file": f"{sid}.wav", "durata_s": 1.0}],
        **extra,
    }


def raw_board(sounds: list[dict[str, Any]], groups: list[str], **extra: Any) -> dict[str, Any]:
    return {"id": "b", "nome": "B", "gruppi": groups, "suoni": sounds, "scene": [], **extra}


def v1(sounds: list[dict[str, Any]], groups: list[str]) -> dict[str, Any]:
    return raw_board(sounds, groups, versione=1)


def keys(board: Board) -> dict[str, str | None]:
    return {s.id: s.key for s in board.sounds}


# --- i tasti ammessi -----------------------------------------------------------------------


def test_tile_keys_are_the_33_of_the_keyboard_without_the_players() -> None:
    assert TILE_KEYS == "1234567890qwertyuiopadfghjklzxcvb"
    assert len(TILE_KEYS) == 33


# --- migrazione da v1 -----------------------------------------------------------------------


def test_v1_keys_come_from_the_grid_position() -> None:
    board = Board.model_validate(v1([raw_sound("a"), raw_sound("b"), raw_sound("c")], ["Suoni"]))

    assert board.version == 2
    assert keys(board) == {"a": "1", "b": "2", "c": "3"}


def test_v1_position_is_group_by_group_not_file_order() -> None:
    sounds = [raw_sound("a2", "Due"), raw_sound("a1", "Uno"), raw_sound("b2", "Due")]

    board = Board.model_validate(v1(sounds, ["Uno", "Due"]))

    assert keys(board) == {"a1": "1", "a2": "2", "b2": "3"}


def test_v1_empty_groups_take_no_key() -> None:
    sounds = [raw_sound("a", "Dopo")]

    board = Board.model_validate(v1(sounds, ["Vuoto", "Dopo", "Altro vuoto"]))

    assert keys(board) == {"a": "1"}


def test_v1_only_the_first_33_sounds_get_a_key() -> None:
    sounds = [raw_sound(f"s{i:02d}") for i in range(40)]

    board = Board.model_validate(v1(sounds, ["Suoni"]))

    assert [s.key for s in board.sounds[:33]] == list(TILE_KEYS)
    assert [s.key for s in board.sounds[33:]] == [None] * 7


def test_v1_sounds_of_an_unknown_group_have_no_key_and_do_not_shift_the_others() -> None:
    sounds = [raw_sound("orfano", "Fantasma"), raw_sound("a", "Suoni")]

    board = Board.model_validate(v1(sounds, ["Suoni"]))

    assert keys(board) == {"orfano": None, "a": "1"}


def test_v1_migration_keeps_the_order_of_the_sounds_in_the_file() -> None:
    sounds = [raw_sound("z", "Due"), raw_sound("y", "Uno")]

    board = Board.model_validate(v1(sounds, ["Uno", "Due"]))

    assert [s.id for s in board.sounds] == ["z", "y"]


def test_a_board_without_version_is_current() -> None:
    board = Board.model_validate(raw_board([raw_sound("a")], ["Suoni"]))

    assert board.version == 2
    assert keys(board) == {"a": None}


def test_json_of_v1_is_migrated_too() -> None:
    text = json.dumps(v1([raw_sound("a"), raw_sound("b")], ["Suoni"]))

    assert keys(Board.model_validate_json(text)) == {"a": "1", "b": "2"}


def test_dump_is_v2_with_the_key() -> None:
    board = Board.model_validate(v1([raw_sound("a")], ["Suoni"]))

    dumped = board.model_dump(mode="json")

    assert dumped["versione"] == 2
    assert dumped["suoni"][0]["tasto"] == "1"


def test_unknown_future_version_is_refused() -> None:
    with pytest.raises(ValidationError):
        Board.model_validate(raw_board([], ["Suoni"], versione=3))


# --- validazione ---------------------------------------------------------------------------


def test_duplicate_key_is_refused_in_italian() -> None:
    sounds = [raw_sound("a", tasto="q"), raw_sound("b", tasto="q")]

    with pytest.raises(ValidationError, match="due suoni con lo stesso tasto"):
        Board.model_validate(raw_board(sounds, ["Suoni"]))


@pytest.mark.parametrize("bad", ["s", "n", "m", "S", "!", "", "ab", " ", "é", "12"])
def test_key_outside_the_tile_keys_is_refused_in_italian(bad: str) -> None:
    with pytest.raises(ValidationError, match="tasto non valido"):
        Board.model_validate(raw_board([raw_sound("a", tasto=bad)], ["Suoni"]))


def test_key_e_is_assignable() -> None:
    board = Board.model_validate(raw_board([raw_sound("a", tasto="e")], ["Suoni"]))

    assert board.sounds[0].key == "e"


def test_key_is_lowercased() -> None:
    board = Board.model_validate(raw_board([raw_sound("a", tasto="Q")], ["Suoni"]))

    assert board.sounds[0].key == "q"


def test_many_sounds_without_key_are_fine() -> None:
    board = Board.model_validate(raw_board([raw_sound("a"), raw_sound("b")], ["Suoni"]))

    assert keys(board) == {"a": None, "b": None}


# --- riordino dei dati alla PUT -------------------------------------------------------------


def test_tidied_drops_scene_sounds_that_no_longer_exist() -> None:
    board = Board.model_validate(
        raw_board(
            [raw_sound("a"), raw_sound("b")],
            ["Suoni"],
            scene=[{"id": "x", "nome": "X", "suoni": {"a": 0.5, "sparito": 1.0, "b": 0.2}}],
        )
    )

    scene = board.tidied().scenes[0]

    assert scene.sounds == {"a": 0.5, "b": 0.2}


def test_tidied_moves_sounds_of_a_missing_group_to_the_first_group() -> None:
    board = Board.model_validate(
        raw_board([raw_sound("a", "Fantasma"), raw_sound("b", "Due")], ["Uno", "Due"])
    )

    tidy = board.tidied()

    assert {s.id: s.group for s in tidy.sounds} == {"a": "Uno", "b": "Due"}
    assert tidy.groups == ["Uno", "Due"]


def test_tidied_creates_a_group_when_there_are_none() -> None:
    board = Board.model_validate(raw_board([raw_sound("a", "Fantasma")], []))

    tidy = board.tidied()

    assert tidy.groups == [NO_GROUP]
    assert tidy.sounds[0].group == NO_GROUP


def test_tidied_keeps_the_keys_and_returns_the_same_board_when_clean() -> None:
    board = Board.model_validate(raw_board([raw_sound("a", tasto="q")], ["Suoni"]))

    assert board.tidied() == board


# --- gli slot seguono il tasto, non la posizione --------------------------------------------


def _sound(sid: str, key: str | None) -> Sound:
    return Sound.model_validate(raw_sound(sid, tasto=key))


def test_files_come_in_key_order_then_the_sounds_without_key_in_grid_order() -> None:
    board = Board(
        id="b",
        nome="B",
        gruppi=["Suoni"],
        suoni=[
            _sound("senza1", None),
            _sound("zeta", "z"),
            _sound("uno", "1"),
            _sound("senza2", None),
        ],
        scene=[],
    )

    assert board.files() == ["uno.wav", "zeta.wav", "senza1.wav", "senza2.wav"]


def test_files_without_any_key_keep_the_grid_order() -> None:
    board = Board(
        id="b",
        nome="B",
        gruppi=["Due", "Uno"],
        suoni=[
            Sound.model_validate(raw_sound("u", "Uno")),
            Sound.model_validate(raw_sound("d", "Due")),
            Sound.model_validate(raw_sound("f", "Fantasma")),
        ],
        scene=[],
    )

    assert board.files() == ["d.wav", "u.wav", "f.wav"]


def test_engine_slots_are_assigned_in_key_order() -> None:
    board = Board(
        id="b",
        nome="B",
        gruppi=["Suoni"],
        suoni=[_sound("primo-in-griglia", "z"), _sound("secondo-in-griglia", "q")],
        scene=[],
    )

    state, commands = decide(SoundboardState(), Preload(board, 0), lambda: 0.0)

    assert [s.file for s in state.slots[:2] if s] == [
        "secondo-in-griglia.wav",
        "primo-in-griglia.wav",
    ]
    assert [type(c) for c in commands] == [p.SbLoad]
    assert commands[0].path.name == "secondo-in-griglia.wav"  # type: ignore[attr-defined]

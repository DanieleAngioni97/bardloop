"""Tasti stabili e riferimenti rotti alla PUT di una soundboard (schema 2)."""

from __future__ import annotations

import json
from typing import Any

import pytest

from lettore.config import Paths
from tests.api.conftest import Harness


def _sound(sid: str, **extra: Any) -> dict[str, Any]:
    return {
        "id": sid,
        "nome": sid,
        "tipo": "colpo",
        "gruppo": "Suoni",
        "varianti": [{"file": f"{sid}.wav", "durata_s": 0.5}],
        "volume": 1,
        "dissolvenza_ms": 0,
        **extra,
    }


def _new(api: Harness) -> dict[str, Any]:
    return api.client.post("/api/soundboard", json={"nome": "Taverna"}).json()


def _put(api: Harness, board: dict[str, Any]) -> Any:
    return api.client.put(f"/api/soundboard/{board['id']}", json=board)


def _get(api: Harness, board: dict[str, Any]) -> dict[str, Any]:
    return api.client.get(f"/api/soundboard/{board['id']}").json()


def test_put_keeps_the_keys_of_the_sounds(api: Harness) -> None:
    board = _new(api)
    sounds = [_sound("a", tasto="z"), _sound("b", tasto="1")]

    assert _put(api, {**board, "suoni": sounds}).status_code == 200

    saved = _get(api, board)
    assert saved["versione"] == 2
    assert {s["id"]: s["tasto"] for s in saved["suoni"]} == {"a": "z", "b": "1"}


def test_put_with_a_duplicate_key_is_refused_in_italian(api: Harness) -> None:
    board = _new(api)
    sounds = [_sound("a", tasto="q"), _sound("b", tasto="q")]

    response = _put(api, {**board, "suoni": sounds})

    assert response.status_code == 422
    assert "due suoni con lo stesso tasto" in response.text


@pytest.mark.parametrize("bad", ["s", "n", "m", "!", "ab"])
def test_put_with_an_invalid_key_is_refused_in_italian(api: Harness, bad: str) -> None:
    board = _new(api)

    response = _put(api, {**board, "suoni": [_sound("a", tasto=bad)]})

    assert response.status_code == 422
    assert "tasto non valido" in response.text


def test_put_refused_for_a_key_leaves_the_saved_board_alone(api: Harness) -> None:
    board = _new(api)
    _put(api, {**board, "suoni": [_sound("a", tasto="q")]})

    _put(api, {**board, "suoni": [_sound("a", tasto="s")]})

    assert _get(api, board)["suoni"][0]["tasto"] == "q"


def test_put_drops_deleted_sounds_from_the_scenes(api: Harness) -> None:
    board = _new(api)
    scene = {"id": "sc", "nome": "Calma", "suoni": {"a": 0.5, "cancellato": 1.0}}

    response = _put(api, {**board, "suoni": [_sound("a")], "scene": [scene]})

    assert response.status_code == 200
    assert response.json()["scene"][0]["suoni"] == {"a": 0.5}
    assert _get(api, board)["scene"][0]["suoni"] == {"a": 0.5}


def test_put_moves_sounds_of_a_missing_group_to_the_first_group(api: Harness) -> None:
    board = _new(api)
    sounds = [_sound("a", gruppo="Fantasma"), _sound("b", gruppo="Altro")]

    response = _put(api, {**board, "gruppi": ["Suoni", "Altro"], "suoni": sounds})

    assert {s["id"]: s["gruppo"] for s in response.json()["suoni"]} == {"a": "Suoni", "b": "Altro"}
    saved = _get(api, board)
    assert {s["id"]: s["gruppo"] for s in saved["suoni"]} == {"a": "Suoni", "b": "Altro"}


def test_put_without_groups_makes_a_group_for_the_stray_sounds(api: Harness) -> None:
    board = _new(api)

    response = _put(api, {**board, "gruppi": [], "suoni": [_sound("a")]})

    body = response.json()
    assert body["gruppi"] == ["Senza gruppo"]
    assert body["suoni"][0]["gruppo"] == "Senza gruppo"


def test_v1_file_on_disk_is_served_with_keys_and_backed_up_on_put(
    api: Harness, paths: Paths
) -> None:
    folder = paths.soundboard_boards
    folder.mkdir(parents=True)
    old = {
        "versione": 1,
        "id": "vecchia",
        "nome": "Vecchia",
        "gruppi": ["Suoni"],
        "suoni": [_sound("a"), _sound("b")],
    }
    (folder / "vecchia.json").write_text(json.dumps(old), encoding="utf-8")

    served = api.client.get("/api/soundboard/vecchia").json()
    assert served["versione"] == 2
    assert [s["tasto"] for s in served["suoni"]] == ["1", "2"]

    assert _put(api, served).status_code == 200
    assert json.loads((folder / "vecchia.v1.bak").read_text(encoding="utf-8")) == old
    assert json.loads((folder / "vecchia.json").read_text(encoding="utf-8"))["versione"] == 2


def test_put_of_a_v1_body_is_migrated(api: Harness) -> None:
    board = _new(api)
    body = {**board, "versione": 1, "suoni": [_sound("a"), _sound("b")]}

    response = _put(api, body)

    assert response.status_code == 200
    assert [s["tasto"] for s in response.json()["suoni"]] == ["1", "2"]

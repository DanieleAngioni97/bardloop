"""La coda modificabile: «Riproduci dopo», «Togli dalla coda» e lo spostamento dei prossimi si
vedono in `coda` e `indice_coda` di /api/lettore e nell'effetto: cosa suona alla fine del brano."""

from __future__ import annotations

from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest

from lettore.config import Paths
from lettore.engine import protocol as p
from tests.api.conftest import Harness, make_harness, write_wav

IDS = [f"album-brano-{i}" for i in range(5)]


@pytest.fixture
def api5(paths: Paths, tmp_path: Path) -> Iterator[Harness]:
    for i in range(5):
        write_wav(paths.library / "Album" / f"Brano {i}.wav", 2.0)
    yield from make_harness(paths, tmp_path)


def queue_ids(state: dict[str, Any]) -> list[str]:
    return [item["id"] for item in state["coda"]]


def start(api: Harness, ids: list[str], index: int = 0) -> None:
    api.act("suona-coda", {"ids": ids, "indice": index})
    api.wait(lambda s: s["trasporto"] == "caricamento")
    api.emit(p.Loaded(0, 96_000, 48_000))
    api.wait(lambda s: s["trasporto"] == "suona")


def next_after_end(api: Harness) -> str:
    api.emit(p.Ended(0))
    return api.wait(lambda s: s["trasporto"] == "caricamento")["brano"]["id"]


# --- Riproduci dopo --------------------------------------------------------------------


def test_play_next_puts_the_track_right_after_the_playing_one(api5: Harness) -> None:
    start(api5, IDS[:3])

    state = api5.act("riproduci-dopo", {"id": IDS[4]})

    assert queue_ids(state) == [IDS[0], IDS[4], IDS[1], IDS[2]] and state["indice_coda"] == 0
    assert state["trasporto"] == "suona" and state["brano"]["id"] == IDS[0]
    assert next_after_end(api5) == IDS[4]


def test_play_next_with_an_empty_queue_fills_it_without_starting(api5: Harness) -> None:
    state = api5.act("riproduci-dopo", {"id": IDS[2]})

    assert queue_ids(state) == [IDS[2]] and state["trasporto"] == "fermo"
    assert state["indice_coda"] == -1 and state["brano"] is None


def test_play_next_with_an_unknown_track_is_404(api5: Harness) -> None:
    assert api5.client.post("/api/lettore/riproduci-dopo", json={"id": "boh"}).status_code == 404


@pytest.mark.parametrize("transport", ["pausa", "fermo"])
def test_play_next_in_a_paused_or_stopped_player(api5: Harness, transport: str) -> None:
    start(api5, IDS[:2])
    api5.act("pausa" if transport == "pausa" else "stop")
    api5.wait(lambda s: s["trasporto"] == transport)

    state = api5.act("riproduci-dopo", {"id": IDS[3]})

    assert queue_ids(state) == [IDS[0], IDS[3], IDS[1]] and state["trasporto"] == transport


def test_play_next_while_loading(api5: Harness) -> None:
    api5.act("suona-coda", {"ids": IDS[:2], "indice": 0})
    api5.wait(lambda s: s["trasporto"] == "caricamento")

    state = api5.act("riproduci-dopo", {"id": IDS[3]})

    assert queue_ids(state) == [IDS[0], IDS[3], IDS[1]] and state["trasporto"] == "caricamento"


# --- Togli dalla coda ------------------------------------------------------------------


def test_remove_takes_the_voice_out_and_the_next_one_plays_after(api5: Harness) -> None:
    start(api5, IDS[:4])

    state = api5.act("togli-dalla-coda", {"indice": 1})

    assert queue_ids(state) == [IDS[0], IDS[2], IDS[3]] and state["indice_coda"] == 0
    assert next_after_end(api5) == IDS[2]


def test_remove_the_playing_voice_changes_nothing(api5: Harness) -> None:
    start(api5, IDS[:3], 1)

    state = api5.act("togli-dalla-coda", {"indice": 1})

    assert queue_ids(state) == IDS[:3] and state["brano"]["id"] == IDS[1]


def test_remove_out_of_range_changes_nothing(api5: Harness) -> None:
    start(api5, IDS[:3])

    assert queue_ids(api5.act("togli-dalla-coda", {"indice": 9})) == IDS[:3]
    assert api5.client.post("/api/lettore/togli-dalla-coda", json={"indice": -1}).status_code == 422
    assert api5.client.post("/api/lettore/togli-dalla-coda", json={}).status_code == 422


def test_remove_the_track_that_is_coming_cancels_the_handover(api5: Harness) -> None:
    start(api5, IDS[:3])
    api5.act("successivo")
    api5.wait(lambda s: s["passaggio"] is not None)

    state = api5.act("togli-dalla-coda", {"indice": 1})

    assert state["passaggio"] is None and queue_ids(state) == [IDS[0], IDS[2]]
    assert state["brano"]["id"] == IDS[0] and state["trasporto"] == "suona"
    assert api5.engine.sent[-1] == p.Stop(1, 0)


# --- trascinare i prossimi -------------------------------------------------------------


def test_move_changes_what_plays_next(api5: Harness) -> None:
    start(api5, IDS[:4])

    state = api5.act("sposta-in-coda", {"da": 3, "a": 1})

    assert queue_ids(state) == [IDS[0], IDS[3], IDS[1], IDS[2]] and state["indice_coda"] == 0
    assert next_after_end(api5) == IDS[3]


def test_move_the_playing_voice_or_before_it_changes_nothing(api5: Harness) -> None:
    start(api5, IDS[:4], 1)

    assert queue_ids(api5.act("sposta-in-coda", {"da": 1, "a": 3})) == IDS[:4]
    assert queue_ids(api5.act("sposta-in-coda", {"da": 3, "a": 0})) == IDS[:4]
    assert (
        api5.client.post("/api/lettore/sposta-in-coda", json={"da": -1, "a": 2}).status_code == 422
    )


def test_edits_with_shuffle_on_are_undone_in_the_original_order_when_it_is_off(
    api5: Harness,
) -> None:
    api5.client.app.state.service.seed_source = lambda: 3  # type: ignore[attr-defined]
    start(api5, IDS)
    api5.act("casuale", {"attivo": True})
    state = api5.act("riproduci-dopo", {"id": IDS[0]})  # un doppione, subito dopo chi suona
    gone = queue_ids(state)[2]
    state = api5.act("togli-dalla-coda", {"indice": 2})
    assert gone not in queue_ids(state)

    state = api5.act("casuale", {"attivo": False})

    assert queue_ids(state) == [IDS[0], IDS[0], *(i for i in IDS[1:] if i != gone)]
    assert state["brano"]["id"] == IDS[0] and state["indice_coda"] == 0


def test_the_edits_survive_an_engine_restart(api5: Harness) -> None:
    start(api5, IDS[:3])
    api5.act("riproduci-dopo", {"id": IDS[4]})
    api5.act("sposta-in-coda", {"da": 3, "a": 2})

    assert api5.client.post("/api/motore/riavvia").status_code == 200

    state = api5.wait(lambda s: s["trasporto"] == "fermo")
    assert queue_ids(state) == [IDS[0], IDS[4], IDS[2], IDS[1]]


# --- suonare una voce della coda --------------------------------------------------------


def test_play_from_the_queue_jumps_without_mixing_the_order_again(api5: Harness) -> None:
    api5.client.app.state.service.seed_source = lambda: 3  # type: ignore[attr-defined]
    start(api5, IDS)
    queue = queue_ids(api5.act("casuale", {"attivo": True}))

    api5.act("suona-dalla-coda", {"indice": 3})
    api5.wait(lambda s: s["passaggio"] is not None)
    api5.emit(p.Loaded(1, 96_000, 48_000))

    state = api5.wait(lambda s: s["indice_coda"] == 3)
    assert queue_ids(state) == queue and state["brano"]["id"] == queue[3]


def test_play_from_the_queue_out_of_range_changes_nothing(api5: Harness) -> None:
    start(api5, IDS[:3])

    state = api5.act("suona-dalla-coda", {"indice": 9})

    assert state["indice_coda"] == 0 and state["passaggio"] is None
    response = api5.client.post("/api/lettore/suona-dalla-coda", json={"indice": -1})
    assert response.status_code == 422

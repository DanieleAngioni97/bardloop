"""La riproduzione casuale: si legge in /api/lettore (`casuale`), si imposta con /casuale, si
ritrova al prossimo avvio e si vede nell'effetto: la coda mescolata, con il brano che suona in
testa, e cosa suona dopo la fine di un brano."""

from __future__ import annotations

import json
from collections.abc import Iterator
from dataclasses import replace
from pathlib import Path
from typing import Any

import pytest

from lettore.config import Paths
from lettore.engine import protocol as p
from tests.api.conftest import Harness, make_harness, write_wav

IDS = [f"album-brano-{i}" for i in range(6)]


@pytest.fixture
def library6(paths: Paths) -> Paths:
    for i in range(6):
        write_wav(paths.library / "Album" / f"Brano {i}.wav", 2.0)
    return paths


@pytest.fixture
def api6(library6: Paths, tmp_path: Path) -> Iterator[Harness]:
    yield from make_harness(library6, tmp_path)


def seed(api: Harness, value: int) -> None:
    api.client.app.state.service.seed_source = lambda: value  # type: ignore[attr-defined]


def start(api: Harness, index: int = 0) -> None:
    api.act("suona-coda", {"ids": IDS, "indice": index})
    api.wait(lambda s: s["trasporto"] == "caricamento")
    api.emit(p.Loaded(0, 96_000, 48_000))
    api.wait(lambda s: s["trasporto"] == "suona")


def queue_ids(state: dict[str, Any]) -> list[str]:
    return [item["id"] for item in state["coda"]]


def test_shuffle_is_off_at_the_start(api: Harness) -> None:
    assert api.state()["casuale"] is False


@pytest.mark.parametrize("on", [True, False])
def test_shuffle_is_set_with_the_new_endpoint(api: Harness, on: bool) -> None:
    assert api.act("casuale", {"attivo": on})["casuale"] is on
    assert api.state()["casuale"] is on


def test_shuffle_with_a_wrong_body_is_422(api: Harness) -> None:
    assert api.client.post("/api/lettore/casuale", json={"attivo": "boh"}).status_code == 422
    assert api.client.post("/api/lettore/casuale", json={}).status_code == 422


def test_shuffle_mixes_the_queue_and_keeps_the_playing_track_first(api6: Harness) -> None:
    seed(api6, 3)
    start(api6, 2)

    state = api6.act("casuale", {"attivo": True})

    assert state["indice_coda"] == 0 and queue_ids(state)[0] == IDS[2]
    assert sorted(queue_ids(state)) == sorted(IDS) and queue_ids(state) != IDS
    assert state["brano"]["id"] == IDS[2] and state["trasporto"] == "suona"


def test_shuffle_with_the_same_seed_gives_the_same_queue(library6: Paths, tmp_path: Path) -> None:
    orders = []
    for api in make_harness(library6, tmp_path):
        seed(api, 8)
        start(api)
        orders.append(queue_ids(api.act("casuale", {"attivo": True})))
    library6.defaults.write_text(json.dumps({"qualita": "alta"}))  # la prima l'ha ricordata
    for api in make_harness(library6, tmp_path):
        seed(api, 8)
        start(api)
        orders.append(queue_ids(api.act("casuale", {"attivo": True})))

    assert orders[0] == orders[1]


def test_shuffle_off_brings_back_the_order_and_goes_on_from_the_playing_track(
    api6: Harness,
) -> None:
    seed(api6, 5)
    start(api6)
    api6.act("casuale", {"attivo": True})
    api6.act("successivo")
    api6.wait(lambda s: s["passaggio"] is not None)
    api6.emit(p.Loaded(1, 96_000, 48_000))
    now = api6.wait(lambda s: s["indice_coda"] == 1)["brano"]["id"]

    state = api6.act("casuale", {"attivo": False})

    assert queue_ids(state) == IDS and state["casuale"] is False
    assert state["brano"]["id"] == now and state["indice_coda"] == IDS.index(now)


def test_shuffle_plays_the_shuffled_next_track_at_the_end_of_a_track(api6: Harness) -> None:
    seed(api6, 4)
    start(api6)
    queue = queue_ids(api6.act("casuale", {"attivo": True}))

    api6.emit(p.Ended(0))

    state = api6.wait(lambda s: s["trasporto"] == "caricamento")
    assert state["brano"]["id"] == queue[1] and state["indice_coda"] == 1


def test_shuffle_with_the_playing_queue_started_after_turning_it_on(api6: Harness) -> None:
    seed(api6, 6)
    api6.act("casuale", {"attivo": True})

    api6.act("suona-coda", {"ids": IDS, "indice": 4})

    state = api6.wait(lambda s: s["trasporto"] == "caricamento")
    assert queue_ids(state)[0] == IDS[4] and state["indice_coda"] == 0
    assert sorted(queue_ids(state)) == sorted(IDS)


def test_shuffle_survives_an_engine_restart(api6: Harness) -> None:
    seed(api6, 2)
    start(api6)
    queue = queue_ids(api6.act("casuale", {"attivo": True}))

    assert api6.client.post("/api/motore/riavvia").status_code == 200

    state = api6.wait(lambda s: s["trasporto"] == "fermo")
    assert state["casuale"] is True and queue_ids(state) == queue
    api6.act("casuale", {"attivo": False})  # l'ordine di prima non si è perso
    assert queue_ids(api6.state()) == IDS


def test_shuffle_is_found_again_at_the_next_start(paths: Paths, tmp_path: Path) -> None:
    for api in make_harness(paths, tmp_path):
        api.act("casuale", {"attivo": True})
        assert api.client.get("/api/predefiniti").json()["riproduzione_casuale"] is True

    for api in make_harness(paths, tmp_path):
        assert api.state()["casuale"] is True


def test_saving_the_defaults_keeps_the_remembered_shuffle(api: Harness) -> None:
    api.act("casuale", {"attivo": True})
    defaults = api.client.get("/api/predefiniti").json()

    # la pagina delle Impostazioni ne tiene uno letto quando si è aperta
    response = api.client.put("/api/predefiniti", json={**defaults, "riproduzione_casuale": False})

    assert response.status_code == 200 and response.json()["riproduzione_casuale"] is True
    assert api.state()["casuale"] is True


def test_an_invalid_remembered_shuffle_is_off(paths: Paths, tmp_path: Path) -> None:
    paths.defaults.write_text(json.dumps({"qualita": "alta", "riproduzione_casuale": "forse"}))

    for api in make_harness(paths, tmp_path):
        assert api.state()["casuale"] is False


def test_a_shuffle_found_at_the_start_mixes_the_first_queue(
    library6: Paths, tmp_path: Path
) -> None:
    library6.defaults.write_text(json.dumps({"qualita": "alta", "riproduzione_casuale": True}))

    for api in make_harness(library6, tmp_path):
        service = api.client.app.state.service  # type: ignore[attr-defined]
        service.state = replace(service.state, shuffle_seed=9)
        api.act("suona-coda", {"ids": IDS, "indice": 1})

        state = api.wait(lambda s: s["trasporto"] == "caricamento")

        assert queue_ids(state)[0] == IDS[1] and queue_ids(state) != [IDS[1], *IDS[:1], *IDS[2:]]

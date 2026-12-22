"""La ripetizione (spenta, coda, brano): si legge in /api/lettore, si imposta con /ripeti, si
ritrova al prossimo avvio e si vede nell'effetto: cosa suona dopo la fine di un brano."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from lettore.config import Paths
from lettore.engine import protocol as p
from tests.api.conftest import WITH_SHEET, WITHOUT_SHEET, Harness, make_harness


def start_queue(api: Harness, index: int = 0) -> None:
    """La coda con scheda + senza scheda suona dal brano `index` sul deck 0."""
    api.act("suona-coda", {"ids": [WITH_SHEET, WITHOUT_SHEET], "indice": index})
    api.wait(lambda s: s["trasporto"] == "caricamento")
    api.emit(p.Loaded(0, 192_000 if index == 0 else 144_000, 48_000))
    api.wait(lambda s: s["trasporto"] == "suona")


def test_repeat_is_off_at_the_start(api: Harness) -> None:
    assert api.state()["ripeti"] == "off"


@pytest.mark.parametrize("mode", ["queue", "track", "off"])
def test_repeat_is_set_with_the_new_endpoint(api: Harness, mode: str) -> None:
    assert api.act("ripeti", {"modo": mode})["ripeti"] == mode
    assert api.state()["ripeti"] == mode


def test_repeat_with_an_unknown_mode_is_422(api: Harness) -> None:
    assert api.client.post("/api/lettore/ripeti", json={"modo": "boh"}).status_code == 422
    assert api.client.post("/api/lettore/ripeti", json={}).status_code == 422


def test_repeat_track_restarts_the_track_at_the_end_and_shows_it_in_the_state(
    api: Harness,
) -> None:
    start_queue(api, index=1)
    api.act("ripeti", {"modo": "track"})
    api.emit(p.Position(0, 100_000))
    api.wait(lambda s: s["posizione_s"] > 2.0)

    api.emit(p.Ended(0))

    state = api.wait(lambda s: s["posizione_s"] == 0.0)
    assert state["trasporto"] == "suona" and state["brano"]["id"] == WITHOUT_SHEET
    assert state["indice_coda"] == 1 and state["ripeti"] == "track"
    assert api.engine.sent[-1] == p.Play(0, 0, 20)


def test_repeat_queue_starts_over_from_the_first_track_after_the_last(api: Harness) -> None:
    start_queue(api, index=1)
    api.act("ripeti", {"modo": "queue"})
    before = len(api.engine.sent)

    api.emit(p.Ended(0))

    state = api.wait(lambda s: s["trasporto"] == "caricamento")
    assert state["indice_coda"] == 0 and state["brano"]["id"] == WITH_SHEET
    api.wait(lambda s: any(isinstance(c, p.Load) for c in api.engine.sent[before:]))


def test_repeat_queue_next_on_the_last_track_goes_to_the_first(api: Harness) -> None:
    start_queue(api, index=1)
    api.act("ripeti", {"modo": "queue"})

    api.act("successivo")
    api.wait(lambda s: s["passaggio"] is not None)
    api.emit(p.Loaded(1, 192_000, 48_000))

    state = api.wait(lambda s: s["brano"]["id"] == WITH_SHEET)
    assert state["indice_coda"] == 0 and state["ripeti"] == "queue"


def test_repeat_off_stops_at_the_end_of_the_queue(api: Harness) -> None:
    start_queue(api, index=1)

    api.emit(p.Ended(0))

    state = api.wait(lambda s: s["trasporto"] == "fermo")
    assert state["posizione_s"] == 0.0 and state["ripeti"] == "off"


def test_repeat_survives_an_engine_restart(api: Harness) -> None:
    start_queue(api)
    api.act("ripeti", {"modo": "track"})

    assert api.client.post("/api/motore/riavvia").status_code == 200

    state = api.wait(lambda s: s["trasporto"] == "fermo")
    assert state["ripeti"] == "track"


def test_repeat_is_found_again_at_the_next_start(paths: Paths, tmp_path: Path) -> None:
    for api in make_harness(paths, tmp_path):
        api.act("ripeti", {"modo": "queue"})
        assert api.client.get("/api/predefiniti").json()["ripetizione"] == "queue"

    for api in make_harness(paths, tmp_path):
        assert api.state()["ripeti"] == "queue"


def test_saving_the_defaults_keeps_the_remembered_repeat(api: Harness) -> None:
    api.act("ripeti", {"modo": "track"})
    defaults = api.client.get("/api/predefiniti").json()

    # la pagina delle Impostazioni ne tiene uno letto quando si è aperta
    response = api.client.put("/api/predefiniti", json={**defaults, "ripetizione": "off"})

    assert response.status_code == 200 and response.json()["ripetizione"] == "track"
    assert api.state()["ripeti"] == "track"


def test_an_invalid_remembered_repeat_is_off(paths: Paths, tmp_path: Path) -> None:
    paths.defaults.write_text(json.dumps({"qualita": "alta", "ripetizione": "sempre"}))

    for api in make_harness(paths, tmp_path):
        assert api.state()["ripeti"] == "off"

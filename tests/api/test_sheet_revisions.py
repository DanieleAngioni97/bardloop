"""La vista del lettore dice quante volte è stata salvata la scheda di ogni brano: da lì
l'editor aperto si accorge che qualcun altro l'ha cambiata."""

from __future__ import annotations

from typing import Any

from tests.api.conftest import SHEET, WITH_SHEET, WITHOUT_SHEET, Harness


def _revisions(api: Harness) -> dict[str, int]:
    return api.state()["revisioni_schede"]


def test_revisions_start_empty(api: Harness) -> None:
    assert _revisions(api) == {}


def test_put_sheet_bumps_only_that_tracks_revision(api: Harness) -> None:
    other: dict[str, Any] = {**SHEET, "titolo": "Un altro titolo"}
    assert api.client.put(f"/api/schede/{WITH_SHEET}", json=other).status_code == 200
    assert _revisions(api) == {WITH_SHEET: 1}

    assert api.client.put(f"/api/schede/{WITH_SHEET}", json=SHEET).status_code == 200
    assert _revisions(api) == {WITH_SHEET: 2}

    new = api.client.get(f"/api/schede/{WITHOUT_SHEET}/nuova").json()
    assert api.client.put(f"/api/schede/{WITHOUT_SHEET}", json=new).status_code == 200
    assert _revisions(api) == {WITH_SHEET: 2, WITHOUT_SHEET: 1}


def test_rejected_put_leaves_revisions_alone(api: Harness) -> None:
    invalid = {**SHEET, "fine_s": 99.0}
    assert api.client.put(f"/api/schede/{WITH_SHEET}", json=invalid).status_code == 422
    assert _revisions(api) == {}


def test_revision_reaches_the_websocket(api: Harness) -> None:
    with api.client.websocket_connect("/ws") as ws:
        assert ws.receive_json()["revisioni_schede"] == {}
        api.client.put(f"/api/schede/{WITH_SHEET}", json={**SHEET, "titolo": "Via ws"})
        # il messaggio dopo il salvataggio porta già la revisione nuova
        view = ws.receive_json()
    assert view["revisioni_schede"] == {WITH_SHEET: 1}


def test_put_sheet_answers_with_its_own_revision_in_a_header(api: Harness) -> None:
    first = api.client.put(f"/api/schede/{WITH_SHEET}", json={**SHEET, "titolo": "Uno"})
    second = api.client.put(f"/api/schede/{WITH_SHEET}", json=SHEET)
    other = api.client.get(f"/api/schede/{WITHOUT_SHEET}/nuova").json()
    third = api.client.put(f"/api/schede/{WITHOUT_SHEET}", json=other)

    assert first.headers.get("X-Revisione-Scheda") == "1"
    assert second.headers.get("X-Revisione-Scheda") == "2"
    assert third.headers.get("X-Revisione-Scheda") == "1"
    # il corpo resta la scheda salvata
    assert second.json()["titolo"] == SHEET["titolo"]

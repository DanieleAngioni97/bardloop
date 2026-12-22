from __future__ import annotations

import json

from lettore.config import Paths
from tests.api.conftest import WITH_SHEET, WITHOUT_SHEET, Harness


def test_favorites_add_list_remove(api: Harness, paths: Paths) -> None:
    assert api.client.get("/api/preferiti").json() == []

    assert api.client.put(f"/api/preferiti/{WITHOUT_SHEET}").status_code == 200
    assert api.client.put(f"/api/preferiti/{WITH_SHEET}").status_code == 200
    assert api.client.put(f"/api/preferiti/{WITH_SHEET}").status_code == 200  # già presente

    # l'ultimo aggiunto in cima, come "Brani che ti piacciono"
    assert api.client.get("/api/preferiti").json() == [WITH_SHEET, WITHOUT_SHEET]
    assert json.loads(paths.favorites.read_text())["brani"] == [WITH_SHEET, WITHOUT_SHEET]
    tracks = {t["id"]: t for t in api.client.get("/api/brani").json()}
    assert tracks[WITH_SHEET]["preferito"] and tracks[WITHOUT_SHEET]["preferito"]

    assert api.client.delete(f"/api/preferiti/{WITH_SHEET}").status_code == 200
    assert api.client.get("/api/preferiti").json() == [WITHOUT_SHEET]


def test_unknown_track_cannot_be_a_favorite(api: Harness) -> None:
    assert api.client.put("/api/preferiti/non-esiste").status_code == 404

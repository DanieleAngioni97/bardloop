from __future__ import annotations

import json
from collections.abc import Iterator
from pathlib import Path

from lettore.config import Paths
from tests.api.conftest import WITH_SHEET, Harness, make_harness

MOVED = "altro-disco-rinominato"
MOVED_PATH = "Altro/Disco/Rinominato.wav"


def move(paths: Paths, old: str, new: str) -> None:
    target = paths.library / new
    target.parent.mkdir(parents=True, exist_ok=True)
    (paths.library / old).rename(target)


def test_moved_track_takes_its_sheet_and_playlists_along(api: Harness, paths: Paths) -> None:
    api.client.post("/api/playlist", json={"nome": "Stealth", "brani": [WITH_SHEET]})
    move(paths, "Album/Con scheda.wav", MOVED_PATH)

    assert api.client.post("/api/libreria/scansiona").status_code == 200

    tracks = {t["id"]: t for t in api.client.get("/api/brani").json()}
    assert WITH_SHEET not in tracks and tracks[MOVED]["ha_scheda"]
    assert api.client.get(f"/api/schede/{MOVED}").json()["file"] == MOVED_PATH
    assert not (paths.sheets / f"{WITH_SHEET}.json").exists()
    assert api.client.get("/api/playlist/stealth").json()["brani"] == [MOVED]


def test_track_moved_while_app_was_closed_is_relinked_at_start(
    paths: Paths, tmp_path: Path
) -> None:
    # nessun indice: la prima scansione riconosce il brano dalla scheda (durata e titolo)
    move(paths, "Album/Con scheda.wav", "Nuova cartella/Con scheda.wav")
    harness: Iterator[Harness] = make_harness(paths, tmp_path)
    api = next(harness)
    try:
        saved = json.loads((paths.sheets / "nuova-cartella-con-scheda.json").read_text())
        assert saved["file"] == "Nuova cartella/Con scheda.wav"
        assert api.client.get("/api/schede/nuova-cartella-con-scheda").status_code == 200
    finally:
        harness.close()


def test_scan_writes_the_track_index(api: Harness, paths: Paths) -> None:
    index = json.loads(paths.track_index.read_text())
    assert index[WITH_SHEET]["percorso"] == "Album/Con scheda.wav"


def test_moved_favorite_stays_a_favorite(api: Harness, paths: Paths) -> None:
    api.client.put(f"/api/preferiti/{WITH_SHEET}")
    move(paths, "Album/Con scheda.wav", MOVED_PATH)

    api.client.post("/api/libreria/scansiona")

    assert api.client.get("/api/preferiti").json() == [MOVED]

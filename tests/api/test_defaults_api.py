from __future__ import annotations

import json
from pathlib import Path

from lettore.config import Paths
from lettore.domain.defaults import Defaults
from lettore.engine import protocol as p
from tests.api.conftest import WITH_SHEET, WITHOUT_SHEET, Harness, make_harness


def _put(api: Harness, **changes: object) -> dict[str, object]:
    body = {**Defaults().model_dump(), **changes}
    response = api.client.put("/api/predefiniti", json=body)
    assert response.status_code == 200, response.text
    return response.json()


def test_defaults_start_from_the_built_in_values(api: Harness) -> None:
    assert api.client.get("/api/predefiniti").json() == {
        "dissolvenza_brani_ms": 3000,
        "musica_sotto_colpi": 0.5,
        "soglia_colpo_s": 10,
        "volume_soundboard": 1.0,
        "salto_schede_nuove_ms": 1000,
    }


def test_defaults_are_saved_next_to_the_playlists(api: Harness, paths: Paths) -> None:
    assert _put(api, dissolvenza_brani_ms=1500)["dissolvenza_brani_ms"] == 1500

    saved = json.loads(paths.defaults.read_text())
    assert saved["dissolvenza_brani_ms"] == 1500
    assert paths.defaults.parent == paths.playlists.parent


def test_defaults_out_of_range_are_refused(api: Harness) -> None:
    body = {**Defaults().model_dump(), "musica_sotto_colpi": 2}
    assert api.client.put("/api/predefiniti", json=body).status_code == 422
    assert api.client.get("/api/predefiniti").json()["musica_sotto_colpi"] == 0.5


def test_track_change_uses_the_crossfade_of_the_defaults(api: Harness) -> None:
    _put(api, dissolvenza_brani_ms=1500)
    api.act("suona-brano", {"id": WITHOUT_SHEET})
    api.wait(lambda s: s["trasporto"] == "caricamento")
    api.emit(p.Loaded(0, 144_000, 48_000))
    api.wait(lambda s: s["trasporto"] == "suona")

    api.act("sezione-brano", {"id": WITH_SHEET, "indice": 2})
    api.wait(lambda s: s["passaggio"] is not None)
    api.emit(p.Loaded(1, 192_000, 48_000))
    api.wait(lambda s: s["passaggio"] is None)

    assert api.engine.sent[-2:] == [p.Stop(0, 1500), p.Play(1, 72_000, 1500)]


def test_new_sheet_takes_the_jump_fade_of_the_defaults(api: Harness) -> None:
    _put(api, salto_schede_nuove_ms=400)

    sheet = api.client.get(f"/api/schede/{WITHOUT_SHEET}/nuova").json()

    assert sheet["dissolvenze_ms"]["salto"] == 400


def test_soundboard_volume_is_remembered_at_the_next_start(paths: Paths, tmp_path: Path) -> None:
    for api in make_harness(paths, tmp_path):
        api.client.post("/api/soundboard/volume", json={"volume": 0.5})
        assert api.client.get("/api/predefiniti").json()["volume_soundboard"] == 0.5

    for api in make_harness(paths, tmp_path):
        assert api.state()["soundboard"]["volume"] == 0.5
        assert p.SbVolume(0.25, 50) in api.engine.sent


def test_saving_the_defaults_keeps_the_remembered_soundboard_volume(api: Harness) -> None:
    api.client.post("/api/soundboard/volume", json={"volume": 0.5})

    # the settings page still holds the volume it read when it opened
    saved = _put(api, dissolvenza_brani_ms=2000, volume_soundboard=1.0)

    assert saved["volume_soundboard"] == 0.5
    assert api.client.get("/api/predefiniti").json()["dissolvenza_brani_ms"] == 2000

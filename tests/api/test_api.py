from __future__ import annotations

import json
import logging
from collections.abc import Iterator
from dataclasses import replace
from pathlib import Path
from typing import Any

import pytest

from lettore.analysis.cascade_map import CascadeMap
from lettore.analysis.tempo_map import Suspect
from lettore.config import Paths
from lettore.domain.director import Click
from lettore.domain.grid import bar_index_at, bar_start_s
from lettore.domain.sheet import Grid, Section, Sheet
from lettore.engine import protocol as p
from lettore.storage.json_repositories import JsonClickRepository
from lettore.version import VERSION
from tests.analysis.test_cli import write_click_track
from tests.api.conftest import SHEET, WITH_SHEET, WITHOUT_SHEET, Harness, make_harness, write_wav


def test_brani_lists_library_with_sheet_flag(api: Harness) -> None:
    tracks = api.client.get("/api/brani").json()

    assert [(t["id"], t["ha_scheda"]) for t in tracks] == [
        (WITH_SHEET, True),
        (WITHOUT_SHEET, False),
    ]
    assert tracks[0]["titolo"] == "Con scheda" and tracks[0]["durata_s"] == pytest.approx(4.0)


def test_brani_lists_section_names_in_order(api: Harness) -> None:
    tracks = {t["id"]: t for t in api.client.get("/api/brani").json()}

    assert tracks[WITH_SHEET]["sezioni"] == ["INTRO", "A", "B"]
    assert tracks[WITHOUT_SHEET]["sezioni"] == []


def test_brani_lists_end_section_when_end_marker_leaves_a_tail(api: Harness, paths: Paths) -> None:
    (paths.sheets / f"{WITH_SHEET}.json").write_text(json.dumps({**SHEET, "fine_s": 3.5}))

    tracks = {t["id"]: t for t in api.client.get("/api/brani").json()}

    assert tracks[WITH_SHEET]["sezioni"] == ["INTRO", "A", "B", "END"]


def test_brani_treats_unreadable_sheet_as_missing_like_schede(api: Harness, paths: Paths) -> None:
    (paths.sheets / f"{WITH_SHEET}.json").write_text(json.dumps({**SHEET, "sezioni": []}))

    tracks = {t["id"]: t for t in api.client.get("/api/brani").json()}

    assert (tracks[WITH_SHEET]["ha_scheda"], tracks[WITH_SHEET]["sezioni"]) == (False, [])
    assert api.client.get(f"/api/schede/{WITH_SHEET}").status_code == 404


def test_brani_search_matches_title_artist_album_case_insensitive(api: Harness) -> None:
    found = api.client.get("/api/brani", params={"q": "SENZA"}).json()

    assert [t["id"] for t in found] == [WITHOUT_SHEET]


def test_scansiona_finds_new_files(api: Harness, paths: Paths) -> None:
    write_wav(paths.library / "Nuovo.wav", 1.0)

    response = api.client.post("/api/libreria/scansiona")

    assert response.status_code == 200 and response.json()["brani"] == 3
    assert "nuovo" in [t["id"] for t in api.client.get("/api/brani").json()]


def test_forma_onda_returns_peaks(api: Harness) -> None:
    data = api.client.get(f"/api/brani/{WITH_SHEET}/forma-onda").json()

    assert data["punti_al_secondo"] == 100
    assert len(data["picchi"]) == pytest.approx(400, abs=2)


def test_forma_onda_fine_resolution_on_request(api: Harness) -> None:
    coarse = api.client.get(f"/api/brani/{WITH_SHEET}/forma-onda").json()
    fine = api.client.get(f"/api/brani/{WITH_SHEET}/forma-onda?punti=1000").json()
    again = api.client.get(f"/api/brani/{WITH_SHEET}/forma-onda").json()

    assert fine["punti_al_secondo"] == 1000
    assert len(fine["picchi"]) == pytest.approx(4000, abs=20)
    assert again == coarse


def test_forma_onda_rejects_unknown_resolution(api: Harness) -> None:
    assert api.client.get(f"/api/brani/{WITH_SHEET}/forma-onda?punti=7").status_code == 422


def test_unknown_track_is_404(api: Harness) -> None:
    assert api.client.get("/api/brani/boh/forma-onda").status_code == 404
    assert api.client.post("/api/lettore/suona-brano", json={"id": "boh"}).status_code == 404


def test_play_track_converts_then_loads_and_plays(api: Harness, paths: Paths) -> None:
    api.act("suona-brano", {"id": WITHOUT_SHEET})
    api.wait(lambda s: s["trasporto"] == "caricamento")

    load = next(c for c in api.engine.sent if isinstance(c, p.Load))
    assert load.path == paths.cache / "48000" / f"{WITHOUT_SHEET}.wav" and load.path.exists()

    api.emit(p.Loaded(0, 144_000, 48_000))
    state = api.wait(lambda s: s["trasporto"] == "suona")
    assert state["brano"]["id"] == WITHOUT_SHEET and api.engine.sent[-1] == p.Play(0, 0, 20)

    api.emit(p.Position(0, 72_000))
    state = api.wait(lambda s: s["posizione_s"] == pytest.approx(1.5))
    assert [t["id"] for t in state["coda"]] == [WITHOUT_SHEET] and state["indice_coda"] == 0


def test_engine_loaded_event_is_logged_with_deck_and_duration(
    api: Harness, caplog: pytest.LogCaptureFixture
) -> None:
    caplog.set_level(logging.INFO, logger="lettore.api.service")
    api.act("suona-brano", {"id": WITHOUT_SHEET})
    api.wait(lambda s: s["trasporto"] == "caricamento")

    api.emit(p.Loaded(0, 144_000, 48_000))
    api.wait(lambda s: s["trasporto"] == "suona")

    [record] = [r for r in caplog.records if "caricato" in r.getMessage()]
    assert record.levelno == logging.INFO
    assert "deck 0" in record.getMessage() and "3.0 s" in record.getMessage()


def test_engine_load_error_is_logged_as_a_warning(
    api: Harness, caplog: pytest.LogCaptureFixture
) -> None:
    caplog.set_level(logging.INFO, logger="lettore.api.service")
    api.act("suona-brano", {"id": WITHOUT_SHEET})
    api.wait(lambda s: s["trasporto"] == "caricamento")

    api.emit(p.LoadFailed(0))
    api.wait(lambda s: s["trasporto"] != "caricamento")

    [record] = [r for r in caplog.records if "carica" in r.getMessage()]
    assert record.levelno == logging.WARNING
    assert "deck 0" in record.getMessage()


def start_adaptive(api: Harness) -> None:
    api.act("modalita", {"modalita": "adaptive"})
    api.act("suona-brano", {"id": WITH_SHEET})
    api.wait(lambda s: s["trasporto"] == "caricamento")
    api.emit(p.Loaded(0, 192_000, 48_000))
    api.wait(lambda s: s["trasporto"] == "suona")


def test_adaptive_state_lists_sections_and_current_bar(api: Harness) -> None:
    start_adaptive(api)
    api.emit(p.Position(0, 60_000))  # 1,25 s: battuta 1, sezione A

    state = api.wait(lambda s: s["sezione"] == 1)

    assert state["adaptive_attivo"] and state["battuta"] == 1
    assert state["griglia"] == {
        "prima_battuta_s": 0.0,
        "marcatori": [{"battuta": 0, "bpm": 240.0, "battiti": 4, "graduale": False}],
    }
    assert [(s["nome"], s["pre_s"], s["inizio_s"], s["fine_s"]) for s in state["sezioni"]] == [
        ("INTRO", 0.0, 0.0, 1.0),
        ("A", 1.0, 1.0, 1.5),
        ("B", 1.5, 2.0, 4.0),
    ]


def test_section_click_sends_jump_and_shows_pending(api: Harness) -> None:
    start_adaptive(api)
    api.emit(p.Position(0, 60_000))
    api.wait(lambda s: s["sezione"] == 1)

    api.act("sezione", {"indice": 2})

    assert api.engine.sent[-1] == p.JumpOnBar(0, 72_000, 1000, 96_000, 192_000)
    api.emit(p.Pending(0, 96_000))
    state = api.wait(lambda s: (s["in_attesa"] or {}).get("al_secondo") is not None)
    assert state["in_attesa"] == {"sezione": 2, "al_secondo": 2.0}

    api.emit(p.Jumped(0, 96_000, 72_000))
    state = api.wait(lambda s: s["in_attesa"] is None)
    assert state["sezione"] == 2


def test_arrows_choose_next_or_previous_section_now_or_at_the_end_of_the_loop(
    api: Harness,
) -> None:
    start_adaptive(api)
    api.emit(p.Position(0, 60_000))
    api.wait(lambda s: s["sezione"] == 1)

    api.act("sezione-successiva", {"quando": "fine"})
    # A va in loop da 1,0 a 1,5 s: «a fine giro» aspetta 72_000
    assert api.engine.sent[-1] == p.JumpOnBar(0, 72_000, 1000, 96_000, 192_000, 72_000)

    api.act("sezione-successiva")
    assert api.engine.sent[-1] == p.JumpOnBar(0, 72_000, 1000, 96_000, 192_000, 0)

    api.act("sezione-precedente", {"quando": "giro"})
    assert api.engine.sent[-1] == p.JumpOnBar(0, 0, 1000, 0, 0, 0)


def test_a_section_click_waits_for_the_end_or_for_the_turn_like_the_arrows(
    api: Harness,
) -> None:
    start_adaptive(api)
    api.emit(p.Position(0, 60_000))
    api.wait(lambda s: s["sezione"] == 1)

    # clic semplice: alla fine del giro di loop di A, come →
    api.act("sezione", {"indice": 2, "quando": "fine"})
    assert api.engine.sent[-1] == p.JumpOnBar(0, 72_000, 1000, 96_000, 192_000, 72_000)

    # Maiusc+clic: al prossimo giro di battute, come Maiusc+→
    api.act("sezione", {"indice": 2, "quando": "giro"})
    assert api.engine.sent[-1] == p.JumpOnBar(0, 72_000, 1000, 96_000, 192_000, 0)

    # dalla lista, sul brano che suona, vale lo stesso
    track_id = api.client.get("/api/lettore").json()["brano"]["id"]
    api.act("sezione-brano", {"id": track_id, "indice": 2, "quando": "fine"})
    assert api.engine.sent[-1] == p.JumpOnBar(0, 72_000, 1000, 96_000, 192_000, 72_000)


def test_arrows_reject_an_unknown_moment(api: Harness) -> None:
    response = api.client.post("/api/lettore/sezione-successiva", json={"quando": "dopo"})

    assert response.status_code == 422


def test_track_section_shows_handover_until_the_other_deck_plays(api: Harness) -> None:
    api.act("suona-brano", {"id": WITHOUT_SHEET})
    api.wait(lambda s: s["trasporto"] == "caricamento")
    api.emit(p.Loaded(0, 144_000, 48_000))
    api.wait(lambda s: s["trasporto"] == "suona")

    api.act("sezione-brano", {"id": WITH_SHEET, "indice": 2})

    state = api.wait(lambda s: s["passaggio"] is not None)
    assert state["passaggio"] == {
        "brano": WITH_SHEET,
        "sezione": 2,
        "caricato": False,
        "titolo": "Con scheda",
        "nome_sezione": "B",
        "al_secondo": None,  # il brano che suona non ha griglia: si passa appena caricato
    }
    assert state["modalita"] == "adaptive" and state["brano"]["id"] == WITHOUT_SHEET

    api.emit(p.Loaded(1, 192_000, 48_000))
    state = api.wait(lambda s: s["passaggio"] is None)
    assert state["brano"]["id"] == WITH_SHEET and state["sezione"] == 2
    assert api.engine.sent[-2:] == [p.Stop(0, 3000), p.Play(1, 72_000, 3000)]


def test_handover_from_a_track_with_grid_shows_its_boundary_and_can_go_now(
    api: Harness,
) -> None:
    other = {**SHEET, "file": "Album/Senza scheda.wav", "titolo": "Senza scheda"}
    assert api.client.put(f"/api/schede/{WITHOUT_SHEET}", json=other).status_code == 200
    start_adaptive(api)
    api.emit(p.Position(0, 60_000))  # 1,25 s in A (1-1,5 s, loop): la fine del giro a 1,5 s
    api.wait(lambda s: s["sezione"] == 1)

    api.act("sezione-brano", {"id": WITHOUT_SHEET, "indice": 2, "quando": "fine"})
    state = api.wait(lambda s: s["passaggio"] is not None)
    assert state["passaggio"]["al_secondo"] == 1.5
    assert state["passaggio"]["nome_sezione"] == "B"

    # Maiusc+Mod+clic: subito, appena il brano è caricato
    api.act("sezione-brano", {"id": WITHOUT_SHEET, "indice": 2, "quando": "subito"})
    assert api.wait(lambda s: s["passaggio"] is not None)["passaggio"]["al_secondo"] is None
    api.emit(p.Loaded(1, 192_000, 48_000))
    state = api.wait(lambda s: s["passaggio"] is None)
    assert state["brano"]["id"] == WITHOUT_SHEET and state["sezione"] == 2


def test_section_now_jumps_at_once(api: Harness) -> None:
    start_adaptive(api)
    api.emit(p.Position(0, 60_000))
    api.wait(lambda s: s["sezione"] == 1)

    api.act("sezione-successiva", {"quando": "subito"})

    assert api.engine.sent[-1] == p.Play(0, 72_000, 1000)
    assert api.wait(lambda s: s["sezione"] == 2)["in_attesa"] is None


def test_play_from_a_point_starts_the_stopped_player_in_adaptive_at_the_rounded_sample(
    api: Harness,
) -> None:
    api.act("suona-da", {"id": WITH_SHEET, "secondi": 2.5504166})

    state = api.wait(lambda s: s["trasporto"] == "caricamento")
    assert state["modalita"] == "adaptive" and state["brano"]["id"] == WITH_SHEET

    api.emit(p.Loaded(0, 192_000, 48_000))
    state = api.wait(lambda s: s["trasporto"] == "suona")
    # 2,5504166 s = 122_419,9968 campioni: il motore riceve il campione tondo, nella sezione B
    assert api.engine.sent[-2:] == [p.SetLoop(0, 96_000, 192_000), p.Play(0, 122_420, 20)]
    assert state["sezione"] == 2 and state["modalita"] == "adaptive"


def test_play_from_a_point_on_the_playing_plain_track_switches_mode_and_seeks(api: Harness) -> None:
    api.act("modalita", {"modalita": "plain"})
    api.act("suona-brano", {"id": WITH_SHEET})
    api.wait(lambda s: s["trasporto"] == "caricamento")
    api.emit(p.Loaded(0, 192_000, 48_000))
    api.wait(lambda s: s["trasporto"] == "suona")

    api.act("suona-da", {"id": WITH_SHEET, "secondi": 1.25})

    state = api.wait(lambda s: s["modalita"] == "adaptive")
    assert api.engine.sent[-2:] == [p.SetLoop(0, 48_000, 72_000), p.Play(0, 60_000, 30)]
    assert state["trasporto"] == "suona"


def test_play_from_a_point_on_the_paused_track_plays_from_there(api: Harness) -> None:
    start_adaptive(api)
    api.act("pausa")
    api.wait(lambda s: s["trasporto"] == "pausa")

    api.act("suona-da", {"id": WITH_SHEET, "secondi": 3.0})

    state = api.wait(lambda s: s["trasporto"] == "suona")
    assert api.engine.sent[-1] == p.Play(0, 144_000, 20) and state["sezione"] == 2


def test_play_from_a_point_loads_the_editor_track_when_another_one_plays(api: Harness) -> None:
    api.act("suona-brano", {"id": WITHOUT_SHEET})
    api.wait(lambda s: s["trasporto"] == "caricamento")
    api.emit(p.Loaded(0, 144_000, 48_000))
    api.wait(lambda s: s["trasporto"] == "suona")

    api.act("suona-da", {"id": WITH_SHEET, "secondi": 1.25})
    state = api.wait(lambda s: s["passaggio"] is not None)
    assert state["passaggio"]["brano"] == WITH_SHEET

    api.emit(p.Loaded(1, 192_000, 48_000))
    state = api.wait(lambda s: s["passaggio"] is None)
    assert state["brano"]["id"] == WITH_SHEET and state["modalita"] == "adaptive"
    assert api.engine.sent[-2:] == [p.Stop(0, 3000), p.Play(1, 60_000, 3000)]


def test_play_from_a_point_rejects_unknown_track_and_negative_seconds(api: Harness) -> None:
    post = api.client.post
    assert post("/api/lettore/suona-da", json={"id": "boh", "secondi": 1}).status_code == 404
    assert post("/api/lettore/suona-da", json={"id": WITH_SHEET, "secondi": -1}).status_code == 422


def test_track_section_rejects_unknown_track_and_negative_index(api: Harness) -> None:
    post = api.client.post
    assert post("/api/lettore/sezione-brano", json={"id": "boh", "indice": 0}).status_code == 404
    body = {"id": WITH_SHEET, "indice": -1}
    assert post("/api/lettore/sezione-brano", json=body).status_code == 422


def test_player_actions_map_to_engine_commands(api: Harness) -> None:
    start_adaptive(api)

    api.act("volume", {"volume": 0.5})
    api.act("muto", {"muto": True})
    api.act("posizione", {"secondi": 1.2})
    api.act("pausa")
    api.act("play")

    assert api.engine.sent[-6:] == [
        p.MasterVolume(0.25),
        p.Mute(True),
        p.SetLoop(0, 48_000, 72_000),
        p.Play(0, 57_600, 30),
        p.Pause(0),
        p.Resume(0),
    ]


def test_invalid_action_body_is_422_and_unknown_action_404(api: Harness) -> None:
    assert api.client.post("/api/lettore/volume", json={"volume": "forte"}).status_code == 422
    assert api.client.post("/api/lettore/modalita", json={"modalita": "boh"}).status_code == 422
    assert api.client.post("/api/lettore/vola", json={}).status_code == 404


def test_websocket_streams_state_changes(api: Harness) -> None:
    with api.client.websocket_connect("/ws") as ws:
        first = ws.receive_json()
        assert first["trasporto"] == "fermo"

        api.act("volume", {"volume": 0.3})

        update = ws.receive_json()
        while update["volume"] != pytest.approx(0.3):
            update = ws.receive_json()
        assert update["volume"] == pytest.approx(0.3)


def test_get_sheet_existing_missing_and_default(api: Harness) -> None:
    assert api.client.get(f"/api/schede/{WITH_SHEET}").json()["titolo"] == "Con scheda"
    assert api.client.get(f"/api/schede/{WITHOUT_SHEET}").status_code == 404

    default = api.client.get(f"/api/schede/{WITHOUT_SHEET}/nuova").json()
    assert default["file"] == "Album/Senza scheda.wav"
    assert [s["nome"] for s in default["sezioni"]] == ["INTRO"]


def test_put_sheet_validates_saves_logs_and_updates_player(api: Harness, paths: Paths) -> None:
    start_adaptive(api)
    invalid = {**SHEET, "fine_s": 99.0}
    assert api.client.put(f"/api/schede/{WITH_SHEET}", json=invalid).status_code == 422

    changed = {**SHEET, "griglia": {"bpm": 120.0, "prima_battuta_s": 0.0, "battiti_per_battuta": 4}}
    response = api.client.put(f"/api/schede/{WITH_SHEET}", json=changed)

    assert response.status_code == 200
    saved = json.loads((paths.sheets / f"{WITH_SHEET}.json").read_text())
    # una griglia in formato 1 si converte: un marcatore sulla battuta 0
    assert saved["versione_formato"] == 2 and saved["griglia"]["marcatori"][0]["bpm"] == 120.0
    log = api.client.get("/api/registro").json()
    assert log[0]["scheda"] == WITH_SHEET
    assert log[0]["prima"]["griglia"]["marcatori"][0]["bpm"] == 240.0
    api.wait(lambda s: s["griglia"]["marcatori"][0]["bpm"] == 120.0)
    assert p.SetGrid(0, 0, 96_000, 4) in api.engine.sent


def test_put_sheet_for_new_track_marks_it_as_having_one(api: Harness) -> None:
    sheet = api.client.get(f"/api/schede/{WITHOUT_SHEET}/nuova").json()

    assert api.client.put(f"/api/schede/{WITHOUT_SHEET}", json=sheet).status_code == 200

    tracks = {t["id"]: t for t in api.client.get("/api/brani").json()}
    assert tracks[WITHOUT_SHEET]["ha_scheda"]
    assert api.client.get("/api/registro").json()[0]["prima"] is None


def test_playlist_crud(api: Harness) -> None:
    created = api.client.post("/api/playlist", json={"nome": "Stealth", "brani": [WITH_SHEET]})
    assert created.status_code == 200
    playlist = created.json()
    assert playlist["id"] == "stealth"

    playlist["brani"].append(WITHOUT_SHEET)
    assert api.client.put("/api/playlist/stealth", json=playlist).status_code == 200
    assert api.client.get("/api/playlist/stealth").json()["brani"] == [WITH_SHEET, WITHOUT_SHEET]
    assert [x["id"] for x in api.client.get("/api/playlist").json()] == ["stealth"]

    assert api.client.delete("/api/playlist/stealth").status_code == 200
    assert api.client.get("/api/playlist/stealth").status_code == 404


def test_play_queue_and_next_track(api: Harness) -> None:
    api.act("suona-coda", {"ids": [WITHOUT_SHEET, WITH_SHEET], "indice": 0})
    api.wait(lambda s: s["trasporto"] == "caricamento")
    api.emit(p.Loaded(0, 144_000, 48_000))
    api.wait(lambda s: s["trasporto"] == "suona")

    api.act("successivo")
    api.wait(lambda s: any(isinstance(c, p.Load) and c.deck == 1 for c in api.engine.sent))
    api.emit(p.Loaded(1, 192_000, 48_000))

    state = api.wait(lambda s: s["brano"]["id"] == WITH_SHEET)
    assert state["indice_coda"] == 1


def test_engine_restart_stops_and_keeps_queue(api: Harness) -> None:
    api.act("suona-brano", {"id": WITHOUT_SHEET})
    api.emit(p.Loaded(0, 144_000, 48_000))
    api.wait(lambda s: s["trasporto"] == "suona")

    assert api.client.post("/api/motore/riavvia").status_code == 200

    state = api.wait(lambda s: s["trasporto"] == "fermo")
    assert api.engine.restarts == 1 and [t["id"] for t in state["coda"]] == [WITHOUT_SHEET]
    assert state["motore"]["stato"] == "attivo"


@pytest.fixture
def api_without_pd(paths: Paths, tmp_path: Path) -> Iterator[Harness]:
    yield from make_harness(paths, tmp_path, fail_start=True)


def test_missing_engine_is_reported_and_player_actions_rejected(api_without_pd: Harness) -> None:
    state = api_without_pd.state()

    assert state["motore"]["stato"] == "errore" and "Pd" in state["motore"]["messaggio"]
    assert api_without_pd.client.get("/api/brani").status_code == 200
    response = api_without_pd.client.post("/api/lettore/suona-brano", json={"id": WITHOUT_SHEET})
    assert response.status_code == 503


def test_analizza_returns_unsaved_draft_with_tempo_map_and_suspects(
    api: Harness, paths: Paths
) -> None:
    write_click_track(paths.library / "Clic.wav")
    api.client.post("/api/libreria/scansiona")

    result = api.client.post("/api/schede/clic/analizza").json()

    assert result["scheda"]["versione_formato"] == 2
    assert result["scheda"]["griglia"]["marcatori"][0]["bpm"] == pytest.approx(120.0, abs=0.1)
    assert all(set(s) == {"inizio_s", "fine_s", "tipo", "nota"} for s in result["sospetti"])
    assert not (paths.sheets / "clic.json").exists()


def test_analizza_a_span_changes_only_its_bars(api: Harness, paths: Paths) -> None:
    write_click_track(paths.library / "Clic.wav")
    api.client.post("/api/libreria/scansiona")
    # griglia della bozza un po' lenta: 118 BPM dal primo «uno» vero
    reference = {
        "prima_battuta_s": 0.25,
        "marcatori": [{"battuta": 0, "bpm": 118.0, "battiti": 4, "graduale": False}],
    }
    body = {"griglia": reference, "da_s": 10.0, "a_s": 30.0}

    result = api.client.post("/api/schede/clic/analizza", json=body).json()

    grid = Grid.model_validate(result["scheda"]["griglia"])
    before = Grid.model_validate(reference)
    start = _snap_bar(before, 10.0)
    # le battute prima del tratto restano dove erano; la sua prima segue la musica
    assert [bar_start_s(grid, n) for n in range(start)] == [
        bar_start_s(before, n) for n in range(start)
    ]
    assert any(m.bar >= start and m.bpm == pytest.approx(120.0, abs=0.3) for m in grid.markers)


def test_analizza_flags_sections_off_the_bars(api: Harness, paths: Paths) -> None:
    write_click_track(paths.library / "Clic.wav")
    api.client.post("/api/libreria/scansiona")
    reference = {
        "prima_battuta_s": 0.25,
        "marcatori": [{"battuta": 0, "bpm": 120.0, "battiti": 4, "graduale": False}],
    }
    sections = [
        {"nome": "INTRO", "inizio_s": 0.0, "pre_s": None, "a_fine": "loop"},
        {"nome": "A", "inizio_s": 8.6, "pre_s": None, "a_fine": "loop"},
    ]

    body = {"griglia": reference, "sezioni": sections}
    result = api.client.post("/api/schede/clic/analizza", json=body).json()

    # la cascata sposta le sezioni sulla griglia nuova: i sospetti guardano dove sono finite
    moved = result["scheda"]["sezioni"][1]["inizio_s"]
    assert [(s["tipo"], s["inizio_s"]) for s in result["sospetti"] if s["tipo"] == "sezione"] == [
        ("sezione", moved)
    ]


CASCADE_GRID = Grid.model_validate(
    {
        "prima_battuta_s": 0.5,
        "marcatori": [{"battuta": 0, "bpm": 100.0, "battiti": 4, "graduale": False}],
    }
)


def test_analizza_draft_comes_from_the_hypotheses(
    api: Harness, paths: Paths, monkeypatch: pytest.MonkeyPatch
) -> None:
    import lettore.api.app as app_module

    write_click_track(paths.library / "Clic.wav")
    api.client.post("/api/libreria/scansiona")
    seen: list[Path] = []

    def fake(track, path):  # type: ignore[no-untyped-def]
        seen.append(path)
        sheet = Sheet(
            file=track.path,
            title=track.title,
            duration_s=track.duration_s,
            end_s=track.duration_s,
            grid=CASCADE_GRID,
            sections=(Section(name="INTRO", start_s=0.0),),
        )
        return sheet, (Suspect(1.0, 2.0, "battiti", "da controllare"),)

    monkeypatch.setattr(app_module, "draft_with_hypotheses", fake)

    result = api.client.post("/api/schede/clic/analizza").json()

    assert len(seen) == 1
    assert result["scheda"]["griglia"]["marcatori"][0]["bpm"] == 100.0
    assert [x["nota"] for x in result["sospetti"]] == ["da controllare"]


@pytest.mark.parametrize(
    ("with_grid", "cascade"),
    [(True, "refine_cascade"), (False, "analyze_cascade")],
    ids=["griglia-utente-prudente", "senza-griglia-da-zero"],
)
def test_analizza_whole_track_with_sections_runs_the_cascade_on_them(
    api: Harness,
    paths: Paths,
    monkeypatch: pytest.MonkeyPatch,
    with_grid: bool,
    cascade: str,
) -> None:
    import lettore.api.app as app_module

    write_click_track(paths.library / "Clic.wav")
    api.client.post("/api/libreria/scansiona")
    seen: dict[str, Any] = {}

    def fake(y, reference, sections, *args, **kwargs):  # type: ignore[no-untyped-def]
        seen.update(reference=reference, sections=tuple(sections), samples=len(y))
        moved = tuple(x.model_copy(update={"start_s": x.start_s + 0.5}) for x in sections)
        return CascadeMap(CASCADE_GRID, moved, (Suspect(3.0, 4.0, "battiti", "dalla cascata"),))

    monkeypatch.setattr(app_module, cascade, fake)
    reference = {
        "prima_battuta_s": 0.25,
        "marcatori": [{"battuta": 0, "bpm": 120.0, "battiti": 4, "graduale": False}],
    }
    sections = [
        {"nome": "INTRO", "inizio_s": 0.0, "pre_s": None, "a_fine": "loop"},
        {
            "nome": "Ritornello",
            "inizio_s": 8.0,
            "pre_s": 6.0,
            "a_fine": "prosegui",
            "giro_battute": 2,
            "dissolvenza_ms": 40,
        },
    ]

    body = {"griglia": reference, "sezioni": sections} if with_grid else {"sezioni": sections}

    result = api.client.post("/api/schede/clic/analizza", json=body).json()

    # senza la griglia dell'utente si parte da quella della bozza
    assert seen["reference"] is not None and seen["samples"] > 0
    if with_grid:
        assert seen["reference"] == Grid.model_validate(reference)
    assert [x.name for x in seen["sections"]] == ["INTRO", "Ritornello"]
    assert result["scheda"]["griglia"]["marcatori"][0]["bpm"] == 100.0
    # le sezioni tornano spostate dalla cascata, con tutti i campi dell'utente
    assert result["scheda"]["sezioni"][1] == {
        "nome": "Ritornello",
        "inizio_s": 8.5,
        "pre_s": 6.0,
        "a_fine": "prosegui",
        "giro_battute": 2,
        "dissolvenza_ms": 40,
    }
    assert any(x["nota"] == "dalla cascata" for x in result["sospetti"])


def test_analizza_with_sections_keeps_names_and_fields_on_a_real_track(
    api: Harness, paths: Paths
) -> None:
    write_click_track(paths.library / "Clic.wav")
    api.client.post("/api/libreria/scansiona")
    sections = [
        {"nome": "INTRO", "inizio_s": 0.0, "pre_s": None, "a_fine": "loop"},
        {"nome": "Strofa", "inizio_s": 16.25, "a_fine": "prosegui", "giro_battute": 2},
    ]

    result = api.client.post("/api/schede/clic/analizza", json={"sezioni": sections}).json()

    saved = result["scheda"]["sezioni"]
    assert [(x["nome"], x["a_fine"]) for x in saved] == [("INTRO", "loop"), ("Strofa", "prosegui")]
    assert saved[1]["giro_battute"] == 2
    grid = Grid.model_validate(result["scheda"]["griglia"])
    assert all(m.bpm == pytest.approx(120.0, abs=0.5) for m in grid.markers)


def test_analizza_leaves_a_right_user_grid_and_its_sections_as_they_are(
    api: Harness, paths: Paths, monkeypatch: pytest.MonkeyPatch
) -> None:
    import lettore.api.app as app_module

    write_click_track(paths.library / "Clic.wav")
    api.client.post("/api/libreria/scansiona")

    def forbidden(*args, **kwargs):  # type: ignore[no-untyped-def]
        raise AssertionError("la griglia dell'utente non si rifà da zero")

    monkeypatch.setattr(app_module, "analyze_cascade", forbidden)
    reference = {
        "prima_battuta_s": 0.25,
        "marcatori": [{"battuta": 0, "bpm": 120.0, "battiti": 4, "graduale": False}],
    }
    sections = [
        {"nome": "INTRO", "inizio_s": 0.0, "pre_s": None, "a_fine": "loop"},
        {"nome": "Strofa", "inizio_s": 16.25, "pre_s": None, "a_fine": "prosegui"},
    ]

    result = api.client.post(
        "/api/schede/clic/analizza", json={"griglia": reference, "sezioni": sections}
    ).json()

    assert Grid.model_validate(result["scheda"]["griglia"]) == Grid.model_validate(reference)
    assert [x["inizio_s"] for x in result["scheda"]["sezioni"]] == [0.0, 16.25]


def test_analizza_a_span_with_sections_keeps_the_tempo_map(
    api: Harness, paths: Paths, monkeypatch: pytest.MonkeyPatch
) -> None:
    import lettore.api.app as app_module

    write_click_track(paths.library / "Clic.wav")
    api.client.post("/api/libreria/scansiona")

    def forbidden(*args, **kwargs):  # type: ignore[no-untyped-def]
        raise AssertionError("un tratto non passa dalla cascata")

    monkeypatch.setattr(app_module, "analyze_cascade", forbidden)
    reference = {
        "prima_battuta_s": 0.25,
        "marcatori": [{"battuta": 0, "bpm": 118.0, "battiti": 4, "graduale": False}],
    }
    sections = [{"nome": "INTRO", "inizio_s": 0.0, "pre_s": None, "a_fine": "loop"}]
    body = {"griglia": reference, "sezioni": sections, "da_s": 10.0, "a_s": 30.0}

    result = api.client.post("/api/schede/clic/analizza", json=body).json()

    grid = Grid.model_validate(result["scheda"]["griglia"])
    assert any(m.bpm == pytest.approx(120.0, abs=0.3) for m in grid.markers)


@pytest.mark.parametrize(
    "body",
    [{"da_s": 30.0, "a_s": 10.0}, {"da_s": 10.0}, {"da_s": 10.0, "a_s": 10.5}],
    ids=["rovesciato", "senza-fine", "meno-di-una-battuta"],
)
def test_analizza_refuses_a_bad_span(api: Harness, paths: Paths, body: dict[str, float]) -> None:
    write_click_track(paths.library / "Clic.wav")
    api.client.post("/api/libreria/scansiona")
    reference = {
        "prima_battuta_s": 0.25,
        "marcatori": [{"battuta": 0, "bpm": 120.0, "battiti": 4, "graduale": False}],
    }

    response = api.client.post("/api/schede/clic/analizza", json={"griglia": reference, **body})

    assert response.status_code == 422


def test_analizza_reuses_cached_analysis_until_the_file_changes(
    api: Harness, paths: Paths, monkeypatch: pytest.MonkeyPatch
) -> None:
    import lettore.api.app as app_module

    write_click_track(paths.library / "Clic.wav")
    api.client.post("/api/libreria/scansiona")
    calls: list[Path] = []
    real = app_module.draft_with_hypotheses

    def counting(track, path):  # type: ignore[no-untyped-def]
        calls.append(path)
        return real(track, path)

    monkeypatch.setattr(app_module, "draft_with_hypotheses", counting)

    first = api.client.post("/api/schede/clic/analizza").json()
    second = api.client.post("/api/schede/clic/analizza").json()
    assert (len(calls), second) == (1, first)

    write_click_track(paths.library / "Clic.wav")  # file riscritto: più nuovo dell'analisi
    api.client.post("/api/schede/clic/analizza")
    assert len(calls) == 2


def _snap_bar(grid: Grid, t: float) -> int:
    n = bar_index_at(grid, t)
    return n if t - bar_start_s(grid, n) <= bar_start_s(grid, n + 1) - t else n + 1


def test_audio_lost_is_reported_and_recovery_clears_it(api: Harness) -> None:
    api.emit(p.AudioLost("audio device not responding - closing audio."))

    state = api.wait(lambda s: s["motore"]["stato"] == "errore")
    assert "audio" in state["motore"]["messaggio"].lower()

    api.emit(p.AudioRecovered("successfully reopened audio device"))
    api.wait(lambda s: s["motore"]["stato"] == "attivo")


def test_engine_restart_after_audio_lost_stops_the_live_engine_first(api: Harness) -> None:
    api.emit(p.AudioLost("audio device not responding - closing audio."))
    api.wait(lambda s: s["motore"]["stato"] == "errore")

    assert api.client.post("/api/motore/riavvia").status_code == 200

    state = api.state()
    assert state["motore"]["stato"] == "attivo", state["motore"]["messaggio"]
    assert api.engine.restarts == 1


def test_shutdown_after_audio_lost_stops_the_engine(paths: Paths, tmp_path: Path) -> None:
    harness = make_harness(paths, tmp_path)
    api = next(harness)
    api.emit(p.AudioLost("audio device not responding - closing audio."))
    api.wait(lambda s: s["motore"]["stato"] == "errore")

    with pytest.raises(StopIteration):
        next(harness)

    assert not api.engine.started


def test_cartelle_reports_the_folders_in_use(api: Harness, paths: Paths) -> None:
    folders = api.client.get("/api/cartelle").json()

    assert folders == {"libreria": str(paths.library), "cartella_dati": str(paths.sheets.parent)}


def test_command_that_raises_reports_error_and_next_command_works(
    api: Harness, monkeypatch: pytest.MonkeyPatch
) -> None:
    async def broken_send(*commands: p.Command) -> None:
        raise RuntimeError("guasto di prova")

    monkeypatch.setattr(api.engine, "send", broken_send)
    response = api.client.post("/api/lettore/volume", json={"volume": 0.5})

    assert response.status_code == 500 and "guasto di prova" in response.json()["detail"]
    assert "guasto di prova" in api.state()["errore"]

    monkeypatch.undo()
    api.act("volume", {"volume": 0.4})
    assert api.engine.sent[-1] == p.MasterVolume(pytest.approx(0.16))


def test_load_with_path_pd_cannot_read_acts_like_load_failed(paths: Paths, tmp_path: Path) -> None:
    paths = replace(paths, cache=tmp_path / "a\ncapo")
    for api in make_harness(paths, tmp_path):
        api.act("suona-brano", {"id": WITHOUT_SHEET})

        state = api.wait(lambda s: s["errore"] is not None)
        assert state["trasporto"] == "fermo" and "non si carica" in state["errore"]
        assert not any(isinstance(c, p.Load) for c in api.engine.sent)


def test_clic_changes_engine_state_and_saved_settings(api: Harness, paths: Paths) -> None:
    assert api.state()["clic"] == {"acceso": False, "volume": 0.5, "suono": "legno"}
    # all'avvio il motore riceve il clic salvato (qui i default)
    assert p.ClickOn(False) in api.engine.sent

    state = api.act("clic", {"acceso": True})
    assert state["clic"] == {"acceso": True, "volume": 0.5, "suono": "legno"}
    state = api.act("clic", {"volume": 0.8, "suono": "hihat"})
    assert state["clic"] == {"acceso": True, "volume": 0.8, "suono": "hihat"}

    assert api.engine.sent[-3:] == [
        p.ClickOn(True),
        p.ClickVolume(0.8 * 0.8),
        p.ClickSound("hihat"),
    ]
    saved = json.loads(paths.click.read_text())
    assert saved == {"acceso": True, "volume": 0.8, "suono": "hihat"}


def test_clic_rejects_unknown_sound_and_bad_volume(api: Harness) -> None:
    post = api.client.post
    assert post("/api/lettore/clic", json={"suono": "campanaccio"}).status_code == 422
    assert post("/api/lettore/clic", json={"volume": 2}).status_code == 422


def test_saved_clic_is_sent_when_the_engine_starts_and_restarts(
    paths: Paths, tmp_path: Path
) -> None:
    JsonClickRepository(paths.click).save(Click(True, 1.0, "bip"))
    for api in make_harness(paths, tmp_path):
        assert api.state()["clic"] == {"acceso": True, "volume": 1.0, "suono": "bip"}
        assert api.engine.sent[:3] == [p.ClickOn(True), p.ClickVolume(1.0), p.ClickSound("bip")]
        api.engine.sent.clear()
        assert api.client.post("/api/motore/riavvia").status_code == 200
        assert api.engine.sent[:3] == [p.ClickOn(True), p.ClickVolume(1.0), p.ClickSound("bip")]


def test_griglia_prova_sends_the_draft_grid_without_saving(api: Harness, paths: Paths) -> None:
    start_adaptive(api)
    draft = {"bpm": 120.0, "prima_battuta_s": 0.5, "battiti_per_battuta": 3}

    api.act("griglia-prova", {"id": WITH_SHEET, "griglia": draft})
    assert api.engine.sent[-1] == p.SetGrid(0, 24_000, 72_000, 3)
    api.act("griglia-prova", {"id": WITH_SHEET, "griglia": None})
    assert api.engine.sent[-1] == p.SetGrid(0, 0, 0)

    saved = json.loads((paths.sheets / f"{WITH_SHEET}.json").read_text())
    assert saved["griglia"]["bpm"] == 240.0
    body = {"id": WITH_SHEET, "griglia": {**draft, "bpm": 0}}
    assert api.client.post("/api/lettore/griglia-prova", json=body).status_code == 422


def test_dissolvenza_al_volo_changes_the_jump_fade_until_reset(api: Harness) -> None:
    start_adaptive(api)
    assert api.state()["dissolvenza"] == "brano"

    assert api.act("dissolvenza", {"modalita": "netto"})["dissolvenza"] == "netto"
    api.act("sezione", {"indice": 2})
    jump = api.engine.sent[-1]
    assert isinstance(jump, p.JumpOnBar) and jump.fade_ms == 10

    assert api.act("dissolvenza", {"modalita": "brano"})["dissolvenza"] == "brano"
    assert api.client.post("/api/lettore/dissolvenza", json={"modalita": "boh"}).status_code == 422


def test_sheet_with_markers_is_saved_and_shown_in_the_player_state(
    api: Harness, paths: Paths
) -> None:
    start_adaptive(api)
    grid = {
        "prima_battuta_s": 0.0,
        "marcatori": [
            {"battuta": 0, "bpm": 120.0, "battiti": 4, "graduale": False},
            {"battuta": 2, "bpm": 90.0, "battiti": 3, "graduale": False},
        ],
    }
    response = api.client.put(f"/api/schede/{WITH_SHEET}", json={**SHEET, "griglia": grid})

    assert response.status_code == 200, response.text
    saved = json.loads((paths.sheets / f"{WITH_SHEET}.json").read_text())
    assert saved["griglia"] == grid
    state = api.wait(lambda s: s["griglia"]["marcatori"][0]["bpm"] == 120.0)
    assert state["griglia"] == grid


def test_api_reports_the_version(api: Harness) -> None:
    assert api.client.get("/api/versione").json() == {"versione": VERSION}

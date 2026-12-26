"""Al riavvio il lettore ritrova dov'era: brano, coda e posizione in pausa, modo e volume. Si
vede nell'effetto (GET /api/lettore dopo un riavvio simulato del servizio), non solo nel file."""

from __future__ import annotations

import json
import logging
import time
from collections.abc import Callable
from functools import partial
from pathlib import Path
from typing import Any

import pytest

from lettore.api import service as service_module
from lettore.config import Paths
from lettore.engine import protocol as p
from lettore.storage.repositories import Session
from tests.api.conftest import WITH_SHEET, WITHOUT_SHEET, Harness, make_harness

RATE = 48_000
WITH_SHEET_FRAMES = 4 * RATE
WITHOUT_SHEET_FRAMES = 3 * RATE


def write_session(paths: Paths, **fields: Any) -> None:
    paths.session.write_text(json.dumps({"versione": 1, **fields}))


def listen(api: Harness, frames: int) -> dict[str, Any]:
    """Il brano è in caricamento sul deck 0: il motore finto dice che è pronto."""
    api.wait(lambda s: s["trasporto"] == "caricamento")
    api.emit(p.Loaded(0, frames, RATE))
    return api.wait(lambda s: s["trasporto"] == "pausa")


def played(api: Harness) -> list[p.Play]:
    return [c for c in api.engine.sent if isinstance(c, p.Play)]


def has_sent(api: Harness, command: p.Command) -> bool:
    return command in api.engine.sent


def counting_saves(service: Any) -> list[Session]:
    """Le sessioni che il servizio scrive da adesso in poi."""
    writes: list[Session] = []
    real_save = service.session.save

    def save(session: Session) -> None:
        writes.append(session)
        real_save(session)

    service.session.save = save
    return writes


def poll(condition: Callable[[], bool], timeout: float = 5.0) -> None:
    deadline = time.monotonic() + timeout
    while not condition():
        assert time.monotonic() < deadline, "condizione non raggiunta"
        time.sleep(0.02)


def read_saved(path: Path) -> dict | None:
    """La sessione salvata, o None se manca o la si legge mentre il servizio la sostituisce: su
    Windows un file a metà di `os.replace` non si apre (PermissionError)."""
    try:
        return json.loads(path.read_text())
    except (FileNotFoundError, PermissionError, json.JSONDecodeError):
        return None


def poll_value(read: Callable[[], dict | None], timeout: float = 5.0) -> dict:
    deadline = time.monotonic() + timeout
    while (value := read()) is None:
        assert time.monotonic() < deadline, "valore non letto"
        time.sleep(0.02)
    return value


def test_the_next_start_finds_track_queue_position_and_volume_in_pause(
    paths: Paths, tmp_path: Path
) -> None:
    for api in make_harness(paths, tmp_path):
        api.act("suona-coda", {"ids": [WITH_SHEET, WITHOUT_SHEET], "indice": 1})
        api.wait(lambda s: s["trasporto"] == "caricamento")
        api.emit(p.Loaded(0, WITHOUT_SHEET_FRAMES, RATE))
        api.wait(lambda s: s["trasporto"] == "suona")
        api.emit(p.Position(0, round(1.2504166 * RATE)))
        api.wait(lambda s: s["posizione_s"] > 1.2)
        api.act("volume", {"volume": 0.4})

    for api in make_harness(paths, tmp_path):
        state = listen(api, WITHOUT_SHEET_FRAMES)

        assert state["brano"]["id"] == WITHOUT_SHEET
        assert state["posizione_s"] == pytest.approx(1.2504166, abs=1 / RATE)
        assert [item["id"] for item in state["coda"]] == [WITH_SHEET, WITHOUT_SHEET]
        assert state["indice_coda"] == 1
        assert state["volume"] == 0.4 and state["modalita"] == "plain"
        assert state["errore"] is None
        assert played(api) == []  # mai partire a suonare da solo


def test_play_after_the_resume_starts_from_the_saved_position(paths: Paths, tmp_path: Path) -> None:
    write_session(paths, coda=[WITH_SHEET, WITHOUT_SHEET], indice=0, posizione_s=3.2504166)

    for api in make_harness(paths, tmp_path):
        listen(api, WITH_SHEET_FRAMES)
        # la finestra del punto è già in memoria quando arriva Play
        assert p.Prepare(0, round(3.2504166 * RATE)) in api.engine.sent

        api.act("play")

        assert api.wait(lambda s: s["trasporto"] == "suona")["brano"]["id"] == WITH_SHEET
        assert played(api) == [p.Play(0, round(3.2504166 * RATE), 20)]


def test_the_position_is_restored_at_the_rate_of_the_engine_not_the_one_it_was_saved_at(
    paths: Paths, tmp_path: Path
) -> None:
    write_session(paths, coda=[WITH_SHEET], indice=0, posizione_s=3.2504166)
    paths.defaults.write_text(json.dumps({"qualita": "normale"}))  # 32000 Hz

    for api in make_harness(paths, tmp_path):
        api.wait(lambda s: s["trasporto"] == "caricamento")
        api.emit(p.Loaded(0, 4 * 32_000, 32_000))
        state = api.wait(lambda s: s["trasporto"] == "pausa")

        assert state["posizione_s"] == pytest.approx(3.2504166, abs=1 / 32_000)
        assert p.Prepare(0, round(3.2504166 * 32_000)) in api.engine.sent


def test_adaptive_resumes_in_the_section_of_the_saved_position(
    paths: Paths, tmp_path: Path
) -> None:
    for api in make_harness(paths, tmp_path):
        api.act("suona-coda", {"ids": [WITH_SHEET, WITHOUT_SHEET], "indice": 0})
        api.wait(lambda s: s["trasporto"] == "caricamento")
        api.emit(p.Loaded(0, WITH_SHEET_FRAMES, RATE))
        api.wait(lambda s: s["trasporto"] == "suona")
        api.act("modalita", {"modalita": "adaptive"})
        api.act("pausa")
        api.act("posizione", {"secondi": 2.5})
        api.wait(lambda s: s["posizione_s"] == 2.5)

    for api in make_harness(paths, tmp_path):
        state = listen(api, WITH_SHEET_FRAMES)

        assert state["modalita"] == "adaptive" and state["adaptive_attivo"]
        assert state["sezione"] == 2 and state["posizione_s"] == 2.5
        assert state["trasporto"] == "pausa" and played(api) == []
        assert p.SetLoop(0, 2 * RATE, 4 * RATE) in api.engine.sent  # il loop di B


def test_a_track_gone_from_the_library_is_skipped_and_the_queue_filtered(
    paths: Paths, tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    write_session(
        paths,
        coda=["album-sparito", WITH_SHEET, "altro-sparito", WITHOUT_SHEET],
        indice=2,
        posizione_s=1.5,
    )

    for api in make_harness(paths, tmp_path):
        state = listen(api, WITHOUT_SHEET_FRAMES)

        # il brano che c'era è sparito: si passa al primo che resta dopo, dall'inizio
        assert state["brano"]["id"] == WITHOUT_SHEET and state["posizione_s"] == 0.0
        assert [item["id"] for item in state["coda"]] == [WITH_SHEET, WITHOUT_SHEET]
        assert state["indice_coda"] == 1 and state["errore"] is None
        assert played(api) == []


def test_the_last_surviving_track_takes_over_when_none_is_left_after_the_lost_one(
    paths: Paths, tmp_path: Path
) -> None:
    write_session(paths, coda=[WITH_SHEET, "sparito"], indice=1, posizione_s=1.5)

    for api in make_harness(paths, tmp_path):
        state = listen(api, WITH_SHEET_FRAMES)

        assert state["brano"]["id"] == WITH_SHEET and state["posizione_s"] == 0.0
        assert [item["id"] for item in state["coda"]] == [WITH_SHEET] and state["indice_coda"] == 0


def test_a_queue_with_no_track_left_starts_empty_but_keeps_the_volume(
    paths: Paths, tmp_path: Path
) -> None:
    write_session(paths, coda=["sparito", "anche-questo"], indice=0, volume=0.3)

    for api in make_harness(paths, tmp_path):
        state = api.state()

        assert state["trasporto"] == "fermo" and state["brano"] is None
        assert state["coda"] == [] and state["errore"] is None
        assert state["volume"] == 0.3


def test_a_position_past_the_end_of_the_track_restarts_it(paths: Paths, tmp_path: Path) -> None:
    write_session(paths, coda=[WITH_SHEET], indice=0, posizione_s=900.0)

    for api in make_harness(paths, tmp_path):
        state = listen(api, WITH_SHEET_FRAMES)

        assert state["posizione_s"] == 0.0


def test_a_saved_index_outside_the_queue_resumes_from_the_first_track(
    paths: Paths, tmp_path: Path
) -> None:
    write_session(paths, coda=[WITH_SHEET, WITHOUT_SHEET], indice=-1, posizione_s=2.0)

    for api in make_harness(paths, tmp_path):
        state = listen(api, WITH_SHEET_FRAMES)

        assert state["brano"]["id"] == WITH_SHEET and state["indice_coda"] == 0


@pytest.mark.parametrize(
    "content",
    ["{non è json", '{"versione": 0, "coda": ["x"]}', '{"versione": 7, "coda": ["x"]}'],
)
def test_a_corrupt_or_old_session_is_ignored_with_a_warning(
    paths: Paths, tmp_path: Path, content: str, caplog: pytest.LogCaptureFixture
) -> None:
    paths.session.write_text(content)

    with caplog.at_level(logging.WARNING):
        for api in make_harness(paths, tmp_path):
            state = api.state()

            assert state["trasporto"] == "fermo" and state["brano"] is None
            assert state["coda"] == [] and state["volume"] == 1.0 and state["errore"] is None

    assert any("sessione" in r.message for r in caplog.records)


def test_the_volume_is_back_at_once_without_waiting_for_the_library(
    paths: Paths, tmp_path: Path
) -> None:
    write_session(paths, coda=[WITH_SHEET], indice=0, volume=0.4)

    for api in make_harness(paths, tmp_path, wait_library=False):
        assert api.state()["volume"] == 0.4
        poll(partial(has_sent, api, p.MasterVolume(0.4 * 0.4)))


def test_nothing_is_saved_while_the_engine_never_started(paths: Paths, tmp_path: Path) -> None:
    write_session(paths, coda=[WITH_SHEET], indice=0, posizione_s=2.0, volume=0.4)
    before = paths.session.read_text()

    for api in make_harness(paths, tmp_path, fail_start=True):
        api.wait(lambda s: s["motore"]["stato"] == "errore")

    # lo stato vuoto di questa esecuzione non cancella quello di prima
    assert paths.session.read_text() == before


def test_the_session_is_saved_while_it_plays_and_only_when_it_changes(
    paths: Paths, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(service_module, "SESSION_SAVE_S", 0.02)
    for api in make_harness(paths, tmp_path):
        service = api.client.app.state.service
        writes = counting_saves(service)

        api.act("suona-coda", {"ids": [WITH_SHEET, WITHOUT_SHEET], "indice": 0})
        api.wait(lambda s: s["trasporto"] == "caricamento")
        api.emit(p.Loaded(0, WITH_SHEET_FRAMES, RATE))
        api.wait(lambda s: s["trasporto"] == "suona")
        api.emit(p.Position(0, round(1.5 * RATE)))

        # senza chiudere il servizio: è il salvataggio periodico
        poll(lambda: (read_saved(paths.session) or {}).get("posizione_s") == 1.5)
        saved = poll_value(lambda: read_saved(paths.session))
        assert saved["coda"] == [WITH_SHEET, WITHOUT_SHEET] and saved["indice"] == 0

        # niente cambia: niente nuove scritture, anche dopo molti giri del salvataggio
        count = len(writes)
        time.sleep(0.3)
        assert len(writes) == count


def test_the_session_is_saved_when_the_app_closes(paths: Paths, tmp_path: Path) -> None:
    for api in make_harness(paths, tmp_path):
        api.act("suona-coda", {"ids": [WITH_SHEET, WITHOUT_SHEET], "indice": 1})
        api.wait(lambda s: s["trasporto"] == "caricamento")
        api.emit(p.Loaded(0, WITHOUT_SHEET_FRAMES, RATE))
        api.wait(lambda s: s["trasporto"] == "suona")
        api.emit(p.Position(0, RATE))
        api.wait(lambda s: s["posizione_s"] == 1.0)
        api.act("volume", {"volume": 0.25})
        assert not paths.session.exists()  # il salvataggio periodico è di 5 s: non ancora

    assert json.loads(paths.session.read_text()) == {
        "versione": 1,
        "coda": [WITH_SHEET, WITHOUT_SHEET],
        "indice": 1,
        "posizione_s": 1.0,
        "modalita": "plain",
        "volume": 0.25,
    }


def test_a_fresh_start_that_changes_nothing_leaves_no_file(paths: Paths, tmp_path: Path) -> None:
    for _ in make_harness(paths, tmp_path):
        pass

    assert not paths.session.exists()

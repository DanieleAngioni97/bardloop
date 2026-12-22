"""L'app intera con Pd vero, senza audio (LETTORE_MOTORE_SENZA_AUDIO=1)."""

from __future__ import annotations

import time
from collections.abc import Callable
from dataclasses import replace
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from lettore.api.app import create_app
from lettore.config import Paths
from lettore.engine.process import EngineConfig
from tests.api.conftest import write_wav
from tests.engine.pdharness import process_is_gone, require_pd
from tests.engine.test_motore_tempo_reale import free_port


@pytest.mark.parametrize("cache_name", ["cache", "Lettore Adattivo, è; $1"])
def test_app_plays_a_track_with_real_engine_and_stops_pd(
    paths: Paths, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, cache_name: str
) -> None:
    require_pd()
    paths = replace(paths, cache=tmp_path / cache_name)
    monkeypatch.setenv("LETTORE_MOTORE_SENZA_AUDIO", "1")
    monkeypatch.setenv("LETTORE_MOTORE_PORTA", str(free_port()))
    app = create_app(frontend_dir=tmp_path / "niente", paths=paths)

    with TestClient(app) as client:
        assert client.get("/api/lettore").json()["motore"]["stato"] == "attivo"
        client.post("/api/lettore/suona-brano", json={"id": "album-senza-scheda"})
        deadline = time.monotonic() + 10
        state = client.get("/api/lettore").json()
        while not (state["trasporto"] == "suona" and state["posizione_s"] > 0.3):
            assert time.monotonic() < deadline, state
            time.sleep(0.05)
            state = client.get("/api/lettore").json()
        pid = app.state.service.engine.pid
        assert pid is not None

    assert process_is_gone(pid)


def test_diagnostics_show_how_the_real_pd_was_started(
    paths: Paths, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    require_pd()
    monkeypatch.setenv("LETTORE_MOTORE_SENZA_AUDIO", "1")
    monkeypatch.setenv("LETTORE_MOTORE_PORTA", str(free_port()))
    app = create_app(frontend_dir=tmp_path / "niente", paths=paths)

    with TestClient(app) as client:
        body = client.get("/api/diagnostica").json()

    assert body["stato_motore"] == "attivo"
    assert "-noaudio" in body["riga_di_comando"].split()
    assert "motore.pd" in body["riga_di_comando"]
    assert body["percorso_pd"] and body["riga_di_comando"].startswith(body["percorso_pd"])
    assert (body["frequenza_hz"], body["buffer_ms"]) == (
        48000,
        EngineConfig().effective_audiobuf_ms(),
    )
    assert isinstance(body["dispositivi"], str)
    assert isinstance(body["stderr"], list)


@pytest.mark.parametrize("cache_name", ["cache", "Lettore Adattivo, è; $1"])
def test_soundboard_loads_and_plays_on_the_real_engine(
    paths: Paths, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, cache_name: str
) -> None:
    require_pd()
    paths = replace(paths, cache=tmp_path / cache_name)
    write_wav(paths.soundboard_sounds / "Sparo 1.wav", 0.4)
    write_wav(paths.soundboard_sounds / "Pioggia.wav", 3.0)
    monkeypatch.setenv("LETTORE_MOTORE_SENZA_AUDIO", "1")
    monkeypatch.setenv("LETTORE_MOTORE_PORTA", str(free_port()))
    app = create_app(frontend_dir=tmp_path / "niente", paths=paths)

    def wait(client: TestClient, ok: Callable[[dict[str, Any]], bool]) -> dict[str, Any]:
        deadline = time.monotonic() + 10
        view = client.get("/api/lettore").json()["soundboard"]
        while not ok(view):
            assert time.monotonic() < deadline, view
            time.sleep(0.05)
            view = client.get("/api/lettore").json()["soundboard"]
        return view

    with TestClient(app) as client:
        board = client.post("/api/soundboard", json={"nome": "Prova"}).json()
        sounds = [
            {
                "id": "sparo",
                "nome": "Sparo",
                "tipo": "colpo",
                "gruppo": "Suoni",
                "varianti": [{"file": "Sparo 1.wav", "durata_s": 0.4}],
            },
            {
                "id": "pioggia",
                "nome": "Pioggia",
                "tipo": "loop",
                "gruppo": "Suoni",
                "varianti": [{"file": "Pioggia.wav", "durata_s": 3.0}],
            },
        ]
        client.put(f"/api/soundboard/{board['id']}", json={**board, "suoni": sounds})
        client.post(f"/api/soundboard/{board['id']}/apri")
        wait(client, lambda v: set(v["file"].values()) == {"pronto"})

        client.post(f"/api/soundboard/{board['id']}/premi/sparo")
        client.post(f"/api/soundboard/{board['id']}/premi/pioggia")
        view = client.get("/api/lettore").json()["soundboard"]
        assert [c["suono"] for c in view["colpi"]] == ["sparo"]
        assert view["accesi"] == ["pioggia"] and view["musica_abbassata"] is True
        # Pd manda sb-fine quando il colpo finisce: la musica torna su
        wait(client, lambda v: v["colpi"] == [] and not v["musica_abbassata"])
        client.post("/api/soundboard/ferma", json={"subito": True})
        assert client.get("/api/lettore").json()["motore"]["stato"] == "attivo"

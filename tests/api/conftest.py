from __future__ import annotations

import array
import json
import time
import wave
from collections.abc import Callable, Iterator
from pathlib import Path
from typing import Any
from urllib.request import Request

import pytest
from fastapi.testclient import TestClient

from lettore.api.app import create_app
from lettore.api.browser_session import BrowserSession
from lettore.config import Paths
from lettore.engine.process import EngineDiagnostics, EngineNotFound, EngineUnavailable
from lettore.engine.protocol import Command, Event
from lettore.freesound import Freesound, Response
from lettore.self_update import Updater
from lettore.updates import UpdateInfo

SHEET = {
    "file": "Album/Con scheda.wav",
    "titolo": "Con scheda",
    "durata_s": 4.0,
    "fine_s": 4.0,
    "griglia": {"bpm": 240.0, "prima_battuta_s": 0.0, "battiti_per_battuta": 4},
    "sezioni": [
        {"nome": "INTRO", "inizio_s": 0.0, "a_fine": "prosegui"},
        {"nome": "A", "inizio_s": 1.0, "a_fine": "loop"},
        {"nome": "B", "inizio_s": 2.0, "pre_s": 1.5, "a_fine": "loop"},
    ],
}
WITH_SHEET = "album-con-scheda"
WITHOUT_SHEET = "album-senza-scheda"


def write_wav(path: Path, seconds: float, rate: int = 44100) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with wave.open(str(path), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(rate)
        w.writeframes(array.array("h", [(i % 200) * 100 for i in range(int(seconds * rate))]))


class FakeEngine:
    """Motore finto: registra i comandi; gli eventi li simula il test."""

    def __init__(self, on_event: Callable[[Event], None], fail_start: bool = False) -> None:
        self.on_event = on_event
        self.sent: list[Command] = []
        self.started = False
        self.restarts = 0
        self.fail_start = fail_start
        self.audio: tuple[str, int, int | None] | None = None  # (api, frequenza, buffer) chiesti
        self.window_pieces: int | None = None  # la finestra dei deck chiesta, in pezzi
        self.diagnostics_result = EngineDiagnostics(
            pd_path=Path("pd-finto") / "pd",
            pd_version="0.56-5",
            command_line=["pd-finto", "-nogui", "-r", "48000"],
            rate=48000,
            audiobuf_ms=25,
            devices="audio output devices:\n0. Scheda finta\n",
            stderr=["prima riga", "seconda riga"],
        )

    def set_audio(
        self, api: str, rate: int, buffer_ms: int | None, window_pieces: int | None = None
    ) -> None:
        self.audio = (api, rate, buffer_ms)
        self.window_pieces = window_pieces

    async def diagnostics(self) -> EngineDiagnostics:
        return self.diagnostics_result

    async def start(self) -> None:
        if self.fail_start:
            raise EngineNotFound("Pd vanilla non trovato")
        if self.started:  # come Pd vero: il processo vivo tiene la porta
            raise EngineUnavailable("la porta 3010 è già occupata")
        self.started = True

    async def stop(self) -> None:
        self.started = False

    async def restart(self) -> None:
        self.restarts += 1
        self.started = True

    async def send(self, *commands: Command) -> None:
        self.sent.extend(commands)


@pytest.fixture(autouse=True)
def _no_update_check(monkeypatch: pytest.MonkeyPatch) -> None:
    """Un `create_app()` nudo non esce su internet a cercare aggiornamenti."""
    monkeypatch.setenv("LETTORE_AGGIORNAMENTI", "0")


@pytest.fixture
def paths(tmp_path: Path) -> Paths:
    library = tmp_path / "libreria"
    write_wav(library / "Album" / "Con scheda.wav", 4.0)
    write_wav(library / "Album" / "Senza scheda.wav", 3.0)
    schede = tmp_path / "schede"
    schede.mkdir()
    (schede / f"{WITH_SHEET}.json").write_text(json.dumps(SHEET))
    result = Paths(
        library=library,
        sheets=schede,
        playlists=tmp_path / "playlist",
        change_log=tmp_path / "registro" / "registro.jsonl",
        cache=tmp_path / "cache",
    )
    # i motori finti e i test parlano a 48 kHz: qualità Alta, non quella predefinita dell'app
    result.defaults.parent.mkdir(parents=True, exist_ok=True)
    result.defaults.write_text(json.dumps({"qualita": "alta"}))
    return result


class Harness:
    def __init__(self, client: TestClient, engines: list[FakeEngine]) -> None:
        self.client = client
        self.engines = engines

    @property
    def engine(self) -> FakeEngine:
        return self.engines[-1]

    def emit(self, event: Event) -> None:
        self.engine.on_event(event)

    def state(self) -> dict[str, Any]:
        return self.client.get("/api/lettore").json()

    def wait(
        self, predicate: Callable[[dict[str, Any]], bool], timeout: float = 5.0
    ) -> dict[str, Any]:
        deadline = time.monotonic() + timeout
        while True:
            state = self.state()
            if predicate(state):
                return state
            if time.monotonic() > deadline:
                raise AssertionError(f"stato atteso non raggiunto: {state}")
            time.sleep(0.02)

    def act(self, action: str, body: dict[str, Any] | None = None) -> Any:
        response = self.client.post(f"/api/lettore/{action}", json=body or {})
        assert response.status_code == 200, response.text
        return response.json()


def _no_network(request: Request) -> Response:
    raise AssertionError(f"test senza rete: {request.full_url}")


def make_harness(
    paths: Paths,
    tmp_path: Path,
    fail_start: bool = False,
    wait_library: bool = True,
    freesound: Freesound | None = None,
    opened: list[str] | None = None,
    preferences: Path | None = None,
    output_probe: Callable[[], str | None] | None = None,
    update_check: Callable[[], UpdateInfo] | None = None,
    browser_session: BrowserSession | None = None,
    updater: Updater | None = None,
) -> Iterator[Harness]:
    engines: list[FakeEngine] = []

    def factory(on_event: Callable[[Event], None]) -> FakeEngine:
        engines.append(FakeEngine(on_event, fail_start))
        return engines[-1]

    app = create_app(
        frontend_dir=tmp_path / "niente",
        paths=paths,
        engine_factory=factory,
        # mai il conto Freesound vero dell'utente, mai la rete, mai il browser
        freesound=freesound or Freesound(tmp_path / "freesound.json", transport=_no_network),
        open_url=(opened if opened is not None else []).append,
        # mai le preferenze vere dell'utente
        preferences_file=preferences or tmp_path / "interfaccia.json",
        # mai l'uscita audio vera del Mac: senza sonda il servizio non la controlla
        output_probe=output_probe,
        output_poll_s=0.02,
        # mai GitHub: il controllo degli aggiornamenti è spento salvo uno finto del test
        update_check=update_check,
        browser_session=browser_session,
        updater=updater,
    )
    with TestClient(app) as client:
        harness = Harness(client, engines)
        if wait_library:
            # la scansione gira in background dall'avvio (m1.21.3)
            harness.wait(lambda s: s["libreria_pronta"])
        yield harness


@pytest.fixture
def api(paths: Paths, tmp_path: Path) -> Iterator[Harness]:
    yield from make_harness(paths, tmp_path)


@pytest.fixture
def built_in(paths: Paths, tmp_path: Path) -> Iterator[Harness]:
    """Nessun file dei predefiniti: i valori di fabbrica dell'app (qualità Bassa)."""
    paths.defaults.unlink()
    yield from make_harness(paths, tmp_path)

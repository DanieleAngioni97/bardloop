"""Il ritento dopo un'uscita non disponibile riprende il brano da dov'era.

Cambi uscita mentre un brano suona, ma l'uscita nuova non si trova subito: il motore non parte e
il servizio riprova. Quando il motore riparte il brano deve riprendere, non restare fermo.
"""

from __future__ import annotations

import time
from collections.abc import Callable, Iterator
from pathlib import Path

import pytest

from lettore.config import Paths
from lettore.engine import protocol as p
from lettore.engine.process import AudioOutputUnavailable
from tests.api import conftest
from tests.api.conftest import WITHOUT_SHEET, FakeEngine, Harness, make_harness


class RefusingEngine(FakeEngine):
    """Rifiuta i primi `refusals` riavvii con `AudioOutputUnavailable`."""

    def __init__(self, on_event: Callable[[p.Event], None], fail_start: bool = False) -> None:
        super().__init__(on_event, fail_start)
        self.refusals = 0

    async def restart(self) -> None:
        if self.refusals:
            self.refusals -= 1
            raise AudioOutputUnavailable("L'uscita non risulta tra quelle di Pd")
        await super().restart()


@pytest.fixture
def output() -> list[str]:
    return ["Altoparlanti MacBook Air"]


@pytest.fixture
def api(
    paths: Paths, tmp_path: Path, output: list[str], monkeypatch: pytest.MonkeyPatch
) -> Iterator[Harness]:
    monkeypatch.setattr(conftest, "FakeEngine", RefusingEngine)
    yield from make_harness(paths, tmp_path, output_probe=lambda: output[0])


def wait_for(condition: Callable[[], bool], timeout: float = 3.0) -> None:
    deadline = time.monotonic() + timeout
    while not condition():
        if time.monotonic() > deadline:
            raise AssertionError("condizione non raggiunta")
        time.sleep(0.02)


def test_the_retry_after_a_refused_output_resumes_the_playing_track(
    api: Harness, output: list[str]
) -> None:
    service = api.client.app.state.service  # type: ignore[attr-defined]
    service._engine_retry_s = 0.02
    api.act("suona-brano", {"id": WITHOUT_SHEET})
    api.emit(p.Loaded(0, 144_000, 48_000))
    api.wait(lambda s: s["trasporto"] == "suona")
    api.emit(p.Position(0, 96_000))  # 2,0 s
    api.wait(lambda s: s["posizione_s"] == 2.0)
    api.engine.sent.clear()
    api.engine.refusals = 2

    output[0] = "AirPods - Find My"

    wait_for(lambda: api.engine.restarts == 1)  # rifiutato due volte, poi parte
    api.wait(lambda s: any(isinstance(c, p.Load) for c in api.engine.sent))
    api.emit(p.Loaded(0, 144_000, 48_000))
    state = api.wait(lambda s: s["trasporto"] == "suona")
    assert state["brano"]["id"] == WITHOUT_SHEET
    plays = [c for c in api.engine.sent if isinstance(c, p.Play)]
    assert plays and plays[-1].position == 96_000

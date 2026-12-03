from __future__ import annotations

import time
from collections.abc import Iterator
from pathlib import Path

import pytest

from lettore.config import Paths
from lettore.engine import protocol as p
from tests.api.conftest import WITHOUT_SHEET, Harness, make_harness


@pytest.fixture
def output() -> list[str]:
    """L'uscita di macOS che il servizio legge: il test la cambia come dal Centro di Controllo."""
    return ["Altoparlanti MacBook Air"]


@pytest.fixture
def api(paths: Paths, tmp_path: Path, output: list[str]) -> Iterator[Harness]:
    yield from make_harness(paths, tmp_path, output_probe=lambda: output[0])


def wait_for(condition: object, timeout: float = 3.0) -> None:
    deadline = time.monotonic() + timeout
    while not condition():  # type: ignore[operator]
        if time.monotonic() > deadline:
            raise AssertionError("condizione non raggiunta")
        time.sleep(0.02)


def test_same_output_does_not_restart_the_engine(api: Harness) -> None:
    time.sleep(0.2)
    assert api.engine.restarts == 0


def test_new_output_restarts_the_engine_and_resumes_the_track(
    api: Harness, output: list[str]
) -> None:
    api.act("suona-brano", {"id": WITHOUT_SHEET})
    api.emit(p.Loaded(0, 144_000, 48_000))
    api.wait(lambda s: s["trasporto"] == "suona")
    api.emit(p.Position(0, 96_000))
    api.wait(lambda s: s["posizione_s"] == 2.0)
    api.engine.sent.clear()

    output[0] = "AirPods - Find My"

    wait_for(lambda: api.engine.restarts == 1)
    api.wait(lambda s: any(isinstance(c, p.Load) for c in api.engine.sent))
    api.emit(p.Loaded(0, 144_000, 48_000))
    state = api.wait(lambda s: s["trasporto"] == "suona")
    assert state["brano"]["id"] == WITHOUT_SHEET
    plays = [c for c in api.engine.sent if isinstance(c, p.Play)]
    assert plays and plays[-1].position == 96_000


def test_new_output_while_stopped_restarts_and_stays_stopped(
    api: Harness, output: list[str]
) -> None:
    output[0] = "AirPods - Find My"

    wait_for(lambda: api.engine.restarts == 1)
    assert api.state()["trasporto"] == "fermo"
    assert not [c for c in api.engine.sent if isinstance(c, p.Load)]

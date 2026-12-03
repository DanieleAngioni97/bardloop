"""Modalità browser: la sessione non scade mentre il motore suona (lettore o soundboard)."""

from __future__ import annotations

from collections.abc import Iterator
from pathlib import Path

import pytest

from lettore.api.browser_session import HEARTBEAT_TIMEOUT_S, BrowserSession
from lettore.config import Paths
from lettore.engine import protocol as p
from tests.api.conftest import WITHOUT_SHEET, Harness, make_harness
from tests.api.test_soundboard_api import _create, _loaded, _sound, _sounds_dir


class Clock:
    def __init__(self) -> None:
        self.now = 1000.0

    def __call__(self) -> float:
        return self.now


@pytest.fixture
def clock() -> Clock:
    return Clock()


@pytest.fixture
def session(clock: Clock) -> BrowserSession:
    return BrowserSession("segreto", lambda: None, clock=clock, timeout_s=HEARTBEAT_TIMEOUT_S)


@pytest.fixture
def api(paths: Paths, tmp_path: Path, session: BrowserSession) -> Iterator[Harness]:
    yield from make_harness(paths, tmp_path, browser_session=session)


def silence(clock: Clock) -> None:
    clock.now += HEARTBEAT_TIMEOUT_S + 1


def start_playing(api: Harness) -> None:
    api.act("suona-brano", {"id": WITHOUT_SHEET})
    api.wait(lambda s: s["trasporto"] == "caricamento")
    api.emit(p.Loaded(0, 144_000, 48_000))
    api.wait(lambda s: s["trasporto"] == "suona")


def test_a_page_that_disappears_closes_the_session_when_nothing_plays(
    api: Harness, session: BrowserSession, clock: Clock
) -> None:
    session.beat()

    silence(clock)

    assert session.expired()


def test_the_session_does_not_expire_while_a_track_plays(
    api: Harness, session: BrowserSession, clock: Clock
) -> None:
    session.beat()
    start_playing(api)

    silence(clock)

    assert not session.expired()


def test_the_countdown_restarts_when_the_track_is_paused(
    api: Harness, session: BrowserSession, clock: Clock
) -> None:
    session.beat()
    start_playing(api)
    silence(clock)
    assert not session.expired()

    api.act("pausa")
    api.wait(lambda s: s["trasporto"] == "pausa")
    clock.now += HEARTBEAT_TIMEOUT_S - 1
    assert not session.expired()
    clock.now += 2

    assert session.expired()


def test_the_session_does_not_expire_while_a_soundboard_sound_loops(
    api: Harness, session: BrowserSession, clock: Clock, paths: Paths
) -> None:
    _sounds_dir(paths, "Pioggia.wav")
    board = _create(api, [_sound("pioggia", "Pioggia.wav", "loop")])
    _loaded(api, board["id"])
    session.beat()
    silence(clock)
    assert session.expired()  # la soundboard è aperta ma non suona

    session.beat()
    api.client.post(f"/api/soundboard/{board['id']}/premi/pioggia")
    silence(clock)

    assert not session.expired()

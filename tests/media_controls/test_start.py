from __future__ import annotations

import logging
import sys
from collections.abc import Callable
from types import SimpleNamespace
from typing import Any, cast

import pytest

from lettore.api.service import PlayerService
from lettore.media_controls import start_media_controls
from lettore.media_controls.core import Command, MediaSession, NowPlaying


class IdleBackend:
    def __init__(self, on_command: Callable[[Command], bool]) -> None:
        self.on_command = on_command
        self.closed = False

    def publish(self, info: NowPlaying) -> None:
        pass

    def close(self) -> None:
        self.closed = True


def idle_service() -> PlayerService:
    state = SimpleNamespace(current_track=None, transport=None)
    return cast(PlayerService, SimpleNamespace(state=state, tracks={}, loop=None))


def test_start_returns_a_running_session_when_a_backend_exists() -> None:
    session = start_media_controls(idle_service(), backend_factory=IdleBackend)

    assert isinstance(session, MediaSession)
    session.stop()


def test_start_on_a_system_without_media_controls_returns_none() -> None:
    assert start_media_controls(idle_service(), platform="linux") is None


def test_start_with_a_broken_backend_returns_none_and_warns(
    caplog: pytest.LogCaptureFixture,
) -> None:
    def broken(on_command: Callable[[Command], bool]) -> Any:
        raise OSError("sistema troppo vecchio")

    with caplog.at_level(logging.WARNING):
        session = start_media_controls(idle_service(), backend_factory=broken)

    assert session is None
    assert "controlli multimediali" in caplog.text


@pytest.mark.skipif(sys.platform == "win32", reason="su Windows il backend vero parte davvero")
def test_start_for_windows_without_winrt_returns_none_and_warns(
    caplog: pytest.LogCaptureFixture,
) -> None:
    with caplog.at_level(logging.WARNING):
        session = start_media_controls(idle_service(), platform="win32")

    assert session is None
    assert "controlli multimediali" in caplog.text


@pytest.mark.skipif(sys.platform != "darwin", reason="MediaPlayer c'è solo su macOS")
def test_start_on_macos_registers_the_real_command_center() -> None:
    session = start_media_controls(idle_service(), platform="darwin")

    try:
        assert isinstance(session, MediaSession)
    finally:
        assert session is not None
        session.stop()

"""Il backend di Windows con un WinRT finto: la traduzione dei tasti e dei metadati si prova su ogni
sistema; l'import dei pacchetti veri solo su Windows."""

from __future__ import annotations

import enum
import sys
import threading
from collections.abc import Callable, Iterator
from datetime import timedelta
from types import SimpleNamespace
from typing import Any

import pytest

from lettore.media_controls.core import Command, NowPlaying, Status
from lettore.media_controls.windows import WindowsBackend, load_winrt


class Status_(enum.IntEnum):
    STOPPED = 2
    PLAYING = 3
    PAUSED = 4


class Type_(enum.IntEnum):
    MUSIC = 1


class Button_(enum.IntEnum):
    PLAY = 0
    PAUSE = 1
    STOP = 2
    NEXT = 6
    PREVIOUS = 7
    FAST_FORWARD = 4


class FakeUpdater:
    def __init__(self) -> None:
        self.type: Any = None
        self.music_properties = SimpleNamespace(title="", artist="", album_title="")
        self.thumbnail: Any = None
        self.updates = 0
        self.cleared = 0

    def update(self) -> None:
        self.updates += 1

    def clear_all(self) -> None:
        self.cleared += 1


class FakeSmtc:
    def __init__(self) -> None:
        self.display_updater = FakeUpdater()
        self.is_enabled = False
        self.is_play_enabled = False
        self.is_pause_enabled = False
        self.is_stop_enabled = True
        self.is_next_enabled = False
        self.is_previous_enabled = False
        self.playback_status: Any = None
        self.handler: Callable[[Any, Any], None] | None = None
        self.removed: list[int] = []
        self.timeline: Any = None

    def add_button_pressed(self, handler: Callable[[Any, Any], None]) -> int:
        self.handler = handler
        return 7

    def remove_button_pressed(self, token: int) -> None:
        self.removed.append(token)

    def update_timeline_properties(self, properties: Any) -> None:
        self.timeline = properties

    def press(self, button: Button_) -> None:
        assert self.handler is not None
        self.handler(self, SimpleNamespace(button=button))


class FakePlayer:
    instances: list[FakePlayer] = []

    def __init__(self) -> None:
        self.command_manager = SimpleNamespace(is_enabled=True)
        self.system_media_transport_controls = FakeSmtc()
        self.closed = False
        FakePlayer.instances.append(self)

    def close(self) -> None:
        self.closed = True


class FakeStream:
    def __init__(self) -> None:
        self.written = b""
        self.position = -1

    def seek(self, position: int) -> None:
        self.position = position


class FakeWriter:
    def __init__(self, stream: FakeStream) -> None:
        self.stream = stream

    def write_bytes(self, data: bytes) -> None:
        self.stream.written = bytes(data)

    async def store_async(self) -> int:
        return len(self.stream.written)

    def detach_stream(self) -> FakeStream:
        return self.stream


class FakeReference:
    @staticmethod
    def create_from_stream(stream: FakeStream) -> tuple[str, FakeStream]:
        return ("reference", stream)


def fake_winrt() -> SimpleNamespace:
    return SimpleNamespace(
        MediaPlayer=FakePlayer,
        MediaPlaybackStatus=Status_,
        MediaPlaybackType=Type_,
        Button=Button_,
        TimelineProperties=SimpleNamespace,
        InMemoryRandomAccessStream=FakeStream,
        DataWriter=FakeWriter,
        RandomAccessStreamReference=FakeReference,
    )


def info(status: Status = Status.PLAYING, cover: bytes | None = None) -> NowPlaying:
    return NowPlaying("a", "Titolo", "Artista", "Album", 200.0, 12.5, status, cover)


@pytest.fixture
def commands() -> list[Command]:
    return []


@pytest.fixture
def backend(commands: list[Command]) -> Iterator[WindowsBackend]:
    FakePlayer.instances = []

    def on_command(command: Command) -> bool:
        commands.append(command)
        return True

    created = WindowsBackend(on_command, loader=fake_winrt)
    yield created
    created.close()


def smtc() -> FakeSmtc:
    return FakePlayer.instances[-1].system_media_transport_controls


def test_backend_takes_the_buttons_from_the_media_player_and_enables_them(
    backend: WindowsBackend,
) -> None:
    player = FakePlayer.instances[-1]

    assert player.command_manager.is_enabled is False  # i tasti li gestiamo noi, non il player
    controls = smtc()
    assert controls.is_enabled
    assert (controls.is_play_enabled, controls.is_pause_enabled) == (True, True)
    assert (controls.is_next_enabled, controls.is_previous_enabled) == (True, True)
    assert controls.is_stop_enabled is False


def test_backend_maps_each_button_to_a_command(
    backend: WindowsBackend, commands: list[Command]
) -> None:
    for button in (Button_.PLAY, Button_.PAUSE, Button_.NEXT, Button_.PREVIOUS):
        smtc().press(button)

    assert commands == [Command.PLAY, Command.PAUSE, Command.NEXT, Command.PREVIOUS]


def test_backend_ignores_buttons_it_does_not_offer(
    backend: WindowsBackend, commands: list[Command]
) -> None:
    smtc().press(Button_.FAST_FORWARD)

    assert commands == []


def test_backend_survives_a_failing_command_handler() -> None:
    FakePlayer.instances = []

    def boom(command: Command) -> bool:
        raise RuntimeError("lettore spento")

    backend = WindowsBackend(boom, loader=fake_winrt)
    try:
        smtc().press(Button_.PLAY)  # non solleva: il thread di WinRT non deve cadere
    finally:
        backend.close()


def test_backend_publishes_title_artist_album_and_status(backend: WindowsBackend) -> None:
    backend.publish(info())
    backend.flush()

    updater = smtc().display_updater
    assert updater.type is Type_.MUSIC
    assert (updater.music_properties.title, updater.music_properties.artist) == (
        "Titolo",
        "Artista",
    )
    assert updater.music_properties.album_title == "Album"
    assert updater.updates == 1
    assert smtc().playback_status is Status_.PLAYING


@pytest.mark.parametrize(
    ("status", "expected"),
    [(Status.PAUSED, Status_.PAUSED), (Status.STOPPED, Status_.STOPPED)],
)
def test_backend_publishes_the_other_statuses(
    backend: WindowsBackend, status: Status, expected: Status_
) -> None:
    backend.publish(info(status))
    backend.flush()

    assert smtc().playback_status is expected


def test_backend_publishes_the_timeline(backend: WindowsBackend) -> None:
    backend.publish(info())
    backend.flush()

    timeline = smtc().timeline
    assert timeline.position == timedelta(seconds=12.5)
    assert timeline.end_time == timedelta(seconds=200)
    assert timeline.max_seek_time == timedelta(seconds=200)
    assert timeline.start_time == timeline.min_seek_time == timedelta(0)


def test_backend_publishes_the_cover_as_a_stream_reference(backend: WindowsBackend) -> None:
    backend.publish(info(cover=b"png"))
    backend.flush()

    reference = smtc().display_updater.thumbnail
    assert reference[0] == "reference"
    assert reference[1].written == b"png"
    assert reference[1].position == 0  # riavvolto: il sistema lo legge dall'inizio


def test_backend_without_a_cover_clears_the_thumbnail(backend: WindowsBackend) -> None:
    backend.publish(info(cover=b"png"))
    backend.publish(replace_track(info(), "b"))
    backend.flush()

    assert smtc().display_updater.thumbnail is None


def replace_track(value: NowPlaying, track_id: str) -> NowPlaying:
    return NowPlaying(
        track_id, value.title, value.artist, value.album, value.duration_s, 0.0, value.status
    )


def test_backend_without_a_track_clears_the_display(backend: WindowsBackend) -> None:
    backend.publish(NowPlaying())
    backend.flush()

    assert smtc().display_updater.cleared == 1
    assert smtc().playback_status is Status_.STOPPED


def test_backend_close_removes_the_handler_and_the_player_and_can_be_repeated(
    commands: list[Command],
) -> None:
    FakePlayer.instances = []
    backend = WindowsBackend(lambda command: True, loader=fake_winrt)
    thread = backend._thread  # type: ignore[attr-defined]

    backend.close()
    backend.close()

    assert smtc().removed == [7]
    assert smtc().is_enabled is False
    assert FakePlayer.instances[-1].closed
    assert not thread.is_alive()


def test_backend_that_cannot_start_raises_and_leaves_no_thread() -> None:
    before = threading.active_count()

    def broken() -> SimpleNamespace:
        raise ImportError("manca winrt")

    with pytest.raises(ImportError):
        WindowsBackend(lambda command: True, loader=broken)

    assert threading.active_count() == before


@pytest.mark.skipif(sys.platform != "win32", reason="WinRT c'è solo su Windows")
def test_load_winrt_imports_every_class_the_backend_uses() -> None:
    api = load_winrt()

    for name in (
        "MediaPlayer",
        "MediaPlaybackStatus",
        "MediaPlaybackType",
        "Button",
        "TimelineProperties",
        "InMemoryRandomAccessStream",
        "DataWriter",
        "RandomAccessStreamReference",
    ):
        assert getattr(api, name) is not None

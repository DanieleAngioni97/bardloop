from __future__ import annotations

import threading
from collections.abc import Callable
from dataclasses import replace
from pathlib import Path

import pytest

from lettore.domain import director as d
from lettore.domain.track import Track
from lettore.media_controls.core import (
    Command,
    MediaSession,
    NowPlaying,
    Status,
    action_for,
    needs_publish,
    now_playing,
)

RATE = 48_000
TRACK = Track("a", "Album/a.wav", "Titolo", "Artista", "Album", 200.0)


def ref(duration_s: float = 200.0) -> d.TrackRef:
    return d.TrackRef("a", Path("a.wav"), None, duration_s)


def state(transport: d.Transport, seconds: float = 0.0, with_track: bool = True) -> d.PlayerState:
    return d.PlayerState(
        rate=RATE,
        transport=transport,
        tracks=(ref() if with_track else None, None),
        position=int(seconds * RATE),
    )


# --- comando → azione ------------------------------------------------------------------


@pytest.mark.parametrize(
    ("command", "expected"),
    [
        (Command.PLAY, d.Play()),
        (Command.PAUSE, d.Pause()),
        (Command.NEXT, d.NextTrack()),
        (Command.PREVIOUS, d.PreviousTrack()),
    ],
)
def test_action_for_plain_commands_ignores_the_transport(
    command: Command, expected: d.UserAction
) -> None:
    for transport in d.Transport:
        assert action_for(command, transport) == expected


@pytest.mark.parametrize(
    ("transport", "expected"),
    [
        (d.Transport.PLAYING, d.Pause()),
        (d.Transport.LOADING, d.Pause()),
        (d.Transport.PAUSED, d.Play()),
        (d.Transport.STOPPED, d.Play()),
    ],
)
def test_action_for_toggle_depends_on_the_transport(
    transport: d.Transport, expected: d.UserAction
) -> None:
    assert action_for(Command.TOGGLE, transport) == expected


# --- stato → metadati ------------------------------------------------------------------


def test_now_playing_describes_the_playing_track() -> None:
    info = now_playing(state(d.Transport.PLAYING, 12.5), TRACK, b"img")

    assert info == NowPlaying(
        track_id="a",
        title="Titolo",
        artist="Artista",
        album="Album",
        duration_s=200.0,
        position_s=12.5,
        status=Status.PLAYING,
    )
    assert info.cover == b"img"


@pytest.mark.parametrize(
    ("transport", "status"),
    [
        (d.Transport.PLAYING, Status.PLAYING),
        (d.Transport.LOADING, Status.PLAYING),  # l'utente ha premuto play: il brano sta partendo
        (d.Transport.PAUSED, Status.PAUSED),
        (d.Transport.STOPPED, Status.STOPPED),
    ],
)
def test_now_playing_maps_every_transport_to_a_status(
    transport: d.Transport, status: Status
) -> None:
    assert now_playing(state(transport), TRACK, None).status is status


def test_now_playing_without_a_track_is_empty_and_stopped() -> None:
    info = now_playing(state(d.Transport.STOPPED, with_track=False), None, None)

    assert info == NowPlaying()


def test_now_playing_keeps_the_duration_of_the_ref_when_the_library_forgot_the_track() -> None:
    info = now_playing(state(d.Transport.PAUSED, 3.0), None, None)

    assert (info.track_id, info.title, info.duration_s) == ("a", "", 200.0)


# --- quando ripubblicare ---------------------------------------------------------------


def playing(position_s: float = 10.0) -> NowPlaying:
    return NowPlaying("a", "Titolo", "Artista", "Album", 200.0, position_s, Status.PLAYING)


def test_needs_publish_the_first_time() -> None:
    assert needs_publish(None, playing(), 0.0)


def test_needs_publish_is_false_when_playback_goes_on_as_expected() -> None:
    assert not needs_publish(playing(10.0), playing(14.0), elapsed_s=4.0)


def test_needs_publish_is_false_when_the_position_is_within_tolerance() -> None:
    assert not needs_publish(playing(10.0), playing(11.4), elapsed_s=0.0)


@pytest.mark.parametrize("new_position", [30.0, 2.0])
def test_needs_publish_on_a_seek_in_either_direction(new_position: float) -> None:
    assert needs_publish(playing(10.0), playing(new_position), elapsed_s=1.0)


def test_needs_publish_does_not_extrapolate_while_paused() -> None:
    paused = replace(playing(10.0), status=Status.PAUSED)

    assert not needs_publish(paused, paused, elapsed_s=30.0)


@pytest.mark.parametrize(
    "change",
    [
        {"track_id": "b"},
        {"title": "Altro"},
        {"artist": "Altri"},
        {"album": "Altro album"},
        {"duration_s": 99.0},
        {"status": Status.PAUSED},
    ],
)
def test_needs_publish_when_anything_shown_changes(change: dict[str, object]) -> None:
    assert needs_publish(playing(), replace(playing(), **change), elapsed_s=0.0)


# --- sessione --------------------------------------------------------------------------


class FakePlayer:
    def __init__(self) -> None:
        self.info = playing(10.0)
        self.current = d.Transport.PLAYING
        self.submitted: list[d.UserAction] = []
        self.done: list[Callable[[], None]] = []
        self.accepts = True

    def now_playing(self) -> NowPlaying:
        return self.info

    def transport(self) -> d.Transport:
        return self.current

    def submit(self, action: d.UserAction, on_done: Callable[[], None]) -> bool:
        if self.accepts:
            self.submitted.append(action)
            self.done.append(on_done)
        return self.accepts


class FakeBackend:
    def __init__(self, on_command: Callable[[Command], bool]) -> None:
        self.on_command = on_command
        self.published: list[NowPlaying] = []
        self.closed = 0
        self.fail = False

    def publish(self, info: NowPlaying) -> None:
        if self.fail:
            raise RuntimeError("il sistema non risponde")
        self.published.append(info)

    def close(self) -> None:
        self.closed += 1


class Clock:
    def __init__(self) -> None:
        self.now = 100.0

    def __call__(self) -> float:
        return self.now


@pytest.fixture
def player() -> FakePlayer:
    return FakePlayer()


@pytest.fixture
def clock() -> Clock:
    return Clock()


def make_session(player: FakePlayer, clock: Clock) -> tuple[MediaSession, FakeBackend]:
    backends: list[FakeBackend] = []

    def factory(on_command: Callable[[Command], bool]) -> FakeBackend:
        backends.append(FakeBackend(on_command))
        return backends[0]

    session = MediaSession(player, factory, poll_s=0.01, clock=clock)
    return session, backends[0]


def test_session_gives_the_backend_a_way_to_send_commands(player: FakePlayer, clock: Clock) -> None:
    session, backend = make_session(player, clock)

    assert backend.on_command(Command.NEXT) is True
    assert player.submitted == [d.NextTrack()]


def test_session_toggle_uses_the_transport_at_the_moment_of_the_key(
    player: FakePlayer, clock: Clock
) -> None:
    session, _ = make_session(player, clock)

    session.handle(Command.TOGGLE)
    player.current = d.Transport.PAUSED
    session.handle(Command.TOGGLE)

    assert player.submitted == [d.Pause(), d.Play()]


def test_session_handle_reports_a_refused_command(player: FakePlayer, clock: Clock) -> None:
    session, _ = make_session(player, clock)
    player.accepts = False

    assert session.handle(Command.PLAY) is False


def test_session_refresh_publishes_only_what_changed(player: FakePlayer, clock: Clock) -> None:
    session, backend = make_session(player, clock)

    session.refresh()
    clock.now += 4.0
    player.info = playing(14.0)  # la riproduzione procede: niente da dire
    session.refresh()
    player.info = replace(playing(14.0), title="Altro")
    session.refresh()

    assert [i.title for i in backend.published] == ["Titolo", "Altro"]


def test_session_refresh_publishes_a_seek(player: FakePlayer, clock: Clock) -> None:
    session, backend = make_session(player, clock)
    session.refresh()

    clock.now += 1.0
    player.info = playing(120.0)
    session.refresh()

    assert [i.position_s for i in backend.published] == [10.0, 120.0]


def test_session_refresh_survives_a_failing_backend(player: FakePlayer, clock: Clock) -> None:
    session, backend = make_session(player, clock)
    backend.fail = True

    session.refresh()  # non solleva: i controlli di sistema non fermano mai il lettore
    backend.fail = False
    session.refresh()

    assert len(backend.published) == 1


def test_session_refresh_survives_a_failing_player(player: FakePlayer, clock: Clock) -> None:
    session, backend = make_session(player, clock)

    def boom() -> NowPlaying:
        raise RuntimeError("stato non leggibile")

    player.now_playing = boom  # type: ignore[method-assign]

    session.refresh()

    assert backend.published == []


def test_session_publishes_again_after_a_command_is_done(player: FakePlayer, clock: Clock) -> None:
    session, backend = make_session(player, clock)
    session.refresh()
    session.handle(Command.PAUSE)
    player.info = replace(playing(), status=Status.PAUSED)

    player.done[0]()  # il lettore ha eseguito: sveglia la sessione

    assert session._wakeup.is_set()  # type: ignore[attr-defined]


def test_session_thread_publishes_until_stopped_and_closes_the_backend_once(
    player: FakePlayer, clock: Clock
) -> None:
    session, backend = make_session(player, clock)
    published = threading.Event()
    original = backend.publish

    def publish(info: NowPlaying) -> None:
        original(info)
        published.set()

    backend.publish = publish  # type: ignore[method-assign]

    session.start()
    assert published.wait(5.0)
    session.stop()
    session.stop()

    assert backend.closed == 1

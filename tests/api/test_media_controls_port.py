"""I controlli multimediali parlano col lettore vero (servizio con motore finto)."""

from __future__ import annotations

import threading
from types import SimpleNamespace
from typing import cast

from lettore.api.service import PlayerService
from lettore.domain import director as d
from lettore.engine import protocol as p
from lettore.media_controls.core import Command, MediaSession, NowPlaying, Status
from lettore.media_controls.service_port import ServicePlayer
from tests.api.conftest import WITHOUT_SHEET, Harness


def service_of(api: Harness) -> PlayerService:
    return cast(PlayerService, api.client.app.state.service)  # type: ignore[attr-defined]


def start_playing(api: Harness) -> None:
    api.act("suona-brano", {"id": WITHOUT_SHEET})
    api.wait(lambda s: s["trasporto"] == "caricamento")
    api.emit(p.Loaded(0, 144_000, 48_000))
    api.wait(lambda s: s["trasporto"] == "suona")


class Recorder:
    """Un sistema finto: ricorda ciò che gli si pubblica."""

    published: list[NowPlaying] = []

    def __init__(self, on_command: object) -> None:
        Recorder.published = []

    def publish(self, info: NowPlaying) -> None:
        Recorder.published.append(info)

    def close(self) -> None:
        pass


def test_service_player_describes_the_playing_track(api: Harness) -> None:
    start_playing(api)

    info = ServicePlayer(service_of(api)).now_playing()

    assert (info.title, info.status, info.duration_s) == ("Senza scheda", Status.PLAYING, 3.0)
    assert info.cover is None


def test_service_player_reads_the_cover_next_to_the_track(api: Harness) -> None:
    service = service_of(api)
    (service.paths.library / "Album" / "cover.jpg").write_bytes(b"\xff\xd8immagine")
    start_playing(api)

    assert ServicePlayer(service).now_playing().cover == b"\xff\xd8immagine"


def test_service_player_without_a_track_is_stopped(api: Harness) -> None:
    player = ServicePlayer(service_of(api))

    assert player.now_playing() == NowPlaying()
    assert player.transport() is d.Transport.STOPPED


def test_service_player_submit_runs_the_action_and_tells_when_done(api: Harness) -> None:
    start_playing(api)
    player = ServicePlayer(service_of(api))
    done = threading.Event()

    assert player.submit(d.Pause(), done.set) is True

    assert done.wait(5.0)
    assert api.state()["trasporto"] == "pausa"
    assert player.transport() is d.Transport.PAUSED


def test_session_toggle_key_pauses_and_resumes_the_real_player(api: Harness) -> None:
    start_playing(api)
    session = MediaSession(ServicePlayer(service_of(api)), Recorder)

    session.handle(Command.TOGGLE)
    api.wait(lambda s: s["trasporto"] == "pausa")
    session.refresh()
    session.handle(Command.TOGGLE)
    api.wait(lambda s: s["trasporto"] in ("suona", "caricamento"))

    assert [i.status for i in Recorder.published] == [Status.PAUSED]


def test_service_player_refuses_actions_while_the_service_has_no_loop() -> None:
    player = ServicePlayer(cast(PlayerService, SimpleNamespace(loop=None)))

    assert player.submit(d.Play(), lambda: None) is False

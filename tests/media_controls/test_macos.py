"""Il centro comandi di macOS, creato davvero (senza audio e senza pubblicare nulla: un
Now Playing di prova comparirebbe nel Centro di controllo dell'utente)."""

from __future__ import annotations

import base64
import sys

import pytest

from lettore.media_controls.core import Command, NowPlaying, Status

pytestmark = pytest.mark.skipif(sys.platform != "darwin", reason="MediaPlayer c'è solo su macOS")

if sys.platform == "darwin":
    import MediaPlayer as mp

# un PNG di un pixel
PNG = base64.b64decode(
    "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR4nGNgYGD4DwABBAEAHsx6xQAAAABJRU5ErkJg"
    "gg=="
)


def info(status: Status = Status.PLAYING, cover: bytes | None = None) -> NowPlaying:
    return NowPlaying("a", "Titolo", "Artista", "Album", 200.0, 12.5, status, cover)


def test_now_playing_info_carries_the_metadata_and_the_position() -> None:
    from lettore.media_controls.macos import now_playing_info

    result = now_playing_info(info())

    assert result["title"] == "Titolo"
    assert result["artist"] == "Artista"
    assert result["albumTitle"] == "Album"
    assert result["playbackDuration"] == 200.0
    assert result[mp.MPNowPlayingInfoPropertyElapsedPlaybackTime] == 12.5
    assert result[mp.MPNowPlayingInfoPropertyPlaybackRate] == 1.0


@pytest.mark.parametrize("status", [Status.PAUSED, Status.STOPPED])
def test_now_playing_info_has_rate_zero_unless_playing(status: Status) -> None:
    from lettore.media_controls.macos import now_playing_info

    assert now_playing_info(info(status))[mp.MPNowPlayingInfoPropertyPlaybackRate] == 0.0


def test_now_playing_info_has_no_artwork_without_a_cover() -> None:
    from lettore.media_controls.macos import now_playing_info

    assert mp.MPMediaItemPropertyArtwork not in now_playing_info(info())


def test_now_playing_info_has_the_artwork_of_a_valid_cover() -> None:
    from lettore.media_controls.macos import now_playing_info

    assert mp.MPMediaItemPropertyArtwork in now_playing_info(info(cover=PNG))


def test_now_playing_info_survives_a_broken_cover() -> None:
    from lettore.media_controls.macos import now_playing_info

    result = now_playing_info(info(cover=b"non un'immagine"))

    assert result["title"] == "Titolo"
    assert mp.MPMediaItemPropertyArtwork not in result


def test_backend_registers_the_five_commands_and_routes_each_one() -> None:
    from lettore.media_controls.macos import MacBackend

    received: list[Command] = []

    def on_command(command: Command) -> bool:
        received.append(command)
        return True

    backend = MacBackend(on_command)
    try:
        results = {name: backend.handlers[name](None) for name in backend.handlers}
    finally:
        backend.close()

    assert set(backend.handlers) == {"play", "pause", "toggle", "next", "previous"}
    assert received == [Command(name) for name in backend.handlers]
    assert set(results.values()) == {0}  # MPRemoteCommandHandlerStatusSuccess


def test_backend_tells_the_system_when_a_command_was_refused() -> None:
    from lettore.media_controls.macos import MacBackend

    backend = MacBackend(lambda command: False)
    try:
        result = backend.handlers["next"](None)
    finally:
        backend.close()

    assert result == 200  # MPRemoteCommandHandlerStatusCommandFailed


def test_backend_close_unregisters_the_targets_and_can_be_repeated() -> None:
    from lettore.media_controls.macos import MacBackend

    backend = MacBackend(lambda command: True)

    backend.close()
    backend.close()

    assert backend.targets == []

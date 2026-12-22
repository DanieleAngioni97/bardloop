"""macOS: tasti multimediali e Now Playing (Centro di controllo) con MediaPlayer.

L'audio esce da Pd, non dalla finestra: macOS sceglie l'app a cui mandare i tasti in base a chi
ha pubblicato il Now Playing, quindi basta registrare i comandi e pubblicare lo stato. Le callback
dei comandi arrivano sul thread principale (il ciclo Cocoa di pywebview) e non devono aspettare:
`on_command` inoltra al lettore e torna subito.
"""

from __future__ import annotations

import logging
from collections.abc import Callable
from typing import Any

import MediaPlayer as mp
from AppKit import NSImage
from Foundation import NSData
from PyObjCTools import AppHelper

from lettore.media_controls.core import Command, NowPlaying, Status

logger = logging.getLogger(__name__)

_PLAYBACK_STATE = {
    Status.PLAYING: mp.MPNowPlayingPlaybackStatePlaying,
    Status.PAUSED: mp.MPNowPlayingPlaybackStatePaused,
    Status.STOPPED: mp.MPNowPlayingPlaybackStateStopped,
}


def make_artwork(data: bytes) -> Any:
    """La copertina per il Centro di controllo; solleva `ValueError` se non è un'immagine."""
    image = NSImage.alloc().initWithData_(NSData.dataWithBytes_length_(data, len(data)))
    if image is None:
        raise ValueError("copertina non leggibile")
    return mp.MPMediaItemArtwork.alloc().initWithBoundsSize_requestHandler_(
        image.size(), lambda size: image
    )


def now_playing_info(info: NowPlaying) -> dict[str, Any]:
    result: dict[str, Any] = {
        mp.MPMediaItemPropertyTitle: info.title,
        mp.MPMediaItemPropertyArtist: info.artist,
        mp.MPMediaItemPropertyAlbumTitle: info.album,
        mp.MPMediaItemPropertyPlaybackDuration: info.duration_s,
        mp.MPNowPlayingInfoPropertyElapsedPlaybackTime: info.position_s,
        mp.MPNowPlayingInfoPropertyPlaybackRate: 1.0 if info.status is Status.PLAYING else 0.0,
        mp.MPNowPlayingInfoPropertyMediaType: mp.MPNowPlayingInfoMediaTypeAudio,
    }
    if info.cover:
        try:
            result[mp.MPMediaItemPropertyArtwork] = make_artwork(info.cover)
        except Exception as exc:  # una copertina rotta non toglie il resto
            logger.info("copertina non mostrata nei controlli multimediali: %s", exc)
    return result


class MacBackend:
    """Registra play, pausa, play/pausa, avanti e indietro, e pubblica il Now Playing."""

    COMMANDS = {
        Command.PLAY: "playCommand",
        Command.PAUSE: "pauseCommand",
        Command.TOGGLE: "togglePlayPauseCommand",
        Command.NEXT: "nextTrackCommand",
        Command.PREVIOUS: "previousTrackCommand",
    }

    def __init__(self, on_command: Callable[[Command], bool]) -> None:
        self._on_command = on_command
        self.handlers: dict[str, Callable[[Any], int]] = {}
        self.targets: list[tuple[Any, Any]] = []
        center = mp.MPRemoteCommandCenter.sharedCommandCenter()
        for command, accessor in self.COMMANDS.items():
            remote = getattr(center, accessor)()
            handler = self._handler(command)
            self.handlers[command.value] = handler
            remote.setEnabled_(True)
            self.targets.append((remote, remote.addTargetWithHandler_(handler)))

    def _handler(self, command: Command) -> Callable[[Any], int]:
        def handle(_event: Any) -> int:
            try:
                accepted = self._on_command(command)
            except Exception:
                logger.warning("comando multimediale %s fallito", command, exc_info=True)
                accepted = False
            return (
                mp.MPRemoteCommandHandlerStatusSuccess
                if accepted
                else mp.MPRemoteCommandHandlerStatusCommandFailed
            )

        return handle

    def publish(self, info: NowPlaying) -> None:
        """Da qualunque thread: il Now Playing si aggiorna sul thread principale."""
        AppHelper.callAfter(self._apply, info)

    def _apply(self, info: NowPlaying) -> None:
        center = mp.MPNowPlayingInfoCenter.defaultCenter()
        center.setNowPlayingInfo_(None if info.track_id is None else now_playing_info(info))
        center.setPlaybackState_(_PLAYBACK_STATE[info.status])

    def close(self) -> None:
        targets, self.targets = self.targets, []
        for remote, target in targets:
            remote.removeTarget_(target)
        if targets:
            center = mp.MPNowPlayingInfoCenter.defaultCenter()
            center.setNowPlayingInfo_(None)
            center.setPlaybackState_(mp.MPNowPlayingPlaybackStateStopped)

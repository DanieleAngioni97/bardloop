"""Controlli multimediali di sistema: la parte che non dipende dal sistema operativo.

Traduce i comandi dei tasti multimediali in azioni del regista e lo stato del lettore in ciò che
mostrano il Centro di controllo di macOS e i controlli multimediali di Windows. I due sistemi
(`macos.py`, `windows.py`) sono adattatori sottili dietro `Backend`.
"""

from __future__ import annotations

import logging
import threading
import time
from collections.abc import Callable
from dataclasses import dataclass, field, replace
from enum import StrEnum
from typing import Protocol

from lettore.domain import director as d
from lettore.domain.track import Track

logger = logging.getLogger(__name__)

POLL_S = 1.0
SEEK_TOLERANCE_S = 1.5


class Command(StrEnum):
    PLAY = "play"
    PAUSE = "pause"
    TOGGLE = "toggle"
    NEXT = "next"
    PREVIOUS = "previous"


class Status(StrEnum):
    PLAYING = "playing"
    PAUSED = "paused"
    STOPPED = "stopped"


@dataclass(frozen=True)
class NowPlaying:
    track_id: str | None = None
    title: str = ""
    artist: str = ""
    album: str = ""
    duration_s: float = 0.0
    position_s: float = 0.0
    status: Status = Status.STOPPED
    cover: bytes | None = field(default=None, compare=False)


class Backend(Protocol):
    def publish(self, info: NowPlaying) -> None: ...

    def close(self) -> None: ...


class PlayerPort(Protocol):
    """Ciò che la sessione chiede al lettore."""

    def now_playing(self) -> NowPlaying: ...

    def transport(self) -> d.Transport: ...

    def submit(self, action: d.UserAction, on_done: Callable[[], None]) -> bool: ...


def action_for(command: Command, transport: d.Transport) -> d.UserAction:
    """L'azione del regista per un tasto multimediale. «Play/pausa» guarda il trasporto di ora:
    chi suona (o sta caricando) va in pausa, il resto riparte."""
    match command:
        case Command.PLAY:
            return d.Play()
        case Command.PAUSE:
            return d.Pause()
        case Command.NEXT:
            return d.NextTrack()
        case Command.PREVIOUS:
            return d.PreviousTrack()
        case Command.TOGGLE:
            busy = transport in (d.Transport.PLAYING, d.Transport.LOADING)
            return d.Pause() if busy else d.Play()


_STATUS = {
    d.Transport.PLAYING: Status.PLAYING,
    d.Transport.LOADING: Status.PLAYING,  # l'utente ha premuto play: il brano sta partendo
    d.Transport.PAUSED: Status.PAUSED,
    d.Transport.STOPPED: Status.STOPPED,
}


def now_playing(state: d.PlayerState, track: Track | None, cover: bytes | None) -> NowPlaying:
    """Ciò che i controlli di sistema mostrano. Senza brano caricato, lo stato vuoto e fermo."""
    ref = state.current_track
    if ref is None:
        return NowPlaying()
    return NowPlaying(
        track_id=ref.id,
        title=track.title if track else "",
        artist=track.artist if track else "",
        album=track.album if track else "",
        duration_s=ref.duration_s,
        position_s=state.position_s,
        status=_STATUS[state.transport],
        cover=cover,
    )


def needs_publish(last: NowPlaying | None, new: NowPlaying, elapsed_s: float) -> bool:
    """Il sistema avanza da solo la posizione di chi suona: si ripubblica solo se cambia qualcosa
    di mostrato, o se la posizione si discosta da quella attesa (salto della barra o di sezione)."""
    if last is None or replace(last, position_s=new.position_s) != new:
        return True  # `cover` non conta nel confronto: cambia sempre insieme al brano
    expected = last.position_s + (elapsed_s if last.status is Status.PLAYING else 0.0)
    return abs(new.position_s - expected) > SEEK_TOLERANCE_S


class MediaSession:
    """Collega il lettore ai controlli di sistema: i comandi vanno al lettore, lo stato al sistema.

    Lo stato si legge con un controllo ogni `poll_s` (1 s) e subito dopo ogni comando; si pubblica
    solo ciò che cambia. Un polling e non un aggancio al servizio: il lettore non sa nulla dei
    controlli di sistema, e uno stato in ritardo di un secondo non si nota sul Centro di controllo.
    """

    def __init__(
        self,
        player: PlayerPort,
        backend_factory: Callable[[Callable[[Command], bool]], Backend],
        poll_s: float = POLL_S,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self._player = player
        self._poll_s = poll_s
        self._clock = clock
        self._last: NowPlaying | None = None
        self._last_at = 0.0
        self._failing = False
        self._wakeup = threading.Event()
        self._stopping = threading.Event()
        self._closed = False
        self._thread = threading.Thread(target=self._run, name="media-controls", daemon=True)
        self._backend = backend_factory(self.handle)

    def handle(self, command: Command) -> bool:
        """Un comando dal sistema. Non aspetta il lettore: chi chiama può essere il thread
        principale della finestra (macOS) o un thread di WinRT."""
        action = action_for(command, self._player.transport())
        return self._player.submit(action, self.wake)

    def wake(self) -> None:
        self._wakeup.set()

    def refresh(self) -> None:
        """Legge il lettore e, se serve, aggiorna il sistema. Non solleva mai."""
        try:
            info = self._player.now_playing()
            now = self._clock()
            if not needs_publish(self._last, info, now - self._last_at):
                return
            self._backend.publish(info)
            self._last, self._last_at = info, now
            self._failing = False
        except Exception:
            if not self._failing:  # un solo avviso, non uno al secondo
                logger.warning("controlli multimediali: aggiornamento non riuscito", exc_info=True)
            self._failing = True

    def start(self) -> None:
        self._thread.start()

    def stop(self) -> None:
        """Si può chiamare più volte: alla chiusura della finestra e poi nel `finally`."""
        if self._closed:
            return
        self._closed = True
        self._stopping.set()
        self._wakeup.set()
        if self._thread.is_alive() and self._thread is not threading.current_thread():
            self._thread.join(2.0)
        try:
            self._backend.close()
        except Exception:
            logger.warning("controlli multimediali: chiusura non riuscita", exc_info=True)

    def _run(self) -> None:
        while not self._stopping.is_set():
            self.refresh()
            self._wakeup.wait(self._poll_s)
            self._wakeup.clear()

"""Il lettore vero (`PlayerService`) visto dalla sessione dei controlli multimediali."""

from __future__ import annotations

import asyncio
import logging
from collections.abc import Callable
from concurrent.futures import Future
from typing import TYPE_CHECKING

from lettore.domain import director as d
from lettore.library.covers import read_cover
from lettore.media_controls.core import NowPlaying, now_playing

if TYPE_CHECKING:
    from lettore.api.service import PlayerService

logger = logging.getLogger(__name__)

MAX_COVER_BYTES = 4_000_000  # una copertina più grossa non vale la pena di passarla al sistema


class ServicePlayer:
    """Legge lo stato del servizio da un altro thread (lo stato è immutabile, si sostituisce
    intero) e vi inoltra le azioni sul suo ciclo degli eventi, senza aspettarle."""

    def __init__(self, service: PlayerService) -> None:
        self._service = service
        self._cover: tuple[str, bytes | None] | None = None  # (id del brano, copertina)

    def now_playing(self) -> NowPlaying:
        state = self._service.state
        ref = state.current_track
        track = self._service.tracks.get(ref.id) if ref else None
        cover = self._cover_of(track.id, track.path) if track else None
        return now_playing(state, track, cover)

    def transport(self) -> d.Transport:
        return self._service.state.transport

    def submit(self, action: d.UserAction, on_done: Callable[[], None]) -> bool:
        loop = self._service.loop
        if loop is None or loop.is_closed():
            return False

        def finished(future: Future[None]) -> None:
            if not future.cancelled() and (error := future.exception()) is not None:
                logger.info("comando multimediale non eseguito: %s", error)
            on_done()

        try:
            asyncio.run_coroutine_threadsafe(self._service.act(action), loop).add_done_callback(
                finished
            )
        except RuntimeError:  # il ciclo si è chiuso proprio ora
            return False
        return True

    def _cover_of(self, track_id: str, path: str) -> bytes | None:
        if self._cover is not None and self._cover[0] == track_id:
            return self._cover[1]
        cover: bytes | None = None
        try:
            found = read_cover(self._service.paths.library / path)
            if found is not None and len(found[0]) <= MAX_COVER_BYTES:
                cover = found[0]
        except OSError as exc:
            logger.info("copertina non letta per i controlli multimediali: %s", exc)
        self._cover = (track_id, cover)
        return cover

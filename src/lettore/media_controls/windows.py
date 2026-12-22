"""Windows: tasti multimediali e controlli di sistema (SMTC) con WinRT.

L'audio esce da Pd, non dalla finestra, quindi i controlli non si legano all'HWND (l'interop
`ISystemMediaTransportControlsInterop` non è nelle proiezioni Python): si usa un `MediaPlayer`
fittizio, mai fatto suonare, di cui si prende l'SMTC e si spegne il `command_manager` (i tasti li
gestiamo noi, non il player). È il metodo di pyradio (MIT).

Tutto WinRT vive in un thread proprio con un suo ciclo asyncio: gli eventi dei tasti arrivano da un
thread del pool di WinRT e `on_command` torna subito, senza aspettare il lettore.
"""

from __future__ import annotations

import asyncio
import logging
import threading
from collections.abc import Callable, Coroutine
from concurrent.futures import Future
from datetime import timedelta
from types import SimpleNamespace
from typing import Any

from lettore.media_controls.core import Command, NowPlaying, Status

logger = logging.getLogger(__name__)


def load_winrt() -> SimpleNamespace:
    """Importa i pacchetti WinRT: solo su Windows, e solo quando serve."""
    from winrt.windows.media import (
        MediaPlaybackStatus,
        MediaPlaybackType,
        SystemMediaTransportControlsButton,
        SystemMediaTransportControlsTimelineProperties,
    )
    from winrt.windows.media.playback import MediaPlayer
    from winrt.windows.storage.streams import (
        DataWriter,
        InMemoryRandomAccessStream,
        RandomAccessStreamReference,
    )

    return SimpleNamespace(
        MediaPlayer=MediaPlayer,
        MediaPlaybackStatus=MediaPlaybackStatus,
        MediaPlaybackType=MediaPlaybackType,
        Button=SystemMediaTransportControlsButton,
        TimelineProperties=SystemMediaTransportControlsTimelineProperties,
        InMemoryRandomAccessStream=InMemoryRandomAccessStream,
        DataWriter=DataWriter,
        RandomAccessStreamReference=RandomAccessStreamReference,
    )


class WindowsBackend:
    """Abilita play, pausa, avanti e indietro dell'SMTC e ne pubblica titolo, copertina e stato."""

    def __init__(
        self,
        on_command: Callable[[Command], bool],
        loader: Callable[[], SimpleNamespace] = load_winrt,
        ready_timeout_s: float = 10.0,
    ) -> None:
        self._on_command = on_command
        self._loader = loader
        self._api: SimpleNamespace
        self._player: Any = None
        self._smtc: Any = None
        self._token: Any = None
        self._buttons: dict[Any, Command] = {}
        self._cover: tuple[str, Any] | None = None  # (id del brano, riferimento al flusso)
        self._closed = False
        self._loop = asyncio.new_event_loop()
        self._thread = threading.Thread(target=self._loop.run_forever, name="smtc", daemon=True)
        self._thread.start()
        try:
            self._submit(self._setup()).result(ready_timeout_s)
        except BaseException:
            self._stop_loop()
            raise

    # --- dal sistema al lettore ---------------------------------------------------------

    def _on_button(self, _sender: Any, args: Any) -> None:
        command = self._buttons.get(args.button)
        if command is None:
            return
        try:
            self._on_command(command)
        except Exception:
            logger.warning("comando multimediale %s fallito", command, exc_info=True)

    # --- dal lettore al sistema ---------------------------------------------------------

    def publish(self, info: NowPlaying) -> None:
        """Da qualunque thread: l'aggiornamento gira nel thread di WinRT, senza aspettarlo."""
        if self._closed:
            return
        future = self._submit(self._apply(info))
        future.add_done_callback(self._log_failure)

    def flush(self) -> None:
        """Aspetta che gli aggiornamenti già chiesti siano stati applicati (per i test)."""

        async def nothing() -> None:
            return None

        self._submit(nothing()).result(10.0)

    def close(self) -> None:
        if self._closed:
            return
        self._closed = True
        try:
            self._submit(self._teardown()).result(5.0)
        except Exception:
            logger.warning("chiusura dei controlli multimediali non riuscita", exc_info=True)
        self._stop_loop()

    # --- nel thread di WinRT ------------------------------------------------------------

    def _submit(self, work: Coroutine[Any, Any, None]) -> Future[None]:
        return asyncio.run_coroutine_threadsafe(work, self._loop)

    def _stop_loop(self) -> None:
        self._loop.call_soon_threadsafe(self._loop.stop)
        self._thread.join(5.0)
        if not self._thread.is_alive():
            self._loop.close()

    @staticmethod
    def _log_failure(future: Future[None]) -> None:
        if not future.cancelled() and (error := future.exception()) is not None:
            logger.warning("controlli multimediali: aggiornamento non riuscito: %r", error)

    async def _setup(self) -> None:
        api = self._api = self._loader()
        player = api.MediaPlayer()
        player.command_manager.is_enabled = False
        smtc = player.system_media_transport_controls
        smtc.is_enabled = True
        smtc.is_play_enabled = True
        smtc.is_pause_enabled = True
        smtc.is_next_enabled = True
        smtc.is_previous_enabled = True
        smtc.is_stop_enabled = False
        self._buttons = {
            api.Button.PLAY: Command.PLAY,
            api.Button.PAUSE: Command.PAUSE,
            api.Button.NEXT: Command.NEXT,
            api.Button.PREVIOUS: Command.PREVIOUS,
        }
        self._token = smtc.add_button_pressed(self._on_button)
        self._player, self._smtc = player, smtc

    async def _teardown(self) -> None:
        if self._smtc is not None:
            self._smtc.remove_button_pressed(self._token)
            self._smtc.is_enabled = False
        if self._player is not None:
            self._player.close()

    async def _apply(self, info: NowPlaying) -> None:
        api, smtc = self._api, self._smtc
        updater = smtc.display_updater
        statuses = {
            Status.PLAYING: api.MediaPlaybackStatus.PLAYING,
            Status.PAUSED: api.MediaPlaybackStatus.PAUSED,
            Status.STOPPED: api.MediaPlaybackStatus.STOPPED,
        }
        if info.track_id is None:
            updater.clear_all()
            smtc.playback_status = statuses[Status.STOPPED]
            updater.update()
            return
        updater.type = api.MediaPlaybackType.MUSIC
        music = updater.music_properties
        music.title, music.artist, music.album_title = info.title, info.artist, info.album
        updater.thumbnail = await self._thumbnail(info)
        updater.update()
        smtc.playback_status = statuses[info.status]
        self._update_timeline(info)

    async def _thumbnail(self, info: NowPlaying) -> Any:
        if self._cover is not None and self._cover[0] == info.track_id:
            return self._cover[1]
        reference = None
        if info.cover:
            try:
                api = self._api
                stream = api.InMemoryRandomAccessStream()
                writer = api.DataWriter(stream)
                writer.write_bytes(info.cover)
                await writer.store_async()
                writer.detach_stream()
                stream.seek(0)
                reference = api.RandomAccessStreamReference.create_from_stream(stream)
            except Exception as exc:  # una copertina che non passa non toglie il resto
                logger.info("copertina non mostrata nei controlli multimediali: %s", exc)
        self._cover = (str(info.track_id), reference)
        return reference

    def _update_timeline(self, info: NowPlaying) -> None:
        try:
            timeline = self._api.TimelineProperties()
            duration = timedelta(seconds=info.duration_s)
            timeline.start_time = timeline.min_seek_time = timedelta(0)
            timeline.end_time = timeline.max_seek_time = duration
            timeline.position = timedelta(seconds=min(info.position_s, info.duration_s))
            self._smtc.update_timeline_properties(timeline)
        except Exception as exc:  # la barra del tempo è un di più
            logger.info("posizione non mostrata nei controlli multimediali: %s", exc)

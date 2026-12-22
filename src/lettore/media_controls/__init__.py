"""Tasti multimediali e controlli di sistema (Now Playing di macOS, SMTC di Windows).

`start_media_controls` non solleva mai: un sistema vecchio, una libreria che manca o un errore del
sistema lasciano l'app senza tasti multimediali, con un avviso nel registro, mai senza app.
"""

from __future__ import annotations

import logging
import sys
from collections.abc import Callable
from typing import TYPE_CHECKING

from lettore.media_controls.core import Backend, Command, MediaSession
from lettore.media_controls.service_port import ServicePlayer

if TYPE_CHECKING:
    from lettore.api.service import PlayerService

logger = logging.getLogger(__name__)

BackendFactory = Callable[[Callable[[Command], bool]], Backend]


def backend_factory_for(platform: str) -> BackendFactory | None:
    """Il backend del sistema, importato solo lì: gli altri pacchetti non esistono altrove."""
    if platform == "darwin":
        from lettore.media_controls.macos import MacBackend

        return MacBackend
    if platform == "win32":
        from lettore.media_controls.windows import WindowsBackend

        return WindowsBackend
    return None


def start_media_controls(
    service: PlayerService,
    platform: str = sys.platform,
    backend_factory: BackendFactory | None = None,
) -> MediaSession | None:
    """Da chiamare sul thread principale (su macOS i comandi si registrano lì)."""
    try:
        factory = backend_factory or backend_factory_for(platform)
        if factory is None:
            logger.info("controlli multimediali: nessun supporto su %s", platform)
            return None
        session = MediaSession(ServicePlayer(service), factory)
        session.start()
        logger.info("controlli multimediali attivi (%s)", platform)
        return session
    except Exception:
        logger.warning(
            "controlli multimediali non disponibili: i tasti della tastiera non comandano "
            "il lettore",
            exc_info=True,
        )
        return None

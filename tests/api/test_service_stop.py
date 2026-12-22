"""La chiusura del servizio aspetta i suoi task in background, non li lascia a metà."""

from __future__ import annotations

import asyncio

import pytest

from lettore.api.service import PlayerService
from lettore.config import Paths

from .conftest import FakeEngine


def test_stop_awaits_the_prefetch_worker_cleanup(
    paths: Paths, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Un worker che alla cancellazione ha ancora da fare (una conversione da lasciare a
    metà) deve finire prima che `stop()` ritorni."""
    cleaned: list[str] = []

    async def slow_to_cancel(self: PlayerService, queue: asyncio.Queue[str]) -> None:
        try:
            await queue.get()
        except asyncio.CancelledError:
            await asyncio.sleep(0.05)
            cleaned.append("fatto")
            raise

    monkeypatch.setattr(PlayerService, "_run_prefetch", slow_to_cancel)

    async def scenario() -> None:
        service = PlayerService(paths, lambda on_event: FakeEngine(on_event))
        await service.start()
        await asyncio.sleep(0)  # il worker parte e aspetta sulla coda
        await service.stop()

    asyncio.run(scenario())

    assert cleaned == ["fatto"]

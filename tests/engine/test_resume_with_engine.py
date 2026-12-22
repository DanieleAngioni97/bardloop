"""La ripresa all'avvio con Pd vero (senza audio): il brano si carica in pausa nel campione salvato,
oltre 2^23 a 48000 Hz, e quel punto suona solo quando la persona preme Play."""

from __future__ import annotations

import asyncio
from pathlib import Path

from lettore.domain.director import (
    Play,
    PlayerState,
    ResumeAt,
    TrackRef,
    Transport,
    decide,
)
from lettore.engine.engine import Engine
from lettore.engine.protocol import Event, Loaded, Position
from tests.engine.conftest import RATE
from tests.engine.test_client import config


def test_paused_resume_beyond_2_pow_23_stays_silent_then_plays_from_the_saved_sample(
    long_wav: Path,
) -> None:
    async def scenario() -> None:
        state = PlayerState(rate=RATE)
        queue: asyncio.Queue[Event] = asyncio.Queue()
        engine = Engine(config(), on_event=queue.put_nowait)
        positions: list[int] = []

        async def act(action: object) -> None:
            nonlocal state
            state, commands = decide(state, action)  # type: ignore[arg-type]
            if commands:
                await engine.send(*commands)

        async def follow(seconds: float) -> None:
            loop = asyncio.get_running_loop()
            deadline = loop.time() + seconds
            while (left := deadline - loop.time()) > 0:
                try:
                    event = await asyncio.wait_for(queue.get(), left)
                except TimeoutError:
                    break
                await act(event)
                if isinstance(event, Position):
                    positions.append(event.sample)

        await engine.start()
        try:
            saved = round(195.2500123 * RATE)  # non tondo, oltre 2^23 campioni
            track = TrackRef("lungo", long_wav, None, 300.0)
            await act(ResumeAt(track, 0, saved, queue=(track,), paused=True))
            while not isinstance(event := await queue.get(), Loaded):
                await act(event)
            await act(event)
            assert saved > 2**23 and state.transport is Transport.PAUSED
            assert state.position == saved

            await follow(1.0)
            assert positions == [], "in pausa il motore non suona"

            await act(Play())
            await follow(1.5)
            assert state.transport is Transport.PLAYING
            assert positions and saved - 1 <= positions[0] < saved + 2400 * 2, positions[:3]
        finally:
            await engine.stop()

    asyncio.run(asyncio.wait_for(scenario(), timeout=30))

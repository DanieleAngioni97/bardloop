"""Regista e motore a 44,1 kHz (Impostazioni → Ascolto → Avanzate), in tempo reale e senza audio:
confini non tondi e posizioni oltre 2^23 campioni, come a 48 kHz in `test_director_with_engine`."""

from __future__ import annotations

import asyncio
from pathlib import Path

import pytest

from lettore.domain.director import PlayerState, PlayTrackAt, TrackRef, decide
from lettore.domain.sheet import Sheet
from lettore.engine.engine import Engine
from lettore.engine.protocol import ActualRate, Event, Position
from tests.engine.pdharness import write_position_wav
from tests.engine.test_client import config

RATE = 44100
START_S = 191.5000123  # nella pre-sezione di TARDA, oltre 2^23 campioni a 44,1 kHz
LATE = Sheet.model_validate(
    {
        "file": "lungo.wav",
        "titolo": "Lungo",
        "durata_s": 300.0,
        "fine_s": 300.0,
        "griglia": None,
        "sezioni": [
            {"nome": "INTRO", "inizio_s": 0.0, "a_fine": "loop"},
            {"nome": "TARDA", "inizio_s": 192.5504166, "pre_s": 190.1234567, "a_fine": "loop"},
            {"nome": "CODA", "inizio_s": 194.3333333, "a_fine": "prosegui"},
        ],
    }
)


@pytest.fixture(scope="module")
def long_wav_44100(tmp_path_factory: pytest.TempPathFactory) -> Path:
    path = tmp_path_factory.mktemp("wav") / "lungo-44100.wav"
    write_position_wav(path, 300 * RATE, RATE)
    return path


def test_play_from_a_point_beyond_2_pow_23_at_44100_stays_in_the_section_loop(
    long_wav_44100: Path,
) -> None:
    async def scenario() -> None:
        state = PlayerState(rate=RATE)
        queue: asyncio.Queue[Event] = asyncio.Queue()
        engine = Engine(config(rate=RATE), on_event=queue.put_nowait)
        positions: list[int] = []
        actual: list[int] = []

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
                elif isinstance(event, ActualRate):
                    actual.append(event.hz)

        await engine.start()
        try:
            await act(PlayTrackAt(TrackRef("lungo", long_wav_44100, LATE, 300.0), START_S))
            await follow(3.0)

            start = round(START_S * RATE)
            assert start > 2**23 and state.mode == "adaptive" and state.section == 1
            assert positions and start - 1 <= positions[0] < start + 2400 * 2, positions[:3]
            end = round(194.3333333 * RATE)
            assert all(start - 1 <= s < end + 2400 for s in positions), positions[-3:]
            assert set(actual) <= {RATE}  # Pd ha aperto il motore a 44,1 kHz, non a 48
        finally:
            await engine.stop()

    asyncio.run(asyncio.wait_for(scenario(), timeout=60))

"""I messaggi di Pd sull'audio arrivano all'app invece di sparire nel log."""

from __future__ import annotations

import asyncio
import logging
import sys
from pathlib import Path

import pytest

from lettore.engine import process as process_module
from lettore.engine.process import EngineConfig, EngineProcess
from lettore.engine.protocol import AudioLost, AudioRecovered, Event
from tests.engine.test_motore_tempo_reale import free_port

FAKE_PD = """#!/bin/sh
echo "audio device not responding - closing audio." >&2
echo "trying to reopen audio device" >&2
echo "successfully reopened audio device" >&2
echo "un messaggio qualunque" >&2
exec sleep 1
"""


@pytest.fixture(autouse=True)
def no_output_to_pick(monkeypatch: pytest.MonkeyPatch) -> None:
    """Il Pd finto non elenca le uscite del Mac: qui non se ne sceglie nessuna (la scelta è in
    `test_output_choice.py`)."""
    monkeypatch.setattr(process_module, "default_output_name", lambda: None)


@pytest.mark.skipif(sys.platform == "win32", reason="il Pd finto è uno script di shell")
def test_audio_messages_become_events_and_everything_is_logged(
    tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    fake = tmp_path / "pd"
    fake.write_text(FAKE_PD)
    fake.chmod(0o755)
    events: list[Event] = []

    async def scenario() -> None:
        process = EngineProcess(EngineConfig(pd_path=fake, port=free_port()), events.append)
        await process.start()
        try:
            async with asyncio.timeout(3):
                while len(events) < 2:
                    await asyncio.sleep(0.02)
        finally:
            await process.stop()

    with caplog.at_level(logging.INFO, logger="lettore.engine.process"):
        asyncio.run(scenario())

    assert events == [
        AudioLost("audio device not responding - closing audio."),
        AudioRecovered("successfully reopened audio device"),
    ]
    assert "Pd: un messaggio qualunque" in caplog.text

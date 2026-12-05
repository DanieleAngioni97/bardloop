"""Pd chiede una frequenza e il dispositivo audio ne ha un'altra: cosa riporta `[samplerate~]`?

Il sospetto veniva da Windows (frequenza vera diversa da `-r`, vedi `ActualRate`). Qui si riproduce
sul Mac con BlackHole 2ch, il dispositivo virtuale: Pd suona dentro BlackHole, mai dalle casse,
e la frequenza del dispositivo si cambia con CoreAudio. Il test descrive ciò che si osserva davvero
(docs/pure-data.md, «Frequenza del dispositivo»), non ciò che ci si aspetterebbe.

AUDIO VERO (dentro BlackHole, mai dalle casse): gira solo con `LETTORE_TEST_AUDIO_REALE=1`, in
esclusiva (lock `audio-blackhole`), e Pd si avvia solo se BlackHole è trovato per nome nell'elenco
di Pd (`tests/engine/blackhole.py`). Saltato se non è macOS o se BlackHole 2ch non è installato.
"""

from __future__ import annotations

import asyncio
import os
import sys
from collections.abc import Iterator
from pathlib import Path

import pytest

from lettore.engine.device_rate import DeviceRate
from lettore.engine.engine import Engine
from lettore.engine.process import EngineDiagnostics, free_port
from lettore.engine.protocol import ActualRate, Event
from tests.engine import coreaudio
from tests.engine.audio_guard import AudioGuard
from tests.engine.blackhole import (
    DEVICE,
    BlackHole,
    BlackHoleConfig,
    BlackHoleUnavailable,
    engine_on_blackhole,
    real_audio_enabled,
)
from tests.engine.blackhole_run import (
    audio_lock,
    check_default_output,
    default_output_name,
    find_blackhole,
    kill_blackhole_users,
    wait_until_blackhole_is_free,
)
from tests.engine.pdharness import require_pd
from tests.engine.test_client import wait_until

pytestmark = [
    pytest.mark.skipif(
        sys.platform != "darwin" or not real_audio_enabled(os.environ),
        reason="audio vero in BlackHole: serve LETTORE_TEST_AUDIO_REALE=1 (solo macOS)",
    ),
    # cambia la frequenza di un dispositivo di sistema: nessun altro test deve girare insieme
    pytest.mark.serie,
]


def blackhole_config(blackhole: BlackHole, rate: int) -> BlackHoleConfig:
    """Il motore con audio, che può aprire solo l'uscita di BlackHole."""
    return BlackHoleConfig(
        pd_path=Path(require_pd()),
        port=free_port(),
        no_audio=False,
        rate=rate,
        blackhole_output=blackhole.output,
    )


GUARD_SECONDS = 120.0  # un test dura meno di 40 s: oltre, il guardiano ferma Pd


@pytest.fixture
def blackhole() -> Iterator[BlackHole]:
    """BlackHole come uscita del motore, in esclusiva; alla fine rimette la sua frequenza di prima
    e controlla che l'uscita predefinita (le casse) sia quella di prima."""
    pd = Path(require_pd())
    default_before = default_output_name()
    with audio_lock():
        try:
            found = find_blackhole(pd)
        except BlackHoleUnavailable as error:
            pytest.skip(str(error))
        wait_until_blackhole_is_free(found)
        original = coreaudio.get_rate(found.core_audio_id)
        guard = AudioGuard(max_seconds=GUARD_SECONDS, on_trip=lambda: kill_blackhole_users(found))
        try:
            with guard, engine_on_blackhole(found):
                yield found
        finally:
            coreaudio.set_rate(found.core_audio_id, original)
            check_default_output(default_before)


@pytest.mark.parametrize(
    ("device_hz", "requested_hz"),
    [(48000, 48000), (44100, 48000), (48000, 44100), (96000, 48000)],
)
def test_pd_reports_the_requested_rate_even_when_the_device_runs_at_another(
    blackhole: BlackHole, device_hz: int, requested_hz: int
) -> None:
    coreaudio.set_rate(blackhole.core_audio_id, device_hz)

    async def scenario() -> tuple[list[Event], list[str], list[str]]:
        events: list[Event] = []
        engine = Engine(blackhole_config(blackhole, requested_hz), on_event=events.append)
        await engine.start()
        try:
            await wait_until(events, lambda e: isinstance(e, ActualRate), 5)
            await asyncio.sleep(1.0)  # il tempo che l'uscita si apra davvero (pd dsp 1)
            assert await engine.ping() < 50
            line = engine._process.command_line or []
            return events, line, engine._process.stderr_tail()
        finally:
            await engine.stop()

    events, line, stderr = asyncio.run(asyncio.wait_for(scenario(), timeout=30))

    # Pd è partito sull'uscita BlackHole, a frequenza chiesta
    assert line[line.index("-audiooutdev") + 1] == str(blackhole.output)
    assert line[line.index("-r") + 1] == str(requested_hz)
    assert "-noaudio" not in line
    # `[samplerate~]` riporta sempre la frequenza chiesta, anche se il dispositivo ne ha un'altra
    assert [e for e in events if isinstance(e, ActualRate)] == [ActualRate(requested_hz)]
    # e Pd non cambia la frequenza del dispositivo: la differenza si vede solo da CoreAudio
    assert coreaudio.get_rate(blackhole.core_audio_id) == device_hz
    assert not [row for row in stderr if "error" in row.lower()], stderr


def test_diagnostics_show_the_device_rate_next_to_the_requested_one(blackhole: BlackHole) -> None:
    """Il caso che la diagnostica deve far vedere: Pd chiede 48000, BlackHole è a 44100."""
    coreaudio.set_rate(blackhole.core_audio_id, 44100)

    async def scenario() -> EngineDiagnostics:
        engine = Engine(blackhole_config(blackhole, 48000), on_event=lambda event: None)
        await engine.start()
        try:
            await asyncio.sleep(1.0)  # il tempo che l'uscita si apra davvero
            return await engine.diagnostics()
        finally:
            await engine.stop()

    found = asyncio.run(asyncio.wait_for(scenario(), timeout=30))

    assert found.rate == 48000
    assert found.device_rate == DeviceRate(44100, DEVICE, None)
    assert found.audio_problems == []
    # la diagnostica legge e basta: il dispositivo è ancora a 44100
    assert coreaudio.get_rate(blackhole.core_audio_id) == 44100

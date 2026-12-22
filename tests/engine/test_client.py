"""Il client Python con Pd vero, in tempo reale e senza audio."""

from __future__ import annotations

import asyncio
import logging
import socket
import subprocess
import sys
from collections.abc import Awaitable, Callable
from pathlib import Path

import pytest

from lettore.engine.client import EngineClient
from lettore.engine.engine import Engine
from lettore.engine.process import (
    DEFAULT_API,
    EngineConfig,
    EngineNotFound,
    EngineUnavailable,
    _audio_api,
    decode_pd_output,
    list_devices,
    no_console,
    output_index,
)
from lettore.engine.protocol import ActualRate, Event, Load, Loaded, Ping, Play, Pong, Position
from tests.engine.pdharness import process_is_gone, require_pd
from tests.engine.test_motore_tempo_reale import free_port


def config(**overrides: object) -> EngineConfig:
    require_pd()
    values: dict[str, object] = {"port": free_port(), "no_audio": True}
    values.update(overrides)
    return EngineConfig(**values)  # type: ignore[arg-type]


def run(test: Callable[[], Awaitable[None]]) -> None:
    asyncio.run(asyncio.wait_for(test(), timeout=30))


async def wait_until(
    events: list[Event], predicate: Callable[[Event], bool], timeout: float
) -> Event:
    async with asyncio.timeout(timeout):
        while True:
            for event in events:
                if predicate(event):
                    return event
            await asyncio.sleep(0.01)


def test_engine_start_ping_and_stop_leaves_no_process() -> None:
    async def scenario() -> None:
        engine = Engine(config(), on_event=lambda e: None)
        await engine.start()
        pid = engine.pid
        try:
            assert await engine.ping() < 50
        finally:
            await engine.stop()
        assert engine.pid is None
        assert pid is not None
        assert process_is_gone(pid)

    run(scenario)


def test_engine_load_and_play_reports_events(short_wav: Path) -> None:
    async def scenario() -> None:
        events: list[Event] = []
        engine = Engine(config(), on_event=events.append)
        await engine.start()
        try:
            await engine.send(Load(0, short_wav))
            loaded = await wait_until(events, lambda e: isinstance(e, Loaded), 5)
            assert loaded == Loaded(0, 20 * 48000, 48000)
            await engine.send(Play(0, 1000, 0))
            await asyncio.sleep(0.3)
            positions = [e.sample for e in events if isinstance(e, Position)]
            assert len(positions) >= 4
            assert positions == sorted(positions) and positions[0] >= 1000
        finally:
            await engine.stop()

    run(scenario)


def test_engine_restart_starts_a_new_process() -> None:
    async def scenario() -> None:
        engine = Engine(config(), on_event=lambda e: None)
        await engine.start()
        try:
            first = engine.pid
            await engine.restart()
            assert engine.pid != first
            assert await engine.ping() < 50
        finally:
            await engine.stop()

    run(scenario)


def test_engine_pong_is_not_forwarded_as_event() -> None:
    async def scenario() -> None:
        events: list[Event] = []
        engine = Engine(config(), on_event=events.append)
        await engine.start()
        try:
            await engine.ping()
            await engine.send(Ping(42))
            await wait_until(events, lambda e: e == Pong(42), 2)
            assert Pong(0) not in events
        finally:
            await engine.stop()

    run(scenario)


def test_engine_reports_the_rate_pd_runs_at_when_the_client_connects() -> None:
    async def scenario() -> None:
        events: list[Event] = []
        engine = Engine(config(rate=44100), on_event=events.append)
        await engine.start()
        try:
            await wait_until(events, lambda e: isinstance(e, ActualRate), 5)
            assert [e for e in events if isinstance(e, ActualRate)] == [ActualRate(44100)]
        finally:
            await engine.stop()

    run(scenario)


def test_engine_missing_pd_raises_clear_error() -> None:
    async def scenario() -> None:
        engine = Engine(config(pd_path=Path("/non/esiste/pd")), on_event=lambda e: None)
        with pytest.raises(EngineNotFound):
            await engine.start()

    run(scenario)


def test_engine_busy_port_raises() -> None:
    async def scenario() -> None:
        with socket.socket() as busy:
            busy.bind(("127.0.0.1", 0))
            busy.listen()
            engine = Engine(config(port=busy.getsockname()[1]), on_event=lambda e: None)
            with pytest.raises(EngineUnavailable):
                await engine.start()

    run(scenario)


def test_engine_send_after_crash_raises() -> None:
    async def scenario() -> None:
        engine = Engine(config(), on_event=lambda e: None)
        await engine.start()
        try:
            engine.kill_for_test()
            await asyncio.sleep(0.3)
            with pytest.raises(EngineUnavailable):
                await engine.send(Ping(1))
                await engine.ping(timeout=0.5)
        finally:
            await engine.stop()

    run(scenario)


def test_config_from_env_adds_noaudio(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(sys, "platform", "darwin")  # il buffer dipende dal sistema
    monkeypatch.setenv("LETTORE_MOTORE_SENZA_AUDIO", "1")
    monkeypatch.setenv("LETTORE_MOTORE_PORTA", "3999")
    cfg = EngineConfig.from_env()

    line = cfg.command_line(Path("/bin/pd"), cfg.port)
    assert cfg.no_audio and cfg.port == 3999
    assert line[:3] == [str(Path("/bin/pd")), "-nogui", "-noadc"]
    assert "-noaudio" in line
    assert line[line.index("-send") : line.index("-send") + 2] == ["-send", "motore-porta 3999"]
    assert line[line.index("-r") : line.index("-r") + 2] == ["-r", "48000"]
    assert line[line.index("-audiobuf") : line.index("-audiobuf") + 2] == ["-audiobuf", "25"]
    assert Path(line[-1]).parts[-2:] == ("engine", "motore.pd")


def test_config_from_env_without_flag_keeps_audio(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("LETTORE_MOTORE_SENZA_AUDIO", raising=False)

    assert "-noaudio" not in EngineConfig.from_env().command_line(Path("/bin/pd"), 3010)


def test_command_line_opens_the_macos_output_by_number() -> None:
    # per nome (-audioaddoutdev) Pd 0.56 apre il dispositivo sbagliato: per numero va giusto
    line = EngineConfig().command_line(Path("/bin/pd"), 3010, output=1)

    i = line.index("-audiooutdev")
    assert line[i + 1] == "1"
    assert i < line.index("-send")
    assert "-audioaddoutdev" not in line


def test_command_line_opens_the_first_output_too() -> None:
    line = EngineConfig().command_line(Path("/bin/pd"), 3010, output=0)

    assert line[line.index("-audiooutdev") + 1] == "0"


def test_command_line_without_audio_or_output_names_no_device(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(sys, "platform", "darwin")  # su Windows Pd apre il dispositivo 0 esplicito
    silent = EngineConfig(no_audio=True).command_line(Path("/bin/pd"), 3010, output=1)
    assert "-audiooutdev" not in silent
    assert "-audiooutdev" not in EngineConfig().command_line(Path("/bin/pd"), 3010)


LISTDEV = """audio input devices:
0. Core Audio: Microfono MacBook Air
1. Core Audio: AirPods - Find My
audio output devices:
0. Core Audio: Altoparlanti MacBook Air
1. Core Audio: AirPods - Find My
API number 4

no MIDI input devices found
"""


def test_output_index_reads_the_output_list_not_the_input_one(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(sys, "platform", "darwin")  # elenco nel formato di Core Audio
    assert output_index(LISTDEV, "AirPods - Find My") == 1
    assert output_index(LISTDEV, "Altoparlanti MacBook Air") == 0


def test_output_index_of_an_unknown_or_input_only_device_is_none(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(sys, "platform", "darwin")  # elenco nel formato di Core Audio
    assert output_index(LISTDEV, "Microfono MacBook Air") is None
    assert output_index(LISTDEV, "Casse") is None
    assert output_index("", "Casse") is None


def test_list_devices_asks_the_real_pd() -> None:
    require_pd()
    pd = EngineConfig().resolve_pd()
    listing = list_devices(pd)

    # `list_devices` scarta un esito senza l'elenco delle uscite: se è vuoto, si guarda cosa ha
    # scritto Pd. Solo «nessun dispositivo» (runner di CI senza schede, con MMIO) fa saltare
    if not listing and "no audio output devices found" in _raw_listdev(pd):
        pytest.skip("la macchina non ha schede audio (runner di CI): Pd non elenca uscite")
    assert "audio output devices:" in listing


def _raw_listdev(pd: Path) -> str:
    line = [str(pd), "-nogui", "-noaudio", "-stderr", *_audio_api(DEFAULT_API), "-listdev"]
    result = subprocess.run(
        [*line, "-send", "pd quit"], capture_output=True, timeout=20, check=False, **no_console()
    )
    return decode_pd_output(result.stderr + result.stdout)


def test_connect_waits_for_a_slow_pd_longer_than_five_seconds(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Sul Mac Intel di GitHub Pd ha impiegato più di 5 s ad aprire la porta: un computer lento
    non deve far fallire l'avvio. Orologio finto: ogni tentativo «costa» un secondo."""
    from lettore.engine import client as client_module

    clock = [0.0]
    monkeypatch.setattr(client_module.time, "monotonic", lambda: clock[0])

    async def refused(*_: object) -> object:
        clock[0] += 1.0
        if clock[0] < 9:
            raise ConnectionRefusedError
        raise RuntimeError("collegato")  # oltre i 5 s: basta sapere che non ha rinunciato

    async def no_wait(_: float) -> None:
        return None

    monkeypatch.setattr(client_module.asyncio, "open_connection", refused)
    monkeypatch.setattr(client_module.asyncio, "sleep", no_wait)

    with pytest.raises(RuntimeError, match="collegato"):
        asyncio.run(client_module.EngineClient(lambda _: None).connect(1234))


def test_window_and_notice_events_are_logged_not_forwarded(
    caplog: pytest.LogCaptureFixture,
) -> None:
    # `finestra` e `avviso` sono per la diagnosi: né un avviso di «evento sconosciuto» né un
    # evento per la regia
    events: list[Event] = []
    client = EngineClient(events.append)

    with caplog.at_level(logging.DEBUG, logger="lettore.engine.client"):
        client._dispatch("finestra 0 1440000")
        client._dispatch("avviso 1 carica-sincrona")

    assert events == []
    assert [r.levelno for r in caplog.records] == [logging.DEBUG, logging.INFO]
    assert "1440000" in caplog.records[0].getMessage()
    assert "carica-sincrona" in caplog.records[1].getMessage()
    assert not [r for r in caplog.records if r.levelno >= logging.WARNING]

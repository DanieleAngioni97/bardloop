"""L'uscita con un'API audio non predefinita (Linux con PortAudio) e su Windows.

Senza `-audiooutdev` PortAudio su Linux apre il primo dispositivo della sua lista, spesso `hw:0`
(HDMI, in esclusiva): il motore cerca «default» o «pulse» nell'elenco di `-listdev -portaudio`.
Su Windows l'API predefinita è MMIO, senza dispositivo: il PortAudio del Pd ufficiale non ha MME
né il Sound Mapper. Le preferenze di Pd nel registro possono scegliere un altro dispositivo:
`-noprefs`. Pd e `-listdev` sono finti; nessun suono.
"""

from __future__ import annotations

import asyncio
import sys
from pathlib import Path

import pytest

from lettore.engine import process as process_module
from lettore.engine.process import (
    AudioOutputUnavailable,
    EngineConfig,
    EngineProcess,
    output_index,
)

# come lo stampa Pd con PortAudio su Linux (s_audio_pa.c: «<API di PortAudio>: <dispositivo>»)
LISTDEV_PORTAUDIO = """audio input devices:
0. ALSA: HDA Intel PCH: ALC3234 Analog (hw:0,0)
1. ALSA: pulse
2. ALSA: default
audio output devices:
0. ALSA: HDA Intel PCH: ALC3234 Analog (hw:0,0)
1. ALSA: HDA Intel PCH: HDMI 0 (hw:0,3)
2. ALSA: sysdefault
3. ALSA: pulse
4. ALSA: default
API number 1

no MIDI input devices found
"""
ONLY_HARDWARE = """audio output devices:
0. ALSA: HDA Intel PCH: ALC3234 Analog (hw:0,0)
1. ALSA: HDA Intel PCH: HDMI 0 (hw:0,3)
API number 1
"""
ONLY_PULSE = """audio output devices:
0. ALSA: HDA Intel PCH: HDMI 0 (hw:0,3)
1. ALSA: pulse
API number 1
"""


class FakeProc:
    pid = 5150
    returncode = None

    def __init__(self) -> None:
        self.stderr = self._lines()

    async def _lines(self):  # noqa: ANN202
        return
        yield b""


def start_engine(
    listing: str, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, platform: str, api: str
) -> tuple[list[str], list[str]]:
    """Avvia il motore con audio, l'API `api` e `list_devices` finto. Ritorna la riga di comando
    di Pd e le API di cui si è chiesto l'elenco."""
    monkeypatch.setattr(sys, "platform", platform)
    lines: list[list[str]] = []
    listed: list[str] = []

    async def spawn(*line: str, **kwargs: object) -> FakeProc:
        lines.append(list(line))
        return FakeProc()

    def fake_listing(pd: Path, timeout: float = 5.0, api: str = "predefinita", **_: object) -> str:
        listed.append(api)
        return listing

    monkeypatch.setattr(asyncio, "create_subprocess_exec", spawn)
    monkeypatch.setattr(process_module, "list_devices", fake_listing)
    monkeypatch.setattr(process_module.winjob, "bind_to_app_lifetime", lambda pid: None)
    monkeypatch.setattr(process_module, "die_with_parent", lambda: {})
    pd = tmp_path / "pd"
    pd.write_text("")
    engine = EngineProcess(EngineConfig(pd_path=pd, api=api))

    async def run() -> None:
        await engine.start()
        if engine._log_task is not None:
            await engine._log_task

    asyncio.run(run())
    return lines[0], listed


def outdev(line: list[str]) -> str | None:
    return line[line.index("-audiooutdev") + 1] if "-audiooutdev" in line else None


def test_linux_portaudio_opens_the_default_device_not_the_first_card(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    line, listed = start_engine(LISTDEV_PORTAUDIO, tmp_path, monkeypatch, "linux", "portaudio")

    assert "-portaudio" in line and "-alsa" not in line
    assert outdev(line) == "4"  # «ALSA: default», non l'HDA Intel (0)
    assert listed == ["portaudio"]  # i numeri sono quelli di PortAudio, non di ALSA


def test_linux_portaudio_falls_back_to_pulse_when_there_is_no_default(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    line, _ = start_engine(ONLY_PULSE, tmp_path, monkeypatch, "linux", "portaudio")

    assert outdev(line) == "1"


def test_linux_portaudio_without_default_or_pulse_leaves_the_choice_to_pd(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    with caplog.at_level("WARNING", logger=process_module.logger.name):
        line, _ = start_engine(ONLY_HARDWARE, tmp_path, monkeypatch, "linux", "portaudio")

    assert "-portaudio" in line and outdev(line) is None
    assert "default" in caplog.text


def test_linux_portaudio_with_an_unreadable_listing_does_not_start(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    with pytest.raises(AudioOutputUnavailable):  # Pd aprirebbe `hw:0`: il servizio riprova
        start_engine("", tmp_path, monkeypatch, "linux", "portaudio")


def test_output_index_for_portaudio_on_linux_wants_the_alsa_host_api_prefix(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(sys, "platform", "linux")

    assert output_index(LISTDEV_PORTAUDIO, "default", api="portaudio") == 4
    assert output_index(LISTDEV_PORTAUDIO, "pulse", api="portaudio") == 3
    assert output_index(LISTDEV_PORTAUDIO, "ALSA", api="portaudio") is None


def test_windows_default_api_is_mmio_without_a_device_and_ignores_the_saved_preferences(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    line, listed = start_engine("", tmp_path, monkeypatch, "win32", "predefinita")

    assert "-mmio" in line and "-portaudio" not in line
    assert line.count("-noprefs") == 1
    assert outdev(line) is None and listed == []


def test_windows_explicit_portaudio_choice_wins_over_the_default_api(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    line, listed = start_engine("", tmp_path, monkeypatch, "win32", "portaudio")

    assert "-portaudio" in line and "-mmio" not in line
    assert line.count("-noprefs") == 1  # una volta sola, anche con un'API scelta a mano
    assert outdev(line) is None and listed == []  # i numeri di PortAudio li sceglie Pd

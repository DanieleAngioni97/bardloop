"""All'avvio il registro dice che audio Pd riceve: uscita scelta, API e flag effettivi. Con la
sola riga di comando (`-audiooutdev 1`) non si capisce quale uscita e quale API fossero: nei
ritorni «ronzio» da Windows serve saperlo senza rifare la prova."""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

import pytest

from lettore.engine import process as process_module
from lettore.engine.process import EngineConfig, describe_audio_start
from tests.engine.test_output_choice import (
    LISTING,
    SYSTEM_DEFAULT,
    FakePdRuns,
    start_engine,
)

PD = Path("pd-finto") / "pd"


@pytest.fixture
def macos(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(sys, "platform", "darwin")
    process_module._last_listings.clear()


@pytest.fixture
def windows(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(sys, "platform", "win32")


def test_describe_audio_start_names_the_output_the_device_number_and_the_flags(macos: None) -> None:
    line = EngineConfig().command_line(PD, 3010, output=1)

    text = describe_audio_start(line, SYSTEM_DEFAULT)

    assert SYSTEM_DEFAULT in text
    assert "-audiooutdev 1" in text
    assert "-r 48000" in text and "-audiobuf 25" in text
    assert "-nogui" not in text and "motore-porta" not in text  # solo i flag audio


def test_describe_audio_start_on_windows_names_mmio_and_the_windows_default(windows: None) -> None:
    line = EngineConfig().command_line(PD, 3010)

    text = describe_audio_start(line, None)

    assert "API mmio" in text and "-audiooutdev" not in text
    assert "-audiobuf 80" in text
    assert "predefinita di Windows" in text
    assert "Sound Mapper" not in text  # il Pd ufficiale non ha MME


def test_describe_audio_start_with_a_chosen_api_shows_it(windows: None) -> None:
    line = EngineConfig(api="portaudio").command_line(PD, 3010)

    text = describe_audio_start(line, None)

    assert "-portaudio" in text
    assert "-audiooutdev" not in text


def test_describe_audio_start_without_audio_says_so(macos: None) -> None:
    line = EngineConfig(no_audio=True).command_line(PD, 3010)

    assert "-noaudio" in describe_audio_start(line, None)


def test_engine_start_logs_the_audio_it_gives_to_pd(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture, macos: None
) -> None:
    monkeypatch.setattr(subprocess, "run", FakePdRuns(LISTING.encode()))
    caplog.set_level("INFO", logger=process_module.logger.name)

    start_engine(tmp_path, monkeypatch)

    [line] = [r.getMessage() for r in caplog.records if r.getMessage().startswith("audio del")]
    assert SYSTEM_DEFAULT in line and "-audiooutdev 1" in line

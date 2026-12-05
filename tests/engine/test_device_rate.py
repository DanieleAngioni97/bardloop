"""La frequenza nominale dell'uscita audio letta dal sistema (solo lettura)."""

from __future__ import annotations

import sys

import pytest

from lettore.engine import device_rate
from lettore.engine.audio_device import default_output_name
from lettore.engine.device_rate import DeviceRate, output_rate

macos_only = pytest.mark.skipif(sys.platform != "darwin", reason="CoreAudio c'è solo su macOS")


@pytest.mark.parametrize("platform", ["win32", "linux"])
def test_output_rate_where_the_system_is_not_read_says_why_instead_of_guessing(
    monkeypatch: pytest.MonkeyPatch, platform: str
) -> None:
    monkeypatch.setattr(device_rate.sys, "platform", platform)

    found = output_rate(None)

    assert found.hz is None
    assert found.note
    assert "Pd" in found.note or "sistema" in found.note.lower()


def test_output_rate_on_windows_points_to_the_sound_settings(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(device_rate.sys, "platform", "win32")

    assert "Impostazioni" in (output_rate(None).note or "")


@macos_only
def test_output_rate_reads_the_default_output_when_pd_names_no_device() -> None:
    found = output_rate(None)

    assert found.device == default_output_name()
    assert found.note is None
    assert found.hz is not None
    assert 8000 <= found.hz <= 384000


@macos_only
def test_output_rate_for_an_unknown_device_says_so() -> None:
    found = output_rate("Scheda che non esiste")

    assert found == DeviceRate(None, "Scheda che non esiste", found.note)
    assert found.note
    assert "Scheda che non esiste" in found.note


@macos_only
def test_output_rate_when_coreaudio_cannot_be_loaded_says_so(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def broken() -> None:
        raise OSError("CoreAudio mancante")

    monkeypatch.setattr(device_rate, "_frameworks", broken)

    found = output_rate(None)

    assert found.hz is None
    assert found.note
    assert "CoreAudio" in found.note

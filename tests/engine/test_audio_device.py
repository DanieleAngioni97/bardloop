from __future__ import annotations

import sys

import pytest

from lettore.engine import audio_device
from lettore.engine.audio_device import default_output_name


@pytest.mark.skipif(sys.platform != "darwin", reason="CoreAudio c'è solo su macOS")
def test_default_output_name_reads_the_macos_output() -> None:
    name = default_output_name()
    assert isinstance(name, str) and name.strip()


def test_default_output_name_on_windows_is_none_and_never_touches_ctypes(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Su Windows Pd apre il suo dispositivo predefinito: niente nome, niente CoreAudio."""
    monkeypatch.setattr(sys, "platform", "win32")
    monkeypatch.setattr(
        audio_device.ctypes, "CDLL", lambda *a, **k: pytest.fail("CoreAudio non c'è su Windows")
    )

    assert default_output_name() is None


def test_default_output_name_on_linux_is_the_alsa_default_and_never_touches_ctypes(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(sys, "platform", "linux")
    monkeypatch.setattr(
        audio_device.ctypes, "CDLL", lambda *a, **k: pytest.fail("CoreAudio non c'è su Linux")
    )

    assert default_output_name() == "default"


def test_default_output_name_on_an_unknown_system_is_none(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(sys, "platform", "freebsd14")

    assert default_output_name() is None

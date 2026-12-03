from __future__ import annotations

import sys

import pytest

from lettore.engine.audio_device import default_output_name


@pytest.mark.skipif(sys.platform != "darwin", reason="CoreAudio c'è solo su macOS")
def test_default_output_name_reads_the_macos_output() -> None:
    name = default_output_name()
    assert isinstance(name, str) and name.strip()


def test_default_output_name_without_coreaudio_is_none(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(sys, "platform", "linux")
    assert default_output_name() is None

"""Le impostazioni audio avanzate (API, frequenza, buffer) nella riga di comando di Pd.

Flag letti nei sorgenti di Pd 0.56-5 (s_main.c): `-mmio` solo con USEAPI_MMIO (Windows),
`-portaudio` con USEAPI_PORTAUDIO (Windows e Linux, anche nel pacchetto), `-alsa`/`-alsaadd` con
ALSA (Linux). Su macOS la sola API è Core Audio tramite PortAudio.
"""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

from lettore.engine.process import EngineConfig, available_audio_apis


def line_for(platform: str, monkeypatch: pytest.MonkeyPatch, **config: object) -> list[str]:
    monkeypatch.setattr(sys, "platform", platform)
    pd = Path("pd.exe") if platform == "win32" else Path("/bin/pd")
    output = config.pop("output", None)
    return EngineConfig(**config).command_line(pd, 3010, output)  # type: ignore[arg-type]


def value_of(line: list[str], flag: str) -> str:
    return line[line.index(flag) + 1]


@pytest.mark.parametrize(
    ("platform", "expected"),
    [
        ("win32", ["predefinita", "portaudio"]),
        ("linux", ["predefinita", "portaudio"]),
        ("darwin", ["predefinita"]),
    ],
)
def test_available_apis_are_the_real_ones_of_each_system(
    platform: str, expected: list[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(sys, "platform", platform)

    assert available_audio_apis() == expected


def test_windows_default_api_is_mmio_and_leaves_out_portaudio_and_the_device(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # il PortAudio del Pd ufficiale non ha MME: il suo dispositivo 0 non è il predefinito
    line = line_for("win32", monkeypatch)

    assert "-mmio" in line
    assert "-portaudio" not in line and "-audiooutdev" not in line


def test_windows_portaudio_is_a_choice_and_names_no_device(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    line = line_for("win32", monkeypatch, api="portaudio")

    assert "-portaudio" in line and "-mmio" not in line
    assert "-audiooutdev" not in line


def test_linux_portaudio_replaces_alsa_and_passes_the_given_output(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # l'indice è quello di `-listdev -portaudio`, scelto dal motore (test_output_portaudio.py)
    line = line_for("linux", monkeypatch, api="portaudio", output=3)

    assert "-portaudio" in line and value_of(line, "-audiooutdev") == "3"
    assert "-alsa" not in line and "-alsaadd" not in line


def test_linux_default_api_is_still_alsa_with_the_chosen_output(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    line = line_for("linux", monkeypatch, output=3)

    assert "-alsa" in line and "-portaudio" not in line
    assert value_of(line, "-audiooutdev") == "3"


@pytest.mark.parametrize("platform", ["darwin", "linux"])
def test_an_api_of_another_system_falls_back_to_the_default(
    platform: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    # il file delle impostazioni può arrivare da un altro computer
    assert line_for(platform, monkeypatch, api="mmio") == line_for(platform, monkeypatch)


def test_windows_reads_the_saved_mmio_id_as_the_default(monkeypatch: pytest.MonkeyPatch) -> None:
    assert line_for("win32", monkeypatch, api="mmio") == line_for("win32", monkeypatch)


@pytest.mark.parametrize("rate", [44100, 48000, 88200, 96000])
def test_rate_and_buffer_go_to_pd(rate: int, monkeypatch: pytest.MonkeyPatch) -> None:
    line = line_for("darwin", monkeypatch, rate=rate, audiobuf_ms=60)

    assert value_of(line, "-r") == str(rate)
    assert value_of(line, "-audiobuf") == "60"


def test_without_audio_no_api_flag_is_passed(monkeypatch: pytest.MonkeyPatch) -> None:
    line = line_for("win32", monkeypatch, api="mmio", no_audio=True)

    assert "-noaudio" in line and "-mmio" not in line


def test_the_window_goes_to_pd_with_a_send_after_the_port(monkeypatch: pytest.MonkeyPatch) -> None:
    line = line_for("linux", monkeypatch, window_pieces=7)

    sends = [line[i + 1] for i, arg in enumerate(line) if arg == "-send"]
    assert sends == ["motore-porta 3010", "motore-comando finestra 7"]
    assert line[-1].endswith("motore.pd")


def test_without_a_window_pd_keeps_its_own(monkeypatch: pytest.MonkeyPatch) -> None:
    line = line_for("linux", monkeypatch)

    assert [line[i + 1] for i, arg in enumerate(line) if arg == "-send"] == ["motore-porta 3010"]

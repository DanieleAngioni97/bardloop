"""Le protezioni dello strumento BlackHole: senza BlackHole nell'elenco di Pd non parte nulla.

Niente audio, niente Pd: l'elenco dei dispositivi è un testo e l'avvio è intercettato.
"""

from __future__ import annotations

import asyncio
import sys
from pathlib import Path

import pytest

from lettore.engine import process
from lettore.engine.engine import Engine
from tests.engine.blackhole import (
    DEVICE,
    REAL_AUDIO_ENV,
    BlackHole,
    BlackHoleConfig,
    BlackHoleUnavailable,
    NotBlackHole,
    engine_on_blackhole,
    input_index,
    real_audio_enabled,
    recorder_command,
    resolve,
)

pytestmark = pytest.mark.skipif(
    sys.platform.startswith("linux"),
    reason="elenchi con le etichette «Core Audio» di macOS: su Linux Pd scrive le uscite ALSA",
)

# come lo scrive `pd -listdev`: gli ingressi e le uscite hanno numerazioni diverse
LISTING = """audio input devices:
0. Core Audio: BlackHole 2ch
1. Core Audio: Microfono MacBook Air
audio output devices:
0. Core Audio: BenQ GW2470
1. Core Audio: BlackHole 2ch
2. Core Audio: Altoparlanti MacBook Air
API number 4
"""
WITHOUT_BLACKHOLE = LISTING.replace("BlackHole 2ch", "Altro")
ONLY_AN_OUTPUT = LISTING.replace("0. Core Audio: BlackHole 2ch", "0. Core Audio: Altro")
CORE_AUDIO_ID = 77


def blackhole() -> BlackHole:
    return resolve(LISTING, CORE_AUDIO_ID)


def test_input_index_reads_the_inputs_section_not_the_outputs() -> None:
    assert input_index(LISTING, DEVICE) == 0
    assert (
        input_index(LISTING.replace("0. Core Audio: BlackHole", "0. Core Audio: X"), DEVICE) is None
    )


def test_resolve_takes_the_output_and_the_input_numbers_from_the_listing() -> None:
    found = resolve(LISTING, CORE_AUDIO_ID)

    assert (found.output, found.input, found.core_audio_id) == (1, 0, CORE_AUDIO_ID)


@pytest.mark.parametrize(
    "listing", ["", WITHOUT_BLACKHOLE, ONLY_AN_OUTPUT, "audio output devices:\n"]
)
def test_resolve_refuses_a_listing_without_blackhole_as_input_and_output(listing: str) -> None:
    with pytest.raises(BlackHoleUnavailable, match=DEVICE):
        resolve(listing, CORE_AUDIO_ID)


def test_config_command_line_passes_the_blackhole_output_explicitly(tmp_path: Path) -> None:
    config = BlackHoleConfig(no_audio=False, blackhole_output=1)

    line = config.command_line(tmp_path / "pd", 3010, output=1)

    assert line[line.index("-audiooutdev") + 1] == "1"
    assert "-noaudio" not in line
    assert "-noadc" in line


@pytest.mark.parametrize("output", [None, 0, 2])
def test_config_command_line_refuses_any_output_that_is_not_blackhole(
    tmp_path: Path, output: int | None
) -> None:
    config = BlackHoleConfig(no_audio=False, blackhole_output=1)

    with pytest.raises(NotBlackHole):
        config.command_line(tmp_path / "pd", 3010, output=output)


def test_config_command_line_refuses_to_run_without_audio(tmp_path: Path) -> None:
    with pytest.raises(NotBlackHole):
        BlackHoleConfig(no_audio=True, blackhole_output=1).command_line(
            tmp_path / "pd", 3010, output=1
        )


def start_engine_capturing_the_launch(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, found: BlackHole
) -> tuple[list[tuple[object, ...]], BaseException | None]:
    """Avvia il motore con l'avvio di Pd intercettato: ritorna la riga di comando che avrebbe."""
    fake_pd = tmp_path / "pd"
    fake_pd.write_text("")
    launched: list[tuple[object, ...]] = []

    async def capture(*args: object, **kwargs: object) -> None:
        launched.append(args)
        raise RuntimeError("avvio intercettato")

    def no_listdev(*args: object, **kwargs: object) -> None:
        raise AssertionError("l'elenco si legge una volta, prima del carico")

    monkeypatch.setattr(process.asyncio, "create_subprocess_exec", capture)
    monkeypatch.setattr(process.subprocess, "run", no_listdev)
    config = BlackHoleConfig(pd_path=fake_pd, port=0, no_audio=False, blackhole_output=found.output)
    error: BaseException | None = None
    with engine_on_blackhole(found):
        try:
            asyncio.run(Engine(config, on_event=lambda e: None).start())
        except RuntimeError as caught:
            error = caught
    return launched, error


def test_engine_on_blackhole_starts_pd_on_the_blackhole_output_whatever_the_system_default(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # l'uscita predefinita del sistema sono le casse: non deve contare
    monkeypatch.setattr(process, "default_output_name", lambda: "Altoparlanti MacBook Air")

    launched, error = start_engine_capturing_the_launch(tmp_path, monkeypatch, blackhole())

    assert str(error) == "avvio intercettato"
    (line,) = launched
    assert line[line.index("-audiooutdev") + 1] == "1"


def test_engine_on_blackhole_leaves_the_engine_untouched_afterwards(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    before = (process.default_output_name, process.list_devices)

    start_engine_capturing_the_launch(tmp_path, monkeypatch, blackhole())

    assert (process.default_output_name, process.list_devices) == before


def test_engine_refuses_to_start_when_the_config_names_another_output(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    other = BlackHole(CORE_AUDIO_ID, output=2, input=0, listing=LISTING)  # le casse, non BlackHole
    config_for_blackhole = BlackHole(CORE_AUDIO_ID, output=1, input=0, listing=LISTING)
    fake_pd = tmp_path / "pd"
    fake_pd.write_text("")
    launched: list[object] = []

    async def capture(*args: object, **kwargs: object) -> None:
        launched.append(args)

    monkeypatch.setattr(process.asyncio, "create_subprocess_exec", capture)
    config = BlackHoleConfig(pd_path=fake_pd, no_audio=False, blackhole_output=other.output)

    with engine_on_blackhole(config_for_blackhole), pytest.raises(NotBlackHole):
        asyncio.run(Engine(config, on_event=lambda e: None).start())

    assert launched == []


def test_recorder_command_opens_blackhole_explicitly_as_input_and_output(tmp_path: Path) -> None:
    line = recorder_command(tmp_path / "pd", tmp_path / "rec.pd", blackhole(), 48000, 500)

    assert line[line.index("-audioindev") + 1] == "0"
    assert line[line.index("-audiooutdev") + 1] == "1"
    assert line[line.index("-r") + 1] == "48000"
    assert line[line.index("-audiobuf") + 1] == "500"
    assert "-noaudio" not in line
    assert line[-1] == str(tmp_path / "rec.pd")


def test_real_audio_runs_only_with_the_explicit_environment_variable() -> None:
    assert not real_audio_enabled({})
    assert not real_audio_enabled({REAL_AUDIO_ENV: "0"})
    assert not real_audio_enabled({REAL_AUDIO_ENV: "true"})
    assert real_audio_enabled({REAL_AUDIO_ENV: "1"})

"""La diagnostica del motore: ultime righe di stderr di Pd, riga di comando, dispositivi."""

from __future__ import annotations

import asyncio
import logging
import sys
from pathlib import Path

import pytest

from lettore.config import resources_dir
from lettore.engine import engine as engine_module
from lettore.engine import process
from lettore.engine.device_rate import DeviceRate
from lettore.engine.engine import Engine
from lettore.engine.process import (
    BUNDLED_PD_VERSION,
    STDERR_TAIL_LINES,
    EngineConfig,
    EngineDiagnostics,
    EngineProcess,
    pd_version_from,
)
from tests.engine.test_motore_tempo_reale import free_port

# Pd finto: con `-listdev` elenca due schede, altrimenti scrive 250 righe e resta acceso un attimo
FAKE_PD = """#!/bin/sh
for arg in "$@"; do
  if [ "$arg" = "-listdev" ]; then
    echo "audio output devices:" >&2
    echo "0. Scheda finta" >&2
    exit 0
  fi
done
i=1
while [ $i -le 250 ]; do
  echo "riga $i" >&2
  i=$((i + 1))
done
exec sleep 2
"""

posix_only = pytest.mark.skipif(sys.platform == "win32", reason="il Pd finto è uno script di shell")


@pytest.fixture(autouse=True)
def no_output_to_pick(monkeypatch: pytest.MonkeyPatch) -> None:
    """Il Pd finto non elenca le uscite del Mac: qui non se ne sceglie nessuna (la scelta è in
    `test_output_choice.py`)."""
    monkeypatch.setattr(process, "default_output_name", lambda: None)


def fake_pd(tmp_path: Path) -> Path:
    fake = tmp_path / "pd"
    fake.write_text(FAKE_PD)
    fake.chmod(0o755)
    return fake


async def wait_for_line(tail: object, last: str) -> None:
    async with asyncio.timeout(5):
        while not (lines := tail()) or lines[-1] != last:  # type: ignore[operator]
            await asyncio.sleep(0.02)


@posix_only
def test_stderr_tail_keeps_only_the_last_lines_and_the_log_is_unchanged(
    tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    process = EngineProcess(EngineConfig(pd_path=fake_pd(tmp_path), port=free_port()))

    async def scenario() -> list[str]:
        await process.start()
        try:
            await wait_for_line(process.stderr_tail, "riga 250")
            return process.stderr_tail()
        finally:
            await process.stop()

    with caplog.at_level(logging.INFO, logger="lettore.engine.process"):
        tail = asyncio.run(scenario())

    assert len(tail) == STDERR_TAIL_LINES
    assert tail[0] == "riga 51"
    assert tail[-1] == "riga 250"
    # nel registro finiscono tutte le righe, come prima
    assert "Pd: riga 1" in caplog.text
    assert "Pd: riga 250" in caplog.text


@posix_only
def test_diagnostics_report_the_command_line_the_request_and_the_devices(tmp_path: Path) -> None:
    pd = fake_pd(tmp_path)
    config = EngineConfig(pd_path=pd, port=free_port(), rate=44100, audiobuf_ms=60)
    engine = Engine(config, lambda event: None)

    async def scenario() -> EngineDiagnostics:
        # il motore vero non si collega al Pd finto: si avvia solo il processo
        await engine._process.start()
        try:
            await wait_for_line(engine._process.stderr_tail, "riga 250")
            return await engine.diagnostics()
        finally:
            await engine._process.stop()

    found = asyncio.run(scenario())

    assert found.pd_path == pd
    assert found.command_line is not None
    assert found.command_line[0] == str(pd)
    assert "-audiobuf" in found.command_line
    assert (found.rate, found.audiobuf_ms) == (44100, 60)
    assert "0. Scheda finta" in found.devices
    assert found.stderr[-1] == "riga 250"


def test_diagnostics_without_pd_say_so_instead_of_failing(tmp_path: Path) -> None:
    config = EngineConfig(pd_path=tmp_path / "manca" / "pd", port=free_port())
    found = asyncio.run(Engine(config, lambda event: None).diagnostics())

    assert found.pd_path is None
    assert found.command_line is None
    assert found.devices == ""
    assert found.stderr == []


@pytest.mark.parametrize(
    ("pd", "version"),
    [
        (Path("/Applications/Pd-0.56-5.app/Contents/Resources/bin/pd"), "0.56-5"),
        (Path("/Applications/Pd-0.54-1.app/Contents/Resources/bin/pd"), "0.54-1"),
        (Path("/usr/bin/pd"), None),
        (Path("C:/Program Files/Pd/bin/pd.exe"), None),
    ],
)
def test_pd_version_is_read_from_the_install_folder_when_it_names_it(
    pd: Path, version: str | None
) -> None:
    assert pd_version_from(pd) == version


def test_pd_version_of_the_bundled_pd_is_known_even_without_a_versioned_folder() -> None:
    # il Pd dentro l'app (Windows e Linux; su macOS pure) sta in «pd/bin», senza versione nel nome
    for name in ("pd.exe", "pd"):
        assert pd_version_from(resources_dir() / "pd" / "bin" / name) == BUNDLED_PD_VERSION


def test_pd_version_of_a_pd_outside_the_app_without_a_versioned_folder_stays_unknown(
    tmp_path: Path,
) -> None:
    assert pd_version_from(tmp_path / "bin" / "pd.exe") is None


@posix_only
def test_diagnostics_name_the_output_pd_opened_its_rate_and_the_audio_problems(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    asked: list[str | None] = []

    def fake_output_rate(name: str | None) -> DeviceRate:
        asked.append(name)
        return DeviceRate(44100, name, None)

    monkeypatch.setattr(process, "default_output_name", lambda: "Scheda finta")
    monkeypatch.setattr(process, "output_index", lambda devices, name: 0)
    monkeypatch.setattr(engine_module, "output_rate", fake_output_rate)
    config = EngineConfig(pd_path=fake_pd(tmp_path), port=free_port(), no_audio=False)
    engine = Engine(config, lambda event: None)

    async def scenario() -> EngineDiagnostics:
        await engine._process.start()
        try:
            await wait_for_line(engine._process.stderr_tail, "riga 250")
            engine._process._stderr_tail.append("restart alsa output")
            return await engine.diagnostics()
        finally:
            await engine._process.stop()

    found = asyncio.run(scenario())

    assert asked == ["Scheda finta"]
    assert found.device_rate == DeviceRate(44100, "Scheda finta", None)
    assert [(p.kind, p.line) for p in found.audio_problems] == [
        ("interruzione", "restart alsa output")
    ]


def test_diagnostics_without_a_started_pd_read_the_default_output(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    asked: list[str | None] = []

    def fake_output_rate(name: str | None) -> DeviceRate:
        asked.append(name)
        return DeviceRate(None, None, "non si legge")

    monkeypatch.setattr(engine_module, "output_rate", fake_output_rate)
    monkeypatch.setattr(engine_module, "list_devices", lambda *a, **k: "")  # niente script di shell
    config = EngineConfig(pd_path=fake_pd(tmp_path), port=free_port())

    found = asyncio.run(Engine(config, lambda event: None).diagnostics())

    assert asked == [None]
    assert found.device_rate.note == "non si legge"
    assert found.audio_problems == []


def test_diagnostics_report_the_rate_and_buffer_set_by_the_saved_defaults(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(engine_module, "output_rate", lambda name: DeviceRate(None, None, "-"))
    monkeypatch.setattr(engine_module, "list_devices", lambda *a, **k: "")  # niente script di shell
    engine = Engine(EngineConfig(pd_path=fake_pd(tmp_path), port=free_port()), lambda event: None)
    engine.set_audio("coreaudio", 44100, 120)

    found = asyncio.run(engine.diagnostics())

    assert (found.rate, found.audiobuf_ms) == (44100, 120)

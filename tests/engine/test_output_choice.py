"""La scelta dell'uscita audio quando `pd -listdev` è lento o l'uscita non c'è.

Bug visto con la macchina carica: `-listdev` superava i 5 s, l'elenco tornava vuoto e il motore
partiva senza `-audiooutdev`, cioè sul dispositivo 0 della lista di Pd: sul Mac può essere
BlackHole (nessun suono) o un'uscita diversa da quella scelta. Qui Pd è finto (`subprocess.run`
e `create_subprocess_exec` sostituiti): nessun processo parte, nessun suono esce.
"""

from __future__ import annotations

import asyncio
import subprocess
import sys
from collections.abc import Iterator
from pathlib import Path

import pytest

from lettore.engine import engine as engine_module
from lettore.engine import process as process_module
from lettore.engine.device_rate import DeviceRate
from lettore.engine.engine import Engine
from lettore.engine.process import (
    AudioOutputUnavailable,
    EngineConfig,
    EngineProcess,
    EngineUnavailable,
    last_known_devices,
    list_devices,
    pick_output,
)

# come lo stampa Pd su macOS (CoreAudio): il dispositivo 0 è un'uscita virtuale
LISTING = """audio input devices:
0. Core Audio: MacBook Air Microphone
audio output devices:
0. Core Audio: BlackHole 2ch
1. Core Audio: Altoparlanti MacBook Air
2. Core Audio: AirPods di Daniele
API number 5

no MIDI input devices found
"""
SYSTEM_DEFAULT = "Altoparlanti MacBook Air"


@pytest.fixture(autouse=True)
def macos(monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    monkeypatch.setattr(sys, "platform", "darwin")
    process_module._last_listings.clear()
    yield
    process_module._last_listings.clear()


class FakePdRuns:
    """`subprocess.run` finto: ogni chiamata consuma un esito (byte o eccezione)."""

    def __init__(self, *outcomes: bytes | Exception) -> None:
        self.outcomes = list(outcomes)
        self.timeouts: list[float] = []

    def __call__(self, line: list[str], **kwargs: object) -> subprocess.CompletedProcess[bytes]:
        self.timeouts.append(float(kwargs["timeout"]))  # type: ignore[arg-type]
        outcome = self.outcomes.pop(0)
        if isinstance(outcome, Exception):
            raise outcome
        return subprocess.CompletedProcess(line, 0, stdout=b"", stderr=outcome)


def timeout() -> subprocess.TimeoutExpired:
    return subprocess.TimeoutExpired("pd", 5.0)


def pd_file(tmp_path: Path) -> Path:
    pd = tmp_path / "pd"
    pd.write_text("")
    return pd


# --- list_devices: riprova e memoria dell'ultimo elenco ---


def test_list_devices_retries_after_a_timeout_with_a_longer_wait(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    runs = FakePdRuns(timeout(), LISTING.encode())
    monkeypatch.setattr(subprocess, "run", runs)

    assert list_devices(pd_file(tmp_path)) == LISTING
    assert runs.timeouts == [5.0, 10.0]


def test_list_devices_gives_up_after_three_attempts_up_to_20_seconds(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    runs = FakePdRuns(timeout(), OSError("pd sparito"), timeout())
    monkeypatch.setattr(subprocess, "run", runs)

    assert list_devices(pd_file(tmp_path)) == ""
    assert runs.timeouts == [5.0, 10.0, 20.0]


def test_list_devices_retries_when_pd_answers_without_the_output_list(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Pd può uscire subito con un errore, o con l'elenco troncato: non è un elenco."""
    runs = FakePdRuns(b"audio input devices:\n0. Core Audio: Mic\n", LISTING.encode())
    monkeypatch.setattr(subprocess, "run", runs)

    assert list_devices(pd_file(tmp_path)) == LISTING


def test_list_devices_never_answers_with_an_old_listing_when_a_later_read_fails(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Dopo che un DAC USB si stacca gli indici dell'elenco vecchio sono spostati: all'avvio
    un elenco non riletto non vale, vuoto è meglio di un dispositivo sbagliato."""
    pd = pd_file(tmp_path)
    monkeypatch.setattr(subprocess, "run", FakePdRuns(LISTING.encode()))
    assert list_devices(pd) == LISTING

    monkeypatch.setattr(subprocess, "run", FakePdRuns(timeout(), timeout(), timeout()))

    assert list_devices(pd) == ""


def test_last_known_devices_returns_the_last_good_listing_for_the_diagnostics(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    pd = pd_file(tmp_path)
    assert last_known_devices(pd) == ""
    monkeypatch.setattr(subprocess, "run", FakePdRuns(LISTING.encode()))
    list_devices(pd)

    assert last_known_devices(pd) == LISTING


def test_last_known_devices_never_returns_the_listing_of_another_pd(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(subprocess, "run", FakePdRuns(LISTING.encode()))
    list_devices(pd_file(tmp_path))
    other = tmp_path / "altro" / "pd"
    other.parent.mkdir()
    other.write_text("")

    assert last_known_devices(other) == ""


# --- pick_output: l'uscita scelta, poi quella predefinita, mai il dispositivo 0 a caso ---


def test_pick_output_finds_the_system_default_by_name_not_the_first_device() -> None:
    assert pick_output(LISTING, SYSTEM_DEFAULT) == 1


def test_pick_output_with_no_known_output_refuses_instead_of_taking_device_zero() -> None:
    with pytest.raises(AudioOutputUnavailable) as error:
        pick_output(LISTING, "Uscita che non c'è")

    assert "Uscita che non c'è" in str(error.value)


def test_pick_output_with_an_unreadable_listing_asks_to_retry() -> None:
    with pytest.raises(AudioOutputUnavailable, match="Non riesco a leggere le uscite audio"):
        pick_output("", SYSTEM_DEFAULT)


def test_audio_output_unavailable_is_an_engine_unavailable() -> None:
    """Il servizio già mostra `EngineUnavailable` come stato di errore del motore."""
    assert issubclass(AudioOutputUnavailable, EngineUnavailable)


# --- avvio del motore ---


class FakeProc:
    pid = 5150
    returncode = None

    def __init__(self) -> None:
        self.stderr = self._lines()

    async def _lines(self):  # noqa: ANN202
        return
        yield b""


def start_engine(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, system_default: str | None = SYSTEM_DEFAULT
) -> tuple[EngineProcess, list[list[str]], Exception | None]:
    """Avvia `EngineProcess` con l'audio acceso e Pd finto. Ritorna il motore, le righe di
    comando con cui è partito un Pd (nessuna se l'avvio è rifiutato) e l'errore dell'avvio."""
    spawned: list[list[str]] = []

    async def spawn(*line: str, **kwargs: object) -> FakeProc:
        spawned.append(list(line))
        return FakeProc()

    monkeypatch.setattr(asyncio, "create_subprocess_exec", spawn)
    monkeypatch.setattr(process_module, "default_output_name", lambda: system_default)
    engine = EngineProcess(EngineConfig(pd_path=pd_file(tmp_path)))
    failure: Exception | None = None

    async def run() -> None:
        nonlocal failure
        try:
            await engine.start()
        except EngineUnavailable as error:
            failure = error
            return
        if engine._log_task is not None:
            await engine._log_task

    asyncio.run(run())
    return engine, spawned, failure


def test_engine_start_with_a_listing_that_times_out_never_opens_device_zero(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(subprocess, "run", FakePdRuns(timeout(), timeout(), timeout()))

    _, spawned, failure = start_engine(tmp_path, monkeypatch)

    assert spawned == []  # nessun Pd sul dispositivo 0
    assert isinstance(failure, AudioOutputUnavailable)
    assert "Non riesco a leggere le uscite audio" in str(failure)


def test_engine_start_with_the_system_default_missing_from_the_listing_never_opens_device_zero(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(subprocess, "run", FakePdRuns(LISTING.encode()))

    _, spawned, failure = start_engine(tmp_path, monkeypatch, system_default="AirPods spenti")

    assert spawned == []
    assert isinstance(failure, AudioOutputUnavailable)
    assert "AirPods spenti" in str(failure)


def test_engine_start_after_a_slow_second_attempt_opens_the_system_default(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(subprocess, "run", FakePdRuns(timeout(), LISTING.encode()))

    _, spawned, failure = start_engine(tmp_path, monkeypatch)

    assert failure is None
    line = spawned[0]
    assert line[line.index("-audiooutdev") + 1] == "1"  # Altoparlanti, non BlackHole (0)


def test_engine_start_never_reuses_the_previous_listing_when_the_next_read_fails(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Un elenco vecchio può avere gli indici spostati (DAC USB staccato): si aprirebbe in
    silenzio il dispositivo sbagliato. Meglio il rifiuto, e il ritento del servizio."""
    pd = pd_file(tmp_path)
    monkeypatch.setattr(subprocess, "run", FakePdRuns(LISTING.encode()))
    list_devices(pd)  # per esempio la diagnostica, o un avvio precedente
    monkeypatch.setattr(subprocess, "run", FakePdRuns(timeout(), timeout(), timeout()))

    _, spawned, failure = start_engine(tmp_path, monkeypatch)

    assert spawned == []
    assert isinstance(failure, AudioOutputUnavailable)


def test_engine_start_without_audio_does_not_read_the_listing(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(
        subprocess, "run", lambda *a, **k: pytest.fail("senza audio non serve l'elenco")
    )
    spawned: list[list[str]] = []

    async def spawn(*line: str, **kwargs: object) -> FakeProc:
        spawned.append(list(line))
        return FakeProc()

    monkeypatch.setattr(asyncio, "create_subprocess_exec", spawn)
    engine = EngineProcess(EngineConfig(pd_path=pd_file(tmp_path), no_audio=True))

    async def run() -> None:
        await engine.start()
        if engine._log_task is not None:
            await engine._log_task

    asyncio.run(run())

    assert "-noaudio" in spawned[0]


def test_engine_start_with_another_audio_api_does_not_pick_by_name(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Con un'API scelta dall'utente i nomi dell'elenco sono altri: niente scelta, niente
    rifiuto, e Pd apre il predefinito di quell'API."""
    monkeypatch.setattr(process_module, "available_audio_apis", lambda: ["predefinita", "mmio"])
    monkeypatch.setattr(
        subprocess, "run", lambda *a, **k: pytest.fail("con un'altra API non si legge l'elenco")
    )
    spawned: list[list[str]] = []

    async def spawn(*line: str, **kwargs: object) -> FakeProc:
        spawned.append(list(line))
        return FakeProc()

    monkeypatch.setattr(asyncio, "create_subprocess_exec", spawn)
    monkeypatch.setattr(process_module, "default_output_name", lambda: SYSTEM_DEFAULT)
    engine = EngineProcess(EngineConfig(pd_path=pd_file(tmp_path), api="mmio"))

    async def run() -> None:
        await engine.start()
        if engine._log_task is not None:
            await engine._log_task

    asyncio.run(run())

    assert "-audiooutdev" not in spawned[0]
    assert engine.output_name is None


def test_engine_start_remembers_the_output_it_picked(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(subprocess, "run", FakePdRuns(LISTING.encode()))

    engine, _, failure = start_engine(tmp_path, monkeypatch)

    assert failure is None
    assert engine.output_name == SYSTEM_DEFAULT


# --- diagnostica: legge a parte, può usare l'ultimo elenco, non tocca l'avvio ---


def diagnose(tmp_path: Path) -> str:
    config = EngineConfig(pd_path=pd_file(tmp_path))
    return asyncio.run(Engine(config, lambda event: None).diagnostics()).devices


def test_diagnostics_fall_back_to_the_last_good_listing_when_the_read_fails(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(engine_module, "output_rate", lambda *_: DeviceRate(None, None, None))
    monkeypatch.setattr(subprocess, "run", FakePdRuns(LISTING.encode()))
    list_devices(pd_file(tmp_path))
    monkeypatch.setattr(subprocess, "run", FakePdRuns(timeout(), timeout(), timeout()))

    assert diagnose(tmp_path) == LISTING


def test_diagnostics_try_listdev_once_so_the_page_does_not_wait_35_seconds(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(engine_module, "output_rate", lambda *_: DeviceRate(None, None, None))
    runs = FakePdRuns(timeout(), timeout(), timeout())
    monkeypatch.setattr(subprocess, "run", runs)

    assert diagnose(tmp_path) == ""
    assert runs.timeouts == [5.0]

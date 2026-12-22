"""Il motore audio su Windows (impostazioni avanzate, uscita, riavvio, diagnostica), simulato da
macOS e da Linux: `sys.platform` finto, `subprocess` e processi finti, Job Object finto. Nessun Pd
parte e nessun suono esce; i test girano uguali su un PC Windows (CI).

Gli elenchi di `pd -listdev` sono ricostruiti dai sorgenti di Pd 0.56-5 e dai nomi delle host API
di PortAudio, con le lingue e gli accenti di un Windows italiano: non catturati da un PC vero. Ciò
che solo un PC vero può dire (nomi veri, API che si apre, suono) è in `docs/da-verificare.md`.
"""

from __future__ import annotations

import asyncio
import locale
import subprocess
import sys
from pathlib import Path

import pytest

from lettore.engine import engine as engine_module
from lettore.engine import process as process_module
from lettore.engine import winjob
from lettore.engine.audio_problems import OPENING, AudioProblem, find_audio_problems
from lettore.engine.engine import Engine
from lettore.engine.process import EngineConfig, EngineProcess, last_known_devices, list_devices

# `-portaudio`: nome della host API di PortAudio, due punti, nome del dispositivo. Il primo è il
# «mapper» di MME, che segue l'uscita predefinita di Windows e si chiama come la lingua del sistema;
# i nomi MME sono tagliati a 31 caratteri (la «e» di «Headset» non c'è più).
PORTAUDIO_LISTING = """audio input devices:
0. MME: Mapper suoni Microsoft - Input
1. MME: Microfono (Realtek(R) Audio)
2. Windows DirectSound: Driver di acquisizione audio primario
audio output devices:
0. MME: Mapper suoni Microsoft - Output
1. MME: Altoparlanti (Realtek(R) Audio)
2. MME: Cuffie (Logitech G335 Gaming He
3. Windows DirectSound: Driver audio primario
4. Windows WASAPI: Altoparlanti (Realtek(R) Audio)
5. Windows WDM-KS: Altoparlanti (Realtek HD Audio output)
API number 4

no MIDI input devices found
no MIDI output devices found
"""

# `-mmio`: i dispositivi veri, senza prefisso e senza mapper (s_audio_mmio.c, `mmio_getdevs`)
MMIO_LISTING = """audio input devices:
0. Microfono (Realtek(R) Audio)
audio output devices:
0. Altoparlanti (Realtek(R) Audio)
1. Cuffie (Logitech G335 Gaming He
API number 3

no MIDI input devices found
"""


@pytest.fixture(autouse=True)
def windows(monkeypatch: pytest.MonkeyPatch) -> list[int]:
    """Windows finto. Ritorna i PID che il Job Object finto ha ricevuto."""
    monkeypatch.setattr(sys, "platform", "win32")
    monkeypatch.setattr(process_module.shutil, "which", lambda name, *a, **k: None)
    process_module._last_listings.clear()
    bound: list[int] = []
    monkeypatch.setattr(winjob, "bind_to_app_lifetime", lambda pid: bound.append(pid) or True)
    return bound


def fake_run(calls: list[dict[str, object]], *outcomes: bytes | Exception):  # noqa: ANN201
    """`subprocess.run` finto: ogni chiamata consuma un esito (stderr di Pd, o un'eccezione); con
    uno solo, vale per tutte le chiamate."""
    pending = list(outcomes)

    def run(line: list[str], **kwargs: object) -> subprocess.CompletedProcess[bytes]:
        calls.append({"line": line, **kwargs})
        outcome = pending.pop(0) if len(pending) > 1 else pending[0]
        if isinstance(outcome, Exception):
            raise outcome
        return subprocess.CompletedProcess(line, 0, stdout=b"", stderr=outcome)

    return run


def value_of(line: list[str], flag: str) -> str:
    return line[line.index(flag) + 1]


# --- l'elenco dei dispositivi come lo scrive Pd su Windows ---


@pytest.mark.parametrize("listing", [PORTAUDIO_LISTING, MMIO_LISTING])
def test_list_devices_keeps_the_accented_localized_names_of_windows(
    listing: str, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(subprocess, "run", fake_run([], listing.encode()))

    found = list_devices(tmp_path / "pd.exe")

    assert found == listing
    assert "Altoparlanti (Realtek(R) Audio)" in found


def test_list_devices_reads_the_crlf_line_ends_of_a_windows_console(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Il flusso di testo di Windows scrive «\\r\\n»: l'elenco si riconosce e si divide uguale."""
    crlf = PORTAUDIO_LISTING.replace("\n", "\r\n")
    monkeypatch.setattr(subprocess, "run", fake_run([], crlf.encode()))

    found = list_devices(tmp_path / "pd.exe")

    assert process_module.OUTPUT_LIST_HEADER in found
    assert "1. MME: Altoparlanti (Realtek(R) Audio)" in found.splitlines()


def test_list_devices_with_the_default_api_asks_pd_for_the_mmio_devices(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    calls: list[dict[str, object]] = []
    monkeypatch.setattr(subprocess, "run", fake_run(calls, MMIO_LISTING.encode()))

    list_devices(tmp_path / "pd.exe")

    line = calls[0]["line"]
    assert isinstance(line, list)
    assert "-mmio" in line and "-portaudio" not in line
    assert "-noaudio" in line and "-listdev" in line  # senza aprire l'audio


def test_list_devices_with_portaudio_chosen_asks_for_portaudio(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    calls: list[dict[str, object]] = []
    monkeypatch.setattr(subprocess, "run", fake_run(calls, PORTAUDIO_LISTING.encode()))

    list_devices(tmp_path / "pd.exe", api="portaudio")

    assert "-portaudio" in calls[0]["line"]  # type: ignore[operator]


def test_list_devices_never_reuses_the_listing_of_another_api(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """I numeri e i nomi di MMIO non sono quelli di PortAudio: se la lettura fallisce, l'elenco
    buono di un'altra API non va mostrato come se fosse questo. All'avvio, poi, nessun elenco
    vecchio vale (gli indici si spostano): `list_devices` rilegge sempre."""
    pd = tmp_path / "pd.exe"
    monkeypatch.setattr(subprocess, "run", fake_run([], PORTAUDIO_LISTING.encode()))
    assert list_devices(pd, api="portaudio") == PORTAUDIO_LISTING
    slow = subprocess.TimeoutExpired("pd", 5.0)
    monkeypatch.setattr(subprocess, "run", fake_run([], slow))

    assert list_devices(pd) == ""  # l'API predefinita (MMIO) non ha mai avuto un elenco buono
    assert last_known_devices(pd) == ""
    assert list_devices(pd, api="portaudio") == ""  # mai l'elenco vecchio, per l'avvio
    assert last_known_devices(pd, api="portaudio") == PORTAUDIO_LISTING  # per la diagnostica


def test_list_devices_opens_no_console_window_at_any_attempt(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    calls: list[dict[str, object]] = []
    slow = subprocess.TimeoutExpired("pd", 5.0)
    monkeypatch.setattr(subprocess, "run", fake_run(calls, slow, slow, MMIO_LISTING.encode()))

    assert list_devices(tmp_path / "pd.exe") == MMIO_LISTING
    assert [c["timeout"] for c in calls] == [5.0, 10.0, 20.0]
    assert all(c["creationflags"] == 0x08000000 for c in calls)


# --- impostazioni avanzate nella riga di comando ---


@pytest.mark.parametrize("api", ["predefinita", "portaudio"])
@pytest.mark.parametrize("rate", [44100, 48000, 88200, 96000])
def test_command_line_carries_the_rate_and_the_windows_buffer_for_every_api(
    api: str, rate: int
) -> None:
    line = EngineConfig(api=api, rate=rate).command_line(Path("pd.exe"), 3010)

    assert value_of(line, "-r") == str(rate)
    # il buffer di Windows, finché non lo sceglie la persona
    assert value_of(line, "-audiobuf") == "80"
    assert ("-portaudio" in line) == (api == "portaudio")
    assert ("-mmio" in line) == (api == "predefinita")


def test_command_line_with_a_chosen_buffer_leaves_the_device_to_pd() -> None:
    line = EngineConfig(audiobuf_ms=200).command_line(Path("pd.exe"), 3010)

    assert value_of(line, "-audiobuf") == "200"
    assert "-audiooutdev" not in line and "-portaudio" not in line


def test_command_line_keeps_the_path_with_spaces_and_accents_as_one_argument(
    tmp_path: Path,
) -> None:
    pd = tmp_path / "Program Files" / "Pd è" / "bin" / "pd.exe"
    patch = tmp_path / "Utente Rossi" / "motore è.pd"

    line = EngineConfig(patch=patch).command_line(pd, 3010)

    assert line[0] == str(pd)
    assert line[-1] == str(patch)  # una sola voce: `create_subprocess_exec` non passa da una shell


# --- avvio, riavvio e arresto del processo ---


class FakeProc:
    """Il processo `pd.exe` finto: `terminate` e `kill` registrate; `terminate` può non bastare."""

    def __init__(self, pid: int, stderr: list[bytes], stubborn: bool = False) -> None:
        self.pid = pid
        self.returncode: int | None = None
        self.calls: list[str] = []
        self.stubborn = stubborn
        self._exited = asyncio.Event()
        self.stderr = self._stream(stderr)

    async def _stream(self, lines: list[bytes]):  # noqa: ANN202
        for line in lines:
            yield line

    def _exit(self, code: int) -> None:
        self.returncode = code
        self._exited.set()

    def terminate(self) -> None:
        self.calls.append("terminate")
        if not self.stubborn:
            self._exit(1)  # su Windows `terminate` è TerminateProcess: codice 1

    def kill(self) -> None:
        self.calls.append("kill")
        self._exit(1)

    async def wait(self) -> int | None:
        await self._exited.wait()
        return self.returncode


class FakeClient:
    """Il client TCP del motore, finto: Pd finto non ascolta su nessuna porta."""

    def __init__(self, on_event: object) -> None:
        pass

    async def connect(self, port: int, **kwargs: object) -> None:
        return None

    async def close(self) -> None:
        return None


class Spawner:
    """`asyncio.create_subprocess_exec` finto: registra righe di comando e argomenti."""

    def __init__(self, monkeypatch: pytest.MonkeyPatch, stderr: list[bytes] | None = None) -> None:
        self.lines: list[list[str]] = []
        self.kwargs: list[dict[str, object]] = []
        self.procs: list[FakeProc] = []
        self.stderr = stderr or []
        self.stubborn = False
        monkeypatch.setattr(asyncio, "create_subprocess_exec", self)
        monkeypatch.setattr(engine_module, "EngineClient", FakeClient)
        monkeypatch.setattr(
            process_module, "list_devices", lambda *a, **k: pytest.fail("su Windows non serve")
        )

    async def __call__(self, *line: str, **kwargs: object) -> FakeProc:
        self.lines.append(list(line))
        self.kwargs.append(kwargs)
        proc = FakeProc(5000 + len(self.procs), list(self.stderr), self.stubborn)
        self.procs.append(proc)
        return proc


def make_engine(tmp_path: Path, **config: object) -> Engine:
    pd = tmp_path / "Program Files" / "Pd" / "bin" / "pd.exe"
    pd.parent.mkdir(parents=True)
    pd.write_text("")
    return Engine(
        EngineConfig(pd_path=pd, pid_file=tmp_path / "motore.pid", **config),  # type: ignore[arg-type]
        lambda event: None,
    )


def test_engine_restart_with_the_advanced_settings_starts_pd_again_with_them(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, windows: list[int]
) -> None:
    spawner = Spawner(monkeypatch)
    engine = make_engine(tmp_path)
    pid_file = tmp_path / "motore.pid"

    async def scenario() -> None:
        await engine.start()
        assert pid_file.read_text() == "5000"
        engine.set_audio("portaudio", 44100, 120)
        await engine.restart()
        assert pid_file.read_text() == "5001"
        await engine.stop()

    asyncio.run(scenario())

    first, second = spawner.lines
    assert "-mmio" in first and "-portaudio" not in first and "-audiooutdev" not in first
    assert (value_of(first, "-r"), value_of(first, "-audiobuf")) == ("48000", "80")
    assert "-portaudio" in second and "-mmio" not in second and "-audiooutdev" not in second
    assert (value_of(second, "-r"), value_of(second, "-audiobuf")) == ("44100", "120")
    assert spawner.procs[0].calls == ["terminate"]  # il vecchio Pd chiuso prima del nuovo
    assert spawner.procs[1].calls == ["terminate"]
    assert windows == [5000, 5001]  # ogni Pd nel Job Object, e muore con l'app
    assert not pid_file.exists()
    assert all(kwargs["creationflags"] == 0x08000000 for kwargs in spawner.kwargs)
    assert all("preexec_fn" not in kwargs for kwargs in spawner.kwargs)  # solo Linux


def test_engine_start_on_windows_with_an_unknown_api_falls_back_to_the_default(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Il file delle impostazioni può arrivare da un altro sistema, con un'API che qui non c'è."""
    spawner = Spawner(monkeypatch)
    engine = make_engine(tmp_path, api="alsa")

    async def scenario() -> None:
        await engine.start()
        await engine.stop()

    asyncio.run(scenario())

    assert "-mmio" in spawner.lines[0] and "-portaudio" not in spawner.lines[0]
    assert "-audiooutdev" not in spawner.lines[0]


def test_engine_stop_on_windows_kills_a_pd_that_does_not_terminate(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(process_module, "STOP_TIMEOUT_S", 0.05)
    spawner = Spawner(monkeypatch)
    spawner.stubborn = True
    engine = make_engine(tmp_path)

    async def scenario() -> None:
        await engine.start()
        await engine.stop()

    asyncio.run(scenario())

    assert spawner.procs[0].calls == ["terminate", "kill"]
    assert not (tmp_path / "motore.pid").exists()


# --- cosa scrive Pd: UTF-8, e il testo di Windows nella sua code page ---

MMIO_OPEN_ERROR_IT = "waveOutOpen device: Il dispositivo specificato è già in uso."


async def read_stderr(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, raw: list[bytes]
) -> list[str]:
    spawner = Spawner(monkeypatch, stderr=raw)
    process = EngineProcess(
        EngineConfig(pd_path=make_engine(tmp_path).config.pd_path, no_audio=True)
    )
    await process.start()
    assert spawner.procs
    assert process._log_task is not None
    await process._log_task
    return process.stderr_tail()


def test_stderr_lines_in_utf8_keep_their_accents_and_lose_the_crlf(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    raw = [f"{MMIO_OPEN_ERROR_IT}\r\n".encode(), b"Pd-0.56-5\r\n"]

    tail = asyncio.run(read_stderr(tmp_path, monkeypatch, raw))

    assert tail == [MMIO_OPEN_ERROR_IT, "Pd-0.56-5"]


def test_stderr_line_in_the_windows_ansi_code_page_is_read_with_its_accents(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Il testo dopo i due punti di `waveOutOpen device: …` lo scrive Windows
    (`waveOutGetErrorText`, versione ANSI), non Pd: non è UTF-8, e «è» e «à» sarebbero «�»."""
    monkeypatch.setattr(locale, "getencoding", lambda: "cp1252")
    raw = [f"{MMIO_OPEN_ERROR_IT}\r\n".encode("cp1252"), "uscita è pronta\n".encode()]

    tail = asyncio.run(read_stderr(tmp_path, monkeypatch, raw))

    assert tail == [MMIO_OPEN_ERROR_IT, "uscita è pronta"]  # la riga UTF-8 accanto, intatta
    assert find_audio_problems(tail) == [AudioProblem(OPENING, MMIO_OPEN_ERROR_IT)]


def test_stderr_line_that_is_nothing_known_is_replaced_not_dropped(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(locale, "getencoding", lambda: "cp1252")

    tail = asyncio.run(read_stderr(tmp_path, monkeypatch, [b"errore \x81\x8d\n"]))

    assert tail == ["errore \ufffd\ufffd"]  # 0x81 e 0x8D non esistono in cp1252


def test_stderr_line_on_macos_stays_utf8_only(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """La code page ANSI è di Windows: altrove un byte non UTF-8 è solo un byte rovinato."""
    monkeypatch.setattr(sys, "platform", "darwin")
    monkeypatch.setattr(locale, "getencoding", lambda: "cp1252")

    tail = asyncio.run(read_stderr(tmp_path, monkeypatch, [b"uscita \xe8\n"]))

    assert tail == ["uscita \ufffd"]


def test_list_devices_decodes_each_line_on_its_own(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Un elenco con i nomi in UTF-8 e, accanto, una riga di errore in ANSI: nessuna delle due
    deve rovinare l'altra."""
    monkeypatch.setattr(locale, "getencoding", lambda: "cp1252")
    raw = "waveOutOpen device: già in uso\n".encode("cp1252") + MMIO_LISTING.encode()
    monkeypatch.setattr(subprocess, "run", fake_run([], raw))

    found = list_devices(tmp_path / "pd.exe")

    assert found.startswith("waveOutOpen device: già in uso\n")
    assert "0. Altoparlanti (Realtek(R) Audio)" in found


# --- la diagnostica ---


def test_diagnostics_list_the_devices_of_the_chosen_api_and_say_what_windows_cannot_tell(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    calls: list[dict[str, object]] = []
    monkeypatch.setattr(subprocess, "run", fake_run(calls, MMIO_LISTING.encode()))
    app = tmp_path / "app"
    monkeypatch.setattr(process_module, "resources_dir", lambda: app)
    bundled = app / "pd" / "bin" / "pd.exe"
    bundled.parent.mkdir(parents=True)
    bundled.write_text("")
    engine = Engine(EngineConfig(pd_path=bundled), lambda event: None)
    engine.set_audio("predefinita", 96000, None)

    found = asyncio.run(engine.diagnostics())

    assert "-mmio" in calls[0]["line"]  # type: ignore[operator]
    assert found.devices == MMIO_LISTING
    assert (found.rate, found.audiobuf_ms) == (96000, 80)
    assert found.pd_version == process_module.BUNDLED_PD_VERSION
    assert found.device_rate.hz is None
    assert "Impostazioni di Windows" in (found.device_rate.note or "")
    assert found.command_line is None  # Pd non è mai partito


def test_audio_problems_of_pd_on_windows_keep_the_localized_text() -> None:
    lines = [
        "Pd-0.56-5",
        "error: waveOutOpen device: Il dispositivo specificato è già in uso.",
        "error#-9996 opening audio: Invalid device",
        "could not start stream; closing audio: Errore host non previsto",
    ]

    found = find_audio_problems(lines)

    assert [p.kind for p in found] == ["apertura", "apertura", "apertura"]
    assert found[0].line == lines[1]

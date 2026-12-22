"""Il processo del motore su Windows, simulato da macOS: `sys.platform` finto, `subprocess` e
`os.kill` finti. Nessun Pd parte e nessun suono esce. Quello che solo un PC Windows può dire
(nomi veri dei dispositivi, PowerShell, Job Object) resta da provare su un PC Windows."""

from __future__ import annotations

import asyncio
import locale
import os
import subprocess
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

from lettore.engine import process as process_module
from lettore.engine import winproc
from lettore.engine.process import (
    EngineConfig,
    EngineProcess,
    find_pd,
    list_devices,
    output_index,
    stop_orphan,
)
from lettore.engine.winproc import ProcessInfo


@pytest.fixture
def windows(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(sys, "platform", "win32")
    # `shutil.which` con la piattaforma finta cercherebbe le API di Windows: PowerShell non c'è
    monkeypatch.setattr(process_module.shutil, "which", lambda name, *a, **k: None)


@pytest.fixture
def no_env_pd(monkeypatch: pytest.MonkeyPatch) -> None:
    for name in ("PD_BIN", "ProgramFiles", "ProgramFiles(x86)"):
        monkeypatch.delenv(name, raising=False)


def make_exe(path: Path) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("")
    return path


# --- find_pd ---


def test_find_pd_on_windows_prefers_the_pd_inside_the_app(
    windows: None, no_env_pd: None, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    bundled = make_exe(tmp_path / "app" / "pd" / "bin" / "pd.exe")
    make_exe(tmp_path / "pf" / "Pd" / "bin" / "pd.exe")
    monkeypatch.setattr(process_module, "resources_dir", lambda: tmp_path / "app")
    monkeypatch.setenv("ProgramFiles", str(tmp_path / "pf"))

    assert find_pd() == bundled


def test_find_pd_on_windows_falls_back_to_program_files(
    windows: None, no_env_pd: None, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    installed = make_exe(tmp_path / "pf" / "Pd" / "bin" / "pd.exe")
    monkeypatch.setattr(process_module, "resources_dir", lambda: tmp_path / "app")
    monkeypatch.setenv("ProgramFiles", str(tmp_path / "pf"))
    monkeypatch.setenv("ProgramFiles(x86)", str(tmp_path / "pf86"))

    assert find_pd() == installed


def test_find_pd_on_windows_tries_program_files_x86_last(
    windows: None, no_env_pd: None, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    installed = make_exe(tmp_path / "pf86" / "Pd" / "bin" / "pd.exe")
    monkeypatch.setattr(process_module, "resources_dir", lambda: tmp_path / "app")
    monkeypatch.setenv("ProgramFiles", str(tmp_path / "pf"))
    monkeypatch.setenv("ProgramFiles(x86)", str(tmp_path / "pf86"))

    assert find_pd() == installed


def test_find_pd_on_windows_env_var_wins(
    windows: None, no_env_pd: None, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    make_exe(tmp_path / "app" / "pd" / "bin" / "pd.exe")
    monkeypatch.setattr(process_module, "resources_dir", lambda: tmp_path / "app")
    monkeypatch.setenv("PD_BIN", str(tmp_path / "mio" / "pd.exe"))

    assert find_pd() == tmp_path / "mio" / "pd.exe"


def test_find_pd_on_windows_none_found_is_none_and_ignores_macos_folders(
    windows: None, no_env_pd: None, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(process_module, "resources_dir", lambda: tmp_path / "app")
    monkeypatch.setattr(
        process_module.glob, "glob", lambda *a, **k: pytest.fail("/Applications non esiste")
    )

    assert find_pd() is None


def test_find_pd_on_macos_ignores_the_windows_executable(
    no_env_pd: None, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(sys, "platform", "darwin")
    make_exe(tmp_path / "pd" / "bin" / "pd.exe")
    monkeypatch.setattr(process_module, "resources_dir", lambda: tmp_path)
    monkeypatch.setattr(process_module.glob, "glob", lambda *a, **k: [])

    assert find_pd() is None


# pd.exe è un programma GUI (subsystem WINDOWS): senza console non scrive su stderr né
# `-listdev` sulla pipe. pd.com, nello stesso zip, è lo stesso Pd come programma a console.


def test_find_pd_on_windows_prefers_pd_com_next_to_the_bundled_pd_exe(
    windows: None, no_env_pd: None, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    make_exe(tmp_path / "app" / "pd" / "bin" / "pd.exe")
    console = make_exe(tmp_path / "app" / "pd" / "bin" / "pd.com")
    monkeypatch.setattr(process_module, "resources_dir", lambda: tmp_path / "app")

    assert find_pd() == console


def test_find_pd_on_windows_prefers_pd_com_in_program_files_too(
    windows: None, no_env_pd: None, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    make_exe(tmp_path / "pf" / "Pd" / "bin" / "pd.exe")
    console = make_exe(tmp_path / "pf" / "Pd" / "bin" / "pd.com")
    monkeypatch.setattr(process_module, "resources_dir", lambda: tmp_path / "app")
    monkeypatch.setenv("ProgramFiles", str(tmp_path / "pf"))

    assert find_pd() == console


def test_find_pd_on_windows_env_var_pointing_at_pd_exe_gets_its_pd_com(
    windows: None, no_env_pd: None, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """La CI imposta PD_BIN su pd.exe: anche lì deve partire la versione a console."""
    make_exe(tmp_path / "mio" / "pd.exe")
    console = make_exe(tmp_path / "mio" / "pd.com")
    monkeypatch.setenv("PD_BIN", str(tmp_path / "mio" / "pd.exe"))

    assert find_pd() == console


def test_find_pd_on_windows_without_pd_com_keeps_pd_exe(
    windows: None, no_env_pd: None, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    bundled = make_exe(tmp_path / "app" / "pd" / "bin" / "pd.exe")
    monkeypatch.setattr(process_module, "resources_dir", lambda: tmp_path / "app")

    assert find_pd() == bundled


def test_find_pd_on_windows_leaves_a_pd_com_given_by_the_env_var_alone(
    windows: None, no_env_pd: None, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    console = make_exe(tmp_path / "mio" / "pd.com")
    monkeypatch.setenv("PD_BIN", str(console))

    assert find_pd() == console


def test_missing_pd_message_on_windows_does_not_mention_brew(windows: None, tmp_path: Path) -> None:
    with pytest.raises(process_module.EngineNotFound) as error:
        EngineConfig(pd_path=tmp_path / "no.exe").resolve_pd()

    assert "brew" not in str(error.value) and "PD_BIN" in str(error.value)


# --- uscita audio: MMIO predefinita, il PortAudio ufficiale non ha MME ---


def test_command_line_on_windows_asks_for_mmio_and_leaves_the_device_to_pd(windows: None) -> None:
    """Il Pd ufficiale per Windows ha solo le host API WASAPI e ASIO di PortAudio (niente MME,
    niente «Sound Mapper»): con `-portaudio -audiooutdev 0` aprirebbe il primo dispositivo WASAPI
    o ASIO, non l'uscita predefinita di Windows. Con `-mmio` Pd apre il predefinito di MME
    (s_audio_mmio.c). `-noprefs`: le preferenze di Pd nel registro non scelgono un'altra API o
    un altro dispositivo."""
    line = EngineConfig().command_line(Path("C:/Pd/bin/pd.exe"), 3010)

    assert "-mmio" in line
    assert "-portaudio" not in line
    assert "-audiooutdev" not in line
    assert "-noprefs" in line
    assert "-asio" not in line  # senza ASIO nel binario Pd salta anche l'argomento seguente


def test_command_line_on_windows_with_portaudio_chosen_asks_for_it_without_a_device(
    windows: None,
) -> None:
    line = EngineConfig(api="portaudio").command_line(Path("C:/Pd/bin/pd.exe"), 3010)

    assert "-portaudio" in line and "-mmio" not in line
    assert "-audiooutdev" not in line


def test_command_line_on_windows_passes_a_device_only_when_one_is_chosen(windows: None) -> None:
    line = EngineConfig().command_line(Path("C:/Pd/bin/pd.exe"), 3010, output=2)

    assert "-mmio" in line
    assert line[line.index("-audiooutdev") + 1] == "2"


def test_audio_apis_on_windows_are_the_default_mmio_and_portaudio(windows: None) -> None:
    assert process_module.available_audio_apis() == ["predefinita", "portaudio"]


def test_a_saved_mmio_api_on_windows_is_the_default(windows: None) -> None:
    """Chi aveva scelto «mmio» nelle impostazioni (la scelta di prima) ottiene lo stesso `-mmio`."""
    line = EngineConfig(api="mmio").command_line(Path("C:/Pd/bin/pd.exe"), 3010)

    assert "-mmio" in line and "-portaudio" not in line


def test_noprefs_is_only_for_windows(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(sys, "platform", "darwin")

    assert "-noprefs" not in EngineConfig().command_line(Path("/bin/pd"), 3010)


def test_command_line_on_windows_without_audio_leaves_the_audio_flags_out(windows: None) -> None:
    line = EngineConfig(no_audio=True).command_line(Path("C:/Pd/bin/pd.exe"), 3010)

    assert "-noaudio" in line and "-portaudio" not in line and "-mmio" not in line
    assert "-audiooutdev" not in line


def test_engine_start_on_windows_does_not_list_the_devices(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Niente elenco da leggere: un avvio di Pd in meno prima del motore."""
    monkeypatch.setattr(sys, "platform", "win32")
    monkeypatch.setattr(subprocess, "CREATE_NO_WINDOW", 0x08000000, raising=False)
    monkeypatch.setattr(
        process_module, "list_devices", lambda *a, **k: pytest.fail("su Windows non serve")
    )
    seen: list[str] = []

    async def fake_spawn(*line: str, **kwargs: object) -> None:
        seen.extend(line)
        raise RuntimeError("fermo qui: niente processo vero")

    monkeypatch.setattr(asyncio, "create_subprocess_exec", fake_spawn)
    pd = tmp_path / "pd.exe"
    pd.write_text("")
    engine = EngineProcess(EngineConfig(pd_path=pd))

    with pytest.raises(RuntimeError, match="fermo qui"):
        asyncio.run(engine.start())

    assert "-mmio" in seen


def test_output_index_on_windows_finds_nothing(windows: None) -> None:
    listing = "audio output devices:\n0. MME: Microsoft Sound Mapper - Output\n"

    assert output_index(listing, "Casse") is None


# --- nessuna finestra a console ---


def fake_run(calls: list[dict[str, object]], stderr: bytes = b""):  # noqa: ANN201
    def run(line: list[str], **kwargs: object) -> subprocess.CompletedProcess[bytes]:
        calls.append({"line": line, **kwargs})
        return subprocess.CompletedProcess(line, 0, stdout=b"", stderr=stderr)

    return run


def test_list_devices_on_windows_opens_no_console_window(
    windows: None, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    calls: list[dict[str, object]] = []
    monkeypatch.setattr(subprocess, "run", fake_run(calls))
    monkeypatch.setattr(subprocess, "CREATE_NO_WINDOW", 0x08000000, raising=False)

    list_devices(tmp_path / "pd.exe")

    assert calls[0]["creationflags"] == 0x08000000


def test_list_devices_on_windows_reads_pd_output_as_utf8_not_the_ansi_code_page(
    windows: None, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Pd 0.5x scrive i nomi in UTF-8 (`u8_nativetoutf8` in s_audio_pa.c): con la code page
    ANSI «è» diventerebbe «Ã¨» e il nome del dispositivo non coinciderebbe più."""
    calls: list[dict[str, object]] = []
    monkeypatch.setattr(locale, "getencoding", lambda: "cp1252")  # come un Windows italiano
    out = "audio output devices:\n0. MME: Altoparlanti (Realtek è)\n".encode()
    # 0x81 e 0x8D non sono né UTF-8 né cp1252: sostituiti, nessuna eccezione
    monkeypatch.setattr(subprocess, "run", fake_run(calls, stderr=out + b"\x81\x8d"))

    listing = list_devices(tmp_path / "pd.exe")

    assert "0. MME: Altoparlanti (Realtek è)" in listing
    assert "\ufffd" in listing
    assert not calls[0].get("text") and not calls[0].get("encoding")


def test_list_devices_on_macos_passes_no_creation_flags(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(sys, "platform", "darwin")
    calls: list[dict[str, object]] = []
    monkeypatch.setattr(subprocess, "run", fake_run(calls))

    list_devices(tmp_path / "pd")

    assert "creationflags" not in calls[0]


@pytest.mark.parametrize(("platform", "expected"), [("win32", True), ("darwin", False)])
def test_engine_start_hides_the_console_only_on_windows(
    platform: str, expected: bool, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(sys, "platform", platform)
    monkeypatch.setattr(subprocess, "CREATE_NO_WINDOW", 0x08000000, raising=False)
    seen: dict[str, object] = {}

    async def fake_spawn(*line: str, **kwargs: object) -> None:
        seen.update(kwargs)
        raise RuntimeError("fermo qui: niente processo vero")

    monkeypatch.setattr(asyncio, "create_subprocess_exec", fake_spawn)
    pd = tmp_path / "pd"
    pd.write_text("")
    engine = EngineProcess(EngineConfig(pd_path=pd, no_audio=True))

    with pytest.raises(RuntimeError, match="fermo qui"):
        asyncio.run(engine.start())

    assert ("creationflags" in seen) is expected


# --- stop_orphan: l'eseguibile e l'ora di partenza, senza PowerShell ---

PD_EXE = "C:\\Program Files\\Pd\\bin\\pd.exe"


def orphan_setup(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    infos: list[ProcessInfo | None],
    pid_written_at: float = 1_000_000.0,
) -> tuple[Path, Path, list[tuple[int, int]]]:
    """PID file con 4242, scritto a `pid_written_at`; `winproc.process_info` risponde con `infos`
    (l'ultimo si ripete); `signal` come su Windows (senza SIGKILL); `os.kill` registra le
    chiamate; PowerShell non deve mai partire."""
    pid_file = tmp_path / "motore.pid"
    pid_file.write_text("4242")
    os.utime(pid_file, (pid_written_at, pid_written_at))
    patch = tmp_path / "motore.pd"
    answers = list(infos)
    monkeypatch.setattr(
        winproc, "process_info", lambda pid: answers.pop(0) if len(answers) > 1 else answers[0]
    )
    monkeypatch.setattr(process_module, "signal", SimpleNamespace(SIGTERM=15))
    monkeypatch.setattr(
        subprocess, "run", lambda *a, **k: pytest.fail("su Windows niente processi esterni")
    )
    kills: list[tuple[int, int]] = []
    monkeypatch.setattr(process_module.os, "kill", lambda pid, sig: kills.append((pid, sig)))
    return pid_file, patch, kills


def pd_started(at: float = 999_000.0, image: str = PD_EXE) -> ProcessInfo:
    return ProcessInfo(image=image, started=at)


def test_stop_orphan_on_windows_terminates_our_pd_without_sigkill(
    windows: None, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    pid_file, patch, kills = orphan_setup(tmp_path, monkeypatch, [pd_started(), None])

    stop_orphan(pid_file, patch)

    assert kills == [(4242, 15)]
    assert not pid_file.exists()


def test_stop_orphan_on_windows_terminates_our_pd_com_too(
    windows: None, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Dal pacchetto parte pd.com, non pd.exe: il nome dell'immagine è quello."""
    image = "C:\\Users\\Mario\\AppData\\Local\\Programs\\Bardloop\\_internal\\pd\\bin\\pd.com"
    pid_file, patch, kills = orphan_setup(tmp_path, monkeypatch, [pd_started(image=image), None])

    stop_orphan(pid_file, patch)

    assert kills == [(4242, 15)]
    assert not pid_file.exists()


def test_stop_orphan_on_windows_that_survives_is_terminated_again_not_sigkilled(
    windows: None, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    pid_file, patch, kills = orphan_setup(tmp_path, monkeypatch, [pd_started()])
    monkeypatch.setattr(process_module, "_wait_exit", lambda pid, timeout: False)

    stop_orphan(pid_file, patch)

    assert kills == [(4242, 15), (4242, 15)]


def test_stop_orphan_on_windows_leaves_a_different_program_alone(
    windows: None, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    other = pd_started(image="C:\\Windows\\System32\\notepad.exe")
    pid_file, patch, kills = orphan_setup(tmp_path, monkeypatch, [other])

    stop_orphan(pid_file, patch)

    assert kills == []
    assert not pid_file.exists()


def test_stop_orphan_on_windows_leaves_a_reused_pid_alone(
    windows: None, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Un altro pd.exe (il Pd di un'altra persona, o dell'utente) partito dopo il PID file ha
    solo lo stesso numero: non è il nostro."""
    newer = pd_started(at=1_000_500.0)
    pid_file, patch, kills = orphan_setup(tmp_path, monkeypatch, [newer])

    stop_orphan(pid_file, patch)

    assert kills == []
    assert not pid_file.exists()


def test_stop_orphan_on_windows_with_no_such_process_only_removes_the_pid_file(
    windows: None, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    pid_file, patch, kills = orphan_setup(tmp_path, monkeypatch, [None])

    stop_orphan(pid_file, patch)

    assert kills == []
    assert not pid_file.exists()


def test_stop_orphan_when_the_process_vanishes_before_the_kill_does_not_raise(
    windows: None, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    pid_file, patch, _ = orphan_setup(tmp_path, monkeypatch, [pd_started()])

    def gone(pid: int, sig: int) -> None:
        raise PermissionError("[WinError 5] Accesso negato")

    monkeypatch.setattr(process_module.os, "kill", gone)

    stop_orphan(pid_file, patch)

    assert not pid_file.exists()


def test_stop_orphan_on_windows_never_starts_an_external_program(
    windows: None, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Niente PowerShell: non parte e non costa i suoi secondi all'avvio dell'app."""
    pid_file, patch, _ = orphan_setup(tmp_path, monkeypatch, [pd_started(), None])

    stop_orphan(pid_file, patch)  # `subprocess.run` di orphan_setup fallisce se chiamato


def test_command_line_of_on_macos_still_uses_ps(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(sys, "platform", "darwin")
    calls: list[list[str]] = []

    def run(line: list[str], **kwargs: object) -> subprocess.CompletedProcess[str]:
        calls.append(line)
        return subprocess.CompletedProcess(line, 0, stdout="pd -nogui x.pd\n", stderr="")

    monkeypatch.setattr(subprocess, "run", run)

    assert process_module.command_line_of(7) == "pd -nogui x.pd"
    assert calls == [["ps", "-p", "7", "-o", "command="]]


# --- buffer audio per sistema ---


def audiobuf_of(line: list[str]) -> str:
    return line[line.index("-audiobuf") + 1]


def test_command_line_on_windows_uses_an_80_ms_audio_buffer(windows: None) -> None:
    # MME con 25 ms va in underrun appena la CPU è carica e ripete il buffer: un ronzio
    assert audiobuf_of(EngineConfig().command_line(Path("pd.exe"), 3010)) == "80"


@pytest.mark.parametrize("platform", ["darwin", "linux"])
def test_command_line_elsewhere_keeps_the_25_ms_audio_buffer(
    platform: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(sys, "platform", platform)

    assert audiobuf_of(EngineConfig().command_line(Path("/bin/pd"), 3010)) == "25"


def test_command_line_honours_an_explicit_audio_buffer_on_windows(windows: None) -> None:
    line = EngineConfig(audiobuf_ms=40).command_line(Path("pd.exe"), 3010)

    assert audiobuf_of(line) == "40"

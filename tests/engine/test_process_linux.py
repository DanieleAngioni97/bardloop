"""Il processo del motore su Linux, simulato da macOS: `sys.platform` finto, `subprocess` finto.
Nessun Pd parte e nessun suono esce. Quello che solo un PC Linux può dire (come Pd elenca
davvero le schede ALSA, PipeWire o PulseAudio che tengono occupata la scheda, `ss` senza
permessi) resta da provare su Linux."""

from __future__ import annotations

import asyncio
import signal
import subprocess
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

from lettore import checks
from lettore.checks import port_owner
from lettore.engine import process as process_module
from lettore.engine import winjob
from lettore.engine.audio_device import default_output_name
from lettore.engine.process import (
    AudioOutputUnavailable,
    EngineConfig,
    EngineProcess,
    command_line_of,
    find_pd,
    list_devices,
    output_index,
    stop_orphan,
)


@pytest.fixture
def linux(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(sys, "platform", "linux")


@pytest.fixture
def no_env_pd(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("PD_BIN", raising=False)


def make_exe(path: Path) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("")
    return path


# --- find_pd ---


def test_find_pd_on_linux_prefers_the_pd_inside_the_package(
    linux: None, no_env_pd: None, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    bundled = make_exe(tmp_path / "app" / "pd" / "bin" / "pd")
    monkeypatch.setattr(process_module, "resources_dir", lambda: tmp_path / "app")
    monkeypatch.setattr(process_module.shutil, "which", lambda name, *a, **k: "/usr/bin/pd")

    assert find_pd() == bundled


def test_find_pd_on_linux_falls_back_to_pd_on_the_path(
    linux: None, no_env_pd: None, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(process_module, "resources_dir", lambda: tmp_path / "app")
    asked: list[str] = []

    def which(name: str, *args: object, **kwargs: object) -> str:
        asked.append(name)
        return "/usr/bin/pd"

    monkeypatch.setattr(process_module.shutil, "which", which)

    assert find_pd() == Path("/usr/bin/pd")
    assert asked == ["pd"]


def test_find_pd_on_linux_none_found_is_none_and_ignores_macos_folders(
    linux: None, no_env_pd: None, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(process_module, "resources_dir", lambda: tmp_path / "app")
    monkeypatch.setattr(process_module.shutil, "which", lambda name, *a, **k: None)
    monkeypatch.setattr(
        process_module.glob, "glob", lambda *a, **k: pytest.fail("/Applications non c'è su Linux")
    )

    assert find_pd() is None


def test_find_pd_on_linux_env_var_wins(
    linux: None, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    make_exe(tmp_path / "app" / "pd" / "bin" / "pd")
    monkeypatch.setattr(process_module, "resources_dir", lambda: tmp_path / "app")
    monkeypatch.setenv("PD_BIN", str(tmp_path / "mio" / "pd"))

    assert find_pd() == tmp_path / "mio" / "pd"


def test_find_pd_on_macos_does_not_look_on_the_path(
    no_env_pd: None, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(sys, "platform", "darwin")
    monkeypatch.setattr(process_module, "resources_dir", lambda: tmp_path / "app")
    monkeypatch.setattr(process_module.glob, "glob", lambda *a, **k: [])
    monkeypatch.setattr(
        process_module.shutil,
        "which",
        lambda *a, **k: pytest.fail("su macOS non si cerca nel PATH"),
    )

    assert find_pd() is None


def test_missing_pd_message_on_linux_does_not_mention_brew(linux: None, tmp_path: Path) -> None:
    with pytest.raises(process_module.EngineNotFound) as error:
        EngineConfig(pd_path=tmp_path / "no").resolve_pd()

    assert "brew" not in str(error.value)
    assert "PD_BIN" in str(error.value) and "reinstalla l'app" in str(error.value)


def test_missing_pd_message_on_linux_does_not_push_the_distribution_package(
    linux: None, tmp_path: Path
) -> None:
    """Le patch in engine/ sono provate solo con Pd 0.56; Ubuntu 22.04 ha la 0.52 (mai provata):
    il consiglio è il Pd incluso nell'app, non `apt install`."""
    with pytest.raises(process_module.EngineNotFound) as error:
        EngineConfig(pd_path=tmp_path / "no").resolve_pd()

    assert "apt install" not in str(error.value)
    assert "0.56" in str(error.value)


# --- riga di comando: backend ALSA esplicito e dispositivo «default» ---


def test_command_line_on_linux_asks_for_alsa_and_adds_the_default_device(linux: None) -> None:
    """`-alsaadd default` (s_main.c:872) aggiunge il PCM «default» di ALSA, quello che passa da
    PipeWire o PulseAudio, in coda all'elenco delle schede (s_audio_alsa.c:976)."""
    line = EngineConfig().command_line(Path("/usr/bin/pd"), 3010, output=3)

    assert "-alsa" in line
    assert line[line.index("-alsaadd") + 1] == "default"
    assert line[line.index("-audiooutdev") + 1] == "3"
    assert line.index("-alsaadd") < line.index("-audiooutdev")


def test_command_line_on_linux_without_a_chosen_output_still_asks_for_alsa(linux: None) -> None:
    line = EngineConfig().command_line(Path("/usr/bin/pd"), 3010)

    assert "-alsa" in line and "-audiooutdev" not in line


def test_command_line_on_linux_without_audio_leaves_the_audio_flags_out(linux: None) -> None:
    line = EngineConfig(no_audio=True).command_line(Path("/usr/bin/pd"), 3010, output=1)

    assert "-noaudio" in line and "-alsa" not in line and "-audiooutdev" not in line


@pytest.mark.parametrize("platform", ["darwin", "win32"])
def test_command_line_elsewhere_does_not_ask_for_alsa(
    platform: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(sys, "platform", platform)

    assert "-alsa" not in EngineConfig().command_line(Path("/bin/pd"), 3010, output=1)


def fake_run(calls: list[dict[str, object]]):  # noqa: ANN201
    def run(line: list[str], **kwargs: object) -> subprocess.CompletedProcess[bytes]:
        calls.append({"line": line, **kwargs})
        return subprocess.CompletedProcess(line, 0, stdout=b"", stderr=b"")

    return run


def test_list_devices_on_linux_lists_the_alsa_devices_without_a_console_flag(
    linux: None, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    calls: list[dict[str, object]] = []
    monkeypatch.setattr(subprocess, "run", fake_run(calls))

    list_devices(tmp_path / "pd")

    assert "-alsa" in calls[0]["line"] and "-listdev" in calls[0]["line"]  # type: ignore[operator]
    assert "-noaudio" in calls[0]["line"]  # type: ignore[operator]
    assert "creationflags" not in calls[0]


def test_list_devices_on_linux_adds_the_default_device_to_the_list(
    linux: None, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Senza `-alsaadd default` l'elenco non ha «default» e il suo numero non si trova."""
    calls: list[dict[str, object]] = []
    monkeypatch.setattr(subprocess, "run", fake_run(calls))

    list_devices(tmp_path / "pd")

    line = calls[0]["line"]
    assert line[line.index("-alsaadd") + 1] == "default"  # type: ignore[index]


def test_list_devices_on_macos_does_not_ask_for_alsa(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(sys, "platform", "darwin")
    calls: list[dict[str, object]] = []
    monkeypatch.setattr(subprocess, "run", fake_run(calls))

    list_devices(tmp_path / "pd")

    assert "-alsa" not in calls[0]["line"]  # type: ignore[operator]


# --- output_index ---

# come lo stampa Pd con ALSA (s_audio_alsa.c, alsa_getdevs): per ogni scheda due voci,
# «<nome della scheda> (hardware)» e «<nome> (plug-in)», senza prefisso dell'API, da 0
LISTDEV_ALSA = """audio input devices:
0. HDA Intel PCH (hardware)
1. HDA Intel PCH (plug-in)
2. USB Audio (hardware)
3. USB Audio (plug-in)
audio output devices:
0. HDA Intel PCH (hardware)
1. HDA Intel PCH (plug-in)
2. USB Audio (hardware)
3. USB Audio (plug-in)
4. default
API number 1

no MIDI input devices found
"""


def test_output_index_on_linux_finds_the_default_device_added_with_alsaadd(linux: None) -> None:
    assert output_index(LISTDEV_ALSA, "default") == 4


def test_output_index_on_linux_without_cards_the_default_device_is_the_first(linux: None) -> None:
    assert output_index("audio output devices:\n0. default\nAPI number 1\n", "default") == 0


def test_output_index_on_linux_does_not_choose_the_first_hardware_card(linux: None) -> None:
    """La scheda 0 è spesso l'HDMI, aperta in esclusiva: solo «default» passa dal server audio."""
    assert output_index(LISTDEV_ALSA, "default") != 0
    assert output_index("audio output devices:\n0. HDA Intel PCH (hardware)\n", "default") is None


def test_output_index_on_linux_unknown_is_none_and_does_not_match_a_part_of_the_name(
    linux: None,
) -> None:
    assert output_index(LISTDEV_ALSA, "USB") is None
    assert output_index(LISTDEV_ALSA, "Casse") is None
    assert output_index("", "Casse") is None


def test_output_index_on_linux_ignores_the_windows_and_macos_prefixes(linux: None) -> None:
    assert output_index("audio output devices:\n0. Core Audio: Casse\n", "Casse") is None
    assert output_index("audio output devices:\n0. MME: Casse\n", "Casse") is None


def test_output_index_on_macos_ignores_the_alsa_suffixes(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(sys, "platform", "darwin")

    assert output_index(LISTDEV_ALSA, "USB Audio") is None


# --- command_line_of, stop_orphan ---


def test_command_line_of_on_linux_uses_ps_and_survives_a_system_without_it(
    linux: None, monkeypatch: pytest.MonkeyPatch
) -> None:
    def missing(line: list[str], **kwargs: object) -> subprocess.CompletedProcess[str]:
        raise FileNotFoundError("ps")

    monkeypatch.setattr(subprocess, "run", missing)

    assert command_line_of(7) is None


def test_stop_orphan_on_linux_terminates_then_kills_a_pd_that_does_not_exit(
    linux: None, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    pid_file = tmp_path / "motore.pid"
    pid_file.write_text("4242")
    patch = tmp_path / "motore.pd"
    monkeypatch.setattr(process_module, "command_line_of", lambda pid: f"pd -nogui {patch}")
    monkeypatch.setattr(process_module, "_wait_exit", lambda pid, timeout: False)
    kills: list[tuple[int, int]] = []
    monkeypatch.setattr(process_module.os, "kill", lambda pid, sig: kills.append((pid, sig)))
    # `signal.SIGKILL` non esiste su Windows, dove questo test gira con la piattaforma finta
    monkeypatch.setattr(process_module, "signal", SimpleNamespace(SIGTERM=15, SIGKILL=9))

    stop_orphan(pid_file, patch)

    assert kills == [(4242, 15), (4242, 9)]
    assert not pid_file.exists()


# --- avvio: niente console e niente Job Object fuori da Windows ---


class FakeProc:
    pid = 5150
    returncode = None

    def __init__(self) -> None:
        self.stderr = self._lines()

    async def _lines(self):  # noqa: ANN202
        return
        yield b""


def start_engine(
    platform: str, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> tuple[dict[str, object], list[int]]:
    """Avvia `EngineProcess` con un processo finto; ritorna le opzioni di avvio e i PID legati
    al Job Object."""
    monkeypatch.setattr(sys, "platform", platform)
    monkeypatch.setattr(subprocess, "CREATE_NO_WINDOW", 0x08000000, raising=False)
    seen: dict[str, object] = {}
    bound: list[int] = []

    async def spawn(*line: str, **kwargs: object) -> FakeProc:
        seen.update(kwargs)
        return FakeProc()

    monkeypatch.setattr(asyncio, "create_subprocess_exec", spawn)
    monkeypatch.setattr(
        process_module.ctypes, "CDLL", lambda *a, **k: FakeLibc()
    )  # no prctl su macOS
    monkeypatch.setattr(winjob, "bind_to_app_lifetime", lambda pid: bound.append(pid) or True)
    pd = tmp_path / "pd"
    pd.write_text("")
    engine = EngineProcess(EngineConfig(pd_path=pd, no_audio=True))

    async def run() -> None:
        await engine.start()
        if engine._log_task is not None:
            await engine._log_task

    asyncio.run(run())
    return seen, bound


def test_engine_start_on_linux_uses_no_console_flag_and_no_job_object(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    seen, bound = start_engine("linux", tmp_path, monkeypatch)

    assert "creationflags" not in seen
    assert bound == []


def test_engine_start_on_linux_asks_the_kernel_to_stop_pd_when_python_dies(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    seen, _ = start_engine("linux", tmp_path, monkeypatch)

    assert callable(seen.get("preexec_fn"))


@pytest.mark.parametrize("platform", ["darwin", "win32"])
def test_engine_start_elsewhere_passes_no_preexec_function(
    platform: str, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    seen, _ = start_engine(platform, tmp_path, monkeypatch)

    assert "preexec_fn" not in seen


def test_engine_start_on_macos_uses_no_job_object(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _, bound = start_engine("darwin", tmp_path, monkeypatch)

    assert bound == []


def test_engine_start_on_windows_binds_pd_to_the_job_object(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    seen, bound = start_engine("win32", tmp_path, monkeypatch)

    assert "creationflags" in seen
    assert bound == [5150]


def start_with_audio(
    listing: str, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, api: str = "predefinita"
) -> tuple[list[str], list[str]]:
    """Avvia il motore su «Linux» con l'audio acceso e `list_devices` finto: ritorna la riga di
    comando di Pd e le uscite chieste a `list_devices`."""
    monkeypatch.setattr(sys, "platform", "linux")
    lines: list[list[str]] = []
    listed: list[str] = []

    async def spawn(*line: str, **kwargs: object) -> FakeProc:
        lines.append(list(line))
        return FakeProc()

    def fake_listing(pd: Path, timeout: float = 5.0) -> str:
        listed.append(str(pd))
        return listing

    monkeypatch.setattr(asyncio, "create_subprocess_exec", spawn)
    monkeypatch.setattr(process_module, "list_devices", fake_listing)
    # il prctl vero non c'entra con la riga di comando, e `ctypes.CDLL(None)` su Windows non esiste
    monkeypatch.setattr(process_module, "die_with_parent", lambda: {})
    pd = tmp_path / "pd"
    pd.write_text("")
    engine = EngineProcess(EngineConfig(pd_path=pd, api=api))

    async def run() -> None:
        await engine.start()
        if engine._log_task is not None:
            await engine._log_task

    asyncio.run(run())
    return lines[0], listed


def test_engine_start_on_linux_opens_the_default_device_not_the_first_card(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    line, listed = start_with_audio(LISTDEV_ALSA, tmp_path, monkeypatch)

    assert listed
    assert line[line.index("-alsaadd") + 1] == "default"
    assert line[line.index("-audiooutdev") + 1] == "4"


def test_engine_start_on_linux_without_a_device_list_does_not_open_the_first_card(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    with pytest.raises(AudioOutputUnavailable):  # Pd non parte: aprirebbe `hw:0`, l'HDMI
        start_with_audio("", tmp_path, monkeypatch)


# --- Pd non resta orfano se Python muore ---


class FakePrctl:
    def __init__(self) -> None:
        self.calls: list[tuple[int, ...]] = []
        self.argtypes: list[object] | None = None  # ctypes ci scrive i tipi degli argomenti

    def __call__(self, *args: int) -> int:
        self.calls.append(args)
        return 0


class FakeLibc:
    def __init__(self) -> None:
        self.prctl = FakePrctl()

    @property
    def calls(self) -> list[tuple[int, ...]]:
        return self.prctl.calls


def fake_libc(monkeypatch: pytest.MonkeyPatch) -> FakeLibc:
    libc = FakeLibc()
    monkeypatch.setattr(process_module.ctypes, "CDLL", lambda *a, **k: libc)
    return libc


def test_die_with_parent_on_linux_sets_pdeathsig_to_sigterm_in_the_child(
    linux: None, monkeypatch: pytest.MonkeyPatch
) -> None:
    """PR_SET_PDEATHSIG = 1 (linux/prctl.h): il kernel manda SIGTERM a Pd quando muore il
    processo che l'ha avviato, anche con `kill -9`."""
    libc = fake_libc(monkeypatch)
    monkeypatch.setattr(process_module.os, "getppid", lambda: process_module.os.getpid())

    preexec = process_module.die_with_parent()["preexec_fn"]
    preexec()

    assert libc.calls == [(1, signal.SIGTERM, 0, 0, 0)]


def test_die_with_parent_loads_libc_before_the_fork_not_inside_the_child(
    linux: None, monkeypatch: pytest.MonkeyPatch
) -> None:
    loaded: list[object] = []
    libc = FakeLibc()
    monkeypatch.setattr(process_module.ctypes, "CDLL", lambda *a, **k: loaded.append(a) or libc)

    process_module.die_with_parent()

    assert loaded == [(None,)]  # il preexec_fn non carica niente: gira tra fork ed exec


def test_die_with_parent_if_python_died_before_prctl_the_child_exits(
    linux: None, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Se il padre muore tra il fork e `prctl` il segnale non arriva mai: lo si vede dal nuovo
    padre (init, PID 1)."""
    fake_libc(monkeypatch)
    monkeypatch.setattr(process_module.os, "getppid", lambda: 1)
    exits: list[int] = []

    def fake_exit(code: int) -> None:
        exits.append(code)

    monkeypatch.setattr(process_module.os, "_exit", fake_exit)

    process_module.die_with_parent()["preexec_fn"]()

    assert exits == [1]


def test_die_with_parent_without_libc_is_empty_and_does_not_stop_the_start(
    linux: None, monkeypatch: pytest.MonkeyPatch
) -> None:
    def broken(*args: object, **kwargs: object) -> None:
        raise OSError("libc non caricabile")

    monkeypatch.setattr(process_module.ctypes, "CDLL", broken)

    assert process_module.die_with_parent() == {}


@pytest.mark.parametrize("platform", ["darwin", "win32"])
def test_die_with_parent_elsewhere_is_empty_and_never_touches_ctypes(
    platform: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(sys, "platform", platform)
    monkeypatch.setattr(
        process_module.ctypes, "CDLL", lambda *a, **k: pytest.fail("prctl c'è solo su Linux")
    )

    assert process_module.die_with_parent() == {}


@pytest.mark.skipif(not sys.platform.startswith("linux"), reason="prctl c'è solo su Linux")
def test_a_child_dies_when_its_parent_is_killed_on_linux(tmp_path: Path) -> None:
    """Prova vera: un Python avvia un `sleep` con il preexec_fn, poi viene ucciso con SIGKILL."""
    import os
    import textwrap
    import time

    script = tmp_path / "parent.py"
    script.write_text(
        textwrap.dedent(
            """
            import subprocess, sys
            from lettore.engine.process import die_with_parent
            child = subprocess.Popen(["sleep", "30"], **die_with_parent())
            print(child.pid, flush=True)
            sys.stdin.read()
            """
        )
    )
    parent = subprocess.Popen(
        [sys.executable, str(script)], stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True
    )
    assert parent.stdout is not None
    child_pid = int(parent.stdout.readline())
    parent.kill()
    parent.wait()

    def gone() -> bool:
        try:
            os.kill(child_pid, 0)
        except ProcessLookupError:
            return True
        try:  # terminato ma non ancora raccolto da init: per kill(0) è ancora «vivo»
            state = Path(f"/proc/{child_pid}/stat").read_text().rsplit(")", 1)[1].split()[0]
        except FileNotFoundError:
            return True
        return state == "Z"

    deadline = time.monotonic() + 5
    while not gone() and time.monotonic() < deadline:
        time.sleep(0.05)

    assert gone()


# --- port_owner ---

LSOF = "p4321\ncpython3\n"
SS = """State  Recv-Q Send-Q Local Address:Port Peer Address:PortProcess
LISTEN 0      128        127.0.0.1:18766     0.0.0.0:*    users:(("other",pid=1111,fd=3))
LISTEN 0      128        127.0.0.1:8766      0.0.0.0:*    users:(("python3",pid=4321,fd=5))
LISTEN 0      128             [::]:8766         [::]:*    users:(("python3",pid=4321,fd=6))
"""
SS_NO_PROCESS = """State  Recv-Q Send-Q Local Address:Port Peer Address:PortProcess
LISTEN 0      128        127.0.0.1:8766      0.0.0.0:*
"""


def tools(
    monkeypatch: pytest.MonkeyPatch, available: set[str], outputs: dict[str, str]
) -> list[list[str]]:
    """`which` conosce solo `available`; `subprocess.run` risponde con `outputs` per programma."""
    calls: list[list[str]] = []

    def which(name: str, *args: object, **kwargs: object) -> str | None:
        return f"/usr/bin/{name}" if name in available else None

    def run(line: list[str], **kwargs: object) -> subprocess.CompletedProcess[str]:
        calls.append(line)
        return subprocess.CompletedProcess(line, 0, stdout=outputs.get(line[0], ""), stderr="")

    monkeypatch.setattr(checks.shutil, "which", which)
    monkeypatch.setattr(subprocess, "run", run)
    return calls


def test_port_owner_on_linux_uses_lsof_when_it_is_there(
    linux: None, monkeypatch: pytest.MonkeyPatch
) -> None:
    calls = tools(monkeypatch, {"lsof", "ss"}, {"lsof": LSOF, "ss": SS})

    assert port_owner(8766) == "python3 (PID 4321)"
    assert [line[0] for line in calls] == ["lsof"]


def test_port_owner_on_linux_without_lsof_reads_ss(
    linux: None, monkeypatch: pytest.MonkeyPatch
) -> None:
    calls = tools(monkeypatch, {"ss"}, {"ss": SS})

    assert port_owner(8766) == "python3 (PID 4321)"
    assert [line[0] for line in calls] == ["ss"]
    assert "-ltnp" in calls[0]


def test_port_owner_on_linux_ss_ignores_a_longer_port(
    linux: None, monkeypatch: pytest.MonkeyPatch
) -> None:
    tools(monkeypatch, {"ss"}, {"ss": SS})

    assert port_owner(766) is None
    assert port_owner(18766) == "other (PID 1111)"


def test_port_owner_on_linux_ss_without_permission_to_see_the_process_is_none(
    linux: None, monkeypatch: pytest.MonkeyPatch
) -> None:
    tools(monkeypatch, {"ss"}, {"ss": SS_NO_PROCESS})

    assert port_owner(8766) is None


def test_port_owner_on_linux_with_neither_tool_is_none_and_runs_nothing(
    linux: None, monkeypatch: pytest.MonkeyPatch
) -> None:
    calls = tools(monkeypatch, set(), {})

    assert port_owner(8766) is None
    assert calls == []


def test_port_owner_on_linux_when_the_tool_vanishes_is_none(
    linux: None, monkeypatch: pytest.MonkeyPatch
) -> None:
    tools(monkeypatch, {"lsof"}, {})

    def gone(line: list[str], **kwargs: object) -> subprocess.CompletedProcess[str]:
        raise FileNotFoundError(line[0])

    monkeypatch.setattr(subprocess, "run", gone)

    assert port_owner(8766) is None


# --- uscita predefinita ---


def test_default_output_name_on_linux_is_the_alsa_default_device(linux: None) -> None:
    assert default_output_name() == "default"

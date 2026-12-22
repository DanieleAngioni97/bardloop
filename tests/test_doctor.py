"""scripts/doctor.py: i controlli sono simulati (programmi, comandi e cartelle finti), su macOS,
Linux e Windows. Nessun test guarda il computer vero."""

from __future__ import annotations

import shutil
import subprocess
from collections.abc import Sequence
from pathlib import Path

import pytest

from scripts import doctor
from scripts.doctor import Environment, Result

SYSTEMS = ["macos", "linux", "windows"]


def make_env(
    tmp_path: Path,
    system: str = "linux",
    *,
    programs: Sequence[str] = (),
    commands: dict[tuple[str, ...], tuple[int, str]] | None = None,
    files: Sequence[Path] = (),
    folders: dict[Path, list[str]] | None = None,
    environ: dict[str, str] | None = None,
    pd: Path | None = None,
    pd_version: str | None = None,
    pd_helpers: bool = True,
) -> Environment:
    """Un computer finto: solo i programmi, i file e i comandi elencati esistono."""
    commands = commands or {}
    folders = folders or {}
    known_files = set(files)

    def which(name: str) -> str | None:
        return str(tmp_path / "bin" / name) if name in programs else None

    def run(command: Sequence[str], cwd: Path | None = None) -> tuple[int, str]:
        return commands.get(tuple(command), (127, ""))

    return Environment(
        system=system,
        project=tmp_path / "progetto",
        home=tmp_path / "casa",
        environ=environ or {},
        which=which,
        run=run,
        exists=lambda path: path in known_files or path in folders,
        list_dir=lambda path: folders.get(path, []),
        find_pd=(lambda: pd) if pd_helpers else None,
        pd_version=(lambda path: pd_version) if pd_helpers else None,
    )


# --- uv --------------------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("system", "command"),
    [
        ("macos", "brew install uv"),
        ("linux", "curl -LsSf https://astral.sh/uv/install.sh | sh"),
        ("windows", "winget install --id=astral-sh.uv -e"),
    ],
)
def test_uv_missing_says_how_to_install_it_on_each_system(
    tmp_path: Path, system: str, command: str
) -> None:
    result = doctor.check_uv(make_env(tmp_path, system))

    assert result.status == doctor.MISSING
    assert command in result.fix


def test_uv_found_reports_its_version(tmp_path: Path) -> None:
    env = make_env(
        tmp_path, programs=["uv"], commands={("uv", "--version"): (0, "uv 0.12.5 (210d1f678)\n")}
    )

    result = doctor.check_uv(env)

    assert result.status == doctor.OK
    assert "0.12.5" in result.detail


# --- Python ----------------------------------------------------------------------------------


def test_python_found_by_uv_is_ok(tmp_path: Path) -> None:
    env = make_env(
        tmp_path,
        programs=["uv"],
        commands={("uv", "python", "find", ">=3.12"): (0, "/usr/bin/python3.12\n")},
    )

    result = doctor.check_python(env)

    assert result.status == doctor.OK
    assert "/usr/bin/python3.12" in result.detail


def test_python_not_found_is_only_a_warning_because_uv_downloads_it(tmp_path: Path) -> None:
    env = make_env(
        tmp_path,
        programs=["uv"],
        commands={("uv", "python", "find", ">=3.12"): (2, "No interpreter found")},
    )

    result = doctor.check_python(env)

    assert result.status == doctor.WARNING
    assert "uv sync" in result.fix


def test_python_without_uv_cannot_be_checked(tmp_path: Path) -> None:
    result = doctor.check_python(make_env(tmp_path))

    assert result.status == doctor.UNKNOWN


# --- Node.js e npm ---------------------------------------------------------------------------


@pytest.mark.parametrize("version", ["v20.19.0", "v22.12.0", "v24.0.0", "v26.10.0"])
def test_node_with_a_supported_version_is_ok(tmp_path: Path, version: str) -> None:
    env = make_env(tmp_path, programs=["node"], commands={("node", "--version"): (0, version)})

    assert doctor.check_node(env).status == doctor.OK


@pytest.mark.parametrize("version", ["v18.20.4", "v20.18.0", "v21.7.3", "v22.11.0", "v23.5.0"])
def test_node_with_an_unsupported_version_is_missing(tmp_path: Path, version: str) -> None:
    env = make_env(tmp_path, programs=["node"], commands={("node", "--version"): (0, version)})

    result = doctor.check_node(env)

    assert result.status == doctor.MISSING
    assert version in result.detail


@pytest.mark.parametrize(
    ("system", "command"),
    [
        ("macos", "brew install node"),
        ("linux", "installa_sviluppo.sh"),
        ("windows", "winget install --id=OpenJS.NodeJS.LTS -e"),
    ],
)
def test_node_missing_says_how_to_install_it_on_each_system(
    tmp_path: Path, system: str, command: str
) -> None:
    result = doctor.check_node(make_env(tmp_path, system))

    assert result.status == doctor.MISSING
    assert command in result.fix


def test_npm_missing_is_missing(tmp_path: Path) -> None:
    assert doctor.check_npm(make_env(tmp_path)).status == doctor.MISSING


def test_npm_found_reports_its_version(tmp_path: Path) -> None:
    env = make_env(tmp_path, programs=["npm"], commands={("npm", "--version"): (0, "11.19.1\n")})

    result = doctor.check_npm(env)

    assert result.status == doctor.OK
    assert "11.19.1" in result.detail


# --- Pure Data -------------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("system", "command"),
    [
        ("macos", "brew install --cask pd"),
        ("linux", "installa_sviluppo.sh"),
        ("windows", "winget install --id MillerPuckette.PureData --version 0.56-5"),
    ],
)
def test_pd_not_found_says_how_to_install_it_on_each_system(
    tmp_path: Path, system: str, command: str
) -> None:
    result = doctor.check_pd(make_env(tmp_path, system, pd=None))

    assert result.status == doctor.MISSING
    assert command in result.fix


def test_pd_found_with_a_tested_version_is_ok(tmp_path: Path) -> None:
    pd = tmp_path / "Pd-0.56-5.app" / "bin" / "pd"

    result = doctor.check_pd(make_env(tmp_path, "macos", pd=pd, pd_version="0.56-5"))

    assert result.status == doctor.OK
    assert "0.56-5" in result.detail
    assert str(pd) in result.detail


def test_pd_older_than_the_tested_version_is_a_warning(tmp_path: Path) -> None:
    pd = tmp_path / "bin" / "pd"

    result = doctor.check_pd(make_env(tmp_path, "linux", pd=pd, pd_version="0.54.1"))

    assert result.status == doctor.WARNING
    assert "prepara_pd.py" in result.fix


def test_pd_with_unknown_version_is_ok_and_says_so(tmp_path: Path) -> None:
    pd = tmp_path / "bin" / "pd"

    result = doctor.check_pd(make_env(tmp_path, "windows", pd=pd, pd_version=None))

    assert result.status == doctor.OK
    assert "versione non rilevabile" in result.detail


def test_pd_version_is_read_from_the_debian_package_on_linux(tmp_path: Path) -> None:
    pd = tmp_path / "bin" / "pd"
    env = make_env(
        tmp_path,
        "linux",
        programs=["dpkg-query"],
        commands={
            ("dpkg-query", "-W", "-f=${Version}", "puredata-core"): (0, "0.54.1+ds-4build3"),
        },
        pd=pd,
        pd_version=None,
    )

    result = doctor.check_pd(env)

    assert result.status == doctor.WARNING
    assert "0.54.1" in result.detail


def test_pd_without_the_project_environment_cannot_be_looked_for(tmp_path: Path) -> None:
    result = doctor.check_pd(make_env(tmp_path, pd_helpers=False))

    assert result.status == doctor.UNKNOWN
    assert "uv sync" in result.fix


# --- dipendenze Python e dell'interfaccia ----------------------------------------------------


def test_python_dependencies_out_of_sync_are_missing(tmp_path: Path) -> None:
    env = make_env(tmp_path, programs=["uv"], commands={("uv", "sync", "--check"): (1, "outdated")})

    result = doctor.check_python_dependencies(env)

    assert result.status == doctor.MISSING
    assert result.fix == "uv sync"


def test_python_dependencies_in_sync_are_ok(tmp_path: Path) -> None:
    env = make_env(tmp_path, programs=["uv"], commands={("uv", "sync", "--check"): (0, "")})

    assert doctor.check_python_dependencies(env).status == doctor.OK


def test_python_dependencies_without_uv_cannot_be_checked(tmp_path: Path) -> None:
    assert doctor.check_python_dependencies(make_env(tmp_path)).status == doctor.UNKNOWN


@pytest.mark.parametrize("system", SYSTEMS)
def test_node_modules_missing_are_missing(tmp_path: Path, system: str) -> None:
    result = doctor.check_node_modules(make_env(tmp_path, system))

    assert result.status == doctor.MISSING
    assert result.fix == "npm ci --prefix frontend"


@pytest.mark.parametrize(("system", "tool"), [("linux", "vitest"), ("windows", "vitest.cmd")])
def test_node_modules_with_the_test_runner_are_ok(tmp_path: Path, system: str, tool: str) -> None:
    project = tmp_path / "progetto"
    bin_dir = project / "frontend" / "node_modules" / ".bin"
    env = make_env(tmp_path, system, files=[bin_dir / tool])

    assert doctor.check_node_modules(env).status == doctor.OK


# --- Chromium di Playwright ------------------------------------------------------------------

CACHES = {
    "macos": lambda base: base / "casa" / "Library" / "Caches" / "ms-playwright",
    "linux": lambda base: base / "casa" / ".cache" / "ms-playwright",
    "windows": lambda base: base / "Local" / "ms-playwright",
}


@pytest.mark.parametrize("system", SYSTEMS)
def test_chromium_found_in_the_playwright_cache_is_ok(tmp_path: Path, system: str) -> None:
    cache = CACHES[system](tmp_path)
    env = make_env(
        tmp_path,
        system,
        folders={cache: ["ffmpeg-1011", "chromium-1255"]},
        environ={"LOCALAPPDATA": str(tmp_path / "Local")},
    )

    assert doctor.check_chromium(env).status == doctor.OK


@pytest.mark.parametrize("system", SYSTEMS)
def test_chromium_missing_says_how_to_install_it(tmp_path: Path, system: str) -> None:
    cache = CACHES[system](tmp_path)
    env = make_env(
        tmp_path,
        system,
        folders={cache: ["ffmpeg-1011", "firefox-1500"]},
        environ={"LOCALAPPDATA": str(tmp_path / "Local")},
    )

    result = doctor.check_chromium(env)

    assert result.status == doctor.MISSING
    assert result.fix == "uv run --with playwright playwright install chromium"


def test_chromium_folder_can_be_moved_with_playwright_browsers_path(tmp_path: Path) -> None:
    elsewhere = tmp_path / "browser"
    env = make_env(
        tmp_path,
        folders={elsewhere: ["chromium_headless_shell-1255"]},
        environ={"PLAYWRIGHT_BROWSERS_PATH": str(elsewhere)},
    )

    assert doctor.check_chromium(env).status == doctor.OK


# --- scheda audio virtuale (facoltativa) -----------------------------------------------------


def test_blackhole_on_macos_is_ok(tmp_path: Path) -> None:
    driver = Path("/Library/Audio/Plug-Ins/HAL/BlackHole2ch.driver")

    result = doctor.check_virtual_audio(make_env(tmp_path, "macos", files=[driver]))

    assert result.status == doctor.OK
    assert "BlackHole 2ch" in result.detail


def test_blackhole_missing_on_macos_is_optional(tmp_path: Path) -> None:
    result = doctor.check_virtual_audio(make_env(tmp_path, "macos"))

    assert result.status == doctor.OPTIONAL
    assert "brew install --cask blackhole-2ch" in result.fix


def test_snd_aloop_on_linux_is_ok(tmp_path: Path) -> None:
    env = make_env(
        tmp_path,
        "linux",
        programs=["lsmod"],
        commands={("lsmod",): (0, "Module  Size  Used by\nsnd_aloop  32768  0\nsnd_pcm  1  1\n")},
    )

    assert doctor.check_virtual_audio(env).status == doctor.OK


def test_pipewire_null_sink_on_linux_is_ok(tmp_path: Path) -> None:
    env = make_env(
        tmp_path,
        "linux",
        programs=["pactl"],
        commands={
            ("pactl", "list", "short", "sinks"): (0, "52\tbardloop_prova\tPipeWire\ts16le\tIDLE\n"),
            ("pactl", "list", "short", "modules"): (
                0,
                "7\tmodule-null-sink\tsink_name=bardloop_prova\n",
            ),
        },
    )

    assert doctor.check_virtual_audio(env).status == doctor.OK


def test_the_automatic_dummy_sink_is_not_a_virtual_card(tmp_path: Path) -> None:
    env = make_env(
        tmp_path,
        "linux",
        programs=["pactl"],
        commands={
            ("pactl", "list", "short", "sinks"): (0, "0\tauto_null\tPipeWire\ts16le\tSUSPENDED\n"),
            ("pactl", "list", "short", "modules"): (0, ""),
        },
    )

    assert doctor.check_virtual_audio(env).status == doctor.OPTIONAL


def test_virtual_audio_missing_on_linux_is_optional(tmp_path: Path) -> None:
    result = doctor.check_virtual_audio(make_env(tmp_path, "linux"))

    assert result.status == doctor.OPTIONAL
    assert "snd-aloop" in result.fix


def test_vb_cable_on_windows_is_ok(tmp_path: Path) -> None:
    command = (
        "powershell",
        "-NoProfile",
        "-Command",
        "Get-CimInstance Win32_SoundDevice | Select-Object -ExpandProperty Name",
    )
    env = make_env(
        tmp_path,
        "windows",
        programs=["powershell"],
        commands={command: (0, "Realtek Audio\nVB-Audio Virtual Cable\n")},
    )

    result = doctor.check_virtual_audio(env)

    assert result.status == doctor.OK
    assert "VB-Cable" in result.detail


def test_vb_cable_missing_on_windows_is_optional(tmp_path: Path) -> None:
    result = doctor.check_virtual_audio(make_env(tmp_path, "windows"))

    assert result.status == doctor.OPTIONAL
    assert "vb-audio.com" in result.fix


# --- esito e rapporto ------------------------------------------------------------------------


def test_run_checks_returns_one_result_per_check_in_order(tmp_path: Path) -> None:
    results = doctor.run_checks(make_env(tmp_path))

    assert [result.name for result in results] == [
        "Python",
        "uv",
        "Node.js",
        "npm",
        "Pure Data",
        "Dipendenze Python",
        "Dipendenze dell'interfaccia",
        "Chromium di Playwright",
        "Scheda audio virtuale (prove con audio vero)",
    ]


@pytest.mark.parametrize("system", SYSTEMS)
def test_an_empty_computer_fails_on_every_system(tmp_path: Path, system: str) -> None:
    results = doctor.run_checks(make_env(tmp_path, system))

    assert doctor.exit_code(results) == 1


def test_exit_code_is_zero_when_only_optional_things_are_missing() -> None:
    results = [
        Result("uv", doctor.OK, "uv 0.12.5"),
        Result("Pure Data", doctor.WARNING, "0.54", "come aggiornarlo"),
        Result("Scheda audio virtuale", doctor.OPTIONAL, "assente", "come installarla"),
    ]

    assert doctor.exit_code(results) == 0


def test_exit_code_is_one_when_something_required_is_missing() -> None:
    results = [
        Result("uv", doctor.OK, "uv 0.12.5"),
        Result("npm", doctor.MISSING, "non trovato", "installa npm"),
    ]

    assert doctor.exit_code(results) == 1


def test_report_has_one_line_per_check_and_the_fix_under_what_is_missing() -> None:
    results = [
        Result("uv", doctor.OK, "uv 0.12.5"),
        Result("npm", doctor.MISSING, "non trovato", "brew install node"),
        Result("Scheda audio virtuale", doctor.OPTIONAL, "assente", "brew install x"),
    ]

    lines = doctor.format_report(results).splitlines()

    assert any(line.startswith("  ok") and "uv: uv 0.12.5" in line for line in lines)
    missing = next(i for i, line in enumerate(lines) if "npm: non trovato" in line)
    assert lines[missing].lstrip().startswith("MANCA")
    assert "brew install node" in lines[missing + 1]
    optional = next(i for i, line in enumerate(lines) if "Scheda audio virtuale" in line)
    assert lines[optional].lstrip().startswith("facoltativo")
    assert "brew install x" in lines[optional + 1]


def test_report_ends_with_the_verdict() -> None:
    good = doctor.format_report([Result("uv", doctor.OK, "uv 0.12.5")])
    bad = doctor.format_report([Result("npm", doctor.MISSING, "non trovato", "x")])

    assert good.splitlines()[-1] == "C'è tutto l'obbligatorio."
    assert bad.splitlines()[-1] == "Manca 1 cosa obbligatoria: sistemala e rilancia il controllo."


# --- il computer vero, con programmi e comandi simulati --------------------------------------


def test_main_with_no_programs_prints_the_report_and_fails(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], tmp_path: Path
) -> None:
    def refuse(*args: object, **kwargs: object) -> subprocess.CompletedProcess[str]:
        raise FileNotFoundError

    monkeypatch.setattr(shutil, "which", lambda name, *args, **kwargs: None)
    monkeypatch.setattr(subprocess, "run", refuse)

    code = doctor.main(["--progetto", str(tmp_path)])

    out = capsys.readouterr().out
    assert code == 1
    assert "MANCA" in out
    assert "uv:" in out
    assert (
        "winget install --id=astral-sh.uv" in out or "install.sh" in out or "brew install uv" in out
    )


def test_main_with_every_program_present_succeeds(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], tmp_path: Path
) -> None:
    answers = {
        "--version": "v26.10.0",
    }

    def fake_run(command: Sequence[str], **kwargs: object) -> subprocess.CompletedProcess[str]:
        output = answers["--version"] if command[0] == "node" else "1.0.0"
        return subprocess.CompletedProcess(list(command), 0, stdout=output, stderr="")

    monkeypatch.setattr(shutil, "which", lambda name, *args, **kwargs: f"/finto/{name}")
    monkeypatch.setattr(subprocess, "run", fake_run)
    frontend_bin = tmp_path / "frontend" / "node_modules" / ".bin"
    frontend_bin.mkdir(parents=True)
    for name in ("vitest", "vitest.cmd"):
        (frontend_bin / name).write_text("")
    pd = tmp_path / "Pd-0.56-5.app" / "bin" / "pd"
    monkeypatch.setenv("PD_BIN", str(pd))
    monkeypatch.setenv("PLAYWRIGHT_BROWSERS_PATH", str(tmp_path / "browser"))
    (tmp_path / "browser" / "chromium-1255").mkdir(parents=True)

    code = doctor.main(["--progetto", str(tmp_path)])

    out = capsys.readouterr().out
    assert code == 0, out
    assert out.splitlines()[-1] == "C'è tutto l'obbligatorio."


def _pin_node(tmp_path: Path, major: str) -> None:
    project = tmp_path / "progetto"
    project.mkdir(exist_ok=True)
    (project / ".nvmrc").write_text(f"{major}\n", encoding="utf-8")


def test_node_of_another_major_than_nvmrc_is_a_warning(tmp_path: Path) -> None:
    _pin_node(tmp_path, "26")
    env = make_env(tmp_path, programs=["node"], commands={("node", "--version"): (0, "v24.23.0")})

    result = doctor.check_node(env)

    assert result.status == doctor.WARNING
    assert "26" in result.detail and "v24.23.0" in result.detail


def test_node_of_the_nvmrc_major_is_ok(tmp_path: Path) -> None:
    _pin_node(tmp_path, "26")
    env = make_env(tmp_path, programs=["node"], commands={("node", "--version"): (0, "v26.14.0")})

    assert doctor.check_node(env).status == doctor.OK


def test_project_nvmrc_pins_the_node_major_used_by_the_ci() -> None:
    nvmrc = (doctor.PROJECT / ".nvmrc").read_text(encoding="utf-8").strip()
    workflows = doctor.PROJECT / ".github" / "workflows"

    assert nvmrc.isdigit()
    for name in ("ci.yml", "build.yml"):
        text = (workflows / name).read_text(encoding="utf-8")
        assert "node-version-file: .nvmrc" in text and "node-version:" not in text

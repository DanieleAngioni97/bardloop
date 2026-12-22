"""scripts/installa_sviluppo.sh (Linux) e .ps1 (Windows): preparano un computer nuovo per
sviluppare. Nessun test installa niente: lo script Linux si prova con `--prova` (stampa i comandi
senza eseguirli) e con programmi finti in un PATH tutto suo; quello Windows si legge soltanto."""

from __future__ import annotations

import shutil
import subprocess
import sys
from pathlib import Path

import pytest

from lettore.config import PROJECT_DIR

SH = PROJECT_DIR / "scripts" / "installa_sviluppo.sh"
PS1 = PROJECT_DIR / "scripts" / "installa_sviluppo.ps1"
MAKEFILE = PROJECT_DIR / "Makefile"

posix_only = pytest.mark.skipif(sys.platform == "win32", reason="script per Linux, gira con bash")
needs_bash = pytest.mark.skipif(shutil.which("bash") is None, reason="serve bash")


def test_both_install_scripts_exist() -> None:
    assert SH.is_file()
    assert PS1.is_file()


def test_linux_script_installs_the_expected_packages() -> None:
    text = SH.read_text(encoding="utf-8")

    for expected in (
        "pacman -S --needed",
        "puredata-core",
        "apt-get install",
        "nodejs",
        "npm",
        "https://astral.sh/uv/install.sh",
        "uv sync",
        "npm ci --prefix frontend",
        "playwright install",
        "packaging/prepara_pd.py",
    ):
        assert expected in text


def test_windows_script_installs_the_expected_winget_packages() -> None:
    text = PS1.read_text(encoding="utf-8-sig")

    for expected in (
        "astral-sh.uv",
        "OpenJS.NodeJS.LTS",
        "MillerPuckette.PureData",
        "0.56-5",
        "uv sync",
        "npm ci --prefix frontend",
        "playwright install chromium",
        "prepara_pd.py",
        "PD_BIN",
    ):
        assert expected in text


def test_windows_script_has_a_byte_order_mark_for_powershell_5() -> None:
    # Windows PowerShell 5.1 legge come ANSI un file UTF-8 senza BOM: gli accenti si rovinerebbero
    assert PS1.read_bytes().startswith(b"\xef\xbb\xbf")


@pytest.mark.skipif(shutil.which("pwsh") is None, reason="serve PowerShell (pwsh)")
def test_windows_script_parses_in_powershell() -> None:
    parser = "[System.Management.Automation.Language.Parser]"
    parse = (
        f"$errors = $null; {parser}::ParseFile('{PS1}', [ref]$null, [ref]$errors) | Out-Null; "
        "if ($errors) { $errors; exit 1 }"
    )

    done = subprocess.run(["pwsh", "-NoProfile", "-Command", parse], capture_output=True, text=True)

    assert done.returncode == 0, done.stdout + done.stderr


def test_makefile_runs_the_right_installer_on_each_system() -> None:
    text = MAKEFILE.read_text(encoding="utf-8")

    assert "brew bundle" in text
    assert "scripts/installa_sviluppo.sh" in text
    assert "scripts/installa_sviluppo.ps1" in text
    assert "npm ci --prefix frontend" in text
    assert "playwright install chromium" in text


@posix_only
@needs_bash
def test_linux_script_has_valid_bash_syntax() -> None:
    done = subprocess.run(["bash", "-n", str(SH)], capture_output=True, text=True)

    assert done.returncode == 0, done.stderr


# --- prove a secco ---------------------------------------------------------------------------


def dry_run(
    tmp_path: Path,
    *,
    managers: tuple[str, ...] = (),
    present: tuple[str, ...] = (),
    args: tuple[str, ...] = (),
    environ: dict[str, str] | None = None,
) -> subprocess.CompletedProcess[str]:
    """Lo script con `--prova` in un PATH che contiene solo i programmi finti elencati."""
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    executed = tmp_path / "eseguiti.log"
    for name in ("sudo", *managers, *present):
        stub = bin_dir / name
        stub.write_text(f'#!/bin/sh\necho "{name} $*" >> "{executed}"\n')
        stub.chmod(0o755)
    (bin_dir / "id").symlink_to(shutil.which("id") or "/usr/bin/id")
    bash = shutil.which("bash")
    assert bash is not None
    done = subprocess.run(
        [bash, str(SH), "--prova", *args],
        capture_output=True,
        text=True,
        env={"PATH": str(bin_dir), "HOME": str(tmp_path / "casa"), **(environ or {})},
        check=False,
    )
    assert not executed.exists(), "con --prova non si esegue niente: " + executed.read_text()
    return done


@posix_only
@needs_bash
def test_linux_script_on_pacman_installs_pd_node_npm_and_uv_with_pacman(tmp_path: Path) -> None:
    done = dry_run(tmp_path, managers=("pacman",))

    assert done.returncode == 0, done.stderr
    assert "sudo pacman -S --needed pd nodejs npm uv" in done.stdout
    assert "password" in done.stdout
    assert "uv sync" in done.stdout
    assert "npm ci --prefix frontend" in done.stdout
    assert "playwright install chromium" in done.stdout
    assert "--with-deps" not in done.stdout
    assert "astral.sh" not in done.stdout


@posix_only
@needs_bash
def test_linux_script_on_apt_installs_with_apt_and_uv_with_the_official_installer(
    tmp_path: Path,
) -> None:
    done = dry_run(tmp_path, managers=("apt-get",))

    assert done.returncode == 0, done.stderr
    assert "sudo apt-get update" in done.stdout
    assert "sudo apt-get install -y puredata-core nodejs npm curl ca-certificates" in done.stdout
    assert "curl -LsSf https://astral.sh/uv/install.sh | sh" in done.stdout
    assert "playwright install --with-deps chromium" in done.stdout


@posix_only
@needs_bash
def test_linux_script_skips_what_is_already_installed(tmp_path: Path) -> None:
    done = dry_run(tmp_path, managers=("pacman",), present=("pd", "node", "npm", "uv"))

    assert done.returncode == 0, done.stderr
    assert "pacman -S" not in done.stdout
    assert "già" in done.stdout
    assert "uv sync" in done.stdout


@posix_only
@needs_bash
def test_linux_script_can_build_pd_with_the_same_logic_as_the_ci(tmp_path: Path) -> None:
    done = dry_run(tmp_path, managers=("apt-get",), args=("--compila-pd",))

    assert done.returncode == 0, done.stderr
    assert "build-essential autoconf automake libtool libasound2-dev" in done.stdout
    assert "packaging/prepara_pd.py linux" in done.stdout
    assert "PD_BIN" in done.stdout


@posix_only
@needs_bash
def test_linux_script_refuses_an_unsupported_package_manager(tmp_path: Path) -> None:
    done = dry_run(tmp_path, environ={"BARDLOOP_GESTORE": "zypper"})

    assert done.returncode == 1
    assert "zypper" in done.stderr


@posix_only
@needs_bash
def test_linux_script_says_what_it_supports_when_no_package_manager_is_found(
    tmp_path: Path,
) -> None:
    done = dry_run(tmp_path)

    assert done.returncode == 1
    assert "pacman" in done.stderr
    assert "apt" in done.stderr

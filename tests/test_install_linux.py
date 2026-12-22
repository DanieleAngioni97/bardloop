"""packaging/install-linux.sh: installa e toglie l'AppImage nella cartella dell'utente.

Gira con `sh` anche sul Mac: il download punta a una cartella locale (`file://`) e la casa
dell'utente è una cartella temporanea, così il test non tocca niente di vero.
"""

from __future__ import annotations

import hashlib
import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

from lettore.config import PROJECT_DIR

SCRIPT = PROJECT_DIR / "packaging" / "install-linux.sh"
APPIMAGE = "Bardloop-linux-x86_64.AppImage"

pytestmark = [
    pytest.mark.skipif(shutil.which("curl") is None, reason="serve curl"),
    pytest.mark.skipif(sys.platform == "win32", reason="script per Linux, gira con sh POSIX"),
]


@pytest.fixture
def release(tmp_path: Path) -> Path:
    """Una finta release: AppImage, la sua impronta e l'icona."""
    folder = tmp_path / "release"
    folder.mkdir()
    body = b"#!/bin/sh\necho bardloop\n"
    (folder / APPIMAGE).write_bytes(body)
    digest = hashlib.sha256(body).hexdigest()
    (folder / f"{APPIMAGE}.sha256").write_text(f"{digest}  {APPIMAGE}\n")
    (folder / "bardloop.png").write_bytes(b"\x89PNG finta")
    return folder


def fake_tools(folder: Path, arch: str = "x86_64", fuse: bool = True) -> Path:
    """`uname` e `fusermount3` finti, davanti al PATH: il test decide architettura e FUSE."""
    folder.mkdir(exist_ok=True)
    uname = folder / "uname"
    uname.write_text(f"#!/bin/sh\necho {arch}\n")
    uname.chmod(0o755)
    if fuse:
        fusermount = folder / "fusermount3"
        fusermount.write_text("#!/bin/sh\n")
        fusermount.chmod(0o755)
    return folder


def run(
    home: Path, release: Path, *args: str, tools: Path | None = None
) -> subprocess.CompletedProcess[str]:
    tools = tools or fake_tools(home.parent / "strumenti")
    env = {
        "PATH": f"{tools}:{os.environ['PATH']}",
        "HOME": str(home),
        "BARDLOOP_URL": release.as_uri(),
    }
    return subprocess.run(
        ["sh", str(SCRIPT), *args], env=env, capture_output=True, text=True, check=False
    )


def test_install_puts_app_launcher_and_icon_in_the_user_home(tmp_path: Path, release: Path) -> None:
    home = tmp_path / "home"
    home.mkdir()

    result = run(home, release)

    assert result.returncode == 0, result.stderr
    app = home / ".local" / "bin" / APPIMAGE
    assert app.is_file() and os.access(app, os.X_OK)
    desktop = home / ".local" / "share" / "applications" / "bardloop.desktop"
    text = desktop.read_text()
    assert f'Exec="{app}"' in text and "Name=Bardloop" in text
    assert (
        home / ".local" / "share" / "icons" / "hicolor" / "256x256" / "apps" / "bardloop.png"
    ).is_file()


def test_install_refuses_a_download_with_the_wrong_fingerprint(
    tmp_path: Path, release: Path
) -> None:
    home = tmp_path / "home"
    home.mkdir()
    (release / APPIMAGE).write_bytes(b"manomesso")

    result = run(home, release)

    assert result.returncode != 0
    assert "impronta" in result.stderr
    assert not (home / ".local" / "bin" / APPIMAGE).exists()


def test_uninstall_removes_everything_it_installed(tmp_path: Path, release: Path) -> None:
    home = tmp_path / "home"
    home.mkdir()
    assert run(home, release).returncode == 0

    result = run(home, release, "--disinstalla")

    assert result.returncode == 0, result.stderr
    assert not any((home / ".local").rglob("*bardloop*"))
    assert not (home / ".local" / "bin" / APPIMAGE).exists()


def test_reinstall_replaces_the_previous_version(tmp_path: Path, release: Path) -> None:
    home = tmp_path / "home"
    home.mkdir()
    assert run(home, release).returncode == 0
    body = b"#!/bin/sh\necho nuova\n"
    (release / APPIMAGE).write_bytes(body)
    (release / f"{APPIMAGE}.sha256").write_text(f"{hashlib.sha256(body).hexdigest()}  {APPIMAGE}\n")

    assert run(home, release).returncode == 0

    assert (home / ".local" / "bin" / APPIMAGE).read_bytes() == body


def test_install_refuses_a_processor_other_than_x86_64(tmp_path: Path, release: Path) -> None:
    home = tmp_path / "home"
    home.mkdir()

    result = run(home, release, tools=fake_tools(tmp_path / "arm", arch="aarch64"))

    assert result.returncode != 0
    assert "x86_64" in result.stderr
    assert not (home / ".local" / "bin" / APPIMAGE).exists()


def test_launcher_works_with_spaces_in_the_home_path(tmp_path: Path, release: Path) -> None:
    home = tmp_path / "casa con spazi"
    home.mkdir()

    assert run(home, release).returncode == 0

    desktop = (home / ".local" / "share" / "applications" / "bardloop.desktop").read_text()
    assert f'Exec="{home}/.local/bin/{APPIMAGE}"' in desktop


@pytest.mark.skipif(
    shutil.which("fusermount3") is not None or shutil.which("fusermount") is not None,
    reason="FUSE vero nel PATH: non si può simulare la sua assenza",
)
def test_without_fuse_the_launcher_extracts_and_runs(tmp_path: Path, release: Path) -> None:
    home = tmp_path / "home"
    home.mkdir()

    result = run(home, release, tools=fake_tools(tmp_path / "nofuse", fuse=False))

    assert result.returncode == 0, result.stderr
    desktop = (home / ".local" / "share" / "applications" / "bardloop.desktop").read_text()
    assert "Exec=env APPIMAGE_EXTRACT_AND_RUN=1 " in desktop


def test_script_body_runs_only_when_fully_downloaded() -> None:
    lines = [r for r in SCRIPT.read_text().splitlines() if r.strip()]

    assert lines[-1].strip() == 'main "$@"'

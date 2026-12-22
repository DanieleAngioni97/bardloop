from __future__ import annotations

import os
import re
import stat
import sys
from pathlib import Path

import build_appimage
import pytest
from build_appimage import APPIMAGETOOL, build_appdir, desktop_entry, run_appimagetool


def fake_dist(path: Path) -> Path:
    (path / "_internal" / "pd" / "bin").mkdir(parents=True)
    (path / "Bardloop").write_text("#!/bin/sh\n")
    (path / "Bardloop").chmod(0o755)
    (path / "_internal" / "pd" / "bin" / "pd").write_text("pd")
    return path


def test_appimagetool_is_pinned_by_version_and_sha256() -> None:
    assert re.fullmatch(r"\d+\.\d+\.\d+", APPIMAGETOOL.version)
    assert APPIMAGETOOL.version in APPIMAGETOOL.url
    assert APPIMAGETOOL.url.startswith(
        "https://github.com/AppImage/appimagetool/releases/download/"
    )
    assert re.fullmatch(r"[0-9a-f]{64}", APPIMAGETOOL.sha256)


def test_desktop_entry_is_a_valid_launcher() -> None:
    entry = desktop_entry()

    assert entry.startswith("[Desktop Entry]\n")
    assert "Type=Application" in entry
    assert "Name=Bardloop" in entry
    assert "Exec=Bardloop" in entry
    assert "Icon=bardloop" in entry
    assert "Categories=AudioVideo;Audio;Player;" in entry


@pytest.mark.skipif(
    sys.platform == "win32",
    reason="l'AppImage è solo Linux e su Windows non ci sono i bit di esecuzione",
)
def test_build_appdir_has_apprun_desktop_icon_and_the_app(tmp_path: Path) -> None:
    icon = tmp_path / "icona.png"
    icon.write_bytes(b"\x89PNG")
    appdir = tmp_path / "Bardloop.AppDir"

    build_appdir(appdir, fake_dist(tmp_path / "dist"), icon)

    apprun = appdir / "AppRun"
    assert apprun.stat().st_mode & stat.S_IXUSR
    assert apprun.read_text().startswith("#!/bin/sh")
    assert "usr/lib/bardloop/Bardloop" in apprun.read_text()
    assert (appdir / "bardloop.desktop").read_text() == desktop_entry()
    assert (appdir / "bardloop.png").read_bytes() == b"\x89PNG"
    assert (appdir / ".DirIcon").exists()
    app = appdir / "usr" / "lib" / "bardloop"
    assert os.access(app / "Bardloop", os.X_OK)
    assert (app / "_internal" / "pd" / "bin" / "pd").read_text() == "pd"


def test_build_appdir_replaces_an_old_appdir(tmp_path: Path) -> None:
    icon = tmp_path / "icona.png"
    icon.write_bytes(b"\x89PNG")
    appdir = tmp_path / "Bardloop.AppDir"
    (appdir / "avanzo").mkdir(parents=True)

    build_appdir(appdir, fake_dist(tmp_path / "dist"), icon)

    assert not (appdir / "avanzo").exists()


def test_build_appdir_refuses_a_dist_without_the_executable(tmp_path: Path) -> None:
    icon = tmp_path / "icona.png"
    icon.write_bytes(b"\x89PNG")
    (tmp_path / "dist").mkdir()

    with pytest.raises(FileNotFoundError, match="Bardloop"):
        build_appdir(tmp_path / "Bardloop.AppDir", tmp_path / "dist", icon)


def test_run_appimagetool_extracts_and_runs_without_fuse(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    seen: dict[str, object] = {}

    def fake_run(command: list[str], check: bool, env: dict[str, str]) -> None:
        seen.update(command=command, check=check, env=env)

    monkeypatch.setattr(build_appimage.subprocess, "run", fake_run)

    run_appimagetool(tmp_path / "tool", tmp_path / "AppDir", tmp_path / "out.AppImage")

    assert seen["command"] == [
        str(tmp_path / "tool"),
        "--no-appstream",
        str(tmp_path / "AppDir"),
        str(tmp_path / "out.AppImage"),
    ]
    env = seen["env"]
    assert isinstance(env, dict)
    assert env["APPIMAGE_EXTRACT_AND_RUN"] == "1"
    assert env["ARCH"] == "x86_64"

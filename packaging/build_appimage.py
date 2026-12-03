"""Costruisce `Bardloop-linux-x86_64.AppImage` dalla cartella di PyInstaller (onedir).

Uso (in CI, su Linux):
`python packaging/build_appimage.py --dist dist/Bardloop --icon packaging/Bardloop.png
 --output dist/Bardloop-linux-x86_64.AppImage`

L'AppDir ha `AppRun`, il file `.desktop` e l'icona; l'app sta in `usr/lib/bardloop/`. Lo strumento
è `appimagetool` con il runtime statico «type2»: l'AppImage parte anche senza libfuse2.
In CI non c'è FUSE: `APPIMAGE_EXTRACT_AND_RUN=1` fa estrarre lo strumento e lanciarlo.
"""

from __future__ import annotations

import argparse
import logging
import os
import shutil
import stat
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path

from scarica import download

logger = logging.getLogger("build_appimage")

APP_DIR_NAME = "usr/lib/bardloop"
EXECUTABLE = "Bardloop"


@dataclass(frozen=True)
class Tool:
    version: str
    url: str
    sha256: str


# versione fissata; impronta pubblicata da GitHub e ricalcolata sul file scaricato (2026-12-03)
APPIMAGETOOL = Tool(
    version="1.9.1",
    url="https://github.com/AppImage/appimagetool/releases/download/1.9.1/appimagetool-x86_64.AppImage",
    sha256="ed4ce84f0d9caff66f50bcca6ff6f35aae54ce8135408b3fa33abfc3cb384eb0",
)

APPRUN = f"""#!/bin/sh
# Lancia l'app dalla cartella in cui l'AppImage è stata montata o estratta.
HERE="$(dirname "$(readlink -f "$0")")"
exec "$HERE/{APP_DIR_NAME}/{EXECUTABLE}" "$@"
"""


def desktop_entry() -> str:
    return (
        "[Desktop Entry]\n"
        "Type=Application\n"
        "Name=Bardloop\n"
        "Comment=Musica adattiva e soundboard per i giochi di ruolo da tavolo\n"
        "Comment[en]=Adaptive music and soundboards for tabletop roleplaying games\n"
        f"Exec={EXECUTABLE}\n"
        "Icon=bardloop\n"
        "Categories=AudioVideo;Audio;Player;\n"
        "Terminal=false\n"
    )


def build_appdir(appdir: Path, dist: Path, icon: Path) -> None:
    """Crea l'AppDir da zero con la cartella `dist` di PyInstaller dentro."""
    if not (dist / EXECUTABLE).is_file():
        raise FileNotFoundError(f"{dist / EXECUTABLE} non esiste: PyInstaller ha costruito l'app?")
    if appdir.exists():
        shutil.rmtree(appdir)
    shutil.copytree(dist, appdir / APP_DIR_NAME, symlinks=True)
    apprun = appdir / "AppRun"
    apprun.write_text(APPRUN)
    apprun.chmod(apprun.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
    (appdir / "bardloop.desktop").write_text(desktop_entry())
    shutil.copy2(icon, appdir / "bardloop.png")
    (appdir / ".DirIcon").symlink_to("bardloop.png")


def run_appimagetool(tool: Path, appdir: Path, output: Path) -> None:
    env = {**os.environ, "ARCH": "x86_64", "APPIMAGE_EXTRACT_AND_RUN": "1"}
    subprocess.run([str(tool), "--no-appstream", str(appdir), str(output)], check=True, env=env)


def fetch_tool(directory: Path) -> Path:
    tool = download(APPIMAGETOOL.url, directory, sha256=APPIMAGETOOL.sha256)
    tool.chmod(tool.stat().st_mode | stat.S_IXUSR)
    return tool


def main(argv: list[str] | None = None) -> int:
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("--dist", type=Path, required=True, help="cartella di PyInstaller")
    parser.add_argument("--icon", type=Path, required=True, help="icona PNG")
    parser.add_argument("--output", type=Path, required=True, help="file .AppImage da scrivere")
    parser.add_argument(
        "--tool", type=Path, help="appimagetool già scaricato (altrimenti lo scarica)"
    )
    parser.add_argument("--work", type=Path, default=Path("build/appimage"))
    args = parser.parse_args(argv)
    tool = args.tool or fetch_tool(args.work / "strumento")
    appdir = args.work / "Bardloop.AppDir"
    build_appdir(appdir, args.dist, args.icon)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    run_appimagetool(tool, appdir, args.output)
    logger.info("scritto %s", args.output)
    return 0


if __name__ == "__main__":
    sys.exit(main())

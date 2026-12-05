"""Prepara Pure Data per il pacchetto di un sistema: una cartella con `bin/pd` e `LICENSE.txt`.

Uso (in CI): `python packaging/prepara_pd.py {windows,macos,linux} CARTELLA_DI_LAVORO`.
Stampa su stdout solo il percorso della cartella pronta, da mettere in `BARDLOOP_PD_DIR`;
tutto il resto va su stderr.

- **windows**: lo zip ufficiale (`pd.exe`, `pd.com` e le DLL), verificato con SHA-256.
- **macos**: il disco ufficiale; ne copia solo `bin/pd` (universale) e la licenza.
- **linux**: compila Pd dai sorgenti ufficiali, senza JACK, e controlla con `ldd` che dipenda
  solo da librerie di sistema.

La versione è la stessa su tutti i sistemi, quella con cui il motore è provato.
"""

from __future__ import annotations

import argparse
import logging
import os
import shutil
import subprocess
import sys
import tarfile
from dataclasses import dataclass
from pathlib import Path

from scarica import download, extract_zip

logger = logging.getLogger("prepara_pd")

PD_VERSION = "0.56-5"
BASE_URL = "https://msp.ucsd.edu/Software"


@dataclass(frozen=True)
class Artifact:
    url: str
    sha256: str


# impronte calcolate sui file scaricati dal sito ufficiale il 2026-12-03
ARTIFACTS = {
    "windows": Artifact(
        f"{BASE_URL}/pd-{PD_VERSION}.msw.zip",
        "73f031bcc28304323c9a41ac03c874c7a1a5a92b5c665a9b301576e7b8de1b68",
    ),
    "macos": Artifact(
        f"{BASE_URL}/pd-{PD_VERSION}.macos.zip",
        "e524e8d0c714399c699c6c02445215a408b2202c427b66e7866577310d6dab82",
    ),
    "source": Artifact(
        f"{BASE_URL}/pd-{PD_VERSION}.src.tar.gz",
        "18eca74eab449dbd8d0fc918f1fad578c8632ac730609d7f23d44bb261291f41",
    ),
}

# librerie con cui `pd` può essere legato su Linux: solo quelle che ogni distribuzione ha.
# JACK, portaudio e simili sul computer di chi scarica non ci sono: il pacchetto non partirebbe
LINUX_ALLOWED_LIBRARIES = (
    "linux-vdso",
    "ld-linux",
    "libc.so",
    "libm.so",
    "libdl.so",
    "libpthread.so",
    "librt.so",
    "libasound.so",
    "libgcc_s.so",
)
LINUX_FORBIDDEN_LIBRARIES = (
    "libjack",
    "libportaudio",
    "libportmidi",
    "libfftw",
    "libX11",
    "libtcl",
    "libtk",
)


def prepare_windows(work: Path) -> Path:
    artifact = ARTIFACTS["windows"]
    archive = download(artifact.url, work / "scaricati", sha256=artifact.sha256)
    extract_zip(archive, work / "windows")
    root = work / "windows" / f"pd-{PD_VERSION}"
    # pd.com è lo stesso Pd come programma a console: il motore parte con quello
    for name in ("pd.exe", "pd.com"):
        if not (root / "bin" / name).is_file():
            raise FileNotFoundError(f"{name} non trovato in {root / 'bin'}: lo zip è cambiato?")
    return root


def prepare_macos(work: Path) -> Path:
    artifact = ARTIFACTS["macos"]
    archive = download(artifact.url, work / "scaricati", sha256=artifact.sha256)
    extract_zip(archive, work / "macos")
    image = work / "macos" / f"Pd-{PD_VERSION}.dmg"
    mount = work / "disco"
    mount.mkdir(parents=True)
    subprocess.run(
        [
            "hdiutil",
            "attach",
            "-nobrowse",
            "-readonly",
            "-noverify",
            "-mountpoint",
            str(mount),
            str(image),
        ],
        check=True,
        stdout=subprocess.DEVNULL,
    )
    root = work / f"pd-{PD_VERSION}-macos"
    try:
        resources = mount / f"Pd-{PD_VERSION}.app" / "Contents" / "Resources"
        (root / "bin").mkdir(parents=True)
        shutil.copy2(resources / "bin" / "pd", root / "bin" / "pd")
        shutil.copy2(resources / "LICENSE.txt", root / "LICENSE.txt")
    finally:
        subprocess.run(["hdiutil", "detach", str(mount), "-force", "-quiet"], check=False)
    return root


def configure_arguments(prefix: Path) -> list[str]:
    """Pd solo con ALSA: niente JACK (non c'è sul computer di chi scarica), niente traduzioni."""
    return [f"--prefix={prefix}", "--disable-jack", "--disable-locales"]


def check_linux_libraries(ldd_output: str) -> list[str]:
    """I problemi trovati nell'uscita di `ldd pd`: librerie mancanti o che non ci saranno."""
    problems = []
    for line in ldd_output.splitlines():
        line = line.strip()
        if not line:
            continue
        name = line.split()[0].rsplit("/", 1)[-1]
        if "not found" in line:
            problems.append(f"{name}: non trovata")
        elif name.startswith(LINUX_FORBIDDEN_LIBRARIES):
            problems.append(f"{name}: non c'è sul computer di chi scarica")
        elif not name.startswith(LINUX_ALLOWED_LIBRARIES):
            logger.warning("libreria non prevista, da controllare: %s", name)
    return problems


def _run(command: list[str], cwd: Path) -> None:
    logger.info("$ %s", " ".join(command))
    # l'uscita dei comandi va su stderr: su stdout resta solo il percorso finale
    subprocess.run(command, cwd=cwd, check=True, stdout=sys.stderr)


def build_linux(work: Path) -> Path:
    artifact = ARTIFACTS["source"]
    archive = download(artifact.url, work / "scaricati", sha256=artifact.sha256)
    with tarfile.open(archive) as tar:
        tar.extractall(work / "sorgenti", filter="data")
    source = work / "sorgenti" / f"pd-{PD_VERSION}"
    root = work / f"pd-{PD_VERSION}-linux"
    _run(["./autogen.sh"], source)
    _run(["./configure", *configure_arguments(root)], source)
    _run(["make", f"-j{os.cpu_count() or 2}"], source)
    _run(["make", "install"], source)
    pd = root / "bin" / "pd"
    if not pd.is_file():
        raise FileNotFoundError(f"la compilazione non ha prodotto {pd}")
    shutil.copy2(source / "LICENSE.txt", root / "LICENSE.txt")
    ldd = subprocess.run(["ldd", str(pd)], check=True, capture_output=True, text=True).stdout
    logger.info("ldd pd:\n%s", ldd)
    if problems := check_linux_libraries(ldd):
        raise RuntimeError("Pd compilato male: " + "; ".join(problems))
    return root


def prepare(system: str, work: Path) -> Path:
    builders = {"windows": prepare_windows, "macos": prepare_macos, "linux": build_linux}
    return builders[system](work)


def main(argv: list[str] | None = None) -> int:
    logging.basicConfig(level=logging.INFO, format="%(message)s", stream=sys.stderr)
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("sistema", choices=["windows", "macos", "linux"])
    parser.add_argument("cartella", type=Path, help="cartella di lavoro, nuova o vuota")
    args = parser.parse_args(argv)
    root = prepare(args.sistema, args.cartella.resolve())
    sys.stdout.write(f"{root}\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())

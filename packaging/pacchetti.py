"""I nomi dei pacchetti scaricabili: una sola fonte per Makefile, workflow e prove.

I nomi non contengono la versione, così il link `releases/latest/download/<nome>` del README
porta sempre all'ultima release. La versione sta nel titolo della release.
"""

from __future__ import annotations

import argparse
import hashlib
import sys
from pathlib import Path

ASSETS = {
    "mac-arm64": "Bardloop-mac-arm64.dmg",
    "mac-intel": "Bardloop-mac-intel.dmg",
    "windows": "Bardloop-windows-setup.exe",
    "linux": "Bardloop-linux-x86_64.AppImage",
}


# allegati alla release oltre ai pacchetti: lo script d'installazione per Linux e la sua icona
EXTRA_FILES = ["install-linux.sh", "bardloop.png"]


def checksum_name(asset: str) -> str:
    return f"{asset}.sha256"


def all_files() -> list[str]:
    """Ogni pacchetto con la sua impronta SHA-256."""
    return [name for asset in ASSETS.values() for name in (asset, checksum_name(asset))]


def mac_asset_for_machine(machine: str) -> str:
    """Il pacchetto Mac che si costruisce su questo processore (`uname -m`)."""
    if machine == "arm64":
        return ASSETS["mac-arm64"]
    if machine == "x86_64":
        return ASSETS["mac-intel"]
    raise ValueError(f"processore sconosciuto: {machine}")


def release_files() -> list[str]:
    """Tutto ciò che la release deve contenere, con nomi fissi."""
    return [*all_files(), *EXTRA_FILES]


def write_checksum(path: Path) -> Path:
    """Scrive `<nome>.sha256` accanto al file, nel formato di `sha256sum`: «<impronta>  <nome>»."""
    digest = hashlib.sha256()
    with path.open("rb") as file:
        while chunk := file.read(1 << 20):
            digest.update(chunk)
    written = path.with_name(checksum_name(path.name))
    # «\n» anche su Windows: con «\r\n» sha256sum --check non trova il file
    written.write_text(f"{digest.hexdigest()}  {path.name}\n", newline="\n")
    return written


def main(argv: list[str] | None = None) -> int:
    """`pacchetti.py checksum FILE...`: uguale su Mac, Windows e Linux (shasum e sha256sum no)."""
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("comando", choices=["checksum"])
    parser.add_argument("file", nargs="+", type=Path)
    args = parser.parse_args(argv)
    for path in args.file:
        sys.stdout.write(write_checksum(path).read_text())
    return 0


if __name__ == "__main__":
    sys.exit(main())

"""Rigenera `packaging/Bardloop.icns` da `packaging/icona.svg`.

Serve solo quando cambia il disegno; l'icona prodotta sta in git, così `make app` non ha
bisogno di un browser. Uso: `uv run --with playwright python scripts/crea_icona.py`.
"""

from __future__ import annotations

import logging
import subprocess
import sys
import tempfile
from pathlib import Path

from playwright.sync_api import sync_playwright

logger = logging.getLogger("crea_icona")

PACKAGING = Path(__file__).resolve().parents[1] / "packaging"
SORGENTE = PACKAGING / "icona.svg"
ICONA = PACKAGING / "Bardloop.icns"
# le misure che macOS si aspetta in un .iconset: (lato, suffisso)
MISURE = [(16, ""), (32, "@2x"), (32, ""), (64, "@2x"), (128, ""), (256, "@2x"), (256, ""),
          (512, "@2x"), (512, ""), (1024, "@2x")]  # fmt: skip


def disegna(sorgente: Path, png: Path) -> None:
    """Disegna l'SVG a 1024 px con sfondo trasparente."""
    with sync_playwright() as p:
        browser = p.chromium.launch()
        pagina = browser.new_page(viewport={"width": 1024, "height": 1024})
        pagina.goto(sorgente.as_uri())
        pagina.screenshot(path=str(png), omit_background=True)
        browser.close()


def main() -> int:
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    with tempfile.TemporaryDirectory() as cartella:
        grande = Path(cartella) / "icona-1024.png"
        disegna(SORGENTE, grande)
        iconset = Path(cartella) / "Bardloop.iconset"
        iconset.mkdir()
        for lato, suffisso in MISURE:
            base = lato // 2 if suffisso else lato
            nome = iconset / f"icon_{base}x{base}{suffisso}.png"
            subprocess.run(
                ["sips", "-z", str(lato), str(lato), str(grande), "--out", str(nome)],
                check=True,
                capture_output=True,
            )
        subprocess.run(["iconutil", "-c", "icns", str(iconset), "-o", str(ICONA)], check=True)
    logger.info("icona scritta in %s", ICONA)
    return 0


if __name__ == "__main__":
    sys.exit(main())

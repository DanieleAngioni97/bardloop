"""Rigenera `packaging/Bardloop.ico` (Windows) e `packaging/Bardloop.png` (Linux) da `icona.svg`.

Come `crea_icona.py` per il Mac, ma senza `sips`: il browser disegna l'SVG a ogni misura e il
file `.ico` si scrive a mano (un ICO può contenere PNG). Serve solo quando cambia il disegno; i
file prodotti stanno in git. Uso: `uv run --with playwright python scripts/crea_icone_portabili.py`.
"""

from __future__ import annotations

import logging
import struct
import sys
import tempfile
from pathlib import Path

logger = logging.getLogger("crea_icone_portabili")

PACKAGING = Path(__file__).resolve().parents[1] / "packaging"
SORGENTE = PACKAGING / "icona.svg"
ICO = PACKAGING / "Bardloop.ico"
PNG = PACKAGING / "Bardloop.png"
# le misure che Windows sceglie secondo scala dello schermo e contesto (barra, elenco, Start)
MISURE_ICO = (16, 24, 32, 48, 64, 128, 256)
MISURA_PNG = 256  # quella che appimagetool e i menu di Linux si aspettano
PNG_SIGNATURE = b"\x89PNG\r\n\x1a\n"


def build_ico(images: dict[int, bytes]) -> bytes:
    """Un file .ico con un PNG per misura (leggibile da Windows Vista in poi)."""
    for side, data in images.items():
        if side > 256:
            raise ValueError(f"un'icona di Windows arriva a 256 px, non {side}")
        if not data.startswith(PNG_SIGNATURE):
            raise ValueError(f"l'immagine da {side} px non è un PNG")
    sides = sorted(images)
    header = struct.pack("<HHH", 0, 1, len(sides))
    offset = len(header) + 16 * len(sides)
    directory = b""
    body = b""
    for side in sides:
        data = images[side]
        directory += struct.pack(
            "<BBBBHHII", side % 256, side % 256, 0, 0, 1, 32, len(data), offset + len(body)
        )
        body += data
    return header + directory + body


def disegna(sorgente: Path, lato: int, png: Path) -> None:
    """Disegna l'SVG a `lato` px con sfondo trasparente."""
    from playwright.sync_api import sync_playwright

    with tempfile.TemporaryDirectory() as cartella:
        pagina_html = Path(cartella) / "icona.html"
        pagina_html.write_text(
            f'<body style="margin:0;background:transparent">'
            f'<img src="{sorgente.as_uri()}" width="{lato}" height="{lato}" style="display:block">'
        )
        with sync_playwright() as p:
            browser = p.chromium.launch()
            pagina = browser.new_page(viewport={"width": lato, "height": lato})
            pagina.goto(pagina_html.as_uri())
            pagina.screenshot(path=str(png), omit_background=True)
            browser.close()


def main() -> int:
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    with tempfile.TemporaryDirectory() as cartella:
        immagini = {}
        for lato in MISURE_ICO:
            file = Path(cartella) / f"icona-{lato}.png"
            disegna(SORGENTE, lato, file)
            immagini[lato] = file.read_bytes()
    ICO.write_bytes(build_ico(immagini))
    PNG.write_bytes(immagini[MISURA_PNG])
    logger.info("icone scritte in %s e %s", ICO, PNG)
    return 0


if __name__ == "__main__":
    sys.exit(main())

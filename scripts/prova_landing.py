"""Prova la landing page (docs/index.html) in Chromium, senza suono dalle casse.

Serve docs/ su 127.0.0.1, apre la pagina a misura di computer e di telefono e controlla:
nessun errore in console, il salto sulla battuta della demo (BATTAGLIA in attesa, poi
corrente entro una battuta), il suono della demo renderizzato in un OfflineAudioContext
(non muto, senza clipping). Salva gli screenshot in build/landing/.

    uv run --with playwright python scripts/prova_landing.py
"""

from __future__ import annotations

import functools
import http.server
import logging
import sys
import threading
from pathlib import Path

from playwright.sync_api import Page, sync_playwright

ROOT = Path(__file__).resolve().parents[1]
DOCS = ROOT / "docs"
OUT = ROOT / "build" / "landing"

logger = logging.getLogger("prova_landing")

# rende ogni sezione della demo per due giri e misura picco e livello medio
OFFLINE_RENDER = """
async () => {
  const B = window.Bardloop, sr = 44100, out = [];
  for (let sez = 0; sez < B.SEZIONI; sez++) {
    const c = new OfflineAudioContext(1, sr * (B.BATTUTA * 4 + 3), sr);
    for (let b = 0; b < 4; b++) B.suonaBattuta(c, c.destination, sez, b, b * B.BATTUTA);
    const d = (await c.startRendering()).getChannelData(0);
    let picco = 0, somma = 0;
    for (const v of d) { picco = Math.max(picco, Math.abs(v)); somma += v * v; }
    out.push({ sez, picco, rms: Math.sqrt(somma / d.length) });
  }
  return out;
}
"""


class QuietHandler(http.server.SimpleHTTPRequestHandler):
    def log_message(self, format: str, *args: object) -> None:
        pass


def serve(directory: Path) -> http.server.ThreadingHTTPServer:
    handler = functools.partial(QuietHandler, directory=str(directory))
    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return server


def check_jump(page: Page) -> list[str]:
    errors = []
    battle = page.locator(".apertura .sezione").nth(2)
    page.wait_for_timeout(500)
    battle.click()
    classes = battle.get_attribute("class") or ""
    if "attesa" not in classes and "corrente" not in classes:
        errors.append(f"dopo il clic BATTAGLIA non è in attesa: {classes}")
    page.wait_for_function(
        "document.querySelectorAll('.apertura .sezione')[2].classList.contains('corrente')",
        timeout=2600,
    )
    return errors


def main() -> int:
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    OUT.mkdir(parents=True, exist_ok=True)
    server = serve(DOCS)
    url = f"http://127.0.0.1:{server.server_address[1]}/"
    errors: list[str] = []
    try:
        with sync_playwright() as p:
            browser = p.chromium.launch(args=["--mute-audio"])
            for name, size in {"computer": (1440, 900), "telefono": (390, 844)}.items():
                page = browser.new_page(viewport={"width": size[0], "height": size[1]})
                page.on("console", lambda m: m.type == "error" and errors.append(m.text))
                page.on("pageerror", lambda e: errors.append(str(e)))
                page.goto(url)
                page.screenshot(path=OUT / f"{name}-apertura.png")
                errors.extend(check_jump(page))
                page.screenshot(path=OUT / f"{name}-salto.png")
                page.screenshot(path=OUT / f"{name}-intera.png", full_page=True)
                if name == "computer":
                    for row in page.evaluate(OFFLINE_RENDER):
                        logger.info("sezione %(sez)d: picco %(picco).2f, rms %(rms).3f", row)
                        if row["rms"] < 0.01 or row["picco"] >= 1.0:
                            errors.append(f"suono della sezione {row['sez']} fuori misura: {row}")
                page.close()
            browser.close()
    finally:
        server.shutdown()
    for error in errors:
        logger.error("errore: %s", error)
    logger.info("screenshot in %s", OUT)
    return 1 if errors else 0


if __name__ == "__main__":
    sys.exit(main())

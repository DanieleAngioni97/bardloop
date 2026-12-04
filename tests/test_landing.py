"""La landing page pubblica (docs/index.html, su GitHub Pages): file locali e pubblicazione."""

from __future__ import annotations

import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
LANDING = ROOT / "docs" / "index.html"
LOCAL_REF = re.compile(r'(?:src|href|poster)="(?!https?:|mailto:|#|data:)([^"#?]+)')


def _resolves(target: Path) -> bool:
    """Un file, o una cartella servita dal suo index.html come fa GitHub Pages."""
    return target.is_file() or (target / "index.html").is_file()


def test_landing_exists_with_english_title():
    html = LANDING.read_text(encoding="utf-8")
    assert re.search(r'<html lang="en"[ >]', html)
    assert "<title>Bardloop" in html


def test_landing_has_no_italian_text():
    html = LANDING.read_text(encoding="utf-8")
    # Frasi del testo visibile, anche di quello scritto dal JS; identificatori e commenti restano.
    italian = [
        "Vai al contenuto",
        "Scarica per",
        "Manuale",
        "Gratis",
        "BATTAGLIA",
        "ESPLORAZIONE",
        "si ripete",
        "prosegue",
        "alla prossima battuta",
        "Fine del brano",
        "Ferma la demo",
        "Avvia la demo",
        "Riproduci",
    ]
    assert [phrase for phrase in italian if phrase in html] == []


def test_landing_local_files_exist():
    html = LANDING.read_text(encoding="utf-8")
    refs = LOCAL_REF.findall(html)
    assert refs, "la landing dovrebbe mostrare immagini e video del manuale"
    missing = [ref for ref in refs if not _resolves(LANDING.parent / ref)]
    assert not missing


def test_landing_downloads_point_to_latest_release():
    html = LANDING.read_text(encoding="utf-8")
    base = "https://github.com/DanieleAngioni97/bardloop/releases/latest/download/"
    assert base + "Bardloop-mac-arm64.dmg" in html
    assert base + "Bardloop-windows-setup.exe" in html


def test_landing_is_published():
    rules = (ROOT / "packaging" / "pubblico.txt").read_text(encoding="utf-8").splitlines()
    assert "docs/index.html" in rules

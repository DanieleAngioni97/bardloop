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


RELEASES = "https://github.com/DanieleAngioni97/bardloop/releases/"


def test_landing_mac_download_points_to_the_latest_release():
    """Dalla 0.5.0 `make rilascia` pubblica dmg ed exe insieme: `latest` ha sempre il dmg."""
    html = LANDING.read_text(encoding="utf-8")
    assert RELEASES + "latest/download/Bardloop-mac-arm64.dmg" in html
    assert RELEASES + "download/v" not in html


def test_landing_windows_downloads_the_latest_installer():
    html = LANDING.read_text(encoding="utf-8")
    assert "Download for Windows" in html
    assert RELEASES + "latest/download/Bardloop-windows-setup.exe" in html


def test_windows_is_no_longer_called_beta():
    # dal 2026-12-22 Windows funziona: landing, guide, manuale e README non dicono più «beta»
    pages = [
        LANDING,
        ROOT / "docs" / "guida" / "installazione.md",
        ROOT / "docs" / "guida" / "aggiornare.md",
        ROOT / "docs" / "manuale" / "index.html",
        ROOT / "README.md",
    ]
    for page in pages:
        assert not re.search(r"\bbeta\b", page.read_text(encoding="utf-8"), re.I), page.name


def test_landing_has_search_console_verification():
    html = LANDING.read_text(encoding="utf-8")
    assert '<meta name="google-site-verification" content="' in html


def test_landing_is_published():
    rules = (ROOT / "packaging" / "pubblico.txt").read_text(encoding="utf-8").splitlines()
    assert "docs/index.html" in rules


def test_search_engine_files_are_published_and_consistent():
    rules = (ROOT / "packaging" / "pubblico.txt").read_text(encoding="utf-8").splitlines()
    site = "https://danieleangioni97.github.io/bardloop/"
    robots = (LANDING.parent / "robots.txt").read_text(encoding="utf-8")
    sitemap = (LANDING.parent / "sitemap.xml").read_text(encoding="utf-8")
    assert "docs/robots.txt" in rules
    assert "docs/sitemap.xml" in rules
    assert f"Sitemap: {site}sitemap.xml" in robots
    assert f"<loc>{site}</loc>" in sitemap
    assert f'<link rel="canonical" href="{site}">' in LANDING.read_text(encoding="utf-8")

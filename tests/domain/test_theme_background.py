"""Il colore della finestra nativa prima del primo disegno: lo stesso fondo del tema scelto."""

from __future__ import annotations

import re
from pathlib import Path

import pytest

from lettore.domain.defaults import (
    THEME_BACKGROUNDS,
    THEMES,
    CustomColors,
    Defaults,
    window_background,
)

FRONTEND_SRC = Path(__file__).resolve().parents[2] / "frontend" / "src"
NAMED_THEMES = [t for t in THEMES if t != "personale"]


def _night_of_theme_file(theme: str) -> str:
    """`--notte` dichiarato dal file del tema, come fa `anteprimaDaCss` nel frontend."""
    if theme == "base":
        css = (FRONTEND_SRC / "index.css").read_text(encoding="utf-8")
        block = re.search(r":where\(:root\)\s*\{([^}]*)\}", css)
    else:
        css = (FRONTEND_SRC / "temi" / f"{theme}.css").read_text(encoding="utf-8")
        css = re.sub(r"/\*.*?\*/", "", css, flags=re.DOTALL)
        block = re.search(rf"\[data-tema=[\"']{theme}[\"']\]\s*\{{([^}}]*)\}}", css)
    assert block, f"{theme}: blocco dei token non trovato"
    night = re.search(r"--notte\s*:\s*(#[0-9a-fA-F]{6})", block.group(1))
    assert night, f"{theme}: --notte non dichiarato in esadecimale"
    return night.group(1).lower()


def test_every_named_theme_has_a_background_and_personal_has_none() -> None:
    assert set(THEME_BACKGROUNDS) == set(NAMED_THEMES)


@pytest.mark.parametrize("theme", NAMED_THEMES)
def test_theme_background_is_the_night_of_its_css_file(theme: str) -> None:
    assert THEME_BACKGROUNDS[theme] == _night_of_theme_file(theme)


@pytest.mark.parametrize("theme", NAMED_THEMES)
def test_window_background_of_a_named_theme_is_its_background(theme: str) -> None:
    assert window_background(Defaults(tema=theme)) == THEME_BACKGROUNDS[theme]


def test_window_background_with_default_settings_is_the_base_theme() -> None:
    assert window_background(Defaults()) == "#12131f"


def test_window_background_of_a_dark_theme_is_not_white() -> None:
    assert window_background(Defaults(tema="neon")) == "#0a0b1a"


def test_window_background_of_the_personal_theme_is_the_chosen_ground() -> None:
    personal = Defaults(tema="personale", colori_personali=CustomColors(fondo="#f4efe6"))

    assert window_background(personal) == "#f4efe6"

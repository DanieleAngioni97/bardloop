from __future__ import annotations

import json
import re
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from lettore.api.app import create_app
from lettore.api.index_page import render_index
from lettore.config import Paths
from lettore.domain.defaults import THEMES, CustomColors, Defaults

INDEX = (
    '<!doctype html>\n<html lang="it">\n  <head><title>Bardloop</title></head>\n'
    '  <body><div id="root"></div></body>\n</html>\n'
)
HOSTILE = '"><script>alert(1)</script>'


def _html_tag(page: str) -> str:
    match = re.search(r"<html\b[^>]*>", page)
    assert match
    return match.group(0)


def _attributes(page: str) -> dict[str, str]:
    return dict(re.findall(r'([\w-]+)="([^"]*)"', _html_tag(page)))


def test_theme_and_decorations_are_written_on_the_html_element() -> None:
    page = render_index(INDEX, Defaults(tema="neon", decorazioni=False))

    attributes = _attributes(page)
    assert attributes["data-tema"] == "neon"
    assert attributes["data-decorazioni"] == "no"
    assert attributes["lang"] == "it"
    assert "data-tema-in-attesa" not in _html_tag(page)


def test_decorations_on_leave_no_attribute() -> None:
    page = render_index(INDEX, Defaults(tema="lava", decorazioni=True))

    assert "data-decorazioni" not in _html_tag(page)


def test_the_rest_of_the_page_is_untouched() -> None:
    page = render_index(INDEX, Defaults(tema="neon"))

    assert page.replace(_html_tag(page), '<html lang="it">') == INDEX


def test_every_known_theme_is_written_as_it_is() -> None:
    for theme in THEMES:
        assert _attributes(render_index(INDEX, Defaults(tema=theme)))["data-tema"] == theme


def test_personal_theme_carries_its_colours_and_waits_for_them() -> None:
    colours = CustomColors(fondo="#102030", primario="#aabbcc", secondario="#ddeeff")
    page = render_index(INDEX, Defaults(tema="personale", colori_personali=colours))

    attributes = _attributes(page)
    assert attributes["data-tema"] == "personale"
    assert attributes["data-colori-personali"] == "#102030,#aabbcc,#ddeeff"
    assert "data-tema-in-attesa" in _html_tag(page)
    assert attributes["style"] == "--fondo-attesa:#102030"


def test_other_themes_do_not_carry_the_personal_colours() -> None:
    tag = _html_tag(render_index(INDEX, Defaults(tema="neon")))

    assert "data-colori-personali" not in tag
    assert "style=" not in tag


def test_a_theme_that_skipped_validation_is_base_and_escaped() -> None:
    defaults = Defaults.model_construct(tema=HOSTILE, decorazioni=True)

    page = render_index(INDEX, defaults)

    assert "<script>" not in page
    assert _attributes(page)["data-tema"] == "base"


def test_a_colour_that_skipped_validation_is_dropped() -> None:
    defaults = Defaults.model_construct(
        tema="personale",
        decorazioni=True,
        colori_personali=CustomColors.model_construct(
            fondo=HOSTILE, primario="#aabbcc", secondario="#ddeeff"
        ),
    )

    page = render_index(INDEX, defaults)

    assert "<script>" not in page
    tag = _html_tag(page)
    assert "data-colori-personali" not in tag
    assert "data-tema-in-attesa" not in tag
    assert "style=" not in tag


def test_a_page_without_html_tag_is_returned_as_it_is() -> None:
    assert render_index("<p>niente</p>", Defaults(tema="neon")) == "<p>niente</p>"


@pytest.fixture
def frontend(tmp_path: Path) -> Path:
    directory = tmp_path / "dist"
    directory.mkdir()
    (directory / "index.html").write_text(INDEX, encoding="utf-8")
    (directory / "altro.txt").write_text("statico")
    return directory


def _client(frontend: Path, paths: Paths) -> TestClient:
    return TestClient(
        create_app(frontend_dir=frontend, paths=paths, update_check=None, output_probe=None)
    )


def test_root_serves_the_saved_theme(frontend: Path, paths: Paths) -> None:
    paths.defaults.write_text(json.dumps({"tema": "bosco", "decorazioni": False}))

    with _client(frontend, paths) as client:
        response = client.get("/")

    assert response.status_code == 200
    assert response.headers["content-type"].startswith("text/html")
    attributes = _attributes(response.text)
    assert attributes["data-tema"] == "bosco"
    assert attributes["data-decorazioni"] == "no"
    assert response.headers["cache-control"] == "no-store"


def test_index_html_path_serves_the_same_page(frontend: Path, paths: Paths) -> None:
    paths.defaults.write_text(json.dumps({"tema": "bosco"}))

    with _client(frontend, paths) as client:
        assert _attributes(client.get("/index.html").text)["data-tema"] == "bosco"


def test_an_invalid_saved_theme_is_base(frontend: Path, paths: Paths) -> None:
    paths.defaults.write_text(json.dumps({"tema": HOSTILE}))

    with _client(frontend, paths) as client:
        page = client.get("/").text

    assert "<script>" not in page
    assert _attributes(page)["data-tema"] == "base"


def test_a_theme_saved_through_the_api_shows_on_the_next_load(frontend: Path, paths: Paths) -> None:
    with _client(frontend, paths) as client:
        assert _attributes(client.get("/").text)["data-tema"] == "base"
        body = {**Defaults().model_dump(), "tema": "roccia"}
        assert client.put("/api/predefiniti", json=body).status_code == 200

        assert _attributes(client.get("/").text)["data-tema"] == "roccia"


def test_other_static_files_are_still_served(frontend: Path, paths: Paths) -> None:
    with _client(frontend, paths) as client:
        assert client.get("/altro.txt").text == "statico"

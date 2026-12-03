from __future__ import annotations

import json
import sys
from pathlib import Path

import platformdirs
import pytest

from lettore.config import APP_NAME, DATA_NAME, PROJECT_DIR, Paths, resources_dir

USER_DATA = Path(platformdirs.user_data_dir("Lettore Adattivo", appauthor=False))
USER_CACHE = Path(platformdirs.user_cache_dir("Lettore Adattivo", appauthor=False))


def test_app_name_is_bardloop_but_user_folders_keep_the_old_name() -> None:
    # schede, preferiti e impostazioni già salvati restano dove sono
    assert APP_NAME == "Bardloop"
    assert DATA_NAME == "Lettore Adattivo"


def test_paths_from_source_default_to_project_folders(tmp_path: Path) -> None:
    paths = Paths.from_env({}, settings_file=tmp_path / "manca.json", bundled=False)

    assert paths.library == PROJECT_DIR / "audio"
    assert paths.sheets == PROJECT_DIR / "schede"
    assert paths.change_log == PROJECT_DIR / "registro" / "registro.jsonl"
    assert paths.cache == USER_CACHE


def test_paths_in_the_installed_app_default_to_user_folders(tmp_path: Path) -> None:
    paths = Paths.from_env({}, settings_file=tmp_path / "manca.json", bundled=True)

    assert paths.library == Path(platformdirs.user_music_dir())
    assert paths.sheets == USER_DATA / "schede"
    assert paths.cache == USER_CACHE


def test_paths_settings_file_chooses_data_and_library(tmp_path: Path) -> None:
    settings = tmp_path / "impostazioni.json"
    settings.write_text(json.dumps({"cartella_dati": "/repo", "libreria": "/musica"}))

    paths = Paths.from_env({}, settings_file=settings, bundled=True)

    assert paths.sheets == Path("/repo/schede")
    assert paths.library == Path("/musica")


def test_paths_environment_wins_over_settings_file(tmp_path: Path) -> None:
    settings = tmp_path / "impostazioni.json"
    settings.write_text(json.dumps({"cartella_dati": "/repo", "libreria": "/musica"}))
    environ = {"LETTORE_DATI": str(tmp_path), "LETTORE_LIBRERIA": "/altra"}

    paths = Paths.from_env(environ, settings_file=settings, bundled=True)

    assert paths.library == Path("/altra")
    assert paths.sheets == tmp_path / "schede"
    assert paths.playlists == tmp_path / "playlist"
    assert paths.change_log == tmp_path / "registro" / "registro.jsonl"


def test_paths_broken_settings_file_falls_back_to_defaults(
    tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    settings = tmp_path / "impostazioni.json"
    settings.write_text("{non json")

    paths = Paths.from_env({}, settings_file=settings, bundled=True)

    assert paths.sheets == USER_DATA / "schede"
    assert "impostazioni" in caplog.text


def test_resources_come_from_the_bundle_when_installed(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    assert resources_dir() == PROJECT_DIR

    monkeypatch.setattr(sys, "frozen", True, raising=False)
    monkeypatch.setattr(sys, "_MEIPASS", str(tmp_path), raising=False)

    assert resources_dir() == tmp_path

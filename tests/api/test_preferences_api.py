from __future__ import annotations

from collections.abc import Iterator
from pathlib import Path

import pytest

from lettore.config import Paths
from tests.api.conftest import Harness, make_harness


@pytest.fixture
def prefs_file(tmp_path: Path) -> Path:
    return tmp_path / "config" / "interfaccia.json"


@pytest.fixture
def api(paths: Paths, tmp_path: Path, prefs_file: Path) -> Iterator[Harness]:
    yield from make_harness(paths, tmp_path, preferences=prefs_file)


def test_preferences_start_empty(api: Harness) -> None:
    assert api.client.get("/api/preferenze").json() == {}


def test_preference_is_saved_and_survives_a_restart(
    api: Harness, paths: Paths, tmp_path: Path, prefs_file: Path
) -> None:
    put = api.client.put("/api/preferenze/lettore.altezzaOnda", json={"valore": "80"})
    assert put.status_code == 200, put.text
    assert api.client.get("/api/preferenze").json() == {"lettore.altezzaOnda": "80"}

    again = make_harness(paths, tmp_path, preferences=prefs_file)
    restarted = next(again)
    assert restarted.client.get("/api/preferenze").json() == {"lettore.altezzaOnda": "80"}
    again.close()


@pytest.mark.parametrize("key", ["../fuori", "a b", "x" * 65])
def test_preference_with_a_strange_key_is_refused(api: Harness, key: str) -> None:
    assert api.client.put(f"/api/preferenze/{key}", json={"valore": "1"}).status_code in (404, 422)


def test_preference_too_long_is_refused(api: Harness) -> None:
    response = api.client.put("/api/preferenze/lettore.x", json={"valore": "x" * 2001})
    assert response.status_code == 422

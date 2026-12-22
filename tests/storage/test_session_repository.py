"""L'ultima sessione (brano, coda, posizione, modo, volume): un file a parte, mai un errore."""

from __future__ import annotations

import json
import logging
from pathlib import Path

import pytest

from lettore.storage.json_repositories import JsonSessionRepository
from lettore.storage.repositories import Session

SESSION = Session(
    queue=("a", "b", "c"), index=1, position_s=195.2500123, mode="adaptive", volume=0.4
)


@pytest.fixture
def path(tmp_path: Path) -> Path:
    return tmp_path / "sessione.json"


def test_session_without_a_file_is_none(path: Path) -> None:
    assert JsonSessionRepository(path).get() is None


def test_session_is_saved_and_read_back_exactly(path: Path) -> None:
    JsonSessionRepository(path).save(SESSION)

    assert JsonSessionRepository(path).get() == SESSION
    assert json.loads(path.read_text()) == {
        "versione": 1,
        "coda": ["a", "b", "c"],
        "indice": 1,
        "posizione_s": 195.2500123,
        "modalita": "adaptive",
        "volume": 0.4,
    }


def test_session_in_a_new_folder_creates_it(tmp_path: Path) -> None:
    repo = JsonSessionRepository(tmp_path / "nuova" / "sessione.json")
    repo.save(SESSION)
    assert repo.get() == SESSION


@pytest.mark.parametrize(
    "content",
    [
        "{non è json",
        "[]",
        '"stringa"',
        "",
        '{"versione": 1, "coda": "abc"}',
        '{"versione": 1, "coda": [1, 2]}',
        '{"versione": 1, "indice": "uno"}',
        '{"versione": 1, "posizione_s": -3}',
        '{"versione": 1, "posizione_s": "NaN"}',
        '{"versione": 1, "modalita": "boh"}',
        '{"versione": 1, "volume": 1.5}',
        '{"versione": 1, "volume": -0.1}',
    ],
)
def test_broken_session_is_ignored_with_a_warning(
    path: Path, content: str, caplog: pytest.LogCaptureFixture
) -> None:
    path.write_text(content)

    with caplog.at_level(logging.WARNING):
        assert JsonSessionRepository(path).get() is None

    assert any("sessione" in r.message and r.levelno == logging.WARNING for r in caplog.records)


@pytest.mark.parametrize("version", ['"0"', "0", "2", "null"])
def test_session_of_another_version_is_ignored_with_a_warning(
    path: Path, version: str, caplog: pytest.LogCaptureFixture
) -> None:
    path.write_text(f'{{"versione": {version}, "coda": ["a"], "indice": 0}}')

    with caplog.at_level(logging.WARNING):
        assert JsonSessionRepository(path).get() is None

    assert any("versione" in r.message for r in caplog.records)


def test_session_without_a_version_is_ignored(path: Path) -> None:
    path.write_text('{"coda": ["a"], "indice": 0}')
    assert JsonSessionRepository(path).get() is None


def test_session_with_extra_keys_keeps_the_known_ones(path: Path) -> None:
    path.write_text('{"versione": 1, "coda": ["a"], "indice": 0, "altro": true}')

    session = JsonSessionRepository(path).get()

    assert session is not None and session.queue == ("a",) and session.index == 0

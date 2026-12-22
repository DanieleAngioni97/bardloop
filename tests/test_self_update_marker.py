"""Aggiornamento non riuscito: il marcatore scritto prima del Setup si legge al riavvio.

Se la versione in uso è ancora quella di partenza, l'installazione è fallita (Inno rimette la
vecchia) e l'app lo dice invece di riproporre lo stesso aggiornamento automatico.
"""

from __future__ import annotations

import json
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest

from lettore import self_update
from lettore.self_update import FailedUpdate, Updater, take_failed_update
from tests.test_self_update import WINDOWS

NOW = datetime(2026, 12, 7, 12, 0, tzinfo=UTC)
PAGE = "https://example.test/releases/v0.5.0"


def write_marker(
    file: Path, *, expected: str = "0.5.0", created: datetime = NOW - timedelta(minutes=5)
) -> None:
    file.parent.mkdir(parents=True, exist_ok=True)
    file.write_text(
        json.dumps(
            {
                "from_version": "0.4.0",
                "expected_version": expected,
                "log_file": "C:/log/aggiornamento.log",
                "page_url": PAGE,
                "created": created.isoformat(),
            }
        ),
        encoding="utf-8",
    )


@pytest.fixture
def marker(tmp_path: Path) -> Path:
    return tmp_path / "log" / "aggiornamento-in-corso.json"


def test_no_marker_means_no_failed_update(marker: Path) -> None:
    assert take_failed_update(marker, "0.4.0", NOW) is None


def test_marker_with_the_old_version_is_a_failed_update_and_is_removed(marker: Path) -> None:
    write_marker(marker)

    failed = take_failed_update(marker, "0.4.0", NOW)

    assert failed == FailedUpdate("0.5.0", PAGE, "C:/log/aggiornamento.log")
    assert failed is not None
    assert failed.message == (
        "L'aggiornamento a 0.5.0 non è riuscito: chiudi Bardloop e installa a mano "
        "dalla pagina della release."
    )
    assert not marker.exists()


@pytest.mark.parametrize("current", ["0.5.0", "0.5.1", "1.0.0"])
def test_marker_with_the_expected_or_newer_version_says_nothing_and_is_removed(
    marker: Path, current: str
) -> None:
    write_marker(marker)

    assert take_failed_update(marker, current, NOW) is None
    assert not marker.exists()


def test_marker_older_than_a_day_is_ignored_and_removed(marker: Path) -> None:
    write_marker(marker, created=NOW - timedelta(days=1, minutes=1))

    assert take_failed_update(marker, "0.4.0", NOW) is None
    assert not marker.exists()


def test_marker_just_under_a_day_still_counts(marker: Path) -> None:
    write_marker(marker, created=NOW - timedelta(hours=23, minutes=59))

    assert take_failed_update(marker, "0.4.0", NOW) is not None


@pytest.mark.parametrize(
    "content",
    [
        "",
        "non è json",
        "[]",
        '{"expected_version": "0.5.0"}',
        '{"expected_version": "boh", "created": "2026-12-07T11:00:00+00:00"}',
    ],
)
def test_unreadable_marker_is_ignored_and_removed(marker: Path, content: str) -> None:
    marker.parent.mkdir(parents=True)
    marker.write_text(content, encoding="utf-8")

    assert take_failed_update(marker, "0.4.0", NOW) is None
    assert not marker.exists()


def test_marker_is_taken_only_once(marker: Path) -> None:
    write_marker(marker)

    assert take_failed_update(marker, "0.4.0", NOW) is not None
    assert take_failed_update(marker, "0.4.0", NOW) is None


def test_updater_reads_the_marker_with_the_running_version(
    marker: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    write_marker(marker, expected="99.0.0", created=datetime.now(UTC))
    monkeypatch.setattr(self_update, "VERSION", "0.4.0")
    updater = Updater(WINDOWS, marker_file=marker)

    failed = updater.take_failed_update()

    assert failed is not None
    assert failed.version == "99.0.0"
    assert not marker.exists()

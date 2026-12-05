"""La frequenza con cui Pd suona davvero: esposta in `motore`, segnalata se non è la chiesta."""

from __future__ import annotations

import logging

import pytest

from lettore.engine import protocol as p
from tests.api.conftest import Harness


def test_actual_rate_equal_to_requested_is_exposed_without_warning(
    api: Harness, caplog: pytest.LogCaptureFixture
) -> None:
    caplog.set_level(logging.INFO, logger="lettore.api.service")

    api.emit(p.ActualRate(48000))

    motore = api.wait(lambda s: s["motore"]["frequenza_vera"] is not None)["motore"]
    assert (motore["frequenza_chiesta"], motore["frequenza_vera"]) == (48000, 48000)
    assert [r for r in caplog.records if r.levelno >= logging.WARNING] == []


def test_actual_rate_different_from_requested_is_exposed_and_warned(
    api: Harness, caplog: pytest.LogCaptureFixture
) -> None:
    caplog.set_level(logging.INFO, logger="lettore.api.service")

    api.emit(p.ActualRate(44100))

    motore = api.wait(lambda s: s["motore"]["frequenza_vera"] is not None)["motore"]
    assert (motore["frequenza_chiesta"], motore["frequenza_vera"]) == (48000, 44100)
    [warning] = [r for r in caplog.records if r.levelno == logging.WARNING]
    assert "48000" in warning.getMessage() and "44100" in warning.getMessage()


def test_actual_rate_is_unknown_until_the_engine_reports_it(api: Harness) -> None:
    motore = api.state()["motore"]

    assert (motore["frequenza_chiesta"], motore["frequenza_vera"]) == (48000, None)


def test_actual_rate_is_forgotten_when_the_engine_restarts(api: Harness) -> None:
    api.emit(p.ActualRate(44100))
    api.wait(lambda s: s["motore"]["frequenza_vera"] == 44100)

    assert api.client.post("/api/motore/riavvia").status_code == 200

    assert api.state()["motore"]["frequenza_vera"] is None

"""I marcatori di piattaforma sono registrati: con --strict-markers, un marcatore sconosciuto
(o scritto male) fa fallire la raccolta dei test invece di essere ignorato."""

from __future__ import annotations

import pytest


@pytest.mark.parametrize("name", ["mac", "windows", "linux"])
def test_platform_markers_are_registered(pytestconfig: pytest.Config, name: str) -> None:
    registered = {
        line.split(":")[0].split("(")[0].strip() for line in pytestconfig.getini("markers")
    }
    assert name in registered


def test_strict_markers_is_on(pytestconfig: pytest.Config) -> None:
    assert "--strict-markers" in pytestconfig.getini("addopts")

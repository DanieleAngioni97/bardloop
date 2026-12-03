from __future__ import annotations

import re
import tomllib

from lettore.config import PROJECT_DIR
from lettore.version import VERSION


def test_version_comes_from_pyproject() -> None:
    pyproject = tomllib.loads((PROJECT_DIR / "pyproject.toml").read_text())

    assert pyproject["project"]["version"] == VERSION


def test_spec_writes_no_version_of_its_own() -> None:
    spec = (PROJECT_DIR / "packaging" / "lettore.spec").read_text()

    assert not re.search(r"version\s*=\s*[\"']\d", spec)

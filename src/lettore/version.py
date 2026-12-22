"""La versione dell'app: una sola fonte, `pyproject.toml`, letta dai metadati del pacchetto.

L'app impacchettata li porta con sé (`copy_metadata` in `packaging/lettore.spec`).
"""

from __future__ import annotations

from importlib.metadata import version

VERSION = version("lettore")

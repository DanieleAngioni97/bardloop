"""I moduli di `packaging/` hanno nomi piatti (`spec_support`, `prepara_pd`…) e non formano un
pacchetto: `packaging` sarebbe anche il nome della libreria di PyPA, già installata. Li importa
per nome, con `packaging/` in testa a `sys.path`, come fanno spec e script."""

from __future__ import annotations

import sys

from lettore.config import PROJECT_DIR

PACKAGING_DIR = PROJECT_DIR / "packaging"
if str(PACKAGING_DIR) not in sys.path:
    sys.path.insert(0, str(PACKAGING_DIR))

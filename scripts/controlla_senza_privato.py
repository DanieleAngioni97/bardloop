"""`make release`: il pacchetto per gli amici non deve portare gli strumenti privati di sviluppo
(src/lettore/privato, frontend/src/privato). Cerca le loro tracce nel JavaScript dell'app e
nell'elenco dei moduli di PyInstaller; se ne trova, esce con errore e il dmg non si fa.

Uso: python -m scripts.controlla_senza_privato dist/Bardloop.app build/lettore/PYZ-00.toc
"""

from __future__ import annotations

import argparse
import logging
import sys
from pathlib import Path

logger = logging.getLogger(__name__)

ROUTE_MARK = "api/privato"
MODULE_MARK = "lettore.privato"


def private_traces(app: Path, toc: Path) -> list[str]:
    """I file dell'interfaccia che chiamano le route private e i moduli privati nel pacchetto."""
    traces = [
        str(js.relative_to(app))
        for js in sorted(app.rglob("*.js"))
        if ROUTE_MARK in js.read_text(encoding="utf-8", errors="ignore")
    ]
    if not toc.is_file():
        # senza elenco non si può dire che i moduli manchino: un nome cambiato non deve passare
        return [*traces, f"elenco dei moduli mancante: {toc}"]
    modules = toc.read_text(encoding="utf-8", errors="ignore")
    traces += sorted({word.strip("'\"(),") for word in modules.split() if MODULE_MARK in word})
    return traces


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("app", type=Path)
    parser.add_argument("toc", type=Path)
    args = parser.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    traces = private_traces(args.app, args.toc)
    if traces:
        logger.error("strumenti privati nel pacchetto di rilascio:\n  %s", "\n  ".join(traces))
        return 1
    logger.info("pacchetto senza strumenti privati")
    return 0


if __name__ == "__main__":
    sys.exit(main())

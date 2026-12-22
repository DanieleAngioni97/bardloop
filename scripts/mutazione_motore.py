"""Prova di mutazione del motore Pd: i test devono fallire su una copia guastata apposta.

Copia `engine/` in una cartella temporanea, sostituisce un testo in una patch, esegue pytest
con `LETTORE_ENGINE_DIR` puntato alla copia e stampa i test falliti. Esce con 1 se la
mutazione sopravvive (tutti i test verdi).

    uv run python scripts/mutazione_motore.py sb-voce~.pd "#X connect 4 0 5 0;" "" \
        tests/engine/test_soundboard.py
"""

from __future__ import annotations

import argparse
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

PROJECT_DIR = Path(__file__).resolve().parents[1]


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("patch", help="file in engine/, per esempio sb-voce~.pd")
    parser.add_argument("vecchio", help="testo da sostituire (deve comparire nella patch)")
    parser.add_argument("nuovo", help="testo che lo sostituisce")
    parser.add_argument("test", nargs="+", help="file o test di pytest")
    args = parser.parse_args()

    with tempfile.TemporaryDirectory(prefix="motore-mutato-") as tmp:
        engine = Path(tmp) / "engine"
        shutil.copytree(PROJECT_DIR / "engine", engine)
        patch = engine / args.patch
        text = patch.read_text()
        if args.vecchio not in text:
            print(f"testo non trovato in {args.patch}: {args.vecchio!r}", file=sys.stderr)
            return 2
        patch.write_text(text.replace(args.vecchio, args.nuovo, 1))
        result = subprocess.run(
            [sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider", *args.test],
            cwd=PROJECT_DIR,
            env={**os.environ, "LETTORE_ENGINE_DIR": str(engine)},
            capture_output=True,
            text=True,
            check=False,
        )
    failed = [line.split(" - ")[0] for line in result.stdout.splitlines() if "FAILED" in line]
    print("\n".join(failed) or "mutazione sopravvissuta: nessun test fallito")
    return 0 if failed else 1


if __name__ == "__main__":
    sys.exit(main())

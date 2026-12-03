"""I test girano anche sulla CI Windows: qui si fermano sul Mac gli errori di portabilità già
pagati con un giro di CI (m12, 2026-12-04), prima del push."""

from __future__ import annotations

import ast
from pathlib import Path

TESTS = Path(__file__).resolve().parent


def _test_functions() -> list[tuple[Path, str, str]]:
    """(file, nome, sorgente con i decoratori) di ogni funzione di test."""
    found = []
    for path in sorted(TESTS.rglob("test_*.py")):
        text = path.read_text(encoding="utf-8")
        for node in ast.walk(ast.parse(text)):
            if isinstance(node, ast.FunctionDef) and node.name.startswith("test_"):
                start = min([d.lineno for d in node.decorator_list] + [node.lineno])
                source = "\n".join(text.splitlines()[start - 1 : node.end_lineno])
                found.append((path, node.name, source))
    return found


def test_permission_checks_say_what_happens_on_windows() -> None:
    # Windows non ha i permessi POSIX: st_mode & 0o100 è falso anche su un file appena reso
    # eseguibile. Ogni test che li legge li salta su Windows (skipif o if su sys.platform).
    offenders = [
        f"{path.relative_to(TESTS)}::{name}"
        for path, name, source in _test_functions()
        if "st_mode" in source and "win32" not in source
    ]

    assert offenders == []

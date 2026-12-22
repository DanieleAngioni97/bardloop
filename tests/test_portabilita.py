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


# Cose che esistono solo su macOS e Linux. Un file di test che le usa deve dire, con
# `sys.platform` (skipif o if), cosa succede su Windows: un Pd finto da `#!/bin/sh` non parte lì.
POSIX_ONLY = ("#!/bin/sh", '"/bin/sh"', "os.fork(", "os.getuid(", "os.setsid(", "signal.SIGKILL")


def test_posix_only_tools_in_tests_say_what_happens_on_windows() -> None:
    offenders = []
    for path in sorted(TESTS.rglob("test_*.py")):
        text = path.read_text(encoding="utf-8")
        used = [tool for tool in POSIX_ONLY if tool in text]
        if used and "platform" not in text:
            offenders.append(f"{path.relative_to(TESTS)}: {', '.join(used)}")

    assert offenders == []


POSIX_ONLY_MODULES = {"fcntl", "termios", "pwd", "grp", "resource", "tty", "pty"}


def test_no_module_imports_posix_only_modules_at_top_level() -> None:
    # Su Windows `import fcntl` in cima a un modulo rompe la raccolta di ogni test che lo importa
    # (CI della 0.3.0, 2026-12-05): questi moduli si importano dentro la funzione che li usa.
    offenders = []
    for root in (TESTS, TESTS.parent / "src", TESTS.parent / "scripts"):
        for path in sorted(root.rglob("*.py")):
            for node in ast.parse(path.read_text(encoding="utf-8")).body:
                if isinstance(node, ast.Import):
                    names = {alias.name.split(".")[0] for alias in node.names}
                elif isinstance(node, ast.ImportFrom) and node.module:
                    names = {node.module.split(".")[0]}
                else:
                    continue
                if names & POSIX_ONLY_MODULES:
                    offenders.append(f"{path.relative_to(TESTS.parent)}:{node.lineno}")
    assert offenders == []

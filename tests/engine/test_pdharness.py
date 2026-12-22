"""La patch di prova non deve mai portare a Pd un `\\`: in una patch è un escape e i percorsi
Windows arriverebbero senza barre («C:UsersrunneradminAppData…»)."""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import PurePosixPath, PureWindowsPath

import pytest

from tests.engine import pdharness


def test_harness_writes_windows_paths_with_forward_slashes(monkeypatch: pytest.MonkeyPatch) -> None:
    engine = PureWindowsPath("C:\\repo\\engine")
    out_wav = PureWindowsPath("C:\\Temp\\pytest-0\\out.wav")
    wav = PureWindowsPath("C:\\Temp\\pytest-0\\wav0\\corto.wav")
    monkeypatch.setattr(pdharness, "ENGINE_DIR", engine)

    patch = pdharness.harness(
        [(0, f"carica 0 {wav}")],
        100,
        out_wav,  # type: ignore[arg-type]
        48000,
    )

    assert "declare -path C:/repo/engine;" in patch
    assert "motore-comando carica 0 C:/Temp/pytest-0/wav0/corto.wav;" in patch
    assert "-rate 48000 C:/Temp/pytest-0/out.wav rec-L rec-R" in patch
    # gli unici backslash sono gli escape dei punti e virgola dei messaggi
    assert patch.replace("\\;", "").count("\\") == 0


def test_harness_leaves_posix_paths_alone() -> None:
    # percorsi POSIX scritti a mano: tmp_path su Windows avrebbe i backslash
    folder = PurePosixPath("/tmp/pytest-0")
    patch = pdharness.harness(
        [(0, f"carica 0 {folder}/a.wav")],
        100,
        folder / "out.wav",  # type: ignore[arg-type]
        48000,
    )

    assert "carica 0 /tmp/pytest-0/a.wav;" in patch


def test_process_is_gone_tells_a_running_process_from_an_exited_one() -> None:
    assert not pdharness.process_is_gone(os.getpid())

    child = subprocess.Popen([sys.executable, "-c", "pass"])
    child.wait()

    assert pdharness.process_is_gone(child.pid)

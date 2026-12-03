from __future__ import annotations

import subprocess
from pathlib import Path

import pytest

from tests.brani_locali import require_local_track
from tests.engine.pdharness import write_position_wav

RATE = 48000
SHORT_FRAMES = 20 * RATE
LONG_FRAMES = 5 * 60 * RATE


@pytest.fixture(scope="session")
def short_wav(tmp_path_factory: pytest.TempPathFactory) -> Path:
    """20 s a 48 kHz che codificano la posizione."""
    path = tmp_path_factory.mktemp("wav") / "corto-48000.wav"
    write_position_wav(path, SHORT_FRAMES, RATE)
    return path


@pytest.fixture(scope="session")
def short_wav_44100(tmp_path_factory: pytest.TempPathFactory) -> Path:
    path = tmp_path_factory.mktemp("wav") / "corto-44100.wav"
    write_position_wav(path, 20 * 44100, 44100)
    return path


@pytest.fixture(scope="session")
def long_wav(tmp_path_factory: pytest.TempPathFactory) -> Path:
    """5 minuti: 14,4 milioni di campioni, vicino al limite dei numeri a 32 bit di Pd."""
    path = tmp_path_factory.mktemp("wav") / "lungo-48000.wav"
    write_position_wav(path, LONG_FRAMES, RATE)
    return path


@pytest.fixture(scope="session")
def track_a_wav(tmp_path_factory: pytest.TempPathFactory) -> Path:
    """Il brano A della libreria locale (tests/brani-locali.toml) a 48 kHz."""
    source = require_local_track("a").path
    path = tmp_path_factory.mktemp("wav") / "brano-a-48000.wav"
    subprocess.run(
        ["afconvert", "-f", "WAVE", "-d", f"LEI16@{RATE}", "-c", "2", str(source), str(path)],
        check=True,
    )
    return path

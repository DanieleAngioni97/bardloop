"""Il registratore di BlackHole, provato senza audio (`-noaudio`: l'ingresso è silenzio)."""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

import pytest
import soundfile

from tests.engine.blackhole import RECORDER_PATCH, record_message
from tests.engine.pdharness import require_pd

RATE = 48000

# lo strumento BlackHole è solo macOS; su Windows il percorso passato con `-send` da riga di
# comando non arriva intatto a Pd (CI della 0.3.0). L'app passa i percorsi sul socket, non qui.
pytestmark = pytest.mark.skipif(sys.platform == "win32", reason="strumento BlackHole: solo macOS")


def test_recorder_writes_a_stereo_float_wav_of_the_requested_length(tmp_path: Path) -> None:
    out = tmp_path / "con spazio" / "rec.wav"  # un percorso con uno spazio passa intatto
    out.parent.mkdir()
    frames = RATE // 2

    result = subprocess.run(
        [
            require_pd(),
            "-nogui",
            "-noaudio",
            "-stderr",
            "-r",
            str(RATE),
            "-send",
            record_message(frames, 700, out),
            str(RECORDER_PATCH),
        ],
        capture_output=True,
        text=True,
        timeout=30,
        check=False,
    )

    assert "registrazione: avviata" in result.stderr, result.stderr
    assert "registrazione: finita" in result.stderr, result.stderr
    info = soundfile.info(out)
    assert (info.frames, info.channels, info.samplerate, info.subtype) == (frames, 2, RATE, "FLOAT")

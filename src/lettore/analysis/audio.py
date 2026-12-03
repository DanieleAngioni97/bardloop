"""Audio per l'analisi: mono, a una frequenza scelta."""

from __future__ import annotations

import tempfile
import wave
from pathlib import Path

import numpy as np

from lettore.library.decode import Decoder, default_decoder


def load_mono(path: Path, rate: int, decoder: Decoder | None = None) -> np.ndarray:
    """Il brano come float32 in [-1, 1), un canale, alla frequenza `rate`."""
    with tempfile.TemporaryDirectory() as tmp:
        out = Path(tmp) / "mono.wav"
        (decoder or default_decoder()).to_wav(path, out, rate, 1)
        with wave.open(str(out)) as w:
            data = np.frombuffer(w.readframes(w.getnframes()), dtype="<i2")
    return data.astype(np.float32) / 32768

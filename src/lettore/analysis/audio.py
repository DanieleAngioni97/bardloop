"""Audio per l'analisi: mono, a una frequenza scelta."""

from __future__ import annotations

import tempfile
import wave
from collections.abc import Sequence
from pathlib import Path

import numpy as np

from lettore.config import CACHE_DIR
from lettore.library.decode import (
    BLOCK_FRAMES,
    ConversionError,
    Decoder,
    block_decoder,
    default_decoder,
    to_pcm16,
)

PCM16_SCALE = 32768


def load_mono(path: Path, rate: int, decoder: Decoder | None = None) -> np.ndarray:
    """Il brano come float32 in [-1, 1), un canale, alla frequenza `rate`.

    I valori sono quelli di un WAV a 16 bit riletto (stessa quantizzazione di sempre), ma senza
    il WAV: se il decodificatore dà l'audio a blocchi si ricampiona in memoria, altrimenti il WAV
    d'appoggio sta nella cache dell'app, mai in `/tmp` (su Linux è RAM).
    """
    decoder = decoder or default_decoder()
    reader = block_decoder(decoder, path)
    if reader is None:
        return _load_through_wav(path, rate, decoder)
    pieces = [to_pcm16(block).ravel() for block in reader.blocks(path, rate, 1) if len(block)]
    return _join(pieces, path)


def load_mono_at(
    path: Path, rates: Sequence[int], decoder: Decoder | None = None
) -> list[np.ndarray]:
    """Come `load_mono` per ogni frequenza di `rates`, ma il file si decodifica una volta sola:
    i blocchi decodificati alimentano un ricampionatore per frequenza, e ogni risultato è
    identico a quello di `load_mono` da sola. Il decodificatore che passa dal WAV (PyAV,
    afconvert) ricampiona a modo suo e non dà gli stessi valori da un WAV a frequenza d'origine:
    resta una conversione per frequenza."""
    decoder = decoder or default_decoder()
    reader = block_decoder(decoder, path)
    multi_blocks = getattr(reader, "multi_blocks", None)
    if multi_blocks is None:
        return [load_mono(path, rate, decoder) for rate in rates]
    pieces: list[list[np.ndarray]] = [[] for _ in rates]
    for outs in multi_blocks(path, rates, 1):
        for kept, block in zip(pieces, outs, strict=True):
            if len(block):
                kept.append(to_pcm16(block).ravel())
    return [_join(kept, path) for kept in pieces]


def _join(pieces: list[np.ndarray], path: Path) -> np.ndarray:
    if not pieces:
        raise ConversionError(f"{path.name}: file vuoto")
    out = np.empty(sum(len(piece) for piece in pieces), dtype=np.float32)
    position = 0
    while pieces:  # si libera ogni pezzo appena copiato: il picco resta int16 + float32
        piece = pieces.pop(0)
        out[position : position + len(piece)] = piece
        position += len(piece)
    out /= PCM16_SCALE
    return out


def _load_through_wav(path: Path, rate: int, decoder: Decoder) -> np.ndarray:
    CACHE_DIR.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=CACHE_DIR) as tmp:
        wav = Path(tmp) / "mono.wav"
        decoder.to_wav(path, wav, rate, 1)
        with wave.open(str(wav)) as w:
            out = np.empty(w.getnframes(), dtype=np.float32)
            position = 0
            while position < len(out):
                raw = np.frombuffer(w.readframes(BLOCK_FRAMES), dtype="<i2")
                if not len(raw):
                    break
                out[position : position + len(raw)] = raw
                position += len(raw)
    out = out[:position]
    out /= PCM16_SCALE
    return out

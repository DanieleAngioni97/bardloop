"""Decodifica dei file audio in WAV a 16 bit, alla frequenza e con i canali richiesti.

Un decodificatore per sistema: oggi `afconvert` di macOS; per Windows se ne aggiunge un altro
qui, e `default_decoder` lo sceglie. Il resto dell'app vede solo `Decoder`.
"""

from __future__ import annotations

import shutil
import subprocess
from pathlib import Path
from typing import Protocol


class ConversionError(RuntimeError):
    """Il file non si converte in WAV."""


class Decoder(Protocol):
    def to_wav(self, source: Path, target: Path, rate: int, channels: int) -> None:
        """Scrive `target`; solleva ConversionError se il file non si decodifica."""


class AfconvertDecoder:
    """`afconvert` di macOS: legge MP3, M4A/AAC, FLAC, WAV e AIFF senza dipendenze."""

    def __init__(self, executable: str = "afconvert") -> None:
        self.executable = executable

    def to_wav(self, source: Path, target: Path, rate: int, channels: int) -> None:
        line = [self.executable, "-f", "WAVE", "-d", f"LEI16@{rate}", "-c", str(channels)]
        result = subprocess.run(
            [*line, str(source), str(target)], capture_output=True, text=True, check=False
        )
        if result.returncode != 0:
            raise ConversionError(
                f"{source.name}: {result.stderr.strip() or 'conversione fallita'}"
            )


def default_decoder() -> Decoder:
    afconvert = shutil.which("afconvert")
    if afconvert is not None:
        return AfconvertDecoder(afconvert)
    raise ConversionError("nessun decodificatore audio disponibile su questo sistema")

"""Cache dei brani convertiti in WAV alla frequenza del motore, e delle forme d'onda.

`tabplay~` non ricampiona: il motore legge solo WAV a 16 bit, stereo, alla sua frequenza.
"""

from __future__ import annotations

import hashlib
import json
import logging
import os
import tempfile
import wave
from collections.abc import Callable
from pathlib import Path
from typing import Any

import numpy as np

from lettore.domain.track import Track
from lettore.library.decode import ConversionError, Decoder, default_decoder

logger = logging.getLogger(__name__)

FULL_SCALE = 32768


def _fresh(target: Path, source: Path) -> bool:
    return target.exists() and target.stat().st_mtime_ns >= source.stat().st_mtime_ns


class WavCache:
    def __init__(self, root: Path, rate: int, decoder: Decoder | None = None) -> None:
        self.root = root
        self.rate = rate
        self._decoder = decoder

    @property
    def directory(self) -> Path:
        return self.root / str(self.rate)

    def wav_path(self, track: Track) -> Path:
        return self.directory / f"{track.id}.wav"

    def wav_for(self, track: Track, library_root: Path) -> Path:
        """Il WAV del brano, convertito se manca o è più vecchio dell'originale."""
        source, target = library_root / track.path, self.wav_path(track)
        if _fresh(target, source):
            return target
        self._convert(source, target, track.path)
        return target

    def sound_wav_path(self, source: Path) -> Path:
        """La copia per il motore di un suono della soundboard. Il nome viene da nome,
        dimensione e data del file: senza spazi (protocollo del motore) e nuovo se il file
        cambia."""
        info = source.stat()
        key = f"{source.name}|{info.st_size}|{info.st_mtime_ns}".encode()
        return self.directory / "soundboard" / f"{hashlib.sha1(key).hexdigest()[:16]}.wav"

    def sound_wav_for(self, source: Path) -> Path:
        """La copia del suono alla frequenza del motore, convertita se manca."""
        try:
            target = self.sound_wav_path(source)
        except OSError as exc:
            raise ConversionError(f"{source.name}: file non leggibile ({exc})") from exc
        if not target.exists():
            self._convert(source, target, source.name)
        return target

    def sound_duration_s(self, source: Path) -> float:
        with wave.open(str(self.sound_wav_for(source))) as w:
            return w.getnframes() / w.getframerate()

    def _convert(self, source: Path, target: Path, label: str) -> None:
        decoder = self._decoder or default_decoder()
        target.parent.mkdir(parents=True, exist_ok=True)
        handle, name = tempfile.mkstemp(
            prefix=f"{target.stem}.", suffix=".parziale.wav", dir=target.parent
        )
        os.close(handle)
        partial = Path(name)
        try:
            decoder.to_wav(source, partial, self.rate, 2)
            if partial.stat().st_size == 0:
                raise ConversionError(f"{label}: conversione vuota")
        except BaseException:
            partial.unlink(missing_ok=True)
            raise
        partial.replace(target)
        logger.info("convertito %s → %s", label, target.name)

    def waveform_for(
        self, track: Track, library_root: Path, points_per_second: int = 100
    ) -> list[float]:
        """Picco (0..1) di ogni intervallo di 1/points_per_second secondi, salvato in JSON."""
        wav = self.wav_for(track, library_root)
        stored = self.directory / f"{track.id}.peaks.json"
        if _fresh(stored, wav):
            data = json.loads(stored.read_text())
            if data.get("punti_al_secondo") == points_per_second:
                return data["picchi"]
        with wave.open(str(wav)) as w:
            frames = np.frombuffer(w.readframes(w.getnframes()), dtype="<i2").reshape(-1, 2)
            rate = w.getframerate()
        level = np.abs(frames.astype(np.int32)).max(axis=1)
        bucket = max(1, rate // points_per_second)
        padded = np.pad(level, (0, (-len(level)) % bucket))
        peaks = np.round(padded.reshape(-1, bucket).max(axis=1) / FULL_SCALE, 4).tolist()
        stored.write_text(json.dumps({"punti_al_secondo": points_per_second, "picchi": peaks}))
        return peaks

    def analysis_for(
        self,
        track: Track,
        library_root: Path,
        version: int,
        compute: Callable[[], dict[str, Any]],
    ) -> dict[str, Any]:
        """La bozza dell'analisi, ricalcolata solo se cambia il file o la versione dell'analisi."""
        stored = self.root / "analisi" / f"{track.id}.json"
        if _fresh(stored, library_root / track.path):
            data = json.loads(stored.read_text())
            if data.get("versione") == version:
                return data["bozza"]
        draft = compute()
        stored.parent.mkdir(parents=True, exist_ok=True)
        stored.write_text(json.dumps({"versione": version, "bozza": draft}, ensure_ascii=False))
        return draft

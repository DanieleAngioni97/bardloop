"""Cache dei brani convertiti in WAV alla frequenza del motore, e delle forme d'onda.

`tabplay~` non ricampiona: il motore legge solo WAV a 16 bit, stereo, alla sua frequenza.
"""

from __future__ import annotations

import hashlib
import json
import logging
import os
import tempfile
import threading
import time
import wave
from collections import Counter
from collections.abc import Callable, Iterable, Iterator
from contextlib import contextmanager
from pathlib import Path
from typing import Any

import numpy as np

from lettore.domain.track import Track
from lettore.library.decode import ConversionError, Decoder, RoutingDecoder, default_decoder

logger = logging.getLogger(__name__)

FULL_SCALE = 32768
# tetto dei WAV in cache: oltre, si tolgono i meno usati di recente
DEFAULT_CACHE_LIMIT_BYTES = 4 * 1024**3
PARTIAL_SUFFIX = ".parziale.wav"  # conversione in corso: non è ancora un WAV della cache
WAVEFORM_BLOCK_FRAMES = 65536  # frame letti per volta dalla forma d'onda


def _fresh(target: Path, source: Path) -> bool:
    return target.exists() and target.stat().st_mtime_ns >= source.stat().st_mtime_ns


def _decoder_name(decoder: Decoder, source: Path) -> str:
    """Il decodificatore che converte `source`: dietro un RoutingDecoder, quello che ha scelto."""
    if isinstance(decoder, RoutingDecoder):
        decoder = decoder.pick(source) or decoder
    return type(decoder).__name__


def peaks_of_wav(wav: Path, points_per_second: int) -> list[float]:
    """Picco (0..1) di ogni intervallo di 1/points_per_second secondi di un WAV a 16 bit.

    Legge a blocchi di un numero intero di intervalli: gli intervalli non si spezzano tra due
    blocchi, il risultato è quello di una lettura intera e la memoria resta limitata."""
    peaks: list[np.ndarray] = []
    with wave.open(str(wav)) as w:
        channels = w.getnchannels()
        bucket = max(1, w.getframerate() // points_per_second)
        block = bucket * max(1, WAVEFORM_BLOCK_FRAMES // bucket)
        while data := w.readframes(block):
            frames = np.frombuffer(data, dtype="<i2").reshape(-1, channels)
            level = np.abs(frames.astype(np.int32)).max(axis=1)
            padded = np.pad(level, (0, (-len(level)) % bucket))
            peaks.append(padded.reshape(-1, bucket).max(axis=1))
    if not peaks:
        return []
    return np.round(np.concatenate(peaks) / FULL_SCALE, 4).tolist()


class WavCache:
    def __init__(
        self,
        root: Path,
        rate: int,
        decoder: Decoder | None = None,
        clock: Callable[[], float] = time.monotonic,
        limit_bytes: int = DEFAULT_CACHE_LIMIT_BYTES,
        in_use: Callable[[], Iterable[Path]] = tuple,
    ) -> None:
        self.root = root
        self.rate = rate
        self._decoder = decoder
        self._clock = clock
        self.limit_bytes = limit_bytes
        self._in_use = in_use
        # conversioni in corso (anche da thread diversi) → il massimo numero visto insieme
        self._running: dict[object, int] = {}
        self._running_lock = threading.Lock()
        self._busy: Counter[Path] = Counter()  # WAV in conversione o appena convertiti

    @property
    def directory(self) -> Path:
        return self.root / str(self.rate)

    def wav_path(self, track: Track) -> Path:
        return self.directory / f"{track.id}.wav"

    def wav_for(self, track: Track, library_root: Path) -> Path:
        """Il WAV del brano, convertito se manca o è più vecchio dell'originale."""
        source, target = library_root / track.path, self.wav_path(track)
        if _fresh(target, source):
            self._mark_used(target)
            return target
        with self._protected(target):
            self._convert(source, target, track.path)
            self._mark_used(target)
            try:
                self._evict()
            except Exception:  # il brano è convertito: un errore di pulizia non lo toglie
                logger.exception("pulizia della cache WAV non riuscita")
        return target

    def _mark_used(self, wav: Path) -> None:
        """L'ultimo uso del WAV è adesso. Si scrive l'atime e non l'mtime: la forma d'onda
        salvata vale finché il WAV non è più recente di lei. Un atime esplicito vale anche dove
        il sistema non lo aggiorna da solo (Windows, `noatime`)."""
        try:
            os.utime(wav, ns=(time.time_ns(), wav.stat().st_mtime_ns))
        except OSError as exc:
            logger.warning("ultimo uso di %s non registrato: %s", wav.name, exc)

    @contextmanager
    def _protected(self, wav: Path) -> Iterator[None]:
        """Finché dura, `wav` (in conversione o appena convertito) non si elimina."""
        with self._running_lock:
            self._busy[wav] += 1
        try:
            yield
        finally:
            with self._running_lock:
                self._busy[wav] -= 1
                if not self._busy[wav]:
                    del self._busy[wav]

    def _evict(self) -> None:
        """Sotto il tetto: toglie i WAV usati meno di recente (atime), mai quelli in uso dal
        motore (`in_use`), in conversione o appena convertiti. Contano tutte le frequenze;
        restano fuori le conversioni parziali e le copie della soundboard."""
        files: list[tuple[int, Path, int]] = []
        for rate_dir in self.root.iterdir() if self.root.is_dir() else ():
            if not rate_dir.name.isdigit():
                continue
            for wav in rate_dir.glob("*.wav"):
                if wav.name.endswith(PARTIAL_SUFFIX):
                    continue
                try:
                    info = wav.stat()
                except OSError:
                    continue
                files.append((info.st_atime_ns, wav, info.st_size))
        total = sum(size for _, _, size in files)
        if total <= self.limit_bytes:
            return
        with self._running_lock:
            protected = set(self._busy)
        protected.update(self._in_use())
        for _, wav, size in sorted(files):
            if total <= self.limit_bytes:
                return
            if wav in protected:
                continue
            try:
                wav.unlink()
            except OSError as exc:
                logger.warning("cache WAV: %s non eliminato: %s", wav.name, exc)
                continue
            total -= size
            logger.info(
                "cache WAV: eliminato %s (%.1f MB, usato meno di recente) per stare sotto %.1f GB",
                wav.name,
                size / 1e6,
                self.limit_bytes / 1e9,
            )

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
            prefix=f"{target.stem}.", suffix=PARTIAL_SUFFIX, dir=target.parent
        )
        os.close(handle)
        partial = Path(name)
        started = self._clock()
        token = self._begin_conversion()
        try:
            decoder.to_wav(source, partial, self.rate, 2)
            if partial.stat().st_size == 0:
                raise ConversionError(f"{label}: conversione vuota")
        except BaseException:
            partial.unlink(missing_ok=True)
            raise
        finally:
            together = self._end_conversion(token)
        partial.replace(target)
        logger.info(
            "convertito %s → %s in %.2f s con %s (%d conversioni in corso insieme)",
            label,
            target.name,
            self._clock() - started,
            _decoder_name(decoder, source),
            together,
        )

    def _begin_conversion(self) -> object:
        """Registra una conversione in corso; ognuna ricorda il massimo visto mentre girava."""
        token = object()
        with self._running_lock:
            self._running[token] = 0
            running = len(self._running)
            for other in self._running:
                self._running[other] = max(self._running[other], running)
        return token

    def _end_conversion(self, token: object) -> int:
        with self._running_lock:
            return self._running.pop(token)

    def waveform_for(
        self, track: Track, library_root: Path, points_per_second: int = 100
    ) -> list[float]:
        """Picco (0..1) di ogni intervallo di 1/points_per_second secondi, salvato in JSON."""
        wav = self.wav_for(track, library_root)
        # una risoluzione per file: la fine (zoom alto) non cancella la grossolana
        suffix = "" if points_per_second == 100 else str(points_per_second)
        stored = self.directory / f"{track.id}.peaks{suffix}.json"
        if _fresh(stored, wav):
            data = json.loads(stored.read_text())
            if data.get("punti_al_secondo") == points_per_second:
                return data["picchi"]
        peaks = peaks_of_wav(wav, points_per_second)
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

"""Cache dei brani convertiti in WAV alla frequenza del motore, e delle forme d'onda.

`tabplay~` non ricampiona: il motore legge solo WAV a 16 bit, stereo, alla sua frequenza.
"""

from __future__ import annotations

import errno
import functools
import hashlib
import json
import logging
import math
import os
import shutil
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
# spazio che la cache lascia sempre libero sul disco: il tetto effettivo è il minore tra il tetto
# sopra e (spazio libero + WAV già in cache - questa riserva). Una quota del disco (10%) non va
# bene: sul PC di prova (477 GB, 29 GB liberi) darebbe 48 GB di riserva, più dello spazio libero,
# e nessun brano si convertirebbe. 1 GiB basta a Windows (file di paging, aggiornamenti) per non
# restare senza spazio, e con 1-2 GB liberi lascia ancora posto a qualche brano da 12 minuti.
CACHE_MIN_FREE_BYTES = 1024**3
WAV_HEADER_BYTES = 44
WAV_SAMPLE_BYTES = 2  # 16 bit
WAV_CHANNELS = 2
DISK_FULL_MESSAGE = "spazio su disco insufficiente per convertire il brano: libera spazio e riprova"
PARTIAL_SUFFIX = ".parziale.wav"  # conversione in corso: non è ancora un WAV della cache
STALE_PARTIAL_S = 3600  # nessuna conversione dura un'ora: un parziale più vecchio è di un crash
WAVEFORM_BLOCK_FRAMES = 65536  # frame letti per volta dalla forma d'onda
PEAK_SCALE = 10_000  # i picchi si salvano come interi 0..10000: i 4 decimali della risposta
WAVEFORM_JSON_CHUNK = 8192  # picchi per pezzo di risposta JSON


def _disk_full_error(label: str) -> ConversionError:
    return ConversionError(f"{label}: {DISK_FULL_MESSAGE}")


def _is_disk_full(exc: BaseException | None) -> bool:
    """Un `OSError` ENOSPC (su Windows Python mappa ERROR_DISK_FULL su ENOSPC) nella catena
    delle cause: i decoder lo avvolgono in un `ConversionError`."""
    seen: set[int] = set()
    while exc is not None and id(exc) not in seen:
        if isinstance(exc, OSError) and exc.errno == errno.ENOSPC:
            return True
        seen.add(id(exc))
        exc = exc.__cause__ or exc.__context__
    return False


def estimated_wav_bytes(duration_s: float, rate: int) -> int:
    """La dimensione del WAV a 16 bit stereo di un brano di `duration_s` secondi."""
    frames = int(max(0.0, duration_s) * rate)
    return WAV_HEADER_BYTES + frames * WAV_CHANNELS * WAV_SAMPLE_BYTES


def _fresh(target: Path, source: Path) -> bool:
    return target.exists() and target.stat().st_mtime_ns >= source.stat().st_mtime_ns


def _decoder_name(decoder: Decoder, source: Path) -> str:
    """Il decodificatore che converte `source`: dietro un RoutingDecoder, quello che ha scelto."""
    if isinstance(decoder, RoutingDecoder):
        decoder = decoder.pick(source) or decoder
    return type(decoder).__name__


def quantized_peaks_of_wav(wav: Path, points_per_second: int) -> np.ndarray:
    """Picco di ogni intervallo di 1/points_per_second secondi di un WAV a 16 bit, come intero
    0..PEAK_SCALE (uint16): la risposta arrotonda già a 4 decimali, qui si tiene solo quello.

    L'intervallo k comincia al campione ⌊k·rate/points_per_second⌋: a 22050 Hz e 1000 punti al
    secondo gli intervalli sono di 22 o 23 campioni, e il punto k resta a k/1000 s (con 22 fissi
    l'onda si allungava dello 0,23 %, 218 ms a 96 s). Legge a blocchi di un periodo intero dello
    schema (441 campioni per 20 punti, nell'esempio): gli intervalli non si spezzano tra due
    blocchi, il risultato è quello di una lettura intera e la memoria resta limitata."""
    peaks: list[np.ndarray] = []
    with wave.open(str(wav)) as w:
        channels = w.getnchannels()
        rate = w.getframerate()
        common = math.gcd(rate, points_per_second)
        period, period_points = rate // common, points_per_second // common
        repeats = max(1, WAVEFORM_BLOCK_FRAMES // period)
        block = period * repeats
        starts = np.arange(period_points * repeats) * rate // points_per_second
        while data := w.readframes(block):
            frames = np.frombuffer(data, dtype="<i2").reshape(-1, channels)
            level = np.abs(frames.astype(np.int32)).max(axis=1)
            top = np.maximum.reduceat(level, starts[starts < len(level)])
            peaks.append(np.rint(top / FULL_SCALE * PEAK_SCALE).astype(np.uint16))
    if not peaks:
        return np.zeros(0, dtype=np.uint16)
    return np.concatenate(peaks)


def peaks_of_wav(wav: Path, points_per_second: int) -> list[float]:
    """Come `quantized_peaks_of_wav`, ma come lista di float 0..1 (4 decimali)."""
    return (quantized_peaks_of_wav(wav, points_per_second) / PEAK_SCALE).tolist()


@functools.cache
def _peak_texts() -> list[str]:
    """Il testo JSON di ogni picco possibile (0..PEAK_SCALE): quello che `json.dumps` darebbe
    al float k/PEAK_SCALE. Una tabella di 10001 stringhe al posto di 720k float."""
    return [repr(k / PEAK_SCALE) for k in range(PEAK_SCALE + 1)]


def waveform_json_pieces(peaks: np.ndarray, points_per_second: int) -> Iterator[str]:
    """Il JSON della risposta `{"punti_al_secondo": …, "picchi": […]}` (compatto) a pezzi: la
    memoria resta quella di un pezzo, non quella dei 720k valori di 12 minuti a 1000 al secondo."""
    texts = _peak_texts()
    yield f'{{"punti_al_secondo":{points_per_second},"picchi":['
    for start in range(0, len(peaks), WAVEFORM_JSON_CHUNK):
        chunk = peaks[start : start + WAVEFORM_JSON_CHUNK].tolist()
        joined = ",".join(map(texts.__getitem__, chunk))
        yield joined if start == 0 else "," + joined
    yield "]}"


class WavCache:
    def __init__(
        self,
        root: Path,
        rate: int,
        decoder: Decoder | None = None,
        clock: Callable[[], float] = time.monotonic,
        limit_bytes: int = DEFAULT_CACHE_LIMIT_BYTES,
        in_use: Callable[[], Iterable[Path]] = tuple,
        disk_usage: Callable[[Path], Any] = shutil.disk_usage,
        min_free_bytes: int = CACHE_MIN_FREE_BYTES,
    ) -> None:
        self.root = root
        self.rate = rate
        self._decoder = decoder
        self._clock = clock
        self.limit_bytes = limit_bytes
        self._in_use = in_use
        self._disk_usage = disk_usage  # iniettabile: i test non riempiono dischi veri
        self.min_free_bytes = min_free_bytes
        # conversioni in corso (anche da thread diversi) → il massimo numero visto insieme
        self._running: dict[object, int] = {}
        self._running_lock = threading.Lock()
        self._busy: Counter[Path] = Counter()  # WAV in conversione o appena convertiti
        self._remove_stale_partials()

    def _remove_stale_partials(self) -> None:
        """Toglie i `.parziale.wav` lasciati da un crash: il tetto non li conta, quindi su un disco
        quasi pieno occuperebbero spazio per sempre. Uno più recente di `STALE_PARTIAL_S` può
        essere una conversione in corso di un'altra istanza e resta."""
        if not self.root.is_dir():
            return
        cutoff = time.time() - STALE_PARTIAL_S
        for partial in self.root.glob(f"*/*{PARTIAL_SUFFIX}"):
            try:
                if partial.stat().st_mtime < cutoff:
                    partial.unlink()
                    logger.info("tolta una conversione parziale rimasta: %s", partial.name)
            except OSError:
                logger.warning("conversione parziale non rimossa: %s", partial, exc_info=True)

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
            self._make_room(estimated_wav_bytes(track.duration_s, self.rate), track.path)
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

    def _free_bytes(self) -> int | None:
        """Lo spazio libero del disco della cache; None se non si riesce a leggerlo."""
        path = self.root
        while not path.exists() and path != path.parent:
            path = path.parent
        try:
            return int(self._disk_usage(path).free)
        except (OSError, ValueError) as exc:
            logger.warning("spazio libero del disco non leggibile: %s", exc)
            return None

    def effective_limit_bytes(self, cached_bytes: int | None = None) -> int:
        """Il tetto della cache adesso: il minore tra quello configurato e lo spazio che la cache
        può occupare lasciando libero `min_free_bytes` (libero + già in cache - riserva).
        `cached_bytes`: i WAV già in cache, se chi chiama li ha già contati."""
        free = self._free_bytes()
        if free is None:
            return self.limit_bytes
        if cached_bytes is None:
            cached_bytes = sum(size for _, _, size in self._cached_wavs())
        return max(0, min(self.limit_bytes, cached_bytes + free - self.min_free_bytes))

    def _cached_wavs(self) -> list[tuple[int, Path, int]]:
        """(ultimo uso, percorso, byte) dei WAV in cache, di tutte le frequenze; restano fuori le
        conversioni parziali e le copie della soundboard."""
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
        return files

    def _make_room(self, needed_bytes: int, label: str) -> None:
        """Prima di una conversione: toglie i WAV meno usati finché `needed_bytes` entrano nel
        tetto effettivo; se il disco resta sotto la riserva, ConversionError senza convertire."""
        self._evict(extra=needed_bytes)
        free = self._free_bytes()
        if free is not None and free - needed_bytes < self.min_free_bytes:
            logger.error(
                "cache WAV: %s non si converte, servono %.0f MB e sul disco ne restano %.0f MB "
                "(riserva %.0f MB)",
                label,
                needed_bytes / 1e6,
                free / 1e6,
                self.min_free_bytes / 1e6,
            )
            raise _disk_full_error(label)

    def _evict(self, extra: int = 0) -> None:
        """Sotto il tetto effettivo (lasciando posto a `extra` byte in arrivo): toglie i WAV usati
        meno di recente (atime), mai quelli in uso dal motore (`in_use`), in conversione o appena
        convertiti. Contano tutte le frequenze."""
        files = self._cached_wavs()
        total = sum(size for _, _, size in files)
        with self._running_lock:
            protected = set(self._busy)
        protected.update(self._in_use())
        for _, wav, size in sorted(files):
            if total + extra <= self.effective_limit_bytes(total):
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
                self.effective_limit_bytes(total) / 1e9,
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
        except (OSError, ConversionError) as exc:
            partial.unlink(missing_ok=True)
            if _is_disk_full(exc) or self._disk_below_reserve():
                logger.error("cache WAV: disco pieno convertendo %s: %s", label, exc)
                raise _disk_full_error(label) from exc
            raise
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

    def _disk_below_reserve(self) -> bool:
        """Errore di scrittura senza codice (libsndfile dice solo «System error») con il disco
        sotto la riserva: prima della conversione c'era posto, quindi la causa è il disco."""
        free = self._free_bytes()
        return free is not None and free < self.min_free_bytes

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

    def waveform_peaks(
        self, track: Track, library_root: Path, points_per_second: int = 100
    ) -> np.ndarray:
        """Picco di ogni intervallo di 1/points_per_second secondi (interi 0..PEAK_SCALE), salvato
        in `.npy`: 2 byte a picco, senza liste di float né JSON in memoria."""
        wav = self.wav_for(track, library_root)
        # una risoluzione per file: la fine (zoom alto) non cancella la grossolana
        suffix = "" if points_per_second == 100 else str(points_per_second)
        # «v2»: intervalli esatti; i `.peaks*.npy` di prima, a 22050 e 44100 Hz, si allungavano
        stored = self.directory / f"{track.id}.peaks{suffix}.v2.npy"
        if _fresh(stored, wav):
            try:
                return np.load(stored)
            except (OSError, ValueError):
                logger.warning("forma d'onda salvata illeggibile, la ricalcolo: %s", stored.name)
        peaks = quantized_peaks_of_wav(wav, points_per_second)
        handle, name = tempfile.mkstemp(prefix=f"{stored.stem}.", suffix=".tmp", dir=stored.parent)
        try:
            with os.fdopen(handle, "wb") as out:
                np.save(out, peaks)
            Path(name).replace(stored)
        except BaseException:
            Path(name).unlink(missing_ok=True)
            raise
        return peaks

    def waveform_for(
        self, track: Track, library_root: Path, points_per_second: int = 100
    ) -> list[float]:
        """Picco (0..1) di ogni intervallo di 1/points_per_second secondi."""
        peaks = self.waveform_peaks(track, library_root, points_per_second)
        return (peaks / PEAK_SCALE).tolist()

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

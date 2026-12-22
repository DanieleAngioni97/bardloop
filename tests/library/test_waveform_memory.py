"""La forma d'onda ad alta risoluzione (1000 punti al secondo, 720k valori per 12 minuti) non
costruisce liste di float né un JSON intero in memoria: la risposta si genera a pezzi da una
cache compatta, e il corpo è lo stesso JSON di prima."""

from __future__ import annotations

import json
import tracemalloc
import wave
from collections.abc import Iterator
from pathlib import Path

import numpy as np

from lettore.domain.track import Track
from lettore.library.cache import FULL_SCALE, WavCache, waveform_json_pieces

RATE = 8000  # il numero di punti non dipende dalla frequenza: 12 min a 1000/s sono 720k valori
MINUTES = 12
PEAK_LIMIT_BYTES = 5 * 1024**2  # prima: decine di MB (liste di 720k float, stringa JSON)
TRACK = Track("a", "a.wav", "a", "", "", 1.0)


def write_noise_wav(path: Path, seconds: int) -> None:
    rng = np.random.default_rng(3)
    path.parent.mkdir(parents=True, exist_ok=True)
    with wave.open(str(path), "wb") as w:
        w.setnchannels(2)
        w.setsampwidth(2)
        w.setframerate(RATE)
        for _ in range(seconds):
            second = rng.integers(-32768, 32768, RATE * 2, dtype=np.int16)
            w.writeframes(second.tobytes())


def cached_cache(tmp_path: Path, seconds: int) -> tuple[WavCache, Path]:
    """Una cache con il WAV già convertito (fresco): nessun decoder in gioco."""
    root = tmp_path / "lib"
    root.mkdir()
    (root / "a.wav").write_bytes(b"")
    cache = WavCache(tmp_path / "cache", RATE)
    write_noise_wav(cache.wav_path(TRACK), seconds)
    return cache, root


def legacy_body(wav: Path, points_per_second: int) -> bytes:
    """La risposta di prima: picchi arrotondati a 4 decimali, JSON compatto di FastAPI."""
    with wave.open(str(wav)) as w:
        frames = np.frombuffer(w.readframes(w.getnframes()), dtype="<i2").reshape(-1, 2)
    level = np.abs(frames.astype(np.int32)).max(axis=1)
    bucket = RATE // points_per_second
    padded = np.pad(level, (0, (-len(level)) % bucket))
    peaks = np.round(padded.reshape(-1, bucket).max(axis=1) / FULL_SCALE, 4).tolist()
    return json.dumps(
        {"punti_al_secondo": points_per_second, "picchi": peaks}, separators=(",", ":")
    ).encode()


def response_pieces(cache: WavCache, root: Path, points_per_second: int) -> Iterator[str]:
    """Il percorso dell'endpoint: picchi dalla cache, poi la risposta a pezzi."""
    peaks = cache.waveform_peaks(TRACK, root, points_per_second)
    return waveform_json_pieces(peaks, points_per_second)


def stream_body(cache: WavCache, root: Path, points_per_second: int) -> bytes:
    return b"".join(piece.encode() for piece in response_pieces(cache, root, points_per_second))


def test_waveform_response_is_the_same_json_as_before(tmp_path: Path) -> None:
    cache, root = cached_cache(tmp_path, seconds=7)

    for points in (100, 1000):
        first = stream_body(cache, root, points)  # calcola e salva
        again = stream_body(cache, root, points)  # legge dalla cache su disco
        assert first == again == legacy_body(cache.wav_path(TRACK), points)


def test_waveform_response_of_a_silent_wav_is_an_empty_list(tmp_path: Path) -> None:
    cache, root = cached_cache(tmp_path, seconds=0)

    assert stream_body(cache, root, 1000) == b'{"punti_al_secondo":1000,"picchi":[]}'


def test_waveform_cache_to_response_stays_under_the_memory_limit(tmp_path: Path) -> None:
    cache, root = cached_cache(tmp_path, seconds=MINUTES * 60)
    stream_body(cache, root, 1000)  # prima richiesta: salva la cache su disco

    tracemalloc.start()
    try:
        size = sum(len(piece) for piece in response_pieces(cache, root, 1000))
        _, peak = tracemalloc.get_traced_memory()
    finally:
        tracemalloc.stop()

    assert size > 3_000_000  # i 720k valori ci sono tutti
    assert peak < PEAK_LIMIT_BYTES


def test_waveform_computation_on_a_cache_miss_stays_under_the_memory_limit(
    tmp_path: Path,
) -> None:
    cache, root = cached_cache(tmp_path, seconds=MINUTES * 60)

    tracemalloc.start()
    try:
        size = sum(len(piece) for piece in response_pieces(cache, root, 1000))
        _, peak = tracemalloc.get_traced_memory()
    finally:
        tracemalloc.stop()

    assert size > 3_000_000
    assert peak < PEAK_LIMIT_BYTES

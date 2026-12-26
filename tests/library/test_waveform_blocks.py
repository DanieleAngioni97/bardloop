"""La forma d'onda si legge a blocchi: stesso risultato di una lettura intera, memoria limitata
(un WAV di 3 minuti a 48 kHz occupava 208 MB di picco)."""

from __future__ import annotations

import wave
from pathlib import Path

import numpy as np
import pytest

from lettore.domain.track import Track
from lettore.library import cache as cache_module
from lettore.library.cache import FULL_SCALE, WavCache, peaks_of_wav
from tests.library.test_decode import FakeDecoder
from tests.library.test_library import write_wav


def whole_file_peaks(wav: Path, points_per_second: int) -> list[float]:
    """L'implementazione di prima: l'intero file in memoria, tutti i canali."""
    with wave.open(str(wav)) as w:
        channels = w.getnchannels()
        frames = np.frombuffer(w.readframes(w.getnframes()), dtype="<i2").reshape(-1, channels)
        rate = w.getframerate()
    level = np.abs(frames.astype(np.int32)).max(axis=1)
    bucket = max(1, rate // points_per_second)
    padded = np.pad(level, (0, (-len(level)) % bucket))
    return np.round(padded.reshape(-1, bucket).max(axis=1) / FULL_SCALE, 4).tolist()


def noise(frames: int, channels: int, seed: int = 7) -> list[int]:
    rng = np.random.default_rng(seed)
    return rng.integers(-32768, 32768, frames * channels).tolist()


@pytest.mark.parametrize("channels", [1, 2])
@pytest.mark.parametrize("frames", [1, 479, 480, 48000, 65536, 65537, 200_001])
@pytest.mark.parametrize("points_per_second", [100, 1000, 3])
def test_peaks_of_wav_match_the_whole_file_reading(
    tmp_path: Path, channels: int, frames: int, points_per_second: int
) -> None:
    wav = tmp_path / "a.wav"
    write_wav(wav, noise(frames, channels), rate=48000, channels=channels)

    assert peaks_of_wav(wav, points_per_second) == whole_file_peaks(wav, points_per_second)


@pytest.mark.parametrize("rate", [22050, 44100])
@pytest.mark.parametrize("points_per_second", [100, 1000])
def test_peaks_of_wav_stay_on_time_when_the_rate_is_not_a_multiple_of_the_points(
    tmp_path: Path, rate: int, points_per_second: int
) -> None:
    # 22050 // 1000 = 22 campioni a punto davano 1002,27 punti al secondo: a 96 s l'onda
    # arrivava 218 ms dopo l'audio. Il punto k deve coprire k/points_per_second secondi.
    seconds = 120
    samples = [0] * (seconds * rate)
    click_s = 96.0
    samples[int(click_s * rate)] = 30000
    wav = tmp_path / "a.wav"
    write_wav(wav, samples, rate=rate, channels=1)

    peaks = peaks_of_wav(wav, points_per_second)

    assert len(peaks) == seconds * points_per_second
    assert int(np.argmax(peaks)) == round(click_s * points_per_second)


def test_peaks_of_wav_never_read_more_than_a_block_at_a_time(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    wav = tmp_path / "a.wav"
    write_wav(wav, noise(300_000, 2), rate=48000, channels=2)
    asked: list[int] = []
    real = wave.Wave_read.readframes

    def spy(self: wave.Wave_read, n: int) -> bytes:
        asked.append(n)
        return real(self, n)

    monkeypatch.setattr(wave.Wave_read, "readframes", spy)

    peaks_of_wav(wav, 100)

    assert len(asked) > 1
    assert max(asked) <= cache_module.WAVEFORM_BLOCK_FRAMES


def test_waveform_peaks_ignore_the_files_saved_with_the_old_stretched_intervals(
    tmp_path: Path,
) -> None:
    root = tmp_path / "lib"
    write_wav(root / "a.wav", [0] * 10)
    cache = WavCache(tmp_path / "cache", 48000, decoder=FakeDecoder(frames=4800))
    track = Track("a", "a.wav", "a", "", "", 1.0)
    cache.wav_for(track, root)
    old = np.full(7, 123, dtype=np.uint16)  # salvato prima della correzione, più recente del WAV
    np.save(cache.directory / "a.peaks.npy", old)

    peaks = cache.waveform_peaks(track, root)

    assert len(peaks) == 10 and not np.array_equal(peaks[:7], old)


def test_waveform_for_reads_the_cached_wav_in_blocks(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    root = tmp_path / "lib"
    write_wav(root / "a.wav", [0] * 10)
    cache = WavCache(tmp_path / "cache", 48000, decoder=FakeDecoder(frames=200_000))
    asked: list[int] = []
    real = wave.Wave_read.readframes

    def spy(self: wave.Wave_read, n: int) -> bytes:
        asked.append(n)
        return real(self, n)

    monkeypatch.setattr(wave.Wave_read, "readframes", spy)

    peaks = cache.waveform_for(Track("a", "a.wav", "a", "", "", 1.0), root)

    assert len(peaks) == 417  # 200000 frames / 480 per bucket, arrotondato per eccesso
    assert max(asked) <= cache_module.WAVEFORM_BLOCK_FRAMES

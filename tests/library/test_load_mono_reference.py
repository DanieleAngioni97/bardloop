"""`load_mono` dà lo stesso array di prima (via WAV a 16 bit) con meno memoria e senza /tmp."""

from __future__ import annotations

import tempfile
import tracemalloc
import wave
from pathlib import Path

import numpy as np
import pytest
import soundfile as sf

from lettore.analysis import audio
from lettore.analysis.audio import load_mono
from lettore.library.decode import ConversionError, Decoder, SoundfileDecoder
from tests.library.test_resample_reference import noise


def reference_load_mono(path: Path, rate: int, decoder: Decoder) -> np.ndarray:
    """`load_mono` com'era: un WAV a 16 bit in una cartella temporanea, riletto per intero."""
    with tempfile.TemporaryDirectory() as tmp:
        out = Path(tmp) / "mono.wav"
        decoder.to_wav(path, out, rate, 1)
        with wave.open(str(out)) as w:
            data = np.frombuffer(w.readframes(w.getnframes()), dtype="<i2")
    return data.astype(np.float32) / 32768


@pytest.mark.parametrize(("src_rate", "rate"), [(44100, 22050), (48000, 44100), (44100, 48000)])
@pytest.mark.parametrize("src_channels", [1, 2])
def test_load_mono_is_bit_identical_to_the_reference(
    tmp_path: Path, src_rate: int, rate: int, src_channels: int
) -> None:
    source = tmp_path / "in.wav"
    sf.write(source, noise(src_rate * 3 + 17, src_channels), src_rate, subtype="FLOAT")
    decoder = SoundfileDecoder()

    got = load_mono(source, rate, decoder)

    expected = reference_load_mono(source, rate, decoder)
    assert got.dtype == np.float32 and got.shape == expected.shape
    assert np.array_equal(got, expected)


def test_load_mono_keeps_the_16_bit_quantization_and_the_clipping(tmp_path: Path) -> None:
    """Il percorso vecchio passava da PCM a 16 bit: i valori sono multipli di 1/32768."""
    source = tmp_path / "forte.wav"
    sf.write(source, 1.5 * noise(20000, 1), 44100, subtype="FLOAT")

    got = load_mono(source, 22050, SoundfileDecoder())

    assert np.array_equal(got * 32768, np.rint(got * 32768))
    assert got.min() >= -1.0 and got.max() < 1.0


# --- costo --------------------------------------------------------------------------------


def test_load_mono_does_not_keep_the_whole_track_several_times(tmp_path: Path) -> None:
    """Tre minuti a 44100 Hz stereo, al tasso grosso dell'analisi: il risultato float32 è 16 MB;
    prima il picco ne faceva oltre il doppio (byte del WAV, astype, divisione)."""
    rate, seconds = 44100, 180
    source = tmp_path / "tre-minuti.wav"
    with sf.SoundFile(source, "w", rate, 2, subtype="PCM_16") as f:
        for second in range(seconds):
            f.write(noise(rate, 2, seed=second) * 0.5)
    result_bytes = 22050 * seconds * 4

    tracemalloc.start()
    try:
        data = load_mono(source, 22050, SoundfileDecoder())
        _, peak = tracemalloc.get_traced_memory()
    finally:
        tracemalloc.stop()

    assert data.nbytes == result_bytes
    assert peak < 2.0 * result_bytes


class _WavWriterDecoder:
    """Un decodificatore che passa solo dal WAV (come PyAV o afconvert): ricorda dove scrive."""

    def __init__(self) -> None:
        self.targets: list[Path] = []

    def to_wav(self, source: Path, target: Path, rate: int, channels: int) -> None:
        self.targets.append(target)
        with wave.open(str(target), "wb") as w:
            w.setnchannels(channels)
            w.setsampwidth(2)
            w.setframerate(rate)
            w.writeframes(
                (np.arange(1000, dtype="<i2").reshape(-1, 1) * np.ones(channels, "<i2")).tobytes()
            )


def test_load_mono_through_a_wav_decoder_never_uses_the_system_temp_dir(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """/tmp è tmpfs su Linux, cioè RAM: il WAV d'appoggio va nella cache dell'app."""
    cache = tmp_path / "cache"
    monkeypatch.setattr(audio, "CACHE_DIR", cache)
    system_temp = tmp_path / "sistema"
    system_temp.mkdir()
    monkeypatch.setattr(tempfile, "tempdir", str(system_temp))
    decoder = _WavWriterDecoder()

    data = load_mono(tmp_path / "x.m4a", 22050, decoder)

    assert len(data) == 1000 and data.dtype == np.float32
    assert all(cache in target.parents for target in decoder.targets)
    assert not list(cache.rglob("*"))  # ripulita
    assert not list(system_temp.iterdir())


def test_load_mono_of_an_empty_file_raises_conversion_error(tmp_path: Path) -> None:
    source = tmp_path / "vuoto.wav"
    sf.write(source, np.zeros((0, 1), np.float32), 44100, subtype="PCM_16")

    with pytest.raises(ConversionError):
        load_mono(source, 22050, SoundfileDecoder())

"""PyAV per M4A e AAC su Linux (su Windows c'è Media Foundation).

PyAV non è installato sul Mac (marker in pyproject): questi test girano con
`uv run --with av pytest tests/library/test_pyav_decoder.py` e in CI su Linux.
"""

from __future__ import annotations

import builtins
import shutil
import subprocess
import tracemalloc
from pathlib import Path

import numpy as np
import pytest
import soundfile

from lettore.library import decode
from lettore.library.decode import ConversionError, PyAVDecoder


def test_factories_add_pyav_after_soundfile_on_linux_only() -> None:
    assert decode._factories("linux") == [decode.SoundfileDecoder.create, PyAVDecoder.create]
    assert PyAVDecoder.create not in decode._factories("win32")  # Windows: Media Foundation
    assert decode._factories("darwin") == [decode.AfconvertDecoder.create]


def test_pyav_create_without_av_returns_none(monkeypatch: pytest.MonkeyPatch) -> None:
    real_import = builtins.__import__

    def no_av(name: str, *args: object, **kwargs: object) -> object:
        if name == "av":
            raise ImportError("no av")
        return real_import(name, *args, **kwargs)  # type: ignore[arg-type]

    monkeypatch.setattr(builtins, "__import__", no_av)

    assert PyAVDecoder.create() is None


def encode_m4a(path: Path, seconds: float = 1.0, channels: int = 2) -> Path:
    """440 Hz a metà scala, a 44,1 kHz, in AAC dentro M4A: con afconvert sul Mac, con
    l'encoder AAC di PyAV su Windows e Linux (in CI)."""
    rate = 44100
    tone = 0.5 * np.sin(2 * np.pi * 440 * np.arange(int(rate * seconds)) / rate)
    layout = "mono" if channels == 1 else "stereo"
    if shutil.which("afconvert") is not None:
        wav = path.with_suffix(".wav")
        soundfile.write(wav, np.tile(tone[:, None], (1, channels)), rate, subtype="PCM_16")
        subprocess.run(["afconvert", "-f", "m4af", "-d", "aac", str(wav), str(path)], check=True)
        return path
    av = pytest.importorskip("av")
    pcm = (np.tile(tone[:, None], (1, channels)) * 32767).astype("<i2")
    with av.open(str(path), "w") as container:
        stream = container.add_stream("aac", rate=rate, layout=layout)
        frame = av.AudioFrame.from_ndarray(pcm.reshape(1, -1), format="s16", layout=layout)
        frame.rate = rate
        for packet in stream.encode(frame):
            container.mux(packet)
        for packet in stream.encode(None):
            container.mux(packet)
    return path


@pytest.fixture
def m4a(tmp_path: Path) -> Path:
    return encode_m4a(tmp_path / "tono.m4a")


def test_pyav_decodes_m4a_to_wav_with_requested_shape(m4a: Path, tmp_path: Path) -> None:
    pytest.importorskip("av")
    decoder = PyAVDecoder.create()
    assert decoder is not None
    target = tmp_path / "out.wav"

    decoder.to_wav(m4a, target, 48000, 2)

    info = soundfile.info(target)
    assert (info.samplerate, info.channels, info.subtype) == (48000, 2, "PCM_16")
    assert info.duration == pytest.approx(1.0, abs=0.06)
    data, _ = soundfile.read(target)
    peak_hz = np.argmax(np.abs(np.fft.rfft(data[:, 0]))) * 48000 / len(data)
    assert peak_hz == pytest.approx(440, abs=5)


def test_pyav_mono_request_gives_one_channel(m4a: Path, tmp_path: Path) -> None:
    pytest.importorskip("av")
    decoder = PyAVDecoder.create()
    assert decoder is not None
    target = tmp_path / "mono.wav"

    decoder.to_wav(m4a, target, 44100, 1)

    assert soundfile.info(target).channels == 1


def test_pyav_broken_file_raises_conversion_error(tmp_path: Path) -> None:
    pytest.importorskip("av")
    decoder = PyAVDecoder.create()
    assert decoder is not None
    broken = tmp_path / "rotto.m4a"
    broken.write_bytes(b"non sono audio")

    with pytest.raises(ConversionError, match="rotto.m4a"):
        decoder.to_wav(broken, tmp_path / "out.wav", 48000, 2)


def test_pyav_decoding_a_long_file_keeps_memory_flat(tmp_path: Path) -> None:
    """Un minuto stereo a 48 kHz sono 11,5 MB di PCM: scritto man mano, il picco resta di pochi
    MB; accumulando i pezzi e concatenandoli ne servivano più del doppio."""
    pytest.importorskip("av")
    source = encode_m4a(tmp_path / "lungo.m4a", seconds=60)
    decoder = PyAVDecoder.create()
    assert decoder is not None
    target = tmp_path / "out.wav"

    tracemalloc.start()
    try:
        decoder.to_wav(source, target, 48000, 2)
        _, peak = tracemalloc.get_traced_memory()
    finally:
        tracemalloc.stop()

    assert peak < 4e6
    assert soundfile.info(target).duration == pytest.approx(60, abs=0.1)


def test_pyav_mono_source_keeps_its_level_when_made_stereo(tmp_path: Path) -> None:
    """Il mono ricampionato da FFmpeg a stereo scende di 3 dB: va duplicato, come fa libsndfile."""
    pytest.importorskip("av")
    source = encode_m4a(tmp_path / "mono.m4a", channels=1)
    decoder = PyAVDecoder.create()
    assert decoder is not None
    target = tmp_path / "out.wav"

    decoder.to_wav(source, target, 48000, 2)

    data, _ = soundfile.read(target)
    middle = data[len(data) // 4 : -len(data) // 4]
    assert data.shape[1] == 2 and np.allclose(middle[:, 0], middle[:, 1])
    assert np.sqrt((middle**2).mean()) == pytest.approx(0.5 / np.sqrt(2), abs=0.02)


def test_pyav_file_without_an_audio_track_raises_conversion_error(tmp_path: Path) -> None:
    av = pytest.importorskip("av")
    source = tmp_path / "muto.mp4"
    with av.open(str(source), "w") as container:
        stream = container.add_stream("mpeg4", rate=10)
        stream.width, stream.height, stream.pix_fmt = 64, 48, "yuv420p"
        frame = av.VideoFrame.from_ndarray(np.zeros((48, 64, 3), dtype=np.uint8), format="rgb24")
        for packet in [*stream.encode(frame), *stream.encode(None)]:
            container.mux(packet)
    decoder = PyAVDecoder.create()
    assert decoder is not None

    with pytest.raises(ConversionError, match=r"muto\.mp4.*traccia audio"):
        decoder.to_wav(source, tmp_path / "out.wav", 48000, 2)


@pytest.mark.parametrize("error", [ValueError("format changed"), IndexError("list index")])
def test_pyav_stream_errors_become_conversion_errors(
    monkeypatch: pytest.MonkeyPatch, m4a: Path, tmp_path: Path, error: Exception
) -> None:
    """Un cambio di formato a metà flusso (ValueError) o uno stream mancante (IndexError)
    non devono uscire come eccezioni nude: i chiamanti aspettano ConversionError."""
    av = pytest.importorskip("av")

    class Failing:
        def __init__(self, **_: object) -> None:
            pass

        def resample(self, _frame: object) -> list[object]:
            raise error

    monkeypatch.setattr(av, "AudioResampler", Failing)
    decoder = PyAVDecoder.create()
    assert decoder is not None

    with pytest.raises(ConversionError, match=r"tono\.m4a"):
        decoder.to_wav(m4a, tmp_path / "out.wav", 48000, 2)

"""Più frequenze dallo stesso file: si decodifica una volta sola e i risultati sono quelli di tante
`load_mono` separate, bit per bit (l'analisi del tempo ne vuole due, a 22050 e a 44100 Hz)."""

from __future__ import annotations

import wave
from pathlib import Path

import numpy as np
import pytest
import soundfile as sf

from lettore.analysis import audio, tempo, tempo_map
from lettore.analysis.audio import load_mono, load_mono_at
from lettore.domain.track import Track
from lettore.library.decode import ConversionError, SoundfileDecoder
from tests.analysis.test_characterization import song
from tests.library.test_load_mono_reference import reference_load_mono
from tests.library.test_resample_reference import noise

RATES = (22050, 44100)


@pytest.fixture
def source_opens(monkeypatch: pytest.MonkeyPatch) -> list[Path]:
    """I file origine aperti in lettura da libsndfile (uno per decodifica)."""
    opened: list[Path] = []
    real = sf.SoundFile

    class Counting(real):  # type: ignore[valid-type, misc]
        def __init__(self, file: Path, mode: str = "r", *args: object, **kwargs: object) -> None:
            if mode == "r":
                opened.append(Path(file))
            super().__init__(file, mode, *args, **kwargs)

    monkeypatch.setattr(sf, "SoundFile", Counting)
    return opened


@pytest.mark.parametrize(("src_rate", "frames"), [(44100, 44100 * 3 + 17), (48000, 48000 * 3 + 5)])
@pytest.mark.parametrize("src_channels", [1, 2])
def test_load_mono_at_is_bit_identical_to_separate_loads(
    tmp_path: Path, src_rate: int, frames: int, src_channels: int
) -> None:
    """Oltre tre blocchi di lettura (65536 frame): i due ricampionatori vedono gli stessi blocchi
    che vedrebbero con due decodifiche."""
    source = tmp_path / "in.wav"
    sf.write(source, noise(frames, src_channels), src_rate, subtype="FLOAT")
    decoder = SoundfileDecoder()

    got = load_mono_at(source, RATES, decoder)

    assert len(got) == len(RATES)
    for rate, data in zip(RATES, got, strict=True):
        expected = reference_load_mono(source, rate, decoder)
        assert data.dtype == np.float32 and data.shape == expected.shape
        assert np.array_equal(data, expected)
        assert np.array_equal(data, load_mono(source, rate, decoder))


def test_load_mono_at_with_a_rate_equal_to_the_origin_is_identical(tmp_path: Path) -> None:
    source = tmp_path / "in.wav"
    sf.write(source, noise(44100 * 2, 2), 44100, subtype="FLOAT")
    decoder = SoundfileDecoder()

    got = load_mono_at(source, RATES, decoder)

    for rate, data in zip(RATES, got, strict=True):
        assert np.array_equal(data, reference_load_mono(source, rate, decoder))


def test_load_mono_at_opens_the_source_once(tmp_path: Path, source_opens: list[Path]) -> None:
    source = tmp_path / "in.wav"
    sf.write(source, noise(48000 * 2, 2), 48000, subtype="PCM_16")

    load_mono_at(source, RATES, SoundfileDecoder())

    assert source_opens == [source]


def test_analyze_file_decodes_the_track_once(
    tmp_path: Path, source_opens: list[Path], monkeypatch: pytest.MonkeyPatch
) -> None:
    source = tmp_path / "brano.wav"
    sf.write(source, song("steady", 44100)[: 44100 * 12], 44100, subtype="PCM_16")
    monkeypatch.setattr(audio, "default_decoder", SoundfileDecoder)

    analysis = tempo.analyze_file(source)

    assert analysis.duration_s == pytest.approx(12.0, abs=0.01)
    assert source_opens == [source]


def test_analyze_file_gives_the_analysis_of_two_separate_loads(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    source = tmp_path / "brano.wav"
    sf.write(source, song("change", 48000)[: 48000 * 14], 48000, subtype="PCM_16")
    # same decoder on both sides: on macOS the default one is afconvert, which resamples its own way
    monkeypatch.setattr(audio, "default_decoder", SoundfileDecoder)
    decoder = SoundfileDecoder()

    together = tempo.analyze_file(source)

    separate = tempo.analyze(
        load_mono(source, tempo.COARSE_RATE, decoder), load_mono(source, tempo.FINE_RATE, decoder)
    )
    assert together == separate


def test_draft_with_tempo_map_decodes_the_track_once(
    tmp_path: Path, source_opens: list[Path], monkeypatch: pytest.MonkeyPatch
) -> None:
    source = tmp_path / "brano.wav"
    sf.write(source, song("steady", 44100)[: 44100 * 12], 44100, subtype="PCM_16")
    monkeypatch.setattr(audio, "default_decoder", SoundfileDecoder)
    track = Track("t", "brano.wav", "Brano", "A", "B", 12.0)

    sheet, _ = tempo_map.draft_with_tempo_map(track, source)

    assert sheet.grid.markers
    assert source_opens == [source]


def test_draft_with_tempo_map_gives_the_result_of_two_separate_loads(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    source = tmp_path / "brano.wav"
    sf.write(source, song("change", 48000)[: 48000 * 14], 48000, subtype="PCM_16")
    # same decoder on both sides: on macOS the default one is afconvert, which resamples its own way
    monkeypatch.setattr(audio, "default_decoder", SoundfileDecoder)
    decoder = SoundfileDecoder()
    track = Track("t", "brano.wav", "Brano", "A", "B", 14.0)

    together = tempo_map.draft_with_tempo_map(track, source)

    y = load_mono(source, tempo_map.RATE, decoder)
    analysis, envelope = tempo.analyze_with_envelope(y, load_mono(source, tempo.FINE_RATE, decoder))
    found = tempo_map.analyze_tempo_map(y, tempo.steady_grid(analysis), envelope=envelope)
    sheet = tempo_map.draft_sheet(track, analysis, found.grid)
    separate = (
        sheet,
        found.suspects + tuple(tempo_map.section_suspects(found.grid, sheet.sections)),
    )
    assert together == separate


class _WavOnlyDecoder:
    """Passa solo dal WAV (come PyAV o afconvert): ogni frequenza è una conversione."""

    def __init__(self) -> None:
        self.calls: list[int] = []

    def to_wav(self, source: Path, target: Path, rate: int, channels: int) -> None:
        self.calls.append(rate)
        with wave.open(str(target), "wb") as w:
            w.setnchannels(channels)
            w.setsampwidth(2)
            w.setframerate(rate)
            w.writeframes((np.arange(rate // 10, dtype="<i2") % 100).tobytes() * channels)


def test_load_mono_at_with_a_wav_only_decoder_converts_once_per_rate(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Il WAV d'appoggio alla frequenza d'origine non darebbe gli stessi valori (FFmpeg ricampiona
    a modo suo): questi decodificatori restano come sono, una conversione per frequenza."""
    monkeypatch.setattr(audio, "CACHE_DIR", tmp_path / "cache")
    decoder = _WavOnlyDecoder()

    got = load_mono_at(tmp_path / "x.m4a", RATES, decoder)

    assert decoder.calls == list(RATES)
    assert [len(data) for data in got] == [2205, 4410]


def test_load_mono_at_of_an_empty_file_raises_conversion_error(tmp_path: Path) -> None:
    source = tmp_path / "vuoto.wav"
    sf.write(source, np.zeros((0, 1), np.float32), 44100, subtype="PCM_16")

    with pytest.raises(ConversionError):
        load_mono_at(source, RATES, SoundfileDecoder())

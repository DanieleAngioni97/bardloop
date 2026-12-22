"""Decodifica portabile: `SoundfileDecoder` dove manca `afconvert`, scelta per sistema, formati."""

from __future__ import annotations

import math
import tracemalloc
import wave
from pathlib import Path

import numpy as np
import pytest
import soundfile as sf

from lettore.library import decode, scan
from lettore.library.decode import (
    AfconvertDecoder,
    ConversionError,
    FormatDecoder,
    RoutingDecoder,
    SoundfileDecoder,
    default_decoder,
    supported_extensions,
)

TONE_HZ = 1000
# frames of slack: MP3 adds encoder delay and padding, the other formats are exact
SLACK = {"wav": 64, "flac": 64, "aiff": 64, "ogg": 64, "mp3": 2400}
FORMATS = {"wav": "WAV", "flac": "FLAC", "aiff": "AIFF", "ogg": "OGG", "mp3": "MP3"}


def write_tone(
    path: Path, rate: int, channels: int, seconds: float = 1.0, hz: int = TONE_HZ
) -> None:
    """Un seno a metà scala, scritto nel formato dell'estensione."""
    t = np.arange(int(rate * seconds)) / rate
    data = (0.5 * np.sin(2 * np.pi * hz * t)).astype(np.float32)
    data = np.tile(data[:, None], (1, channels))
    kind = FORMATS[path.suffix[1:]]
    sf.write(path, data, rate, format=kind, subtype="PCM_16" if kind in {"WAV", "AIFF"} else None)


def read_wav(path: Path) -> tuple[np.ndarray, int]:
    with wave.open(str(path)) as w:
        assert w.getsampwidth() == 2
        raw = np.frombuffer(w.readframes(w.getnframes()), dtype="<i2")
        return raw.reshape(-1, w.getnchannels()).astype(np.float64) / 32768, w.getframerate()


def peak_hz(samples: np.ndarray, rate: int) -> float:
    spectrum = np.abs(np.fft.rfft(samples * np.hanning(len(samples))))
    return float(np.argmax(spectrum) * rate / len(samples))


# --- forma dell'uscita -----------------------------------------------------------------------


@pytest.mark.parametrize("kind", FORMATS)
@pytest.mark.parametrize(
    ("src_rate", "src_channels", "rate", "channels"),
    [(44100, 1, 48000, 2), (44100, 2, 48000, 2), (48000, 2, 44100, 2), (96000, 2, 22050, 1)],
)
def test_soundfile_decoder_output_has_the_requested_shape(
    tmp_path: Path, kind: str, src_rate: int, src_channels: int, rate: int, channels: int
) -> None:
    if kind == "mp3" and src_rate > 48000:
        pytest.skip("MPEG audio non arriva a 96000 Hz")
    source = tmp_path / f"in.{kind}"
    write_tone(source, src_rate, src_channels)
    target = tmp_path / "out.wav"

    SoundfileDecoder().to_wav(source, target, rate, channels)

    with wave.open(str(target)) as w:
        assert (w.getnchannels(), w.getframerate(), w.getsampwidth()) == (channels, rate, 2)
        assert abs(w.getnframes() - rate) <= SLACK[kind]


@pytest.mark.skipif(not decode.AfconvertDecoder.create(), reason="afconvert c'è solo su macOS")
@pytest.mark.parametrize("kind", ["wav", "flac", "aiff", "mp3"])
def test_soundfile_and_afconvert_agree_on_shape_and_content(tmp_path: Path, kind: str) -> None:
    source = tmp_path / f"in.{kind}"
    write_tone(source, 44100, 2)
    ours, theirs = tmp_path / "ours.wav", tmp_path / "theirs.wav"

    SoundfileDecoder().to_wav(source, ours, 48000, 2)
    AfconvertDecoder().to_wav(source, theirs, 48000, 2)

    with wave.open(str(ours)) as a, wave.open(str(theirs)) as b:
        assert (a.getnchannels(), a.getframerate(), a.getsampwidth()) == (
            b.getnchannels(),
            b.getframerate(),
            b.getsampwidth(),
        )
        assert abs(a.getnframes() - b.getnframes()) <= SLACK[kind]
    mine, _ = read_wav(ours)
    other, _ = read_wav(theirs)
    assert abs(peak_hz(mine[:, 0], 48000) - peak_hz(other[:, 0], 48000)) <= 2
    assert abs(np.sqrt((mine**2).mean()) - np.sqrt((other**2).mean())) < 0.01


# --- contenuto: rampa di ricampionamento e canali ---------------------------------------------


@pytest.mark.parametrize(("src_rate", "rate"), [(44100, 48000), (48000, 44100), (44100, 22050)])
def test_resampling_keeps_pitch_and_level(tmp_path: Path, src_rate: int, rate: int) -> None:
    source = tmp_path / "in.wav"
    write_tone(source, src_rate, 1, seconds=2.0)
    target = tmp_path / "out.wav"

    SoundfileDecoder().to_wav(source, target, rate, 1)

    out, out_rate = read_wav(target)
    middle = out[len(out) // 4 : -len(out) // 4, 0]
    assert abs(peak_hz(middle, out_rate) - TONE_HZ) <= 2
    assert abs(np.sqrt((middle**2).mean()) - 0.5 / np.sqrt(2)) < 0.01


def test_resampling_removes_what_the_new_rate_cannot_carry(tmp_path: Path) -> None:
    """15 kHz non esiste a 22050 Hz: va tagliato, non specchiato in una nota più bassa."""
    source = tmp_path / "in.wav"
    write_tone(source, 48000, 1, seconds=2.0, hz=15000)
    target = tmp_path / "out.wav"

    SoundfileDecoder().to_wav(source, target, 22050, 1)

    out, _ = read_wav(target)
    middle = out[len(out) // 4 : -len(out) // 4]  # l'attacco brusco del seno fa un transitorio
    assert np.abs(middle).max() < 0.005  # almeno 40 dB sotto il segnale originale (0,5)


def test_mono_source_is_copied_to_both_channels(tmp_path: Path) -> None:
    source = tmp_path / "in.wav"
    write_tone(source, 48000, 1)
    target = tmp_path / "out.wav"

    SoundfileDecoder().to_wav(source, target, 48000, 2)

    out, _ = read_wav(target)
    assert np.array_equal(out[:, 0], out[:, 1]) and np.abs(out).max() > 0.4


def test_stereo_source_is_averaged_to_mono(tmp_path: Path) -> None:
    source = tmp_path / "in.wav"
    sf.write(source, np.tile(np.array([[0.5, -0.25]], dtype=np.float32), (4800, 1)), 48000)
    target = tmp_path / "out.wav"

    SoundfileDecoder().to_wav(source, target, 48000, 1)

    out, _ = read_wav(target)
    assert np.allclose(out, 0.125, atol=1 / 16384)


def write_channels(path: Path, levels: list[float], frames: int = 4800) -> None:
    """Un file con un livello costante per canale."""
    sf.write(
        path, np.tile(np.array([levels], dtype=np.float32), (frames, 1)), 48000, subtype="FLOAT"
    )


SQRT_HALF = math.sqrt(0.5)


def test_surround_5_1_downmix_to_stereo_follows_itu_bs775(tmp_path: Path) -> None:
    """Ordine WAV: FL FR FC LFE BL BR. Centro e surround entrano a -3 dB, l'LFE resta fuori."""
    source = tmp_path / "in.wav"
    write_channels(source, [0.2, 0.1, 0.4, 0.8, 0.3, 0.5])
    target = tmp_path / "out.wav"

    SoundfileDecoder().to_wav(source, target, 48000, 2)

    out, _ = read_wav(target)
    left = 0.2 + SQRT_HALF * (0.4 + 0.3)
    right = 0.1 + SQRT_HALF * (0.4 + 0.5)
    assert np.allclose(out[:, 0], left, atol=1 / 16384)
    assert np.allclose(out[:, 1], right, atol=1 / 16384)


def test_surround_5_1_downmix_to_mono_is_the_mean_of_the_stereo_mix(tmp_path: Path) -> None:
    source = tmp_path / "in.wav"
    write_channels(source, [0.2, 0.1, 0.4, 0.8, 0.3, 0.5])
    target = tmp_path / "out.wav"

    SoundfileDecoder().to_wav(source, target, 48000, 1)

    out, _ = read_wav(target)
    stereo_mean = (0.2 + SQRT_HALF * 0.7 + 0.1 + SQRT_HALF * 0.9) / 2
    assert np.allclose(out, stereo_mean, atol=1 / 16384)


@pytest.mark.parametrize(
    ("levels", "left", "right"),
    [
        ([0.2, 0.4, 0.6], (0.2 + 0.6) / 2, 0.4),  # 3 canali: pari a sinistra, dispari a destra
        ([0.2, 0.4, 0.6, 0.1], (0.2 + 0.6) / 2, (0.4 + 0.1) / 2),  # quadrifonia
        ([0.1, 0.2, 0.3, 0.4, 0.5, 0.6, 0.7, 0.8], 0.4, 0.5),  # 7.1: media di pari e dispari
    ],
)
def test_other_multichannel_downmix_averages_even_and_odd_channels(
    tmp_path: Path, levels: list[float], left: float, right: float
) -> None:
    source = tmp_path / "in.wav"
    write_channels(source, levels)
    target = tmp_path / "out.wav"

    SoundfileDecoder().to_wav(source, target, 48000, 2)

    out, _ = read_wav(target)
    assert np.allclose(out[:, 0], left, atol=1 / 16384)
    assert np.allclose(out[:, 1], right, atol=1 / 16384)


def test_loud_resampled_audio_clips_instead_of_wrapping(tmp_path: Path) -> None:
    source = tmp_path / "in.wav"
    t = np.arange(44100) / 44100
    square = np.where(np.sin(2 * np.pi * 100 * t) >= 0, 1.0, -1.0).astype(np.float32)
    sf.write(source, square, 44100, subtype="PCM_16")
    target = tmp_path / "out.wav"

    SoundfileDecoder().to_wav(source, target, 48000, 1)

    out, _ = read_wav(target)
    assert (out > 0.9).any() and (out < -0.9).any()
    # an overflow that wraps would jump from +1 to -1 between two neighbouring samples,
    # but the steps of a 100 Hz square are only the edges themselves (2 per period)
    assert (np.abs(np.diff(out[:, 0])) > 1.5).sum() <= 2 * 100 * 2


# --- memoria costante e blocchi ----------------------------------------------------------------


def reference_resample(data: np.ndarray, src_rate: int, rate: int) -> np.ndarray:
    """Il ricampionatore a file intero com'era prima dell'elaborazione a blocchi."""
    gcd = math.gcd(src_rate, rate)
    up, down = rate // gcd, src_rate // gcd
    cutoff = min(1.0, up / down) * decode.PASSBAND
    half = math.ceil(decode.ZERO_CROSSINGS / cutoff)
    frames, channels = data.shape
    out_frames = (frames * up + down // 2) // down
    padded = np.pad(data, ((half, half + down + 2), (0, 0)))
    weights = decode._phase_weights(up, down, half, cutoff)
    out = np.empty((out_frames, channels), dtype=np.float32)
    for phase in range(min(up, out_frames)):
        start = phase * down // up + 1
        windows = np.lib.stride_tricks.sliding_window_view(padded[start:], 2 * half, axis=0)
        count = len(range(phase, out_frames, up))
        out[phase::up] = windows[::down][:count] @ weights[phase]
    return out


@pytest.mark.parametrize(
    ("src_rate", "rate", "block"),
    [(44100, 48000, 1000), (48000, 44100, 777), (44100, 22050, 4096), (96000, 22050, 5000)],
)
def test_block_resampling_matches_the_whole_file_resampler(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, src_rate: int, rate: int, block: int
) -> None:
    monkeypatch.setattr(decode, "BLOCK_FRAMES", block)
    noise = np.random.default_rng(7).uniform(-0.8, 0.8, (src_rate * 2 + 123, 2))
    source = tmp_path / "in.wav"
    sf.write(source, noise.astype(np.float32), src_rate, subtype="FLOAT")
    target = tmp_path / "out.wav"

    SoundfileDecoder().to_wav(source, target, rate, 2)

    expected = np.clip(
        np.rint(reference_resample(noise.astype(np.float32), src_rate, rate) * 32768),
        -32768,
        32767,
    )
    out, _ = read_wav(target)
    assert out.shape == expected.shape
    assert np.abs(out - expected / 32768).max() < 1e-4


def test_decoding_a_long_file_keeps_memory_flat(tmp_path: Path) -> None:
    """Un minuto stereo a 44100 Hz sono 21 MB in float32: a blocchi il picco resta di pochi MB,
    qualunque sia la durata (a file intero era oltre 100 MB per un solo minuto)."""
    rate = 44100
    source = tmp_path / "lungo.wav"
    with sf.SoundFile(source, "w", rate, 2, subtype="PCM_16") as f:
        for second in range(60):
            t = (np.arange(rate) + second * rate) / rate
            tone = (0.5 * np.sin(2 * np.pi * 440 * t)).astype(np.float32)
            f.write(np.column_stack([tone, tone]))
    target = tmp_path / "out.wav"

    tracemalloc.start()
    try:
        SoundfileDecoder().to_wav(source, target, 48000, 2)
        _, peak = tracemalloc.get_traced_memory()
    finally:
        tracemalloc.stop()

    assert peak < 12e6
    assert abs(sf.info(target).duration - 60) < 0.01


# --- errori -----------------------------------------------------------------------------------


def test_soundfile_decoder_rejects_garbage_with_conversion_error(tmp_path: Path) -> None:
    source = tmp_path / "rotto.mp3"
    source.write_bytes(b"questo non e' audio" * 100)

    with pytest.raises(ConversionError, match="rotto.mp3"):
        SoundfileDecoder().to_wav(source, tmp_path / "out.wav", 48000, 2)


def test_soundfile_decoder_rejects_a_missing_file(tmp_path: Path) -> None:
    with pytest.raises(ConversionError, match="manca.wav"):
        SoundfileDecoder().to_wav(tmp_path / "manca.wav", tmp_path / "out.wav", 48000, 2)


def test_soundfile_decoder_rejects_an_empty_audio_file(tmp_path: Path) -> None:
    source = tmp_path / "vuoto.wav"
    sf.write(source, np.zeros((0, 2), dtype=np.float32), 44100, subtype="PCM_16")

    with pytest.raises(ConversionError, match="vuoto.wav"):
        SoundfileDecoder().to_wav(source, tmp_path / "out.wav", 48000, 2)


# --- scelta del decoder per sistema -----------------------------------------------------------


def fake_which(found: dict[str, str]):
    return lambda name: found.get(name)


def test_macos_uses_afconvert(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(decode.sys, "platform", "darwin")
    monkeypatch.setattr(decode.shutil, "which", fake_which({"afconvert": "/usr/bin/afconvert"}))

    chosen = default_decoder()

    assert isinstance(chosen, AfconvertDecoder)
    assert chosen.executable == "/usr/bin/afconvert"


@pytest.mark.parametrize("platform", ["win32", "linux"])
def test_other_systems_use_soundfile_even_if_afconvert_exists(
    monkeypatch: pytest.MonkeyPatch, platform: str
) -> None:
    monkeypatch.setattr(decode.sys, "platform", platform)
    monkeypatch.setattr(decode.shutil, "which", fake_which({"afconvert": "/usr/bin/afconvert"}))
    monkeypatch.setattr(decode.PyAVDecoder, "create", classmethod(lambda cls: None))
    monkeypatch.setattr(decode.MediaFoundationDecoder, "create", classmethod(lambda cls: None))

    chosen = default_decoder()

    # su Windows sempre dietro il router (spiega il Media Feature Pack), con solo soundfile
    soundfile_only = chosen.decoders if isinstance(chosen, RoutingDecoder) else [chosen]
    assert [type(d) for d in soundfile_only] == [SoundfileDecoder]


def test_macos_without_afconvert_gives_a_clear_error(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(decode.sys, "platform", "darwin")
    monkeypatch.setattr(decode.shutil, "which", fake_which({}))

    with pytest.raises(ConversionError, match="decodificatore"):
        default_decoder()


def test_soundfile_unusable_gives_a_clear_error(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(decode.sys, "platform", "linux")
    monkeypatch.setattr(SoundfileDecoder, "create", classmethod(lambda cls: None))
    monkeypatch.setattr(decode.PyAVDecoder, "create", classmethod(lambda cls: None))

    with pytest.raises(ConversionError, match="decodificatore"):
        default_decoder()


# --- formati supportati ------------------------------------------------------------------------


def test_macos_supports_m4a_through_afconvert(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(decode.sys, "platform", "darwin")
    monkeypatch.setattr(decode.shutil, "which", fake_which({"afconvert": "/usr/bin/afconvert"}))

    assert {".m4a", ".aac", ".mp3", ".flac", ".wav", ".aiff", ".aif", ".caf"} <= (
        supported_extensions()
    )


@pytest.mark.parametrize("platform", ["win32", "linux"])
def test_without_pyav_m4a_is_not_supported_elsewhere(
    monkeypatch: pytest.MonkeyPatch, platform: str
) -> None:
    monkeypatch.setattr(decode.sys, "platform", platform)
    monkeypatch.setattr(decode.PyAVDecoder, "create", classmethod(lambda cls: None))
    monkeypatch.setattr(decode.MediaFoundationDecoder, "create", classmethod(lambda cls: None))

    extensions = supported_extensions()

    assert {".mp3", ".flac", ".wav", ".aiff", ".aif", ".ogg"} <= extensions
    assert not extensions & {".m4a", ".aac"}


@pytest.mark.parametrize("platform", ["win32", "linux"])
def test_soundfile_extensions_follow_what_libsndfile_can_read(
    monkeypatch: pytest.MonkeyPatch, platform: str
) -> None:
    """Una libsndfile senza MP3 (prima della 1.1) non deve far comparire i .mp3 in libreria."""
    monkeypatch.setattr(decode.sys, "platform", platform)
    monkeypatch.setattr(decode.PyAVDecoder, "create", classmethod(lambda cls: None))
    monkeypatch.setattr(decode.MediaFoundationDecoder, "create", classmethod(lambda cls: None))
    monkeypatch.setattr(sf, "available_formats", lambda: {"WAV": "WAV", "AIFF": "AIFF"})

    assert supported_extensions() == {".wav", ".aif", ".aiff"}

    monkeypatch.setattr(sf, "available_formats", lambda: {"WAV": "WAV", "MP3": "MPEG Layer 3"})

    assert supported_extensions() == {".wav", ".mp3"}


class FakeAacDecoder:
    """Il posto di `PyAVDecoder`: un secondo decoder, che sa solo di M4A e AAC."""

    extensions = frozenset({".m4a", ".aac"})

    def __init__(self) -> None:
        self.seen: list[Path] = []

    @classmethod
    def create(cls) -> FormatDecoder:
        return cls()

    def to_wav(self, source: Path, target: Path, rate: int, channels: int) -> None:
        self.seen.append(source)
        target.write_bytes(b"aac")


def test_a_second_registered_decoder_adds_its_formats_and_gets_its_files(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.setattr(
        decode, "_factories", lambda _platform: [SoundfileDecoder.create, FakeAacDecoder.create]
    )
    wav = tmp_path / "a.wav"
    write_tone(wav, 48000, 2, seconds=0.1)

    assert ".m4a" in supported_extensions() and ".flac" in supported_extensions()
    chosen = default_decoder()
    chosen.to_wav(tmp_path / "b.m4a", tmp_path / "b.out.wav", 48000, 2)
    chosen.to_wav(wav, tmp_path / "a.out.wav", 48000, 2)

    assert (tmp_path / "b.out.wav").read_bytes() == b"aac"
    assert read_wav(tmp_path / "a.out.wav")[1] == 48000


def test_routing_refuses_a_format_nobody_reads(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.setattr(decode.sys, "platform", "linux")
    monkeypatch.setattr(
        decode, "_factories", lambda _platform: [SoundfileDecoder.create, FakeAacDecoder.create]
    )

    with pytest.raises(ConversionError, match="formato"):
        default_decoder().to_wav(tmp_path / "x.wma", tmp_path / "x.wav", 48000, 2)


def test_scan_lists_only_the_formats_the_system_can_decode(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    write_tone(tmp_path / "uno.wav", 44100, 2, seconds=0.2)
    write_tone(tmp_path / "due.flac", 44100, 2, seconds=0.2)

    monkeypatch.setattr(scan, "supported_extensions", lambda: frozenset({".wav"}))
    assert [t.path for t in scan.scan_library(tmp_path)] == ["uno.wav"]

    monkeypatch.setattr(scan, "supported_extensions", lambda: frozenset({".wav", ".flac"}))
    assert [t.path for t in scan.scan_library(tmp_path)] == ["due.flac", "uno.wav"]


def test_decoder_check_names_no_system_in_its_advice(monkeypatch: pytest.MonkeyPatch) -> None:
    from lettore import checks

    def none_available() -> decode.Decoder:
        raise ConversionError("nessun decodificatore audio disponibile su questo sistema")

    monkeypatch.setattr(checks, "default_decoder", none_available)

    check = checks._check_decoder()

    assert not check.ok and check.fix
    assert "afconvert" not in check.fix and "macOS" not in check.fix

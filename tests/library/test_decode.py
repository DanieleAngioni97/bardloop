"""La conversione in WAV passa da un decodificatore sostituibile (afconvert, altri dopo)."""

from __future__ import annotations

import wave
from pathlib import Path

import numpy as np
import pytest

from lettore.analysis.audio import load_mono
from lettore.domain.track import Track
from lettore.library import decode
from lettore.library.cache import WavCache
from lettore.library.decode import AfconvertDecoder, ConversionError, Decoder, SoundfileDecoder
from tests.library.test_library import write_wav


class FakeDecoder:
    """Scrive un WAV di silenzio della durata giusta e ricorda le chiamate."""

    def __init__(self, frames: int = 480, fail: bool = False) -> None:
        self.calls: list[tuple[Path, Path, int, int]] = []
        self.frames, self.fail = frames, fail

    def to_wav(self, source: Path, target: Path, rate: int, channels: int) -> None:
        self.calls.append((source, target, rate, channels))
        if self.fail:
            raise ConversionError("finto errore")
        write_wav(target, [0] * self.frames * channels, rate=rate, channels=channels)


def test_cache_converts_through_the_given_decoder(tmp_path: Path) -> None:
    root = tmp_path / "lib"
    write_wav(root / "a.wav", [0] * 10)
    fake = FakeDecoder()
    cache = WavCache(tmp_path / "cache", 48000, decoder=fake)

    wav = cache.wav_for(Track("a", "a.wav", "a", "", "", 1.0), root)

    [(source, partial, rate, channels)] = fake.calls
    assert (source, rate, channels) == (root / "a.wav", 48000, 2)
    assert partial.parent == wav.parent and partial != wav
    with wave.open(str(wav)) as w:
        assert w.getnframes() == 480


def test_cache_leaves_nothing_behind_when_the_decoder_fails(tmp_path: Path) -> None:
    root = tmp_path / "lib"
    write_wav(root / "a.wav", [0] * 10)
    cache = WavCache(tmp_path / "cache", 48000, decoder=FakeDecoder(fail=True))

    with pytest.raises(ConversionError):
        cache.wav_for(Track("a", "a.wav", "a", "", "", 1.0), root)
    assert not list((tmp_path / "cache").rglob("*.wav"))


def test_cache_rejects_an_empty_conversion(tmp_path: Path) -> None:
    root = tmp_path / "lib"
    write_wav(root / "a.wav", [0] * 10)

    class EmptyDecoder:
        def to_wav(self, source: Path, target: Path, rate: int, channels: int) -> None:
            target.write_bytes(b"")

    with pytest.raises(ConversionError):
        WavCache(tmp_path / "cache", 48000, decoder=EmptyDecoder()).wav_for(
            Track("a", "a.wav", "a", "", "", 1.0), root
        )
    assert not list((tmp_path / "cache").rglob("*.wav"))


def test_load_mono_reads_through_the_given_decoder(tmp_path: Path) -> None:
    fake = FakeDecoder(frames=2205)

    data = load_mono(tmp_path / "brano.mp3", 22050, decoder=fake)

    assert fake.calls[0][2:] == (22050, 1)
    assert data.dtype == np.float32 and len(data) == 2205


def test_no_decoder_available_gives_a_clear_error(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(decode.sys, "platform", "darwin")
    monkeypatch.setattr(decode.shutil, "which", lambda _name: None)

    with pytest.raises(ConversionError, match="decodificatore"):
        decode.default_decoder()


def available_decoders() -> list[Decoder]:
    found: list[Decoder] = [SoundfileDecoder()]
    return [AfconvertDecoder(), *found] if decode.shutil.which("afconvert") else found


@pytest.mark.parametrize("decoder", available_decoders(), ids=lambda d: type(d).__name__)
def test_every_decoder_keeps_duration_rate_and_channels(tmp_path: Path, decoder: Decoder) -> None:
    """Contratto: il motore lavora al campione, quindi la durata deve restare quella."""
    source = tmp_path / "un-secondo.wav"
    write_wav(source, [1000] * 44100, rate=44100, channels=1)
    target = tmp_path / "out.wav"

    decoder.to_wav(source, target, 48000, 2)

    with wave.open(str(target)) as w:
        assert (w.getnchannels(), w.getframerate(), w.getsampwidth()) == (2, 48000, 2)
        assert abs(w.getnframes() - 48000) <= 64


def test_sound_wav_is_converted_once_and_redone_when_the_file_changes(tmp_path: Path) -> None:
    source = tmp_path / "soundboard" / "Sparo 1.wav"
    write_wav(source, [0] * 10)
    fake = FakeDecoder(frames=24000)
    cache = WavCache(tmp_path / "cache", 48000, decoder=fake)

    first = cache.sound_wav_for(source)
    assert first.parent == tmp_path / "cache" / "48000" / "soundboard"
    assert " " not in first.name
    assert cache.sound_wav_for(source) == first
    assert len(fake.calls) == 1
    assert cache.sound_duration_s(source) == 0.5

    write_wav(source, [0] * 20)
    assert cache.sound_wav_for(source) != first
    assert len(fake.calls) == 2


def test_sound_wav_of_a_missing_file_raises(tmp_path: Path) -> None:
    cache = WavCache(tmp_path / "cache", 48000, decoder=FakeDecoder())

    with pytest.raises(ConversionError):
        cache.sound_wav_for(tmp_path / "manca.wav")


@pytest.mark.parametrize("rate", [44100, 48000])
def test_cache_converts_to_the_rate_of_the_engine_in_a_folder_of_its_own(
    tmp_path: Path, rate: int
) -> None:
    root = tmp_path / "libreria"
    write_wav(root / "a.wav", [0] * 10)
    fake = FakeDecoder()
    track = Track("a", "a.wav", "a", "", "", 1.0)

    wav = WavCache(tmp_path / "cache", rate, decoder=fake).wav_for(track, root)

    assert wav.parent == tmp_path / "cache" / str(rate)
    [(_, _, converted_rate, _)] = fake.calls
    assert converted_rate == rate
    with wave.open(str(wav)) as w:
        assert w.getframerate() == rate


def test_cache_keeps_a_separate_wav_for_each_rate(tmp_path: Path) -> None:
    root = tmp_path / "libreria"
    write_wav(root / "a.wav", [0] * 10)
    fake = FakeDecoder()
    track = Track("a", "a.wav", "a", "", "", 1.0)

    first = WavCache(tmp_path / "cache", 44100, decoder=fake).wav_for(track, root)
    second = WavCache(tmp_path / "cache", 48000, decoder=fake).wav_for(track, root)

    assert first != second and first.exists() and second.exists()
    assert len(fake.calls) == 2  # il WAV a 44,1 kHz non vale per 48 kHz

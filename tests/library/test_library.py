from __future__ import annotations

import array
import json
import math
import os
import shutil
import subprocess
import wave
from pathlib import Path

import pytest
import soundfile
from mutagen.easymp4 import EasyMP4

from lettore.domain.track import Track
from lettore.library.cache import WavCache
from lettore.library.decode import ConversionError
from lettore.library.ids import track_id
from lettore.library.scan import scan_library
from tests.brani_locali import require_local_track

PROJECT_DIR = Path(__file__).resolve().parents[2]
REAL_LIBRARY = PROJECT_DIR / "audio"


def write_wav(path: Path, samples: list[int], rate: int = 44100, channels: int = 1) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with wave.open(str(path), "wb") as w:
        w.setnchannels(channels)
        w.setsampwidth(2)
        w.setframerate(rate)
        w.writeframes(array.array("h", samples).tobytes())


def encode_m4a(source: Path, path: Path) -> None:
    """AAC in M4A: afconvert sul Mac, l'encoder di PyAV su Windows e Linux (in CI)."""
    if shutil.which("afconvert") is not None:
        subprocess.run(["afconvert", "-f", "m4af", "-d", "aac", str(source), str(path)], check=True)
        return
    av = pytest.importorskip("av", reason="serve afconvert o PyAV per creare un M4A")
    data, rate = soundfile.read(source, dtype="int16", always_2d=True)
    layout = "mono" if data.shape[1] == 1 else "stereo"
    with av.open(str(path), "w", format="mp4") as container:
        stream = container.add_stream("aac", rate=rate, layout=layout)
        frame = av.AudioFrame.from_ndarray(data.reshape(1, -1), format="s16", layout=layout)
        frame.rate = rate
        for packet in stream.encode(frame):
            container.mux(packet)
        for packet in stream.encode(None):
            container.mux(packet)


def write_tagged_m4a(path: Path, title: str, artist: str, album: str, seconds: float) -> None:
    source = path.with_suffix(".src.wav")
    write_wav(source, [0] * int(44100 * seconds))
    path.parent.mkdir(parents=True, exist_ok=True)
    encode_m4a(source, path)
    source.unlink()
    tags = EasyMP4(path)
    tags["title"], tags["artist"], tags["album"] = title, artist, album
    tags.save()


@pytest.mark.parametrize(
    ("path", "expected"),
    [
        (
            "Colonna sonora/cd2/04 - Compositore - Titolo del brano.mp3",
            "colonna-sonora-cd2-04-compositore-titolo-del-brano",
        ),
        ("Città/Perché è così.flac", "citta-perche-e-cosi"),
        (
            "Colonna sonora/cd1/09 - Compositore - Колыбельная.mp3",
            "colonna-sonora-cd1-09-compositore-колыбельная",
        ),
        ("  __A -- B__ .wav", "a-b"),
        ("Café.mp3", "cafe"),
    ],
)
def test_track_id_slugs_relative_path(path: str, expected: str) -> None:
    assert track_id(path) == expected


def test_scan_library_reads_tags_and_falls_back_to_filename(tmp_path: Path) -> None:
    write_tagged_m4a(tmp_path / "Album/01 - Uno.m4a", "Primo", "Artista", "Disco", 1.5)
    write_wav(tmp_path / "Album/02 - Senza tag.wav", [0] * 22050)
    (tmp_path / "Album/copertina.jpg").write_bytes(b"\xff\xd8")
    write_wav(tmp_path / "Album/._01 - Uno.m4a", [0] * 10)
    write_wav(tmp_path / ".nascosta/x.wav", [0] * 10)

    tracks = scan_library(tmp_path)

    assert [t.path for t in tracks] == ["Album/01 - Uno.m4a", "Album/02 - Senza tag.wav"]
    first, second = tracks
    assert (first.id, first.title, first.artist, first.album) == (
        "album-01-uno",
        "Primo",
        "Artista",
        "Disco",
    )
    assert first.duration_s == pytest.approx(1.5, abs=0.06)
    assert (second.title, second.artist, second.album) == ("02 - Senza tag", "", "")
    assert second.duration_s == pytest.approx(0.5, abs=0.01)


def test_scan_library_makes_colliding_ids_unique(tmp_path: Path) -> None:
    write_wav(tmp_path / "a.wav", [0] * 100)
    data, rate = soundfile.read(tmp_path / "a.wav", dtype="int16")
    soundfile.write(tmp_path / "a.aif", data, rate, format="AIFF", subtype="PCM_16")
    write_wav(tmp_path / "b.wav", [0] * 100)

    ids = sorted(t.id for t in scan_library(tmp_path))

    assert ids == ["a-aif", "a-wav", "b"]


def test_scan_library_skips_unreadable_audio(tmp_path: Path) -> None:
    (tmp_path / "rotto.mp3").write_bytes(b"non sono un mp3")
    write_wav(tmp_path / "buono.wav", [0] * 100)

    assert [t.path for t in scan_library(tmp_path)] == ["buono.wav"]


def test_scan_real_library_finds_the_two_test_tracks() -> None:
    a, b = require_local_track("a"), require_local_track("b")

    tracks = {t.path: t for t in scan_library(REAL_LIBRARY)}

    first, second = tracks[a.relative], tracks[b.relative]
    assert (first.title, first.artist) == (a.title, a.artist)
    assert first.duration_s == pytest.approx(252.578, abs=0.06)
    assert second.title == b.title
    assert second.duration_s == pytest.approx(228.362, abs=0.06)


def track_for(root: Path, rel: str) -> Track:
    return next(t for t in scan_library(root) if t.path == rel)


def test_wav_for_converts_to_engine_rate_stereo(tmp_path: Path) -> None:
    root, cache = tmp_path / "lib", WavCache(tmp_path / "cache", 48000)
    write_wav(root / "Mono brano.wav", [1000] * 44100, rate=44100, channels=1)

    wav = cache.wav_for(track_for(root, "Mono brano.wav"), root)

    assert wav == tmp_path / "cache" / "48000" / "mono-brano.wav"
    with wave.open(str(wav)) as w:
        assert (w.getnchannels(), w.getframerate(), w.getsampwidth()) == (2, 48000, 2)
        assert abs(w.getnframes() - 48000) <= 64
        frames = array.array("h", w.readframes(100))
    assert frames[50 * 2] == frames[50 * 2 + 1] != 0


def test_wav_for_reuses_cache_until_source_changes(tmp_path: Path) -> None:
    root, cache = tmp_path / "lib", WavCache(tmp_path / "cache", 48000)
    write_wav(root / "a.wav", [0] * 4410)
    track = track_for(root, "a.wav")

    first = cache.wav_for(track, root)
    stamp = first.stat().st_mtime_ns
    assert cache.wav_for(track, root).stat().st_mtime_ns == stamp

    write_wav(root / "a.wav", [5] * 8820)
    os.utime(root / "a.wav", ns=(stamp + 10**9, stamp + 10**9))
    with wave.open(str(cache.wav_for(track, root))) as w:
        assert abs(w.getnframes() - 9600) <= 64


def test_wav_for_unreadable_file_raises(tmp_path: Path) -> None:
    root = tmp_path / "lib"
    root.mkdir()
    (root / "rotto.wav").write_bytes(b"RIFF....WAVEboh")
    track = Track("rotto", "rotto.wav", "rotto", "", "", 1.0)

    with pytest.raises(ConversionError):
        WavCache(tmp_path / "cache", 48000).wav_for(track, root)
    assert not list((tmp_path / "cache").rglob("*.wav"))


def test_waveform_for_follows_the_envelope(tmp_path: Path) -> None:
    root, cache = tmp_path / "lib", WavCache(tmp_path / "cache", 48000)
    # 1 s di silenzio, 1 s di sinusoide a metà volume, 1 s a volume pieno
    sine = [math.sin(2 * math.pi * 220 * i / 44100) for i in range(44100)]
    samples = [0] * 44100 + [round(16000 * s) for s in sine] + [round(32000 * s) for s in sine]
    write_wav(root / "onde.wav", samples)
    track = track_for(root, "onde.wav")

    peaks = cache.waveform_for(track, root)

    assert len(peaks) == pytest.approx(300, abs=2)
    assert max(peaks[5:95]) < 0.01
    assert all(0.45 < p < 0.52 for p in peaks[110:190])
    assert all(0.93 < p <= 1.0 for p in peaks[210:290])
    stored = json.loads((tmp_path / "cache" / "48000" / "onde.peaks.json").read_text())
    assert stored["punti_al_secondo"] == 100 and stored["picchi"] == peaks


def test_waveform_resolutions_do_not_overwrite_each_other(tmp_path: Path) -> None:
    root, cache = tmp_path / "lib", WavCache(tmp_path / "cache", 48000)
    write_wav(root / "onde.wav", [0] * 22050 + [20000] * 22050)
    track = track_for(root, "onde.wav")

    coarse = cache.waveform_for(track, root)
    fine = cache.waveform_for(track, root, points_per_second=1000)

    assert len(fine) == pytest.approx(10 * len(coarse), abs=20)
    folder = tmp_path / "cache" / "48000"
    assert json.loads((folder / "onde.peaks.json").read_text())["punti_al_secondo"] == 100
    assert json.loads((folder / "onde.peaks1000.json").read_text())["punti_al_secondo"] == 1000
    assert cache.waveform_for(track, root) == coarse


def test_real_track_converts_and_battle_is_louder_than_stealth(tmp_path: Path) -> None:
    cache = WavCache(tmp_path / "cache", 48000)
    track = track_for(REAL_LIBRARY, require_local_track("a").relative)

    with wave.open(str(cache.wav_for(track, REAL_LIBRARY))) as w:
        assert w.getnframes() / 48000 == pytest.approx(252.578, abs=0.06)
    peaks = cache.waveform_for(track, REAL_LIBRARY)

    def mean(start_s: float, end_s: float) -> float:
        part = peaks[round(start_s * 100) : round(end_s * 100)]
        return sum(part) / len(part)

    stealth, battle = mean(17.651, 53.206), mean(88.762, 239.873)  # battute 7-22 e 39-106
    assert battle > 1.5 * stealth

"""Il suono del clic: parte sul campione del battito, l'uno è più acuto, acceso e volume."""

from __future__ import annotations

import array
from pathlib import Path

import pytest

from tests.engine.conftest import RATE
from tests.engine.pdharness import Render, assert_silent, render, write_sine_wav

MS = RATE // 1000
GRID = "griglia 0 4800 24000 4"  # battiti a 4800 + k·6000 campioni: 200, 325, 450 ms…
BEATS_MS = [200 + 125 * k for k in range(8)]  # l'uno a 200 e 700 ms
SOUNDS = ("legno", "bip", "hihat")


@pytest.fixture(scope="module")
def silent_wav(tmp_path_factory: pytest.TempPathFactory) -> Path:
    """Brano muto: nell'uscita resta solo il clic."""
    path = tmp_path_factory.mktemp("wav") / "muto.wav"
    write_sine_wav(path, 5 * RATE, RATE, 100.0, 0.0)
    return path


def at(ms: float) -> int:
    return round(ms * MS)


def play(tmp_path: Path, wav: Path, *settings: str, stop_ms: int = 1200) -> Render:
    commands = [(0, f"carica 0 {wav}"), (50, GRID)]
    commands += [(60, s) for s in settings]
    commands.append((100, "suona 0 0 0"))
    return render(tmp_path, commands, stop_ms)


def onset(channel: array.array, near: int) -> int:
    """Primo campione udibile a partire da poco prima di `near`."""
    for i in range(near - 200, near + 400):
        if abs(channel[i]) >= 1:
            return i
    raise AssertionError(f"nessun clic vicino al campione {near}")


def crossings(channel: array.array, start: int, length: int) -> int:
    seg = channel[start : start + length]
    return sum(1 for a, b in zip(seg, seg[1:], strict=False) if (a < 0) != (b < 0))


@pytest.mark.parametrize("sound", SOUNDS)
def test_clic_starts_on_the_beat_sample(tmp_path: Path, silent_wav: Path, sound: str) -> None:
    r = play(tmp_path, silent_wav, "clic acceso 1", "clic volume 1", f"clic suono {sound}")

    assert_silent(r, (0, at(200) - 1))
    for beat_ms in BEATS_MS:
        for channel in (r.left, r.right):
            start = onset(channel, at(beat_ms))
            assert at(beat_ms) <= start <= at(beat_ms) + 8, (sound, beat_ms, start)


@pytest.mark.parametrize("sound", SOUNDS)
def test_clic_one_is_higher_than_the_other_beats(
    tmp_path: Path, silent_wav: Path, sound: str
) -> None:
    r = play(tmp_path, silent_wav, "clic acceso 1", "clic volume 1", f"clic suono {sound}")

    window = at(20)
    one = crossings(r.left, at(200), window)
    other = crossings(r.left, at(325), window)
    assert one > other * 1.2, (sound, one, other)


def test_clic_sounds_differ(tmp_path: Path, silent_wav: Path) -> None:
    peaks = {}
    for sound in SOUNDS:
        r = play(tmp_path, silent_wav, "clic acceso 1", "clic volume 1", f"clic suono {sound}")
        # energia tra 40 e 60 ms dopo un battito: il bip dura, legno e hi-hat sono già spenti
        peaks[sound] = max(abs(v) for v in r.left[at(365) : at(385)])
        rate = crossings(r.left, at(325), at(10))
        peaks[f"{sound}-passaggi"] = rate
    assert peaks["bip"] > 1000 > peaks["legno"] and peaks["hihat"] < 1000, peaks
    # l'hi-hat è rumore acuto: molti più passaggi per lo zero del legno
    assert peaks["hihat-passaggi"] > 3 * peaks["legno-passaggi"], peaks


def test_clic_off_by_default_and_when_turned_off(tmp_path: Path, silent_wav: Path) -> None:
    r = play(tmp_path, silent_wav)
    assert_silent(r, (0, at(1200)))

    r = render(
        tmp_path,
        [
            (0, f"carica 0 {silent_wav}"),
            (50, GRID),
            (60, "clic acceso 1"),
            (100, "suona 0 0 0"),
            (500, "clic acceso 0"),
        ],
        1200,
    )
    assert max(abs(v) for v in r.left[at(200) : at(300)]) > 1000
    assert_silent(r, (at(600), at(1200)))


def test_clic_volume_scales_and_master_mute_silences(tmp_path: Path, silent_wav: Path) -> None:
    loud = play(tmp_path, silent_wav, "clic acceso 1", "clic volume 1", "clic suono bip")
    soft = play(tmp_path, silent_wav, "clic acceso 1", "clic volume 0.25", "clic suono bip")
    muted = play(tmp_path, silent_wav, "clic acceso 1", "clic volume 1", "muto 1")

    window = (at(325), at(375))
    peak_loud = max(abs(v) for v in loud.left[window[0] : window[1]])
    peak_soft = max(abs(v) for v in soft.left[window[0] : window[1]])
    assert abs(peak_soft / peak_loud - 0.25) < 0.02, (peak_loud, peak_soft)
    assert_silent(muted, (at(200), at(1200)))

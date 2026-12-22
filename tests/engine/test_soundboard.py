"""Il bus della soundboard nel motore Pd: slot, voci, loop senza buco, volumi, ducking.

Protocollo in docs/ux/soundboard/specifica.md §5. Pd gira in -batch, senza casse.
"""

from __future__ import annotations

import array
import wave
from pathlib import Path

import pytest

from tests.engine.pdharness import (
    FULL_SCALE,
    MAX_LAG,
    assert_silent,
    lag_in_window,
    render,
    write_position_wav,
)

RATE = 48000
MS = RATE // 1000
GUARD = MAX_LAG + 64
DC = 0.25
DC_UNITS = round(DC * FULL_SCALE)
CROSSFADE = 30 * MS  # incrocio di default sul punto del loop


def at(ms: float) -> int:
    return round(ms * MS)


def write_dc_wav(path: Path, frames: int, value: float = DC) -> None:
    """WAV stereo costante: le somme e i volumi si leggono come livelli."""
    data = array.array("h", [round(value * FULL_SCALE)]) * (2 * frames)
    with wave.open(str(path), "wb") as w:
        w.setnchannels(2)
        w.setsampwidth(2)
        w.setframerate(RATE)
        w.writeframes(data.tobytes())


@pytest.fixture(scope="module")
def position_wav(tmp_path_factory: pytest.TempPathFactory) -> Path:
    """Mezzo secondo che codifica la posizione di ogni campione."""
    path = tmp_path_factory.mktemp("sb") / "posizioni.wav"
    write_position_wav(path, RATE // 2, RATE)
    return path


@pytest.fixture(scope="module")
def dc_wav(tmp_path_factory: pytest.TempPathFactory) -> Path:
    path = tmp_path_factory.mktemp("sb") / "costante.wav"
    write_dc_wav(path, RATE // 2)
    return path


def level(r, window: tuple[int, int]) -> tuple[int, int]:
    """Minimo e massimo del canale sinistro nella finestra."""
    a, b = window
    return min(r.left[a:b]), max(r.left[a:b])


def test_carica_reports_slot_and_frames(tmp_path: Path, position_wav: Path) -> None:
    r = render(tmp_path, [(0, f"sb carica 3 {position_wav}")], 200)

    assert [e.args for e in r.named("sb-caricato")] == [("3", str(RATE // 2))]


def test_carica_missing_file_reports_error(tmp_path: Path) -> None:
    r = render(tmp_path, [(0, "sb carica 5 /non/esiste.wav")], 100, allow_errors=True)

    assert [e.args for e in r.named("sb-errore")] == [("5", "carica")]
    assert r.named("sb-caricato") == []


def test_colpo_plays_the_slot_once_and_reports_the_end(tmp_path: Path, position_wav: Path) -> None:
    r = render(
        tmp_path,
        [(0, f"sb carica 3 {position_wav}"), (100, "sb suona 7 3 1 0 0 42")],
        900,
    )

    assert_silent(r, (0, at(100)))
    lag_in_window(r.positions(), (at(100) + GUARD, at(590)), GUARD)
    assert_silent(r, (at(600) + GUARD, at(900)))
    [fine] = r.named("sb-fine")
    assert fine.args == ("7", "42")  # la generazione torna indietro con la fine
    assert 595 <= fine.time_ms <= 610


def test_two_voices_on_one_slot_overlap(tmp_path: Path, dc_wav: Path) -> None:
    r = render(
        tmp_path,
        [
            (0, f"sb carica 0 {dc_wav}"),
            (100, "sb suona 0 0 1 0 0 1"),
            (300, "sb suona 1 0 1 0 0 2"),
        ],
        1000,
    )

    assert level(r, (at(100) + GUARD, at(300))) == (DC_UNITS, DC_UNITS)
    assert level(r, (at(300) + GUARD, at(600))) == (2 * DC_UNITS, 2 * DC_UNITS)
    assert level(r, (at(600) + GUARD, at(800))) == (DC_UNITS, DC_UNITS)
    assert sorted(e.args for e in r.named("sb-fine")) == [("0", "1"), ("1", "2")]


def test_loop_wraps_without_a_gap(tmp_path: Path, position_wav: Path, dc_wav: Path) -> None:
    """Un giro dura campioni − incrocio; fra un incrocio e l'altro il brano esce dritto."""
    frames = RATE // 2
    period = frames - CROSSFADE
    r = render(
        tmp_path,
        [(0, f"sb carica 0 {position_wav}"), (100, "sb suona 2 0 1 0 1 0")],
        100 + 4 * period // MS,
    )

    pos = r.positions()
    start = at(100)
    lag_in_window(pos, (start + GUARD, start + period), GUARD)
    for k in (1, 2, 3):
        wrap = start + k * period
        a = wrap + CROSSFADE + GUARD
        lag_in_window(pos, (a, start + (k + 1) * period), a - wrap)
    assert r.named("sb-fine") == []

    # stesso loop su un segnale costante: nessun buco né calo durante gli incroci
    d = render(
        tmp_path,
        [(0, f"sb carica 0 {dc_wav}"), (100, "sb suona 2 0 1 0 1 0")],
        100 + 4 * period // MS,
    )
    low, _ = level(d, (start + GUARD, start + 4 * period - GUARD))
    assert low >= 0.99 * DC_UNITS


def test_loop_crossfade_length_is_settable(tmp_path: Path, position_wav: Path) -> None:
    frames = RATE // 2
    crossfade = 100 * MS
    period = frames - crossfade
    r = render(
        tmp_path,
        [
            (0, f"sb carica 0 {position_wav}"),
            (10, "sb dissolvenza-loop 100"),
            (100, "sb suona 0 0 1 0 1 0"),
        ],
        100 + 2 * period // MS,
    )

    wrap = at(100) + period
    a = wrap + crossfade + GUARD
    lag_in_window(r.positions(), (a, at(100) + 2 * period), a - wrap)


def test_volume_voce_and_bus_volume(tmp_path: Path, dc_wav: Path) -> None:
    r = render(
        tmp_path,
        [
            (0, f"sb carica 0 {dc_wav}"),
            (100, "sb suona 0 0 1 0 1 0"),
            (200, "sb volume-voce 0 0.5 0"),
            (300, "sb volume 0.5 0"),
        ],
        400,
    )

    assert level(r, (at(100) + GUARD, at(200))) == (DC_UNITS, DC_UNITS)
    assert level(r, (at(200) + GUARD, at(300))) == (DC_UNITS // 2, DC_UNITS // 2)
    assert level(r, (at(300) + GUARD, at(400))) == (DC_UNITS // 4, DC_UNITS // 4)


def test_fade_in_rises_over_the_given_time(tmp_path: Path, dc_wav: Path) -> None:
    r = render(tmp_path, [(0, f"sb carica 0 {dc_wav}"), (100, "sb suona 0 0 1 200 1 0")], 400)

    _, mid = level(r, (at(190), at(210)))
    assert 0.4 * DC_UNITS < mid < 0.6 * DC_UNITS
    assert level(r, (at(300) + GUARD, at(400))) == (DC_UNITS, DC_UNITS)


def test_sfuma_fades_one_voice_and_reports_the_end(tmp_path: Path, dc_wav: Path) -> None:
    r = render(
        tmp_path,
        [
            (0, f"sb carica 0 {dc_wav}"),
            (100, "sb suona 0 0 1 0 1 1"),
            (100, "sb suona 1 0 1 0 1 2"),
            (300, "sb sfuma 1 200"),
        ],
        800,
    )

    assert level(r, (at(200), at(300))) == (2 * DC_UNITS, 2 * DC_UNITS)
    # dopo l'incrocio del primo giro (570–600 ms), dove i due lettori si sommano
    assert level(r, (at(600) + GUARD, at(800))) == (DC_UNITS, DC_UNITS)
    [fine] = r.named("sb-fine")
    assert fine.args == ("1", "2")
    assert 495 <= fine.time_ms <= 505


def test_sfuma_tutto_silences_every_voice_once(tmp_path: Path, dc_wav: Path) -> None:
    r = render(
        tmp_path,
        [
            (0, f"sb carica 0 {dc_wav}"),
            (100, "sb suona 0 0 1 0 1 1"),
            (100, "sb suona 4 0 1 0 1 2"),
            (300, "sb sfuma-tutto 100"),
            (600, "sb sfuma-tutto 100"),
        ],
        900,
    )

    assert_silent(r, (at(400) + GUARD, at(900)))
    assert sorted(e.args for e in r.named("sb-fine")) == [("0", "1"), ("4", "2")]


def test_restarting_a_busy_voice_reports_no_end(tmp_path: Path, dc_wav: Path) -> None:
    r = render(
        tmp_path,
        [
            (0, f"sb carica 0 {dc_wav}"),
            (100, "sb suona 0 0 1 0 0 1"),
            (300, "sb suona 0 0 0.5 0 0 2"),
        ],
        1000,
    )

    assert level(r, (at(300) + GUARD, at(700))) == (DC_UNITS // 2, DC_UNITS // 2)
    [fine] = r.named("sb-fine")
    assert fine.args == ("0", "2")  # solo la fine della seconda suonata
    assert 795 <= fine.time_ms <= 810


def test_ducking_lowers_only_the_music(tmp_path: Path, dc_wav: Path) -> None:
    """La musica scende sotto il ducking; la soundboard non segue né il ducking né il volume."""
    r = render(
        tmp_path,
        [
            (0, f"carica 0 {dc_wav}"),
            (0, f"sb carica 0 {dc_wav}"),
            (100, "suona 0 0 0"),
            (200, "sb ducking 0.5 0"),
            (300, "sb suona 0 0 1 0 1 0"),
            (400, "volume 0"),
        ],
        500,
    )

    assert level(r, (at(100) + GUARD, at(200))) == (DC_UNITS, DC_UNITS)
    assert level(r, (at(200) + GUARD, at(300))) == (DC_UNITS // 2, DC_UNITS // 2)
    assert level(r, (at(300) + GUARD, at(400))) == (DC_UNITS + DC_UNITS // 2,) * 2
    assert level(r, (at(450) + GUARD, at(500))) == (DC_UNITS, DC_UNITS)


def test_restarting_a_looping_voice_stops_both_readers_and_the_loop(
    tmp_path: Path, dc_wav: Path
) -> None:
    """Dopo il primo giro suona il lettore 1: ripartire deve fermare anche lui e il giro."""
    r = render(
        tmp_path,
        [
            (0, f"sb carica 0 {dc_wav}"),
            (100, "sb suona 0 0 1 0 1 0"),
            (700, "sb suona 0 0 1 0 0 0"),
        ],
        1300,
    )

    assert level(r, (at(700) + GUARD, at(1190))) == (DC_UNITS, DC_UNITS)
    assert_silent(r, (at(1200) + GUARD, at(1300)))


def test_carica_long_file_in_pieces_is_sample_exact(tmp_path: Path) -> None:
    """5 s = tre pezzi da 96000: i confini fra i pezzi non si sentono, l'evento arriva alla fine."""
    frames = 5 * RATE
    wav = tmp_path / "lungo.wav"
    write_position_wav(wav, frames, RATE)
    r = render(tmp_path, [(0, f"sb carica 1 {wav}"), (100, "sb suona 0 1 1 0 0 0")], 5300)

    [caricato] = r.named("sb-caricato")
    assert caricato.args == ("1", str(frames))
    assert 5 <= caricato.time_ms <= 50
    lag_in_window(r.positions(), (at(100) + GUARD, at(5090)), GUARD)
    [fine] = r.named("sb-fine")
    assert 5095 <= fine.time_ms <= 5110


def test_a_new_carica_interrupts_the_one_in_progress(tmp_path: Path, position_wav: Path) -> None:
    lungo = tmp_path / "lungo.wav"
    write_position_wav(lungo, 5 * RATE, RATE)
    r = render(tmp_path, [(0, f"sb carica 1 {lungo}"), (7, f"sb carica 2 {position_wav}")], 200)

    assert [e.args for e in r.named("sb-caricato")] == [("2", str(RATE // 2))]

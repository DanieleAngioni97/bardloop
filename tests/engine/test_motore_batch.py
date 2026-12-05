"""Il motore Pd suonato in modalità -batch: quale campione del brano esce, e quando."""

from __future__ import annotations

from pathlib import Path

import pytest

from tests.engine.conftest import LONG_FRAMES, RATE, SHORT_FRAMES
from tests.engine.pdharness import (
    MAX_LAG,
    MIN_LAG,
    assert_silent,
    lag_in_window,
    max_step,
    render,
    write_sine_wav,
)

# margine dopo un comando o una dissolvenza: il ritardo ammesso più un blocco
GUARD = MAX_LAG + 64
MS = RATE // 1000


def at(ms: float) -> int:
    return round(ms * MS)


def test_carica_wav_reports_frames_and_rate(tmp_path: Path, short_wav: Path) -> None:
    r = render(tmp_path, [(0, f"carica 0 {short_wav}")], 300)

    assert [e.args for e in r.named("caricato")] == [("0", str(SHORT_FRAMES), str(RATE))]


@pytest.mark.parametrize("rate", [48000, 44100])
def test_start_reports_the_rate_pd_really_runs_at(tmp_path: Path, rate: int) -> None:
    r = render(tmp_path, [], 100, rate=rate)

    assert [e.args for e in r.named("frequenza")] == [(str(rate),)]
    assert r.named("frequenza")[0].time_ms == 0


def test_carica_missing_file_reports_error(tmp_path: Path) -> None:
    r = render(tmp_path, [(0, "carica 1 /non/esiste.wav")], 100, allow_errors=True)

    assert [e.args for e in r.named("errore")] == [("1", "carica")]
    assert r.named("caricato") == []


def test_suona_plays_from_position(tmp_path: Path, short_wav: Path) -> None:
    r = render(tmp_path, [(0, f"carica 0 {short_wav}"), (100, "suona 0 48000 0")], 1200)

    pos = r.positions()
    assert_silent(r, (0, at(100)))
    lag_in_window(pos, (at(100) + GUARD, at(1200)), 48000 + GUARD)


def test_suona_long_file_is_sample_exact_near_the_end(tmp_path: Path, long_wav: Path) -> None:
    start = LONG_FRAMES - 400_000  # attraversa il confine tra due pezzi del caricamento
    r = render(tmp_path, [(0, f"carica 0 {long_wav}"), (500, f"suona 0 {start} 0")], 1500)

    assert [e.args for e in r.named("caricato")] == [("0", str(LONG_FRAMES), str(RATE))]
    lag_in_window(r.positions(), (at(500) + GUARD, at(1500)), start + GUARD)


def test_suona_at_44100_follows_engine_rate(tmp_path: Path, short_wav_44100: Path) -> None:
    r = render(
        tmp_path,
        [(0, f"carica 0 {short_wav_44100}"), (100, "suona 0 1000 0")],
        600,
        rate=44100,
    )

    a = round(0.1 * 44100) + GUARD
    lag_in_window(r.positions(), (a, round(0.59 * 44100)), 1000 + GUARD)


def test_loop_repeats_section_with_sample_exact_wraps(tmp_path: Path, short_wav: Path) -> None:
    r = render(
        tmp_path,
        [(0, f"carica 0 {short_wav}"), (50, "loop 0 96000 144000"), (100, "suona 0 96000 0")],
        3300,
    )

    pos = r.positions()
    fade = at(30)
    lags = [lag_in_window(pos, (at(100) + GUARD, at(1100)), 96000 + GUARD)]
    for wrap_ms in (1100, 2100):
        a = at(wrap_ms) + fade + GUARD
        lags.append(lag_in_window(pos, (a, at(wrap_ms + 1000)), 96000 + (a - at(wrap_ms))))
    assert len(set(lags)) == 1, f"il ritardo cambia a ogni giro: {lags}"
    assert [e.args for e in r.named("salto")] == [("0", "144000", "96000")] * 3


def test_loop_point_and_jump_have_no_click(tmp_path: Path) -> None:
    # 100 Hz a metà volume: tra due campioni la sinusoide cambia al massimo di 214 unità
    wav = tmp_path / "seno.wav"
    write_sine_wav(wav, 10 * RATE, RATE, 100.0, 0.5)
    r = render(
        tmp_path,
        [
            (0, f"carica 0 {wav}"),
            (40, "griglia 0 0 12345"),
            # il loop torna indietro di un numero di campioni che non è un multiplo del periodo
            (50, "loop 0 100000 112345"),
            (100, "suona 0 100000 30"),
            (900, "alla-battuta 0 300100 200 300100 312345"),
        ],
        1800,
    )

    assert len(r.named("salto")) >= 4
    for channel in (r.left, r.right):
        assert max_step(channel, (at(100), at(1800) - 1)) <= 260


def test_loop_off_plays_through_loop_end(tmp_path: Path, short_wav: Path) -> None:
    r = render(
        tmp_path,
        [
            (0, f"carica 0 {short_wav}"),
            (50, "loop 0 96000 144000"),
            (100, "suona 0 96000 0"),
            (600, "loop 0 0 0"),
        ],
        1600,
    )

    lag_in_window(r.positions(), (at(100) + GUARD, at(1600)), 96000 + GUARD)
    assert r.named("salto") == []


GRID = "griglia 0 4800 24000"  # prima battuta a 4800, battuta di 24000 campioni (0,5 s)


def test_alla_battuta_jumps_on_next_bar_and_sets_loop(tmp_path: Path, short_wav: Path) -> None:
    r = render(
        tmp_path,
        [
            (0, f"carica 0 {short_wav}"),
            (50, GRID),
            (100, "suona 0 0 0"),
            # alle 710 ms la posizione è 29280: la battuta dopo è a 52800, cioè alle 1200 ms
            (710, "alla-battuta 0 480000 0 480000 528000"),
        ],
        2600,
    )

    pos = r.positions()
    lag_in_window(pos, (at(100) + GUARD, at(1200)), GUARD)
    lag_in_window(pos, (at(1200) + GUARD, at(2200)), 480000 + GUARD)
    lag_in_window(pos, (at(2200) + at(30) + GUARD, at(2600)), 480000 + at(30) + GUARD)
    assert [e.args for e in r.named("attesa")][0] == ("0", "52800")
    assert [e.args for e in r.named("salto")] == [
        ("0", "52800", "480000"),
        ("0", "528000", "480000"),
    ]
    jump = r.named("salto")[0]
    assert abs(jump.time_ms - 1200) < 0.05


def test_alla_battuta_new_request_replaces_pending(tmp_path: Path, short_wav: Path) -> None:
    r = render(
        tmp_path,
        [
            (0, f"carica 0 {short_wav}"),
            (50, GRID),
            (100, "suona 0 0 0"),
            (710, "alla-battuta 0 480000 0 0 0"),
            (720, "alla-battuta 0 240000 0 0 0"),
        ],
        1700,
    )

    lag_in_window(r.positions(), (at(1200) + GUARD, at(1700)), 240000 + GUARD)
    assert [e.args for e in r.named("salto")] == [("0", "52800", "240000")]


def test_annulla_cancels_pending_jump(tmp_path: Path, short_wav: Path) -> None:
    r = render(
        tmp_path,
        [
            (0, f"carica 0 {short_wav}"),
            (50, GRID),
            (100, "suona 0 0 0"),
            (710, "alla-battuta 0 480000 0 0 0"),
            (720, "annulla 0"),
        ],
        1700,
    )

    lag_in_window(r.positions(), (at(100) + GUARD, at(1700)), GUARD)
    assert r.named("salto") == []


def test_alla_battuta_without_grid_jumps_now(tmp_path: Path, short_wav: Path) -> None:
    r = render(
        tmp_path,
        [
            (0, f"carica 0 {short_wav}"),
            (100, "suona 0 0 0"),
            (710, "alla-battuta 0 480000 0 0 0"),
        ],
        1200,
    )

    pos = r.positions()
    lag_in_window(pos, (at(100) + GUARD, at(710)), GUARD)
    lag_in_window(pos, (at(710) + GUARD, at(1200)), 480000 + GUARD)


def test_alla_battuta_on_loop_end_wins_over_loop(tmp_path: Path, short_wav: Path) -> None:
    r = render(
        tmp_path,
        [
            (0, f"carica 0 {short_wav}"),
            (50, "griglia 0 0 24000"),
            (60, "loop 0 0 48000"),
            (100, "suona 0 0 0"),
            # fine del loop e battuta coincidono alle 1100 ms: vince il salto
            (1050, "alla-battuta 0 480000 0 0 0"),
        ],
        1600,
    )

    lag_in_window(r.positions(), (at(1100) + GUARD, at(1600)), 480000 + GUARD)
    assert [e.args for e in r.named("salto")] == [("0", "48000", "480000")]


def test_alla_battuta_with_boundary_waits_for_it_not_the_next_bar(
    tmp_path: Path, short_wav: Path
) -> None:
    r = render(
        tmp_path,
        [
            (0, f"carica 0 {short_wav}"),
            (50, GRID),
            (100, "suona 0 0 0"),
            # battuta dopo a 52800 (1200 ms); confine chiesto: la battuta a 100800 (2200 ms)
            (710, "alla-battuta 0 480000 0 480000 528000 100800"),
        ],
        2700,
    )

    pos = r.positions()
    lag_in_window(pos, (at(100) + GUARD, at(2200)), GUARD)
    lag_in_window(pos, (at(2200) + GUARD, at(2700)), 480000 + GUARD)
    assert [e.args for e in r.named("attesa")][0] == ("0", "100800")
    assert [e.args for e in r.named("salto")] == [("0", "100800", "480000")]
    assert abs(r.named("salto")[0].time_ms - 2200) < 0.05


def test_alla_battuta_with_boundary_waits_for_it_even_without_grid(
    tmp_path: Path, short_wav: Path
) -> None:
    r = render(
        tmp_path,
        [
            (0, f"carica 0 {short_wav}"),
            (100, "suona 0 0 0"),
            (710, "alla-battuta 0 480000 0 0 0 52800"),
        ],
        1700,
    )

    pos = r.positions()
    lag_in_window(pos, (at(100) + GUARD, at(1200)), GUARD)
    lag_in_window(pos, (at(1200) + GUARD, at(1700)), 480000 + GUARD)
    assert [e.args for e in r.named("salto")] == [("0", "52800", "480000")]


def test_alla_battuta_with_boundary_on_loop_end_wins_over_loop(
    tmp_path: Path, short_wav: Path
) -> None:
    r = render(
        tmp_path,
        [
            (0, f"carica 0 {short_wav}"),
            (60, "loop 0 0 96000"),
            (100, "suona 0 0 0"),
            # «a fine giro»: il confine è la fine del loop, alle 2100 ms
            (1050, "alla-battuta 0 480000 0 0 0 96000"),
        ],
        2600,
    )

    lag_in_window(r.positions(), (at(2100) + GUARD, at(2600)), 480000 + GUARD)
    assert [e.args for e in r.named("salto")] == [("0", "96000", "480000")]


def test_alla_battuta_with_boundary_beyond_2_23_samples(tmp_path: Path, long_wav: Path) -> None:
    start, boundary = 9_000_000, 9_048_001  # oltre 2^23, dispari: 1000,02 ms dopo la partenza
    r = render(
        tmp_path,
        [
            (0, f"carica 0 {long_wav}"),
            (500, f"suona 0 {start} 0"),
            (800, f"alla-battuta 0 480000 0 0 0 {boundary}"),
        ],
        2000,
    )

    pos = r.positions()
    lag_in_window(pos, (at(500) + GUARD, at(1500)), start + GUARD)
    lag_in_window(pos, (at(1500) + GUARD, at(2000)), 480000 + GUARD)
    (jump,) = r.named("salto")
    assert abs(int(jump.args[1]) - boundary) <= 1 and jump.args[2] == "480000"
    assert abs(jump.time_ms - (500 + (boundary - start) / MS)) < 0.05


def test_alla_battuta_crossfade_keeps_both_ends_clean(tmp_path: Path, short_wav: Path) -> None:
    r = render(
        tmp_path,
        [
            (0, f"carica 0 {short_wav}"),
            (50, GRID),
            (100, "suona 0 0 0"),
            (710, "alla-battuta 0 480000 1000 0 0"),
        ],
        2600,
    )

    pos = r.positions()
    lag_in_window(pos, (at(100) + GUARD, at(1200)), GUARD)
    a = at(2200) + GUARD
    lag_in_window(pos, (a, at(2600)), 480000 + a - at(1200))


def test_pausa_and_riprendi_resume_from_paused_position(tmp_path: Path, short_wav: Path) -> None:
    r = render(
        tmp_path,
        [
            (0, f"carica 0 {short_wav}"),
            (100, "suona 0 0 0"),
            (600, "pausa 0"),
            (1000, "riprendi 0"),
        ],
        1600,
    )

    pos = r.positions()
    lag_in_window(pos, (at(100) + GUARD, at(600)), GUARD)
    assert_silent(r, (at(700) + GUARD, at(1000)))
    lag_in_window(pos, (at(1050) + GUARD, at(1600)), 24000 + at(50) + GUARD)
    assert r.named("pos"), "nessun evento pos"
    assert all(e.time_ms < 600 + 1 or e.time_ms > 1000 - 1 for e in r.named("pos"))


def test_ferma_fades_out_and_stops(tmp_path: Path, short_wav: Path) -> None:
    r = render(
        tmp_path,
        [(0, f"carica 0 {short_wav}"), (100, "suona 0 0 0"), (600, "ferma 0 200")],
        1400,
    )

    lag_in_window(r.positions(), (at(100) + GUARD, at(600)), GUARD)
    assert_silent(r, (at(850) + GUARD, at(1400)))


def test_fine_reported_at_end_of_track(tmp_path: Path, short_wav: Path) -> None:
    start = SHORT_FRAMES - RATE
    r = render(tmp_path, [(0, f"carica 0 {short_wav}"), (100, f"suona 0 {start} 0")], 1500)

    lag_in_window(r.positions(), (at(100) + GUARD, at(1100) - GUARD), start + GUARD)
    assert_silent(r, (at(1100) + GUARD, at(1500)))
    ends = r.named("fine")
    assert [e.args for e in ends] == [("0",)]
    assert abs(ends[0].time_ms - 1100) < 0.05


def test_short_track_after_long_one_never_plays_the_old_tail(
    tmp_path: Path, short_wav: Path, long_wav: Path
) -> None:
    start = SHORT_FRAMES - RATE
    r = render(
        tmp_path,
        [
            (0, f"carica 0 {long_wav}"),
            (400, f"carica 0 {short_wav}"),
            (500, f"suona 0 {start} 0"),
        ],
        2000,
    )

    lag_in_window(r.positions(), (at(500) + GUARD, at(1500) - GUARD), start + GUARD)
    assert_silent(r, (at(1500) + GUARD, at(2000)))


def test_pos_events_follow_playback(tmp_path: Path, short_wav: Path) -> None:
    r = render(tmp_path, [(0, f"carica 0 {short_wav}"), (100, "suona 0 1000 0")], 1100)

    events = r.named("pos")
    assert 18 <= len(events) <= 21
    for e in events:
        expected = 1000 + (e.time_ms - 100) * MS
        assert e.args[0] == "0"
        assert abs(int(e.args[1]) - expected) <= 1, e


def test_battuta_events_on_grid(tmp_path: Path, short_wav: Path) -> None:
    r = render(tmp_path, [(0, f"carica 0 {short_wav}"), (50, GRID), (100, "suona 0 0 0")], 1800)

    # battute a 4800 + n·24000 campioni: 200, 700, 1200, 1700 ms
    bars = r.named("battuta")
    assert [e.args for e in bars] == [("0", str(n)) for n in range(4)]
    for n, e in enumerate(bars):
        assert abs(e.time_ms - (200 + 500 * n)) < 0.05, e


def test_second_deck_loads_and_crossfades_without_glitch(tmp_path: Path, short_wav: Path) -> None:
    r = render(
        tmp_path,
        [
            (0, f"carica 0 {short_wav}"),
            (100, "suona 0 0 0"),
            (1000, f"carica 1 {short_wav}"),
            (1400, "volume-deck 1 0 0"),
            (1500, "suona 1 600000 0"),
            (1500, "volume-deck 1 1 500"),
            (1500, "volume-deck 0 0 500"),
        ],
        2600,
    )

    pos = r.positions()
    lag_in_window(pos, (at(100) + GUARD, at(1500)), GUARD)
    a = at(2000) + GUARD
    lag_in_window(pos, (a, at(2600)), 600000 + a - at(1500))
    assert [e.args[0] for e in r.named("caricato")] == ["0", "1"]


def test_muto_silences_and_volume_scales(tmp_path: Path, short_wav: Path) -> None:
    r = render(
        tmp_path,
        [
            (0, f"carica 0 {short_wav}"),
            (100, "suona 0 0 0"),
            (500, "muto 1"),
            (800, "muto 0"),
            (1100, "volume 0.5"),
        ],
        1600,
    )

    pos = r.positions()
    assert_silent(r, (at(550) + GUARD, at(800)))
    lag_in_window(pos, (at(850) + GUARD, at(1100)), at(750) + GUARD)
    peak = max(abs(v) for v in r.left[at(1150) + GUARD : at(1600)])
    assert 16300 <= peak <= 16400, peak


def test_track_a_three_states_switch_on_bars(tmp_path: Path, track_a_wav: Path) -> None:
    """Come il prototipo approvato all'ascolto: STEALTH, SCOPERTI, BATTAGLIA alla battuta."""
    from tests.engine.pdharness import read_wav

    first, bar = 2.095 * RATE, 240 / 108 * RATE

    def b(n: int) -> int:
        return round(first + n * bar)

    r = render(
        tmp_path,
        [
            (0, f"carica 0 {track_a_wav}"),
            (400, f"griglia 0 {first} {bar}"),
            (500, f"loop 0 {b(7)} {b(9)}"),
            (500, f"suona 0 {b(7)} 0"),
            (5000, f"alla-battuta 0 {b(9)} 500 {b(9)} {b(11)}"),
            (8000, f"alla-battuta 0 {b(11)} 500 {b(11)} {b(13)}"),
        ],
        11000,
    )
    _, src_l, src_r = read_wav(track_a_wav)

    def tick(n: int) -> int:
        return at(500) + round(n * bar)

    def plays(window: tuple[int, int], src_start: int) -> None:
        a, z = window
        for out, src in ((r.left, src_l), (r.right, src_r)):

            def error(lag: int, out=out, src=src) -> int:
                return sum(abs(out[a + i] - src[src_start - lag + i]) for i in range(256))

            lag = min(range(MIN_LAG, MAX_LAG + 1), key=error)
            worst = max(abs(out[a + i] - src[src_start - lag + i]) for i in range(z - a))
            assert worst <= 4, f"finestra {window}: scarto {worst}, ritardo {lag}"

    m = at(20)
    assert tick(3) > at(5000) > tick(2) and tick(4) > at(8000) > tick(3)
    plays((at(500) + m, tick(2) - m), b(7) + m)  # STEALTH, battute 7-8
    plays((tick(2) + at(30) + m, tick(3) - m), b(7) + at(30) + m)  # loop sulla 7
    plays((tick(3) + at(500) + m, tick(4) - m), b(9) + at(500) + m)  # SCOPERTI
    plays((tick(4) + at(500) + m, at(11000) - m), b(11) + at(500) + m)  # BATTAGLIA


def test_sharp_jump_of_10_ms_has_no_click(tmp_path: Path) -> None:
    # «Netto» nell'editor: il salto sulla battuta con una dissolvenza di 10 ms
    wav = tmp_path / "seno.wav"
    write_sine_wav(wav, 10 * RATE, RATE, 100.0, 0.5)
    r = render(
        tmp_path,
        [
            (0, f"carica 0 {wav}"),
            (40, "griglia 0 0 12345 4"),
            (100, "suona 0 100000 0"),
            (300, "alla-battuta 0 300100 10 0 0"),
        ],
        900,
    )

    assert len(r.named("salto")) == 1
    for channel in (r.left, r.right):
        assert max_step(channel, (at(150), at(900) - 1)) <= 260

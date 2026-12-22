"""Il clic del metronomo: quando il deck batte i battiti, anche nei loop e nei salti."""

from __future__ import annotations

from pathlib import Path

from tests.engine.conftest import RATE
from tests.engine.pdharness import Render, render

MS = RATE // 1000
# un battito arriva al suo campione: 0,05 ms sono poco più di 2 campioni a 48 kHz
TOLERANCE_MS = 0.05


def clicks(r: Render) -> list[tuple[float, bool]]:
    """(tempo in ms, è l'uno) per ogni battito del deck 0."""
    out = []
    for e in r.named("clic"):
        assert e.args[0] == "0", e
        out.append((e.time_ms, e.args[1] == "1"))
    return out


def assert_clicks(r: Render, expected: list[tuple[float, bool]]) -> None:
    got = clicks(r)
    assert [uno for _, uno in got] == [uno for _, uno in expected], (got, expected)
    for (t, _), (want, _) in zip(got, expected, strict=True):
        assert abs(t - want) < TOLERANCE_MS, (got, expected)


def beats(start_ms: float, start_pos: float, first: float, beat: float, n: int, until_ms: float):
    """Battiti attesi da `start_pos` in poi, finché il tempo resta sotto `until_ms`."""
    # primo battito non prima di start_pos, con 2 campioni di tolleranza come il motore
    k = -(-(start_pos - first - 2) // beat)
    out = []
    while True:
        pos = first + k * beat
        t = start_ms + (pos - start_pos) / MS
        if t >= until_ms:
            return out
        out.append((t, k % n == 0))
        k += 1


def test_clic_on_every_beat_with_accent_on_the_one(tmp_path: Path, short_wav: Path) -> None:
    r = render(
        tmp_path,
        [(0, f"carica 0 {short_wav}"), (50, "griglia 0 4800 24000 4"), (100, "suona 0 0 0")],
        1300,
    )

    # battiti a 4800 + k·6000 campioni: 200, 325, 450 ms…, l'uno ogni 4
    assert_clicks(r, beats(100, 0, 4800, 6000, 4, 1300))
    assert clicks(r)[0] == (200.0, True)


def test_clic_before_the_first_bar_counts_back_whole_bars(tmp_path: Path, short_wav: Path) -> None:
    r = render(
        tmp_path,
        [(0, f"carica 0 {short_wav}"), (50, "griglia 0 30000 24000 4"), (100, "suona 0 1000 0")],
        800,
    )

    # 6000 è il battito −4: un uno, come la prima battuta
    assert_clicks(r, beats(100, 1000, 30000, 6000, 4, 800))
    assert clicks(r)[0][1] is True


def test_clic_three_beats_per_bar(tmp_path: Path, short_wav: Path) -> None:
    r = render(
        tmp_path,
        [(0, f"carica 0 {short_wav}"), (50, "griglia 0 0 18000 3"), (100, "suona 0 0 0")],
        1300,
    )

    assert_clicks(r, beats(100, 0, 0, 6000, 3, 1300))


def test_clic_in_loop_beats_once_on_every_wrap(tmp_path: Path, short_wav: Path) -> None:
    r = render(
        tmp_path,
        [
            (0, f"carica 0 {short_wav}"),
            (40, "griglia 0 0 24000 4"),
            (50, "loop 0 0 48000"),
            (100, "suona 0 0 0"),
        ],
        2150,
    )

    # il loop dura 1000 ms: a ogni giro l'uno cade sul punto del loop, una volta sola
    one_turn = beats(100, 0, 0, 6000, 4, 1100)
    expected = one_turn + [(t + 1000, uno) for t, uno in one_turn] + [(2100.0, True)]
    assert_clicks(r, expected)


def test_clic_in_loop_starting_off_beat(tmp_path: Path, short_wav: Path) -> None:
    r = render(
        tmp_path,
        [
            (0, f"carica 0 {short_wav}"),
            (40, "griglia 0 0 24000 4"),
            (50, "loop 0 3000 48000"),
            (100, "suona 0 0 0"),
        ],
        2100,
    )

    # fine del loop a 1100 ms: niente clic lì, il brano riparte da 3000 e batte a 6000
    first_turn = beats(100, 0, 0, 6000, 4, 1100)
    second_turn = beats(1100, 3000, 0, 6000, 4, 1100 + 937.5)
    third = beats(2037.5, 3000, 0, 6000, 4, 2100)
    assert_clicks(r, first_turn + second_turn + third)


def test_clic_follows_a_jump_on_the_bar(tmp_path: Path, short_wav: Path) -> None:
    r = render(
        tmp_path,
        [
            (0, f"carica 0 {short_wav}"),
            (50, "griglia 0 4800 24000 4"),
            (100, "suona 0 0 0"),
            # salto alla battuta di 52800 (1200 ms) verso 480000, che cade a metà di un battito
            (710, "alla-battuta 0 480000 0 0 0"),
        ],
        1800,
    )

    before = beats(100, 0, 4800, 6000, 4, 1200)
    after = beats(1200, 480000, 4800, 6000, 4, 1800)
    assert_clicks(r, before + after)
    assert after[0] == (1300.0, True)


def test_clic_stops_in_pause_and_resumes(tmp_path: Path, short_wav: Path) -> None:
    r = render(
        tmp_path,
        [
            (0, f"carica 0 {short_wav}"),
            (50, "griglia 0 0 24000 4"),
            (100, "suona 0 0 0"),
            (610, "pausa 0"),
            (1000, "riprendi 0"),
        ],
        1500,
    )

    # pausa a 24480: alla ripresa il brano riparte da lì
    assert_clicks(r, beats(100, 0, 0, 6000, 4, 610) + beats(1000, 24480, 0, 6000, 4, 1500))


def test_clic_silent_without_grid(tmp_path: Path, short_wav: Path) -> None:
    r = render(
        tmp_path,
        [
            (0, f"carica 0 {short_wav}"),
            (50, "griglia 0 0 24000 4"),
            (100, "suona 0 0 0"),
            (500, "griglia 0 0 0 0"),
        ],
        1000,
    )

    assert_clicks(r, beats(100, 0, 0, 6000, 4, 500))


def test_clic_exact_beyond_2_23_samples_on_a_real_grid(tmp_path: Path, long_wav: Path) -> None:
    # griglia del brano A: prima battuta a 90,5504 s, 108 BPM
    first, bar, start = 90.5504 * RATE, 240 / 108 * RATE, 9_000_001
    r = render(
        tmp_path,
        [
            (0, f"carica 0 {long_wav}"),
            (500, f"griglia 0 {first} {bar} 4"),
            (600, f"suona 0 {start} 0"),
        ],
        2600,
    )

    assert_clicks(r, beats(600, start, first, bar / 4, 4, 2600))


def test_clic_in_loop_on_a_real_grid_beyond_2_23_samples(tmp_path: Path, long_wav: Path) -> None:
    # loop di due battute sulla griglia del brano A, confini arrotondati al campione
    first, bar = 90.5504 * RATE, 240 / 108 * RATE
    start, end = round(first + 80 * bar), round(first + 82 * bar)
    assert start > 2**23
    turn_ms = (end - start) / MS
    r = render(
        tmp_path,
        [
            (0, f"carica 0 {long_wav}"),
            (500, f"griglia 0 {first} {bar} 4"),
            (550, f"loop 0 {start} {end}"),
            (600, f"suona 0 {start} 0"),
        ],
        600 + round(2 * turn_ms) + 100,
    )

    one_turn = beats(600, start, first, bar / 4, 4, 600 + turn_ms - 0.1)
    assert len(one_turn) == 8
    stop = 600 + 2 * turn_ms + 100
    expected = [(t + n * turn_ms, uno) for n in range(3) for t, uno in one_turn]
    assert_clicks(r, [(t, uno) for t, uno in expected if t < stop])

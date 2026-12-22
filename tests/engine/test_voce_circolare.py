"""La voce circolare legge una tabella di W campioni come un anello, senza errori né click.

Il campione q del brano sta all'indice q mod W: la voce riceve `parti <indice> <ms> <campioni>`
e, finito un giro, riparte da zero. Qui la tabella contiene sempre la stessa finestra, quindi
la posizione che esce è `(partenza + n) mod W`: ogni campione deve essere al suo posto anche
alle giunture tra un giro e l'altro.
"""

from __future__ import annotations

import array
import subprocess
from pathlib import Path

from tests.engine.conftest import RATE
from tests.engine.pdharness import (
    ENGINE_DIR,
    MAX_LAG,
    MIN_LAG,
    _pd_path,
    decode_positions,
    max_step,
    read_float_wav,
    require_pd,
    write_position_wav,
    write_sine_wav,
)

# margine dopo un comando o una dissolvenza: il ritardo ammesso più un blocco
GUARD = MAX_LAG + 64
FADE_MS = 10
T0 = 100  # ms a cui parte la voce
# 24000 campioni sono 50 periodi esatti di un seno a 100 Hz: la giuntura del giro è senza salto
WINDOW = 24000
SINE_HZ = 100.0


def at(ms: float) -> int:
    return round(ms * RATE / 1000)


def circular_patch(wav: Path, window: int, commands: list[tuple[float, str]], stop_ms: int) -> str:
    """Patch di prova: carica `wav` nella tabella `circ`, manda i comandi alla voce, registra."""
    out_wav = wav.parent / "out.wav"
    size = stop_ms * RATE // 1000
    lines = [
        "#N canvas 0 0 700 500 12;",
        f"#X declare -path {_pd_path(ENGINE_DIR)};",
        "#X obj 10 10 voce-circolare~ circ;",  # 0
        "#X obj 10 60 tabwrite~ rec-L;",  # 1
        "#X obj 150 60 tabwrite~ rec-R;",  # 2
        f"#X obj 300 10 table rec-L {size};",  # 3
        f"#X obj 400 10 table rec-R {size};",  # 4
        "#X obj 500 10 soundfiler;",  # 5
        f"#X obj 300 60 table circ-L {window};",  # 6
        f"#X obj 400 60 table circ-R {window};",  # 7
        "#X obj 10 120 loadbang;",  # 8
        "#X obj 10 150 t b b b b;",  # 9
        f"#X msg 300 180 read -resize {_pd_path(wav)} circ-L circ-R;",  # 10
        "#X msg 150 180 \\; pd dsp 1;",  # 11
    ]
    conns = [(0, 0, 1, 0), (0, 1, 2, 0), (8, 0, 9, 0), (9, 3, 10, 0), (10, 0, 5, 0)]
    conns += [(9, 2, 11, 0), (9, 1, 1, 0), (9, 1, 2, 0)]
    for delay_ms, command in [*commands, (stop_ms, "")]:
        n = len(lines) - 2  # le righe canvas e declare non sono oggetti
        lines.append(f"#X obj 500 {100 + n * 10} delay {delay_ms};")
        if command:
            lines.append(f"#X msg 500 {120 + n * 10} {command};")
            conns.append((n + 1, 0, 0, 0))
        else:
            lines.append(
                f"#X msg 500 {120 + n * 10} write -bytes 4 -rate {RATE} "
                f"{_pd_path(out_wav)} rec-L rec-R \\; pd quit;"
            )
            conns.append((n + 1, 0, 5, 0))
        conns += [(9, 0, n, 0), (n, 0, n + 1, 0)]
    lines += [f"#X connect {a} {ao} {b} {bi};" for a, ao, b, bi in conns]
    return "\n".join(lines) + "\n"


def play(
    tmp_path: Path,
    wav: Path,
    window: int,
    commands: list[tuple[float, str]],
    stop_ms: int,
) -> tuple[array.array, array.array]:
    """Suona la voce circolare con Pd in -batch e restituisce i due canali registrati."""
    patch = tmp_path / "circolare.pd"
    patch.write_text(circular_patch(wav, window, commands, stop_ms), newline="\n")
    result = subprocess.run(
        [require_pd(), "-nogui", "-noaudio", "-batch", "-stderr", "-r", str(RATE), str(patch)],
        capture_output=True,
        text=True,
        timeout=120,
        check=False,
    )
    assert "couldn't create" not in result.stderr, result.stderr
    assert "error" not in result.stderr.lower(), result.stderr
    rate, left, right = read_float_wav(wav.parent / "out.wav")
    assert rate == RATE
    return left, right


def assert_circular(
    positions: list[int | None], window: int, start_at: int, expected: int, last: int
) -> int:
    """Da `start_at` a `last` la posizione cresce di uno a ogni campione modulo `window`.

    `expected` è l'indice atteso al campione `start_at`. Le giunture tra i giri sono comprese.
    Restituisce il ritardo in campioni.
    """
    first = positions[start_at]
    assert first is not None, f"campione {start_at}: segnale non pulito"
    lag = (expected - first + window // 2) % window - window // 2
    assert MIN_LAG <= lag <= MAX_LAG, f"atteso {expected}, esce {first}"
    for i in range(start_at, last):
        want = (first + i - start_at) % window
        assert positions[i] == want, f"al campione {i} esce {positions[i]}, atteso {want}"
    return lag


def assert_zero(channels: tuple[array.array, array.array], start: int) -> None:
    for channel in channels:
        assert max(abs(v) for v in channel[start:]) == 0, f"non è silenzio dal campione {start}"


def check_positions(tmp_path: Path, window: int, start: int, count: int) -> int:
    """Suona `count` campioni da `start`: posizione esatta, giunture comprese, poi silenzio."""
    wav = tmp_path / "posizioni.wav"
    write_position_wav(wav, window, RATE)
    stop_ms = T0 + count * 1000 // RATE + 300
    left, right = play(tmp_path, wav, window, [(T0, f"parti {start} {FADE_MS} {count}")], stop_ms)

    pos = decode_positions(left, right)
    a = at(T0 + FADE_MS) + GUARD
    end = at(T0) + count
    assert (start + count) // window >= 1, "la prova deve attraversare almeno una giuntura"
    lag = assert_circular(pos, window, a, (start + a - at(T0)) % window, end - GUARD)
    assert_zero((left, right), end + GUARD)
    return lag


def test_voce_circolare_e_esatta_attraverso_i_giri(tmp_path: Path) -> None:
    # tre giri e mezzo dalla testa della tabella: tre giunture
    count = 3 * WINDOW + WINDOW // 2

    check_positions(tmp_path, WINDOW, 0, count)

    # stessa lettura su un seno liscio: una giuntura sbagliata di un campione è un salto
    wav = tmp_path / "seno.wav"
    write_sine_wav(wav, WINDOW, RATE, SINE_HZ, 0.5)
    stop_ms = T0 + count * 1000 // RATE + 300
    left, right = play(tmp_path, wav, WINDOW, [(T0, f"parti 0 {FADE_MS} {count}")], stop_ms)
    span = (at(T0 + FADE_MS) + GUARD, at(T0) + count - GUARD)
    for channel in (left, right):
        assert max_step(channel, span) <= 260
        assert max(abs(v) for v in channel[span[0] : span[1]]) > 10000


def test_voce_circolare_parte_a_meta_tabella(tmp_path: Path) -> None:
    start = 9000  # né un multiplo di W né di 4096
    check_positions(tmp_path, WINDOW, start, 2 * WINDOW + 5000)


def test_voce_circolare_e_esatta_con_tabella_grande_vicino_alla_fine(tmp_path: Path) -> None:
    # indici oltre un milione: in virgola mobile a 32 bit la risoluzione è un ottavo di campione
    window = 1_200_000
    check_positions(tmp_path, window, window - 30_000, 60_000)


def test_voce_circolare_nuovo_parti_cancella_i_giri_vecchi(tmp_path: Path) -> None:
    wav = tmp_path / "posizioni.wav"
    write_position_wav(wav, WINDOW, RATE)
    second_at, second_start, second_count = 500, 5000, 6000
    left, right = play(
        tmp_path,
        wav,
        WINDOW,
        [
            (T0, f"parti 0 {FADE_MS} {3 * WINDOW}"),
            (second_at, f"parti {second_start} {FADE_MS} {second_count}"),
        ],
        1400,
    )

    pos = decode_positions(left, right)
    a = at(second_at + FADE_MS) + GUARD
    end = at(second_at) + second_count
    assert_circular(pos, WINDOW, a, second_start + a - at(second_at), end - GUARD)
    # i giri e il gradino del primo `parti` non devono riaffiorare dopo la fine del secondo
    assert_zero((left, right), end + GUARD)

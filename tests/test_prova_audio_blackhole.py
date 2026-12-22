"""Tabella e buffer minimo della prova con BlackHole (senza audio)."""

from __future__ import annotations

from scripts.prova_audio_blackhole import Row, format_table, minimum_buffers


def row(rate: int, buffer_ms: int, load: int, events: int, repetition: int = 1) -> Row:
    return Row(rate, buffer_ms, load, repetition, 80.0, 1.5, events, events, 0, 1.0, 0, "", 12)


def test_minimum_buffers_is_the_smallest_buffer_clean_from_there_up() -> None:
    rows = [
        row(48000, 25, 0, 3),
        row(48000, 50, 0, 0),
        row(48000, 80, 0, 0),
        row(48000, 25, 10, 9),
        row(48000, 50, 10, 4),
        row(48000, 80, 10, 0),
        row(44100, 25, 10, 2),
        row(44100, 80, 10, 1),
    ]

    assert minimum_buffers(rows) == {
        (44100, 10): None,
        (48000, 0): 50,
        (48000, 10): 80,
    }


def test_minimum_buffers_ignores_a_clean_small_buffer_below_a_dirty_one() -> None:
    """Un 25 ms pulito per caso sotto un 50 ms con eventi non è un buffer sicuro."""
    rows = [row(48000, 25, 0, 0), row(48000, 50, 0, 2), row(48000, 80, 0, 0)]

    assert minimum_buffers(rows) == {(48000, 0): 80}


def test_minimum_buffers_counts_every_repetition() -> None:
    rows = [row(48000, 50, 0, 0, 1), row(48000, 50, 0, 1, 2), row(48000, 80, 0, 0)]

    assert minimum_buffers(rows) == {(48000, 0): 80}


def test_format_table_has_a_header_and_one_line_per_run() -> None:
    lines = format_table([row(48000, 25, 0, 3)]).splitlines()

    assert lines[0].startswith("| Hz | buffer ms")
    assert len(lines) == 3
    assert lines[2].startswith("| 48000 | 25 | 0 | 1 | 80 |")


def test_format_table_shows_how_much_coreaudiod_grew() -> None:
    """La crescita di coreaudiod in ogni prova: il 2026-12-05 è arrivato a 11,5 GB."""
    lines = format_table([row(48000, 25, 0, 3)]).splitlines()

    assert "coreaudiod MB" in lines[0]
    assert lines[2].endswith("| 12 |")

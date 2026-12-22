"""Il livello di Qualità fissa frequenza e buffer di Pd; i campi avanzati li scavalcano."""

from __future__ import annotations

import pytest

from lettore.domain.defaults import (
    AUDIO_RATES,
    DEFAULT_QUALITY,
    QUALITY_LEVELS,
    WINDOW_MIN_PIECES,
    WINDOW_PIECE_SAMPLES,
    Defaults,
    resolve_audio,
    resolve_window_pieces,
    window_pieces,
)


def test_the_default_level_is_the_most_efficient_one() -> None:
    assert DEFAULT_QUALITY == "bassa"
    assert Defaults().qualita == "bassa"
    assert Defaults().frequenza_hz is None
    assert Defaults().buffer_ms is None


def test_levels_are_in_the_provisional_table() -> None:
    assert {name: (level.rate, level.buffer_ms) for name, level in QUALITY_LEVELS.items()} == {
        "alta": (48000, None),
        "normale": (32000, 50),
        "bassa": (22050, 80),
    }


def test_the_new_rates_are_allowed() -> None:
    assert {22050, 32000} <= set(AUDIO_RATES)
    for rate in (22050, 32000):
        assert Defaults(frequenza_hz=rate).frequenza_hz == rate


@pytest.mark.parametrize(
    ("level", "expected"),
    [("alta", (48000, None)), ("normale", (32000, 50)), ("bassa", (22050, 80))],
)
def test_the_level_decides_rate_and_buffer(level: str, expected: tuple[int, int | None]) -> None:
    assert resolve_audio(Defaults(qualita=level)) == expected  # type: ignore[arg-type]


def test_an_explicit_rate_wins_over_the_level() -> None:
    assert resolve_audio(Defaults(qualita="bassa", frequenza_hz=96000)) == (96000, 80)


def test_an_explicit_buffer_wins_over_the_level() -> None:
    assert resolve_audio(Defaults(qualita="normale", buffer_ms=120)) == (32000, 120)
    assert resolve_audio(Defaults(qualita="alta", buffer_ms=25)) == (48000, 25)


def test_rate_and_buffer_are_independent_overrides() -> None:
    defaults = Defaults(qualita="alta", frequenza_hz=44100, buffer_ms=200)

    assert resolve_audio(defaults) == (44100, 200)


@pytest.mark.parametrize(
    ("level", "expected_buffer"), [("alta", None), ("normale", 80), ("bassa", 80)]
)
def test_on_windows_the_level_buffer_never_goes_below_the_floor(
    level: str, expected_buffer: int | None
) -> None:
    resolved = resolve_audio(Defaults(qualita=level), buffer_floor_ms=80)  # type: ignore[arg-type]

    assert resolved[1] == expected_buffer


def test_on_windows_a_level_buffer_above_the_floor_is_kept() -> None:
    assert resolve_audio(Defaults(qualita="bassa"), buffer_floor_ms=60) == (22050, 80)


def test_an_explicit_buffer_is_not_raised_by_the_floor() -> None:
    assert resolve_audio(Defaults(buffer_ms=40), buffer_floor_ms=80) == (22050, 40)


def test_an_unknown_level_is_refused() -> None:
    with pytest.raises(ValueError):
        Defaults(qualita="ultra")  # type: ignore[arg-type]


def test_the_window_of_a_level_is_in_seconds() -> None:
    assert {name: level.window_s for name, level in QUALITY_LEVELS.items()} == {
        "alta": 30,
        "normale": 30,
        "bassa": 20,
    }


@pytest.mark.parametrize(
    ("level", "pieces"),
    [
        ("alta", 15),  # 30 s a 48000 Hz = 1,44 M campioni = 15 pezzi esatti
        ("normale", 10),  # 30 s a 32000 Hz
        ("bassa", 5),  # 20 s a 22050 Hz = 4,59 pezzi, per eccesso
    ],
)
def test_the_level_decides_the_window_in_pieces(level: str, pieces: int) -> None:
    assert resolve_window_pieces(Defaults(qualita=level)) == pieces  # type: ignore[arg-type]


@pytest.mark.parametrize(
    ("rate", "pieces"), [(22050, 7), (32000, 10), (44100, 14), (48000, 15), (96000, 30)]
)
def test_an_explicit_rate_changes_the_pieces_not_the_seconds(rate: int, pieces: int) -> None:
    defaults = Defaults(qualita="alta", frequenza_hz=rate)  # type: ignore[arg-type]

    assert resolve_window_pieces(defaults) == pieces


def test_the_window_in_pieces_covers_at_least_the_seconds_of_the_level() -> None:
    for level in QUALITY_LEVELS.values():
        for rate in AUDIO_RATES:
            samples = window_pieces(level.window_s, rate) * WINDOW_PIECE_SAMPLES
            assert samples >= level.window_s * rate


def test_the_window_is_never_smaller_than_the_engine_minimum() -> None:
    assert WINDOW_MIN_PIECES == 3
    assert window_pieces(1, 22050) == 3
    assert window_pieces(0, 48000) == 3

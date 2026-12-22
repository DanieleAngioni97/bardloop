"""L'analisi delle registrazioni trova buchi e salti, e non inventa eventi su un segnale pulito."""

from __future__ import annotations

from pathlib import Path

import numpy as np
import pytest

from tests.engine.glitches import Analysis, NoSignal, analyse, save_worst

RATE = 48000
FREQ = 480.0  # 100 campioni per periodo
AMPLITUDE = 0.5


def sine(seconds: float, lead_s: float = 2.0, tail_s: float = 2.0) -> np.ndarray:
    """Sinusoide con silenzio prima e dopo, come una registrazione in cui il motore parte tardi."""
    n = np.arange(round(seconds * RATE))
    tone = AMPLITUDE * np.sin(2 * np.pi * FREQ * n / RATE)
    return np.concatenate(
        [np.zeros(round(lead_s * RATE)), tone, np.zeros(round(tail_s * RATE))]
    ).astype(np.float32)


def test_analyse_clean_sine_finds_no_events_and_skips_the_margins() -> None:
    result = analyse(sine(6), RATE)

    assert result.events == 0
    assert result.amplitude == pytest.approx(AMPLITUDE, rel=0.01)
    # 6 s di tono meno un secondo di margine per parte
    assert result.frames == pytest.approx(4 * RATE, abs=RATE // 10)
    assert result.first == pytest.approx(3 * RATE, abs=RATE // 10)


def test_analyse_sine_with_float_noise_finds_no_events() -> None:
    noisy = sine(6) + np.random.default_rng(1).normal(0, 1e-5, 10 * RATE).astype(np.float32)

    assert analyse(noisy, RATE).events == 0


def test_analyse_constant_power_bump_of_a_loop_crossfade_is_not_an_event() -> None:
    """Due voci in fase sommano fino a 1,41 a metà dissolvenza: una gobba, non un click."""
    signal = sine(6)
    start = 5 * RATE
    ramp = np.sin(np.linspace(0, np.pi, 1440))
    signal[start : start + 1440] *= 1 + 0.41 * ramp

    assert analyse(signal, RATE).events == 0


def test_analyse_zero_run_is_one_gap_with_its_length() -> None:
    signal = sine(6)
    at = 5 * RATE
    signal[at : at + 240] = 0  # 5 ms senza audio

    result = analyse(signal, RATE)

    assert [(g.kind, g.length) for g in result.gaps] == [("gap", pytest.approx(240, abs=2))]
    assert result.gaps[0].start == pytest.approx(at, abs=2)
    assert result.jumps == []  # i bordi del buco non contano due volte


def test_analyse_repeated_buffer_gives_a_jump_at_each_seam() -> None:
    """Il buffer ripetuto del ronzio: 20 ms due volte, 9,6 periodi, quindi la fase si spezza."""
    signal = sine(6)
    at = 5 * RATE
    signal[at + 960 : at + 1920] = signal[at : at + 960]

    result = analyse(signal, RATE)

    assert result.gaps == []
    assert [j.start for j in result.jumps] == [
        pytest.approx(at + 960, abs=3),
        pytest.approx(at + 1920, abs=3),
    ]


def test_analyse_three_dropped_samples_are_one_jump() -> None:
    signal = sine(6)
    at = 5 * RATE
    signal = np.delete(signal, [at, at + 1, at + 2])

    result = analyse(signal, RATE)

    assert result.gaps == []
    assert len(result.jumps) == 1
    assert result.jumps[0].start == pytest.approx(at, abs=3)


def test_analyse_events_in_the_margins_are_ignored() -> None:
    signal = sine(6)
    at = round(2.2 * RATE)  # dentro il primo secondo di tono: avvio del motore
    signal[at : at + 240] = 0

    assert analyse(signal, RATE).events == 0


def test_analyse_silence_raises_no_signal() -> None:
    with pytest.raises(NoSignal):
        analyse(np.zeros(RATE, dtype=np.float32), RATE)


def test_worst_puts_the_longest_gap_before_the_strongest_jump() -> None:
    signal = sine(10)
    signal[5 * RATE : 5 * RATE + 100] = 0
    signal[6 * RATE : 6 * RATE + 400] = 0
    signal = np.delete(signal, [7 * RATE, 7 * RATE + 1, 7 * RATE + 2])

    worst = analyse(signal, RATE).worst(2)

    assert [g.kind for g in worst] == ["gap", "gap"]
    assert worst[0].length > worst[1].length


def test_summary_counts_events_and_names_the_longest_gap() -> None:
    signal = sine(6)
    signal[5 * RATE : 5 * RATE + 240] = 0

    text = analyse(signal, RATE).summary()

    assert "1 buchi" in text
    assert "0 salti" in text
    assert "5,0 ms" in text


def test_save_worst_writes_one_csv_per_event_when_matplotlib_is_missing(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setitem(__import__("sys").modules, "matplotlib", None)  # import impossibile
    signal = sine(6)
    signal[5 * RATE : 5 * RATE + 240] = 0
    result: Analysis = analyse(signal, RATE)

    files = save_worst(result, signal, tmp_path, count=3, context=100)

    assert [f.suffix for f in files] == [".csv"]
    rows = files[0].read_text().splitlines()
    assert rows[0] == "sample,time_s,value"
    assert len(rows) - 1 == pytest.approx(100 + 240 + 100, abs=4)  # prima, buco, dopo

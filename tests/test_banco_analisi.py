"""Banco dell'analisi del tempo: stima dell'esponente, tabelle, CSV e un giro su un file breve."""

from __future__ import annotations

import csv
import io
import sys
import wave
from pathlib import Path

import pytest

from scripts.banco_analisi import (
    DEFAULT_CACHE,
    DEFAULT_OUT,
    MIN_FREE_BYTES,
    BenchError,
    check_space,
    csv_text,
    fit_exponent,
    format_table,
    generate_audio,
    main,
    parse_minutes,
    short_name,
    summarize_profile,
)

pytestmark = pytest.mark.skipif(
    sys.platform != "linux", reason="banco di misura: solo Linux (/proc, PipeWire, resource)"
)

SIZES = (60.0, 180.0, 360.0, 720.0)


def test_fit_exponent_linear_times_gives_one() -> None:
    assert fit_exponent(SIZES, [0.01 * n for n in SIZES]) == pytest.approx(1.0, abs=1e-9)


def test_fit_exponent_quadratic_times_gives_two() -> None:
    assert fit_exponent(SIZES, [3e-5 * n**2 for n in SIZES]) == pytest.approx(2.0, abs=1e-9)


def test_fit_exponent_constant_times_gives_zero() -> None:
    assert fit_exponent(SIZES, [0.5] * 4) == pytest.approx(0.0, abs=1e-9)


def test_fit_exponent_with_noise_stays_close() -> None:
    noisy = [0.01 * n * f for n, f in zip(SIZES, (1.05, 0.95, 1.04, 0.98), strict=True)]

    assert fit_exponent(SIZES, noisy) == pytest.approx(1.0, abs=0.1)


def test_fit_exponent_skips_missing_and_non_positive_values() -> None:
    values = [None, 0.0, 0.01 * 360, 0.01 * 720]

    assert fit_exponent(SIZES, values) == pytest.approx(1.0, abs=1e-9)


def test_fit_exponent_with_fewer_than_two_points_is_none() -> None:
    assert fit_exponent((60.0,), [1.0]) is None
    assert fit_exponent(SIZES, [None, None, None, 2.0]) is None
    assert fit_exponent((60.0, 60.0), [1.0, 2.0]) is None  # stessa dimensione: nessuna pendenza


def test_parse_minutes_accepts_decimals_and_ignores_blanks() -> None:
    assert parse_minutes("1, 3,6,0.5,") == (1.0, 3.0, 6.0, 0.5)


def test_format_table_aligns_columns_and_shows_dash_for_missing() -> None:
    text = format_table(["nome", "tempo", "esp."], [["a", 1.234, None], ["lungo", 12.0, 2.0]])

    lines = text.splitlines()
    assert len(lines) == 4  # intestazione, riga di separazione, due righe
    assert len({len(line) for line in lines}) == 1  # tutte alla stessa larghezza
    assert lines[2].split() == ["a", "1.23", "-"]
    assert lines[3].split() == ["lungo", "12.00", "2.00"]


def test_csv_text_round_trips_through_the_csv_reader() -> None:
    text = csv_text(["f", "t"], [["analysis/tempo.py:79(_comb)", 1.5], ["x, y", None]])

    rows = list(csv.reader(io.StringIO(text)))
    assert rows == [["f", "t"], ["analysis/tempo.py:79(_comb)", "1.5"], ["x, y", ""]]


def test_short_name_keeps_the_path_from_the_package() -> None:
    assert (
        short_name("/home/x/src/lettore/analysis/tempo.py", 79, "_comb")
        == "analysis/tempo.py:79(_comb)"
    )
    assert short_name("~", 0, "<built-in method numpy.dot>") == "<built-in method numpy.dot>"
    assert short_name("/usr/lib/numpy/fft/_pocketfft.py", 10, "rfft") == "_pocketfft.py:10(rfft)"


def test_summarize_profile_keeps_package_functions_and_the_heaviest_others() -> None:
    stats = {
        ("/r/src/lettore/analysis/tempo.py", 79, "_comb"): (1, 10, 0.5, 2.0, {}),
        ("/r/src/lettore/analysis/onset.py", 60, "onset_strength"): (1, 2, 0.1, 1.0, {}),
        ("~", 0, "<built-in method numpy.dot>"): (1, 100, 1.5, 1.5, {}),
        ("/r/numpy/x.py", 1, "light"): (1, 100, 0.001, 0.001, {}),
        ("/r/numpy/y.py", 2, "other"): (1, 5, 0.2, 0.2, {}),
    }

    found = summarize_profile(stats, top_others=2)

    assert [f.name for f in found] == [
        "analysis/tempo.py:79(_comb)",
        "analysis/onset.py:60(onset_strength)",
        "<built-in method numpy.dot>",
        "y.py:2(other)",
    ]
    comb = found[0]
    assert (comb.calls, comb.tottime, comb.cumtime) == (10, 0.5, 2.0)


def test_generate_audio_writes_a_wav_of_the_requested_length(tmp_path: Path) -> None:
    target = tmp_path / "dentro" / "ritmo.wav"

    generate_audio(target, seconds=3, bpm=120, seed=1, rate=8000)

    with wave.open(str(target)) as w:
        assert (w.getnchannels(), w.getframerate(), w.getsampwidth()) == (2, 8000, 2)
        assert w.getnframes() == 3 * 8000
    assert not list(target.parent.glob("*.part"))


def test_defaults_are_never_under_tmp() -> None:
    assert Path.home() / ".cache" / "bardloop-bench" / "analisi" == DEFAULT_CACHE
    assert DEFAULT_OUT.parts[-3:] == (".claude", "tmp", "banco-analisi")
    assert "/tmp" not in str(DEFAULT_CACHE)


def test_main_runs_the_analysis_on_short_files_and_saves_csv(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    # la riserva di spazio ha i suoi test (`check_space`); qui non deve dipendere da quanto è
    # libero il disco della macchina (`tmp_path` sta in /tmp, che su Linux può essere in RAM)
    monkeypatch.setattr("scripts.banco_analisi.MIN_FREE_BYTES", 0)
    out, cache = tmp_path / "out", tmp_path / "cache"

    code = main(["--durate", "0.15,0.3", "--cache", str(cache), "--uscita", str(out)])

    assert code == 0
    assert sorted(p.name for p in cache.glob("*.wav"))  # l'audio sta nella cache indicata
    assert (out / ".gitignore").read_text().strip() == "*"
    with (out / "totali.csv").open() as f:
        totals = list(csv.DictReader(f))
    assert [row["minuti"] for row in totals] == ["0.15", "0.3"]
    assert all(float(row["tempo_s"]) > 0 and float(row["picco_mb"]) > 0 for row in totals)
    with (out / "funzioni.csv").open() as f:
        functions = list(csv.DictReader(f))
    names = {row["funzione"] for row in functions}
    assert any(n.startswith("analysis/tempo.py:") and n.endswith("(analyze_file)") for n in names)
    assert any("_comb" in n for n in names)
    shown = capsys.readouterr().out
    assert "analyze_file" in shown and "picco" in shown.lower()


def test_check_space_refuses_when_the_audio_would_leave_less_than_the_reserve() -> None:
    check_space(10**9, MIN_FREE_BYTES + 10**9)  # resta esattamente la riserva: va bene
    with pytest.raises(BenchError, match="riserva"):
        check_space(10**9, MIN_FREE_BYTES + 10**9 - 1)

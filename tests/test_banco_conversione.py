"""Banco della conversione: rapporto, tabella, CSV e una misura vera su un file di 2 secondi."""

from __future__ import annotations

import csv
import sys
import wave
from pathlib import Path

import pytest

from scripts.banco_conversione import (
    MIN_AVAILABLE_BYTES,
    Measure,
    available_bytes,
    check_memory,
    format_table,
    generate_file,
    measure_file,
    measure_in_subprocess,
    seconds_per_minute,
    write_csv,
)

pytestmark = pytest.mark.skipif(
    sys.platform != "linux", reason="banco di misura: solo Linux (/proc, PipeWire, resource)"
)


def measure(name: str = "a.mp3", audio_s: float = 180.0, convert_s: float = 9.0) -> Measure:
    return Measure(
        file=name,
        audio_s=audio_s,
        convert_s=convert_s,
        convert_cpu_s=convert_s * 0.9,
        peaks_s=1.5,
        peaks_cpu_s=1.4,
        base_mb=80.0,
        peak_mb=120.5,
        wav_mb=31.1,
    )


def test_seconds_per_minute_scales_conversion_time_to_one_minute_of_audio() -> None:
    assert seconds_per_minute(9.0, 180.0) == pytest.approx(3.0)
    assert seconds_per_minute(5.0, 30.0) == pytest.approx(10.0)


def test_seconds_per_minute_without_audio_is_zero() -> None:
    assert seconds_per_minute(1.0, 0.0) == 0.0


def test_measure_exposes_both_ratios() -> None:
    row = measure(audio_s=180.0, convert_s=9.0)

    assert row.convert_per_minute == pytest.approx(3.0)
    assert row.peaks_per_minute == pytest.approx(0.5)


def test_format_table_has_one_line_per_file_with_minutes_and_ratio() -> None:
    table = format_table([measure("uno.mp3"), measure("due.mp3", 720.0, 36.0)])

    lines = table.splitlines()
    assert "s/min" in lines[0]
    assert any("uno.mp3" in line and "3:00" in line and "3.00" in line for line in lines)
    assert any("due.mp3" in line and "12:00" in line and "3.00" in line for line in lines)


def test_format_table_with_no_rows_still_has_the_header() -> None:
    assert len(format_table([]).splitlines()) == 1


def test_write_csv_round_trips_the_measures(tmp_path: Path) -> None:
    target = tmp_path / "out" / "risultati.csv"

    write_csv([measure("uno.mp3"), measure("due.mp3", 60.0, 2.0)], target)

    rows = list(csv.DictReader(target.open()))
    assert [row["file"] for row in rows] == ["uno.mp3", "due.mp3"]
    assert float(rows[0]["convert_s"]) == pytest.approx(9.0)
    assert float(rows[1]["convert_s_per_min"]) == pytest.approx(2.0)


def test_available_bytes_reads_mem_available_from_meminfo() -> None:
    text = "MemTotal:       16000000 kB\nMemFree: 100 kB\nMemAvailable:    2048000 kB\n"

    assert available_bytes(text) == 2048000 * 1024


def test_available_bytes_without_the_line_is_none() -> None:
    assert available_bytes("MemTotal: 1 kB\n") is None


def test_check_memory_refuses_below_the_threshold() -> None:
    low = f"MemAvailable: {MIN_AVAILABLE_BYTES // 1024 - 1} kB\n"

    with pytest.raises(SystemExit):
        check_memory(low)


def test_check_memory_accepts_enough_memory_or_no_information() -> None:
    check_memory(f"MemAvailable: {MIN_AVAILABLE_BYTES // 1024} kB\n")
    check_memory(None)


@pytest.fixture(scope="module")
def short_file(tmp_path_factory: pytest.TempPathFactory) -> Path:
    return generate_file(tmp_path_factory.mktemp("libreria") / "breve.mp3", seconds=2.0)


def test_generate_file_writes_a_compressed_file_of_the_asked_length(short_file: Path) -> None:
    import av

    assert short_file.stat().st_size > 0
    with av.open(str(short_file)) as container:
        assert container.duration / av.time_base == pytest.approx(2.0, abs=0.2)


def test_measure_file_converts_and_reports_positive_figures(
    short_file: Path, tmp_path: Path
) -> None:
    result = measure_file(short_file, tmp_path / "cache")

    wavs = list((tmp_path / "cache").rglob("*.wav"))
    assert len(wavs) == 1
    with wave.open(str(wavs[0])) as w:
        assert w.getnframes() / w.getframerate() == pytest.approx(2.0, abs=0.2)
    assert result.file == "breve.mp3"
    assert result.audio_s == pytest.approx(2.0, abs=0.2)
    assert result.convert_s > 0
    assert result.convert_cpu_s > 0
    assert result.peaks_s > 0
    assert result.peak_mb > 0
    assert result.wav_mb > 0


def test_measure_in_subprocess_gives_the_same_kind_of_measure(
    short_file: Path, tmp_path: Path
) -> None:
    result = measure_in_subprocess(short_file, tmp_path / "cache")

    assert result.file == "breve.mp3"
    assert result.convert_s > 0
    assert result.peak_mb >= result.base_mb > 0
    assert result.wav_mb > 0

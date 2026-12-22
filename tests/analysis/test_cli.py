"""`lettore analizza`: bozza di scheda da un brano sintetico di cui si sa tutto."""

from __future__ import annotations

import json
import math
import wave
from pathlib import Path

import numpy as np
import pytest

from lettore.__main__ import main
from lettore.analysis.tempo import analyze_file

RATE = 44100
BPM = 120.0
FIRST_BAR = 0.25


def write_click_track(path: Path) -> None:
    """32 battute a 120 BPM: clic su ogni battito, il "uno" più netto; dalla battuta 16 un
    accordo tenuto 12 dB più forte e clic più fitti."""
    path.parent.mkdir(parents=True, exist_ok=True)
    seconds = FIRST_BAR + 32 * 2.0 + 1.0
    y = np.zeros(int(seconds * RATE), dtype=np.float32)
    rng = np.random.default_rng(1)
    click = rng.standard_normal(int(0.02 * RATE)).astype(np.float32)
    click *= np.exp(-np.arange(len(click)) / (0.004 * RATE)).astype(np.float32)
    beat = 60.0 / BPM
    for bar in range(32):
        loud = bar >= 16
        for k in range(8 if loud else 4):
            t = FIRST_BAR + bar * 2.0 + k * beat / (2 if loud else 1)
            gain = 0.6 if k == 0 else 0.25
            a = int(t * RATE)
            y[a : a + len(click)] += gain * click
    t = np.arange(len(y)) / RATE
    chord = sum(np.sin(2 * math.pi * f * t) for f in (220.0, 277.2, 329.6)) / 3
    level = np.where(t >= FIRST_BAR + 32.0, 0.2, 0.05)
    y += (level * chord).astype(np.float32)
    data = (np.clip(y, -1, 1) * 32767).astype("<i2")
    with wave.open(str(path), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(RATE)
        w.writeframes(data.tobytes())


@pytest.fixture(scope="module")
def library(tmp_path_factory: pytest.TempPathFactory) -> Path:
    root = tmp_path_factory.mktemp("libreria")
    write_click_track(root / "Prove" / "Clic.wav")
    return root


def test_analyze_synthetic_track_finds_tempo_downbeat_and_change(library: Path) -> None:
    analysis = analyze_file(library / "Prove" / "Clic.wav")

    assert analysis.bpm == pytest.approx(BPM, abs=0.1)
    assert analysis.first_bar_s == pytest.approx(FIRST_BAR, abs=0.025)
    assert analysis.downbeat_confidence > 1.05
    assert list(analysis.changes) == [16]


def test_cli_prints_draft_sheet(
    library: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setenv("LETTORE_LIBRERIA", str(library))

    assert main(["analizza", str(library / "Prove" / "Clic.wav")]) == 0

    sheet = json.loads(capsys.readouterr().out)
    assert sheet["file"] == "Prove/Clic.wav"
    assert sheet["griglia"]["marcatori"][0]["bpm"] == pytest.approx(BPM, abs=0.1)
    assert [s["nome"] for s in sheet["sezioni"]] == ["INTRO", "CODA"]


def test_cli_saves_sheet_without_overwriting(
    library: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("LETTORE_LIBRERIA", str(library))
    schede = tmp_path / "schede"
    track = str(library / "Prove" / "Clic.wav")

    assert main(["analizza", track, "--salva", "--schede", str(schede)]) == 0
    saved = schede / "prove-clic.json"
    assert json.loads(saved.read_text())["titolo"] == "Clic"

    saved.write_text("{}")
    assert main(["analizza", track, "--salva", "--schede", str(schede)]) == 1
    assert saved.read_text() == "{}"
    assert main(["analizza", track, "--salva", "--forza", "--schede", str(schede)]) == 0
    assert json.loads(saved.read_text())["titolo"] == "Clic"


def test_cli_rejects_file_outside_library(
    library: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("LETTORE_LIBRERIA", str(library))
    outside = tmp_path / "fuori.wav"
    write_click_track(outside)

    assert main(["analizza", str(outside)]) == 2

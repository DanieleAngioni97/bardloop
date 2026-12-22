"""Caratterizzazione dell'analisi del tempo: l'output completo di `analyze` e della mappa del
tempo su tre brani sintetici deterministici (tempo fisso, tempo che cambia, intro diversa) è
fissato in `golden/` dal codice prima delle ottimizzazioni di tempo e memoria.

Chi tocca `onset.py`, `tempo.py` o `tempo_map.py` per andare più veloce deve lasciare questi
numeri uguali: i valori arrotondati e discreti (battute, sezioni, sospetti, note) esatti; i
valori continui, che nascono da inviluppi in float32, entro un'incertezza di 1e-5 relativa
(l'ordine delle somme in virgola mobile, non il risultato). Per rigenerare i golden, dopo un
cambio voluto dell'analisi (e di `ANALYSIS_VERSION`):
`uv run python -m tests.analysis.test_characterization`.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import numpy as np
import pytest

from lettore.analysis.tempo import (
    COARSE_HOP,
    COARSE_RATE,
    FINE_HOP,
    FINE_RATE,
    _onset_envelope,
    analyze,
    steady_grid,
)
from lettore.analysis.tempo_map import TempoMap, analyze_tempo_map
from lettore.domain.sheet import Grid

GOLDEN = Path(__file__).parent / "golden"
ENV_RTOL, ENV_ATOL = 1e-4, 1e-6  # inviluppo float32: per bin vicini allo zero conta l'atol
VALUE_RTOL = 1e-5  # grandezze float64 derivate dall'inviluppo float32
MASK64 = (1 << 64) - 1


def noise(n: int, seed: int) -> np.ndarray:
    """Rumore bianco uniforme in [-1, 1) da un hash di interi (splitmix64): identico su ogni
    versione di numpy, a differenza dei flussi di `numpy.random`."""
    z = np.arange(n, dtype=np.uint64) + np.uint64((seed * 0x9E3779B97F4A7C15) & MASK64)
    z = (z ^ (z >> np.uint64(30))) * np.uint64(0xBF58476D1CE4E5B9)
    z = (z ^ (z >> np.uint64(27))) * np.uint64(0x94D049BB133111EB)
    z ^= z >> np.uint64(31)
    return 2.0 * (z >> np.uint64(11)).astype(np.float64) / 2.0**53 - 1.0


def beat_times(sections: list[tuple[float, int]], first_s: float) -> list[tuple[float, int]]:
    """Gli istanti dei battiti con il loro posto nella battuta; `sections` è (BPM, battute)."""
    out, when = [], first_s
    for bpm, bars in sections:
        for _ in range(bars):
            for beat in range(4):
                out.append((when, beat))
                when += 60.0 / bpm
    return out


def render(beats: list[tuple[float, int]], rate: int, seconds: float, intro_s: float) -> np.ndarray:
    """Cassa e rullante sui battiti (forti sul primo), charleston sugli ottavi, su un fruscio;
    prima di `intro_s` solo un charleston leggero."""
    y = 0.003 * noise(int(seconds * rate), 1)
    t = np.arange(int(0.25 * rate)) / rate
    kick = np.sin(2 * np.pi * (50 + 90 * np.exp(-t / 0.03)) * t) * np.exp(-t / 0.08)
    snare = noise(len(t), 2) * np.exp(-t / 0.05)
    hat_t = np.arange(int(0.04 * rate)) / rate
    hat = noise(len(hat_t), 3) * np.exp(-hat_t / 0.01)

    def hit(when: float, sound: np.ndarray, gain: float) -> None:
        i = int(round(when * rate))
        part = y[i : i + len(sound)]
        part += gain * sound[: len(part)]

    for i, (when, beat) in enumerate(beats):
        length = (beats[i + 1][0] if i + 1 < len(beats) else when + 0.5) - when
        hit(when, hat, 0.03 if when >= intro_s else 0.01)
        hit(when + length / 2, hat, 0.03 if when >= intro_s else 0.01)
        if when < intro_s:
            continue
        if beat == 0:
            hit(when, kick, 1.0)
            hit(when, snare, 1.0)
        elif beat == 2:
            hit(when, kick, 0.3)
        else:
            hit(when, snare, 0.08)
    return y.astype(np.float32)


# nome -> (sezioni (BPM, battute), primo battito, durata, fine dell'intro)
SONGS: dict[str, tuple[list[tuple[float, int]], float, float, float]] = {
    "steady": ([(120.0, 12)], 0.5, 26.0, 0.0),
    "change": ([(120.0, 8), (132.0, 7)], 0.5, 31.0, 0.0),
    "intro": ([(104.0, 12)], 0.4, 28.0, 4.6),
}


def song(name: str, rate: int) -> np.ndarray:
    sections, first_s, seconds, intro_s = SONGS[name]
    return render(beat_times(sections, first_s), rate, seconds, intro_s)


def tempo_map_summary(found: TempoMap) -> dict[str, object]:
    return {
        "first_bar_s": found.grid.first_bar_s,
        "markers": [[m.bar, m.bpm, m.beats, m.gradual] for m in found.grid.markers],
        "suspects": [[s.start_s, s.end_s, s.kind, s.note] for s in found.suspects],
    }


def snapshot(name: str) -> tuple[dict[str, object], dict[str, np.ndarray]]:
    """Tutto ciò che l'analisi di un brano produce: la parte numerica (JSON) e gli inviluppi."""
    y_coarse, y_fine = song(name, COARSE_RATE), song(name, FINE_RATE)
    analysis = analyze(y_coarse, y_fine)
    reference = steady_grid(analysis)
    whole = analyze_tempo_map(y_coarse, reference)
    data: dict[str, object] = {
        "analysis": {
            "duration_s": analysis.duration_s,
            "bpm": analysis.bpm,
            "first_bar_s": analysis.first_bar_s,
            "beats_per_bar": analysis.beats_per_bar,
            "downbeat_confidence": analysis.downbeat_confidence,
            "bars": [[b.index, b.start_s, b.db, b.onset] for b in analysis.bars],
            "changes": list(analysis.changes),
        },
        "tempo_map": tempo_map_summary(whole),
    }
    if name == "change":  # un tratto da solo: la DP ancorata, con un inviluppo che non è l'intero
        span = analyze_tempo_map(y_coarse, whole.grid, 9.0, 22.0)
        data["tempo_map_span"] = tempo_map_summary(span)
    arrays = {
        "coarse": _onset_envelope(y_coarse, COARSE_RATE, COARSE_HOP),
        "fine": _onset_envelope(y_fine, FINE_RATE, FINE_HOP),
    }
    return data, arrays


def write_golden() -> None:
    GOLDEN.mkdir(exist_ok=True)
    for name in SONGS:
        data, arrays = snapshot(name)
        (GOLDEN / f"{name}.json").write_text(json.dumps(data, indent=1) + "\n")
        np.savez_compressed(GOLDEN / f"{name}.npz", **arrays)
        print(f"{name}: {len(arrays['coarse'])} + {len(arrays['fine'])} frame")


def assert_same(found: object, expected: object, path: str = "") -> None:
    """Uguaglianza esatta per interi, testi e booleani; per i float, entro VALUE_RTOL."""
    if isinstance(expected, dict):
        assert isinstance(found, dict) and found.keys() == expected.keys(), path
        for key, value in expected.items():
            assert_same(found[key], value, f"{path}.{key}")
    elif isinstance(expected, list):
        assert isinstance(found, list) and len(found) == len(expected), path
        for i, (a, b) in enumerate(zip(found, expected, strict=True)):
            assert_same(a, b, f"{path}[{i}]")
    elif isinstance(expected, float):
        assert found == pytest.approx(expected, rel=VALUE_RTOL, abs=1e-9), path
    else:
        assert found == expected, path


@pytest.fixture(scope="module", params=sorted(SONGS))
def run(request: pytest.FixtureRequest) -> tuple[str, dict[str, Any], dict[str, np.ndarray]]:
    data, arrays = snapshot(request.param)
    # passa per JSON come il golden: tuple e liste diventano uguali
    return request.param, json.loads(json.dumps(data)), arrays


def test_analysis_and_tempo_map_keep_the_golden_output(
    run: tuple[str, dict[str, Any], dict[str, np.ndarray]],
) -> None:
    name, data, _ = run

    expected = json.loads((GOLDEN / f"{name}.json").read_text())

    assert_same(data, expected)


def test_discrete_results_are_exactly_the_golden_ones(
    run: tuple[str, dict[str, Any], dict[str, np.ndarray]],
) -> None:
    name, data, _ = run
    expected = json.loads((GOLDEN / f"{name}.json").read_text())

    for field in ("first_bar_s", "beats_per_bar", "downbeat_confidence", "changes"):
        assert data["analysis"][field] == expected["analysis"][field], field
    assert [b[:2] for b in data["analysis"]["bars"]] == [
        b[:2] for b in expected["analysis"]["bars"]
    ]
    for key in ("tempo_map", "tempo_map_span"):
        if key not in expected:
            continue
        assert data[key]["first_bar_s"] == expected[key]["first_bar_s"]
        assert data[key]["suspects"] == expected[key]["suspects"]
        assert [[m[0], m[2], m[3]] for m in data[key]["markers"]] == [
            [m[0], m[2], m[3]] for m in expected[key]["markers"]
        ]


def test_envelopes_keep_the_golden_values(
    run: tuple[str, dict[str, Any], dict[str, np.ndarray]],
) -> None:
    name, _, arrays = run

    with np.load(GOLDEN / f"{name}.npz") as golden:
        for key in ("coarse", "fine"):
            assert arrays[key].shape == golden[key].shape
            np.testing.assert_allclose(
                arrays[key], golden[key], rtol=ENV_RTOL, atol=ENV_ATOL * float(golden[key].max())
            )


def test_every_song_is_a_grid_the_analysis_can_follow() -> None:
    """Il golden ha senso solo se il brano sintetico è davvero un tempo leggibile."""
    for name, bpm in (("steady", 120.0), ("intro", 104.0)):
        analysis = analyze(song(name, COARSE_RATE), song(name, FINE_RATE))

        assert analysis.bpm == pytest.approx(bpm, rel=0.01)
        assert isinstance(steady_grid(analysis), Grid)


if __name__ == "__main__":
    write_golden()

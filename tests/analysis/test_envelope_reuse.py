"""La mappa del tempo su tutto il brano ricalcolava l'inviluppo che `analyze` ha già in mano
(circa il 7 % della mappa): si passa esplicitamente, e il risultato non cambia."""

from __future__ import annotations

from collections.abc import Sequence
from pathlib import Path

import numpy as np
import pytest

from lettore.analysis import tempo, tempo_map
from lettore.analysis.tempo import COARSE_RATE, FINE_RATE, analyze, analyze_with_envelope
from lettore.analysis.tempo_map import analyze_tempo_map, draft_with_tempo_map
from lettore.domain.track import Track
from tests.analysis.test_characterization import song


def grid_of(found: tempo_map.TempoMap) -> tuple[object, ...]:
    return (found.grid.model_dump(), found.suspects)


def test_analyze_with_envelope_returns_the_same_analysis_and_the_coarse_envelope() -> None:
    y_coarse, y_fine = song("steady", COARSE_RATE), song("steady", FINE_RATE)

    analysis, envelope = analyze_with_envelope(y_coarse, y_fine)

    assert analysis == analyze(y_coarse, y_fine)
    assert np.array_equal(envelope, tempo._onset_envelope(y_coarse, COARSE_RATE, tempo.COARSE_HOP))


def test_tempo_map_with_the_envelope_does_not_compute_it_again(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    y_coarse, y_fine = song("change", COARSE_RATE), song("change", FINE_RATE)
    analysis, envelope = analyze_with_envelope(y_coarse, y_fine)
    reference = tempo.steady_grid(analysis)
    expected = analyze_tempo_map(y_coarse, reference)

    def forbidden(*args: object) -> np.ndarray:
        raise AssertionError("inviluppo ricalcolato")

    monkeypatch.setattr(tempo_map, "_onset_envelope", forbidden)

    found = analyze_tempo_map(y_coarse, reference, envelope=envelope)

    assert grid_of(found) == grid_of(expected)


def test_a_span_that_is_not_the_whole_track_still_computes_its_own_envelope() -> None:
    y_coarse, y_fine = song("change", COARSE_RATE), song("change", FINE_RATE)
    analysis, envelope = analyze_with_envelope(y_coarse, y_fine)
    reference = analyze_tempo_map(y_coarse, tempo.steady_grid(analysis)).grid

    alone = analyze_tempo_map(y_coarse, reference, 9.0, 22.0)
    reused = analyze_tempo_map(y_coarse, reference, 9.0, 22.0, envelope=envelope)

    assert grid_of(reused) == grid_of(alone)


def test_draft_with_tempo_map_computes_the_coarse_envelope_once(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    rates: list[int] = []
    real = tempo._onset_envelope

    def counting(y: np.ndarray, rate: int, hop: int, *args: int) -> np.ndarray:
        rates.append(rate)
        return real(y, rate, hop, *args)

    def fake_load(path: Path, rates: Sequence[int]) -> list[np.ndarray]:
        return [song("steady", rate) for rate in rates]

    monkeypatch.setattr(tempo, "_onset_envelope", counting)
    monkeypatch.setattr(tempo_map, "_onset_envelope", counting)
    monkeypatch.setattr(tempo_map, "load_mono_at", fake_load)
    track = Track("t", "steady.wav", "Steady", "A", "B", 26.0)

    sheet, _ = draft_with_tempo_map(track, Path("steady.wav"))

    assert sorted(rates) == [COARSE_RATE, FINE_RATE]
    assert sheet.grid.markers

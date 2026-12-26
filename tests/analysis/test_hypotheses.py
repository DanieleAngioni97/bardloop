"""La bozza da zero «per ipotesi» (m19.9.26): il campione della ricerca sulla griglia, su segnali
sintetici fatti in numpy (cassa, rullante, hi-hat: mai riprodotti). Il critico, la fase sul
battere, il «uno» e la metrica, il righello delle copie, la mappa a tratti dalla coerenza di
fase, e la bozza intera con le sezioni sugli inizi di battuta."""

from __future__ import annotations

from collections.abc import Sequence
from pathlib import Path

import numpy as np
import pytest

from lettore.analysis import hypotheses
from lettore.analysis.audio import load_mono_at
from lettore.analysis.coherence import coherence_candidates
from lettore.analysis.copies import ruler_grid
from lettore.analysis.critic import Signals, score
from lettore.analysis.hypotheses import (
    draft_with_hypotheses,
    hypotheses_grid,
    sections_on_bars,
)
from lettore.analysis.phase import best_phase, downbeat_choice, refine_steady
from lettore.analysis.sections import SectionCue
from lettore.analysis.tempo import FINE_RATE
from lettore.analysis.tempo_map import RATE
from lettore.domain.grid import bar_start_s
from lettore.domain.sheet import Grid, TempoMarker
from lettore.domain.track import Track
from tests.brani_locali import require_local_track

Event = tuple[float, np.ndarray]


def steady(bpm: float, first: float, beats: int = 4) -> Grid:
    return Grid(first_bar_s=first, markers=(TempoMarker(bar=0, bpm=bpm, beats=beats),))


# --- i suoni -------------------------------------------------------------------------------------


def _decay(rate: int, tau: float, length_s: float) -> np.ndarray:
    return np.exp(-np.arange(int(length_s * rate)) / (tau * rate))


def kick(rate: int, gain: float = 0.9) -> np.ndarray:
    """Cassa: un seno che scende da 140 a 50 Hz, 80 ms di decadimento."""
    t = np.arange(int(0.25 * rate)) / rate
    freq = 50.0 + 90.0 * np.exp(-t / 0.02)
    return (gain * _decay(rate, 0.08, 0.25) * np.sin(2 * np.pi * np.cumsum(freq) / rate)).astype(
        np.float32
    )


def snare(rate: int, gain: float = 0.5) -> np.ndarray:
    rng = np.random.default_rng(1)
    t = np.arange(int(0.2 * rate)) / rate
    body = np.sin(2 * np.pi * 190 * t) + rng.normal(0.0, 1.0, len(t))
    return (gain * 0.5 * _decay(rate, 0.05, 0.2) * body).astype(np.float32)


def hat(rate: int, gain: float = 0.3) -> np.ndarray:
    """Hi-hat: rumore passa-alto (differenza seconda) che decade in 15 ms."""
    rng = np.random.default_rng(2)
    noise = np.diff(rng.normal(0.0, 1.0, int(0.08 * rate) + 2), n=2)
    return (gain * 0.5 * _decay(rate, 0.015, 0.08) * noise).astype(np.float32)


def crash(rate: int, gain: float = 0.5) -> np.ndarray:
    rng = np.random.default_rng(3)
    noise = np.diff(rng.normal(0.0, 1.0, int(0.4 * rate) + 1))
    return (gain * 0.5 * _decay(rate, 0.12, 0.4) * noise).astype(np.float32)


def render(events: Sequence[Event], duration_s: float, rate: int) -> np.ndarray:
    rng = np.random.default_rng(0)
    y = rng.normal(0.0, 0.002, int(duration_s * rate)).astype(np.float32)
    for when, sound in events:
        start = round(when * rate)
        if 0 <= start < len(y):
            part = y[start : start + len(sound)]
            part += sound[: len(part)]
    return y


def signals_of(make_events, duration_s: float) -> Signals:
    """`make_events(rate)` dà gli eventi (istante, suono) per quel campionamento."""
    return Signals(
        render(make_events(RATE), duration_s, RATE),
        render(make_events(FINE_RATE), duration_s, FINE_RATE),
    )


# --- i ritmi -------------------------------------------------------------------------------------


def rock_bars(
    grid: Grid,
    bars: range,
    offbeat_hat: float = 0.3,
    onbeat_hat: float = 0.0,
    kicks: tuple[int, ...] = (0, 2),
):  # noqa: ANN201
    """4/4: cassa sui battiti `kicks` (0 = il «uno»), rullante sugli altri, hi-hat sul levare."""

    def events(rate: int) -> list[Event]:
        out: list[Event] = []
        for n in bars:
            start, beat = (
                bar_start_s(grid, n),
                (bar_start_s(grid, n + 1) - bar_start_s(grid, n)) / 4,
            )
            for k in range(4):
                out.append((start + k * beat, kick(rate) if k in kicks else snare(rate)))
                if onbeat_hat:
                    out.append((start + k * beat, hat(rate, onbeat_hat)))
                out.append((start + (k + 0.5) * beat, hat(rate, offbeat_hat)))
        return out

    return events


def waltz_bars(grid: Grid, bars: range):  # noqa: ANN201
    """3/4: sul «uno» cassa e piatto, sul 2 e sul 3 un tocco leggero."""

    def events(rate: int) -> list[Event]:
        out: list[Event] = []
        for n in bars:
            start = bar_start_s(grid, n)
            beat = (bar_start_s(grid, n + 1) - start) / 3
            out += [(start, kick(rate)), (start, crash(rate))]
            out += [(start + k * beat, hat(rate, 0.15)) for k in (1, 2)]
        return out

    return events


def beat_phase_error_s(grid: Grid, true_beat_s: float) -> float:
    """Quanto i battiti di `grid` stanno lontani da quelli veri (sempre al massimo ½ battito)."""
    beat = 60.0 / grid.markers[0].bpm
    off = (grid.first_bar_s - true_beat_s) % beat
    return min(off, beat - off)


# --- il critico ----------------------------------------------------------------------------------


def test_the_critic_prefers_the_true_grid_to_one_shifted_by_half_a_beat() -> None:
    truth = steady(120.0, 0.5)
    signals = signals_of(rock_bars(truth, range(0, 14)), 30.0)

    right = score(signals, truth).total
    shifted = score(signals, steady(120.0, 0.5 + 0.25)).total
    slower = score(signals, steady(112.0, 0.5)).total

    assert right > shifted + 0.5
    assert right > slower + 0.5


# --- fase sul battere ----------------------------------------------------------------------------


def test_the_phase_goes_to_the_kick_when_the_offbeat_hats_are_louder() -> None:
    """Gli hi-hat sul levare sono più forti della cassa sul battere: l'inviluppo preferisce il
    levare, la cassa dice il battere."""
    truth = steady(120.0, 0.5)
    signals = signals_of(rock_bars(truth, range(0, 20), offbeat_hat=1.2), 42.0)
    start = steady(120.0, 0.5 + 0.25)  # una griglia che sta sul levare

    phase_only = best_phase(signals, 120.0, start.first_bar_s)
    refined = refine_steady(signals, start, on_kick=True)

    assert beat_phase_error_s(steady(120.0, phase_only), 0.5) > 0.2  # da sola, sbaglia
    assert beat_phase_error_s(refined, 0.5) < 0.015


# --- «uno» e metrica -----------------------------------------------------------------------------


def test_the_downbeat_choice_finds_three_beats_when_the_accent_is_on_the_one() -> None:
    truth = steady(120.0, 0.5, beats=3)
    signals = signals_of(waltz_bars(truth, range(0, 24)), 38.0)

    # i battiti contati da 0 s: il «uno» (0,5 s) è il secondo
    meter, first, _ = downbeat_choice(signals, 120.0, 0.5)

    assert (meter, first) == (3, 1)


def test_the_downbeat_choice_keeps_four_beats_and_finds_the_one() -> None:
    truth = steady(120.0, 0.5)
    events = rock_bars(truth, range(0, 20), offbeat_hat=0.2, kicks=(0,))

    def with_crash(rate: int) -> list[Event]:  # il piatto sul «uno» di ogni battuta
        return [*events(rate), *((bar_start_s(truth, n), crash(rate)) for n in range(0, 20))]

    signals = signals_of(with_crash, 42.0)

    # i battiti contati da 0 s: il «uno» (0,5 s) è il secondo
    meter, first, _ = downbeat_choice(signals, 120.0, 0.5)

    assert (meter, first) == (4, 1)


# --- il righello delle copie ---------------------------------------------------------------------


def test_the_copies_ruler_gives_the_bpm_to_the_thousandth() -> None:
    """40 battute copiate di un loop a 117,347 BPM: la griglia di partenza ha 117,3 (lo 0,04 %
    in meno), il righello delle copie ritrova il tempo vero. Il BPM tondo più vicino che regge le
    distanze misurate (entro 4 ms) vince: 117,35, a 3 millesimi."""
    truth = steady(117.347, 0.5)
    signals = signals_of(rock_bars(truth, range(0, 40)), 85.0)

    found = ruler_grid(signals, steady(117.3, 0.5))

    assert found.markers[0].bpm == pytest.approx(117.347, abs=0.005)
    assert beat_phase_error_s(found, 0.5) < 0.01


# --- la mappa a tratti ---------------------------------------------------------------------------


def tempo_change_grid() -> Grid:
    """100 BPM per 20 battute, poi 120 BPM: cambio netto su una battuta."""
    return Grid(
        first_bar_s=0.5,
        markers=(
            TempoMarker(bar=0, bpm=100.0, beats=4),
            TempoMarker(bar=20, bpm=120.0, beats=4),
        ),
    )


def tempo_change_signals() -> Signals:
    truth = tempo_change_grid()
    return signals_of(rock_bars(truth, range(0, 46)), bar_start_s(truth, 46))


def test_the_coherence_map_finds_two_tempos_for_a_clean_tempo_change() -> None:
    signals = tempo_change_signals()
    fixed = steady(104.0, 0.5)

    candidates = dict(coherence_candidates(signals, steady(104.0, 0.5), fixed))

    maps = [g for name, g in candidates.items() if name != "fisso"]
    assert any(len(g.markers) >= 2 for g in maps), candidates
    best = max(maps, key=lambda g: len(g.markers))
    assert best.markers[0].bpm == pytest.approx(100.0, abs=0.5)
    assert any(m.bpm == pytest.approx(120.0, abs=0.5) for m in best.markers[1:])


def test_the_hypotheses_grid_follows_a_tempo_change_and_the_map_beats_a_fixed_tempo() -> None:
    truth = tempo_change_grid()
    signals = tempo_change_signals()

    grid, _ = hypotheses_grid(signals.y, signals.y_fine)

    tempos = {round(m.bpm) for m in grid.markers}
    assert {100, 120} <= tempos, grid.markers
    for n in (4, 12, 28, 40):  # gli inizi di battuta cadono sulla musica, prima e dopo il cambio
        beat = 4 * 60.0 / 100.0 if n < 20 else 4 * 60.0 / 120.0
        error = (bar_start_s(grid, n) - bar_start_s(truth, n)) % (beat / 4)
        assert min(error, beat / 4 - error) < 0.02


def test_the_hypotheses_grid_gives_three_beats_for_a_waltz_with_the_accent_on_the_one() -> None:
    truth = steady(120.0, 0.6, beats=3)
    signals = signals_of(waltz_bars(truth, range(0, 26)), 42.0)

    grid, _ = hypotheses_grid(signals.y, signals.y_fine)

    assert grid.markers[0].beats == 3
    assert grid.markers[0].bpm == pytest.approx(120.0, abs=0.5)
    off = (bar_start_s(grid, 0) - 0.6) % 1.5
    assert min(off, 1.5 - off) < 0.02


def test_the_hypotheses_grid_of_a_steady_loop_has_the_ruler_tempo_and_the_kick_phase() -> None:
    truth = steady(117.347, 0.5)
    signals = signals_of(rock_bars(truth, range(0, 40), offbeat_hat=0.3), 85.0)

    grid, _ = hypotheses_grid(signals.y, signals.y_fine)

    assert len(grid.markers) == 1
    assert grid.markers[0].bpm == pytest.approx(117.347, abs=0.005)
    assert beat_phase_error_s(grid, 0.5) < 0.015  # sul battere (cassa), non sul levare (hi-hat)


# --- le sezioni ----------------------------------------------------------------------------------


def test_sections_start_on_the_nearest_bar_of_the_new_grid() -> None:
    grid = steady(120.0, 0.5)  # battuta da 2 s: 0,5 · 2,5 · 4,5 · 6,5 …
    cues = (
        SectionCue(10.9, "energy"),  # tra 10,5 e 12,5: più vicina a 10,5
        SectionCue(11.1, "timbre"),  # stessa battuta: una sezione sola
        SectionCue(20.7, "tempo"),
    )

    sections = sections_on_bars(cues, grid, 60.0)

    assert [s.name for s in sections] == ["INTRO", "A", "CODA"]
    assert [round(s.start_s, 3) for s in sections] == [0.0, 10.5, 20.5]
    assert sections[-1].on_end == "prosegui"


def test_sections_snapped_to_the_start_of_the_track_or_to_its_end_are_dropped() -> None:
    grid = steady(120.0, 0.0)  # battute da 2 s: 0 · 2 · … · 58 · 60

    sections = sections_on_bars((SectionCue(0.2, "energy"), SectionCue(59.9, "energy")), grid, 60.0)

    assert [s.start_s for s in sections] == [0.0]


def test_the_draft_has_the_grid_of_the_hypotheses_and_sections_on_its_bars(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    truth = steady(117.347, 0.5)
    base = rock_bars(truth, range(0, 40))

    def events(rate: int) -> list[Event]:  # dalla battuta 20 entrano gli hi-hat sul battere
        extra = [
            (bar_start_s(truth, n) + k * 60.0 / 117.347, hat(rate, 0.6))
            for n in range(20, 40)
            for k in range(4)
        ]
        return [*base(rate), *extra]

    signals = signals_of(events, 85.0)

    def fake_load(path: Path, rates: Sequence[int]) -> list[np.ndarray]:
        return [signals.y if rate == RATE else signals.y_fine for rate in rates]

    monkeypatch.setattr(hypotheses, "load_mono_at", fake_load)
    track = Track("t", "loop.wav", "Loop", "A", "B", 85.0)

    sheet, suspects = draft_with_hypotheses(track, Path("loop.wav"))

    assert sheet.grid is not None
    assert sheet.grid.markers[0].bpm == pytest.approx(117.347, abs=0.005)
    assert sheet.sections[0].start_s == 0.0
    for section in sheet.sections[1:]:  # ogni inizio di sezione è un inizio di battuta
        bars = [bar_start_s(sheet.grid, n) for n in range(0, 60)]
        assert min(abs(section.start_s - b) for b in bars) < 0.001
    assert sheet.duration_s == 85.0
    assert all(s.kind != "sezione" for s in suspects)


def test_the_draft_keeps_sections_inside_the_track_duration_when_decoding_is_longer(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # un mp3 decodificato può durare qualche ms più dei metadati: una sezione in mezzo non deve
    # rompere la scheda (l'API risponderebbe 500)
    truth = steady(120.0, 1.99)  # battute da 2 s: … 27,99 · 29,99
    signals = signals_of(rock_bars(truth, range(0, 15)), 30.0)

    def fake_load(path: Path, rates: Sequence[int]) -> list[np.ndarray]:
        return [signals.y if rate == RATE else signals.y_fine for rate in rates]

    monkeypatch.setattr(hypotheses, "load_mono_at", fake_load)
    monkeypatch.setattr(hypotheses, "choose_grid", lambda signals, steady_grid: truth)
    monkeypatch.setattr(
        hypotheses,
        "propose_sections",
        lambda *args: (SectionCue(15.9, "energy"), SectionCue(29.5, "energy")),
    )
    track = Track("t", "loop.wav", "Loop", "A", "B", 29.98)

    sheet, _ = draft_with_hypotheses(track, Path("loop.wav"))

    assert [s.start_s for s in sheet.sections] == [0.0, 15.99]
    assert sheet.end_s == 29.98


def test_the_draft_puts_proposed_sections_on_the_bars_of_the_chosen_grid(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    truth = steady(117.347, 0.5)
    signals = signals_of(rock_bars(truth, range(0, 40)), 85.0)

    def fake_load(path: Path, rates: Sequence[int]) -> list[np.ndarray]:
        return [signals.y if rate == RATE else signals.y_fine for rate in rates]

    monkeypatch.setattr(hypotheses, "load_mono_at", fake_load)
    monkeypatch.setattr(
        hypotheses,
        "propose_sections",
        lambda *args: (SectionCue(33.3, "energy"), SectionCue(60.1, "tempo")),
    )
    track = Track("t", "loop.wav", "Loop", "A", "B", 85.0)

    sheet, _ = draft_with_hypotheses(track, Path("loop.wav"))

    assert len(sheet.sections) == 3
    bars = [bar_start_s(sheet.grid, n) for n in range(0, 45)]
    for section in sheet.sections[1:]:
        assert min(abs(section.start_s - b) for b in bars) < 0.001


def test_a_hypothesis_that_breaks_does_not_vote(monkeypatch: pytest.MonkeyPatch) -> None:
    def broken(*args: object) -> Grid:
        raise ValueError("segnale strano")

    monkeypatch.setattr(hypotheses, "ruler_grid", broken)
    monkeypatch.setattr(hypotheses, "coherence_candidates", broken)
    signals = signals_of(rock_bars(steady(120.0, 0.5), range(0, 10)), 22.0)
    start = steady(120.0, 0.5)

    assert hypotheses.choose_grid(signals, start) == start


@pytest.mark.parametrize("duration_s", [0.3, 2.0, 3.5])
def test_short_tracks_still_get_a_grid(duration_s: float) -> None:
    rate_events = rock_bars(steady(120.0, 0.1), range(0, 2))
    signals = signals_of(rate_events, duration_s)

    grid, sections = hypotheses.hypotheses_grid(signals.y, signals.y_fine)

    assert grid.markers[0].bpm > 0
    assert sections[0].start_s == 0.0


# --- brani veri della ricerca, se ci sono ---

REAL = {
    # brano locale (tests/brani-locali.toml): cambio misurato dalla ricerca (BPM prima, BPM dopo, s)
    "e": (180.0, 188.0, 45.5),
    "f": (110.0, 116.0, 78.3),
}


@pytest.mark.parametrize("name", list(REAL))
def test_real_track_tempo_change_is_found_and_sections_sit_on_the_bars(name: str) -> None:
    before, after, when = REAL[name]
    path = require_local_track(name).path
    y, y_fine = load_mono_at(path, (RATE, FINE_RATE))

    grid, sections = hypotheses_grid(y, y_fine)

    assert grid.markers[0].bpm == pytest.approx(before, abs=0.6)
    changed = [m for m in grid.markers if m.bpm == pytest.approx(after, abs=0.6)]
    assert changed, grid.markers
    assert bar_start_s(grid, changed[0].bar) == pytest.approx(when, abs=2.5)
    bars = [bar_start_s(grid, n) for n in range(0, 400)]
    for section in sections[1:]:
        assert min(abs(section.start_s - b) for b in bars) < 0.001

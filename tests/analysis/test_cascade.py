"""Conti della cascata (m19.9.18.2): attacchi, retta dei battiti, raccordi, intro con pre-sezione.
Segnali sintetici e due casi veri (brano W, brano C)."""

from __future__ import annotations

import numpy as np
import pytest

from lettore.analysis.cascade import attack_time, bridge, fit_tempo, intro_with_pickup
from lettore.domain.grid import bar_start_s
from lettore.domain.sheet import Grid, Section, TempoMarker

TOLERANCE_ATTACK_S = 0.003


def burst_signal(
    rate: int, length_s: float, onset_s: float, *, level: float = 0.5, seed: int = 0
) -> np.ndarray:
    """Rumore di fondo e, a `onset_s`, uno scoppio che decade (un colpo di cassa)."""
    rng = np.random.default_rng(seed)
    n = int(length_s * rate)
    y = rng.normal(0.0, 0.01, n).astype(np.float32)
    start = round(onset_s * rate)
    t = np.arange(int(0.3 * rate)) / rate
    y[start : start + len(t)] += (level * np.exp(-t / 0.08) * np.sin(2 * np.pi * 900 * t)).astype(
        np.float32
    )
    return y


@pytest.mark.parametrize("rate", [22050, 48000])
@pytest.mark.parametrize("offset_s", [0.0, 0.04, -0.05])
def test_attack_time_burst_found_within_3ms(rate: int, offset_s: float) -> None:
    onset_s = 3.0137
    y = burst_signal(rate, 6.0, onset_s)
    found = attack_time(y, rate, onset_s + offset_s)
    assert found is not None
    assert abs(found - onset_s) < TOLERANCE_ATTACK_S


def test_attack_time_beyond_2_pow_23_samples() -> None:
    rate = 48000
    onset_s = 8_400_000 / rate + 0.00137  # oltre 2^23 campioni
    y = burst_signal(rate, onset_s + 1.0, onset_s)
    assert len(y) > 2**23
    found = attack_time(y, rate, onset_s + 0.01)
    assert found is not None
    assert abs(found - onset_s) < TOLERANCE_ATTACK_S


def test_attack_time_without_jump_is_none() -> None:
    rng = np.random.default_rng(1)
    y = rng.normal(0.0, 0.05, 48000 * 4).astype(np.float32)
    assert attack_time(y, 48000, 2.0) is None


def test_attack_time_window_outside_signal_is_none() -> None:
    y = burst_signal(22050, 4.0, 0.1)
    assert attack_time(y, 22050, 0.1) is None  # il livello prima esce dal segnale
    assert attack_time(y, 22050, 3.95) is None  # il livello dopo esce dal segnale


def test_attack_time_ignores_a_slow_swell_before_the_burst() -> None:
    """Un'ondata lenta prima dello scoppio non anticipa l'attacco: conta il salto."""
    rate = 48000
    onset_s = 3.0
    y = burst_signal(rate, 6.0, onset_s)
    rise = np.linspace(0.0, 0.02, int(0.08 * rate), dtype=np.float32)
    y[round(onset_s * rate) - len(rise) : round(onset_s * rate)] += rise
    found = attack_time(y, rate, onset_s + 0.02)
    assert found is not None
    assert abs(found - onset_s) < TOLERANCE_ATTACK_S


# Brano W: attacchi misurati a mano su undici battiti sparsi in 8 minuti
WYCTD_BEATS = [80, 208, 336, 464, 528, 720, 784, 864, 992, 1024, 1096]
WYCTD_TIMES = [
    36.943,
    96.027,
    155.103,
    214.174,
    243.696,
    332.316,
    361.852,
    398.792,
    457.868,
    472.622,
    505.867,
]


def test_fit_tempo_where_you_come_to_die_is_130_rounded() -> None:
    fit = fit_tempo(WYCTD_BEATS, WYCTD_TIMES)
    assert fit.bpm == 130.0
    assert fit.rounded
    assert fit.phase_s == pytest.approx(0.0166, abs=0.002)
    assert len(fit.residuals_s) == len(WYCTD_BEATS)
    assert max(abs(r) for r in fit.residuals_s) < 0.015
    assert fit.rms_s < 0.015


def test_fit_tempo_non_integer_bpm_is_kept() -> None:
    beats = list(range(0, 600, 24))
    times = [0.25 + k * 60.0 / 127.4 for k in beats]
    fit = fit_tempo(beats, times)
    assert not fit.rounded
    assert fit.bpm == pytest.approx(127.4, abs=1e-6)
    assert fit.phase_s == pytest.approx(0.25, abs=1e-6)
    assert fit.rms_s < 1e-9


def test_fit_tempo_discards_a_wild_attack() -> None:
    rng = np.random.default_rng(3)
    beats = list(range(0, 480, 16))
    times = [1.0 + k * 60.0 / 113.7 + rng.normal(0, 0.002) for k in beats]
    times[7] += 0.2  # un attacco preso per un altro
    fit = fit_tempo(beats, times)
    assert fit.bpm == pytest.approx(113.7, abs=0.02)
    assert fit.phase_s == pytest.approx(1.0, abs=0.005)
    assert fit.residuals_s[7] == pytest.approx(0.2, abs=0.01)
    assert fit.rms_s < 0.005


def test_fit_tempo_needs_two_beats() -> None:
    with pytest.raises(ValueError):
        fit_tempo([4], [1.0])
    with pytest.raises(ValueError):
        fit_tempo([1, 2, 3], [1.0, 2.0])


def landing_on_grid(start_s: float, markers: tuple[TempoMarker, ...], bars: int) -> float:
    """Dove atterra davvero un raccordo, letto sulla griglia e non con la formula."""
    return bar_start_s(Grid(first_bar_s=start_s, markers=markers), bars)


def test_bridge_crow_needs_two_linear_pieces() -> None:
    """Brano C, confermato a orecchio: nessuna rampa unica atterra, due tratti su due battute sì."""
    start_s, land_s = 76.3604, 80.5704
    found = bridge(start_s, 110.0, land_s, 116.0, 4)
    assert found is not None
    assert found.bars == 2
    assert found.mid_bpm == pytest.approx(115.067, abs=0.01)
    assert [(m.bar, m.gradual) for m in found.markers] == [(0, True), (1, True), (2, False)]
    assert [m.bpm for m in found.markers][::2] == [110.0, 116.0]
    assert all(m.beats == 4 for m in found.markers)
    landed = landing_on_grid(start_s, found.markers, found.bars)
    assert abs(landed - land_s) < 0.001
    assert found.landing_error_s == pytest.approx(landed - land_s, abs=1e-9)


def test_bridge_prefers_a_single_ramp_when_it_lands() -> None:
    start_s = 12.0
    markers = (
        TempoMarker(bar=0, bpm=100.0, beats=4, gradual=True),
        TempoMarker(bar=3, bpm=120.0, beats=4),
    )
    land_s = landing_on_grid(start_s, markers, 3) + 0.003  # entro 5 ms
    found = bridge(start_s, 100.0, land_s, 120.0, 4)
    assert found is not None
    assert found.bars == 3
    assert found.mid_bpm is None
    assert [(m.bar, m.bpm, m.gradual) for m in found.markers] == [
        (0, 100.0, True),
        (3, 120.0, False),
    ]
    assert found.landing_error_s == pytest.approx(-0.003, abs=1e-6)


def test_bridge_uses_the_beats_per_bar() -> None:
    start_s = 5.0
    markers = (
        TempoMarker(bar=0, bpm=90.0, beats=3, gradual=True),
        TempoMarker(bar=2, bpm=96.0, beats=3),
    )
    land_s = landing_on_grid(start_s, markers, 2)
    found = bridge(start_s, 90.0, land_s, 96.0, 3)
    assert found is not None
    assert found.bars == 2
    assert all(m.beats == 3 for m in found.markers)
    assert abs(found.landing_error_s) < 1e-6


def test_bridge_same_tempo_lands_on_whole_bars() -> None:
    found = bridge(10.0, 120.0, 14.0, 120.0, 4)  # due battute esatte a 120
    assert found is not None
    assert found.bars == 2
    assert not any(m.gradual for m in found.markers)
    assert abs(found.landing_error_s) < 1e-9


def test_bridge_same_tempo_with_a_different_phase_is_a_phase_jump() -> None:
    assert bridge(10.0, 120.0, 14.3, 120.0, 4) is None


def test_bridge_unreachable_landing_is_none() -> None:
    assert bridge(76.3604, 110.0, 90.0, 116.0, 4) is None  # troppo lontano
    assert bridge(76.3604, 110.0, 76.0, 116.0, 4) is None  # prima della partenza


def test_intro_with_pickup_starts_on_the_first_bar_with_the_audio_before_as_pre() -> None:
    sections = [Section(name="Intro", start_s=0.0), Section(name="Verse", start_s=30.0)]
    result = intro_with_pickup(sections, 1.75)
    assert (result[0].name, result[0].start_s, result[0].pre_s) == ("Intro", 1.75, 0.0)
    assert result[1] == sections[1]
    assert len(result) == 2


def test_intro_with_pickup_keeps_a_section_that_has_its_own_pre() -> None:
    sections = [Section(name="Intro", start_s=0.5, pre_s=0.2), Section(name="Verse", start_s=30.0)]
    assert intro_with_pickup(sections, 1.75) == tuple(sections)


def test_intro_with_pickup_keeps_a_section_that_starts_on_or_after_the_first_bar() -> None:
    on_bar = [Section(name="Intro", start_s=1.75), Section(name="Verse", start_s=30.0)]
    assert intro_with_pickup(on_bar, 1.75) == tuple(on_bar)
    after = [Section(name="Intro", start_s=4.0)]
    assert intro_with_pickup(after, 1.75) == tuple(after)


def test_intro_with_pickup_without_sections_is_empty() -> None:
    assert intro_with_pickup([], 1.75) == ()

"""Il motore suona dentro BlackHole, un secondo Pd registra, l'analisi conta buchi e salti.

AUDIO VERO (dentro BlackHole 2ch, mai dalle casse): gira solo con `LETTORE_TEST_AUDIO_REALE=1`, una
prova alla volta (lock `audio-blackhole`, lo stesso di `exclusive.py`), mai nella suite normale e
mai in parallelo ad altro lavoro pesante. Si lancia con `make prova-audio-blackhole`.

Le due prove tarano lo strumento prima di fidarsi dei suoi numeri:
- con un buffer grande (500 ms) non ci sono eventi: il registratore non inventa difetti;
- con Pd fermato a forza (SIGSTOP) a buffer piccolo, l'analisi vede un difetto: lo strumento
  sa vederli (la «mutazione voluta» delle prove audio).
"""

from __future__ import annotations

import os
import sys
from collections.abc import Iterator
from pathlib import Path

import pytest

from tests.engine import coreaudio
from tests.engine.blackhole import BlackHole, real_audio_enabled
from tests.engine.blackhole_run import (
    RunSpec,
    audio_lock,
    check_default_output,
    default_output_name,
    find_blackhole,
    run_once,
)
from tests.engine.pdharness import require_pd

pytestmark = pytest.mark.skipif(
    sys.platform != "darwin" or not real_audio_enabled(os.environ),
    reason="audio vero in BlackHole: serve LETTORE_TEST_AUDIO_REALE=1 (solo macOS)",
)


@pytest.fixture(scope="module")
def rig() -> Iterator[tuple[Path, BlackHole]]:
    """Pd e BlackHole, in esclusiva; alla fine rimette la frequenza di BlackHole e controlla
    che l'uscita predefinita sia quella di prima."""
    pd = Path(require_pd())
    default_before = default_output_name()
    with audio_lock():
        blackhole = find_blackhole(pd)
        original_rate = coreaudio.get_rate(blackhole.core_audio_id)
        try:
            yield pd, blackhole
        finally:
            coreaudio.set_rate(blackhole.core_audio_id, original_rate)
            check_default_output(default_before)


def test_a_large_buffer_records_a_clean_tone(rig: tuple[Path, BlackHole], tmp_path: Path) -> None:
    pd, blackhole = rig

    result = run_once(pd, blackhole, RunSpec(rate=48000, buffer_ms=500, seconds=8), tmp_path)

    assert result.analysis.events == 0, result.analysis.summary()
    assert result.analysis.frames > 5 * 48000  # il tono c'è per quasi tutta la prova
    assert result.analysis.amplitude == pytest.approx(0.5, rel=0.1)


def test_a_frozen_engine_shows_up_as_a_gap_or_a_jump(
    rig: tuple[Path, BlackHole], tmp_path: Path
) -> None:
    pd, blackhole = rig

    result = run_once(
        pd, blackhole, RunSpec(rate=48000, buffer_ms=25, seconds=8, freeze_ms=400), tmp_path
    )

    assert result.analysis.events >= 1, result.analysis.summary()

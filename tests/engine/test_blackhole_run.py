"""Gli attrezzi della prova con BlackHole che non toccano l'audio: carico, lock, controlli."""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

from tests.engine import blackhole_run
from tests.engine.blackhole_run import (
    DefaultOutputChanged,
    LockBusy,
    audio_lock,
    check_default_output,
    cpu_load,
    parse_blackhole_users,
    parse_idle_percent,
)
from tests.engine.pdharness import process_is_gone

pytestmark = pytest.mark.skipif(sys.platform == "win32", reason="solo macOS e Linux (fcntl, ps)")


def test_cpu_load_runs_the_requested_workers_and_stops_them_at_the_end() -> None:
    with cpu_load(2) as pids:
        assert len(pids) == 2
        assert not any(process_is_gone(pid) for pid in pids)

    assert all(process_is_gone(pid) for pid in pids)


def test_cpu_load_stops_the_workers_even_when_the_body_fails() -> None:
    seen: list[int] = []

    with pytest.raises(RuntimeError, match="boom"), cpu_load(1) as pids:
        seen += pids
        raise RuntimeError("boom")

    assert seen
    assert all(process_is_gone(pid) for pid in seen)


def test_cpu_load_of_zero_starts_nothing() -> None:
    with cpu_load(0) as pids:
        assert pids == []


def test_audio_lock_refuses_a_second_holder(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("CLAUDE_LOCK_DIR", str(tmp_path))

    with audio_lock(), pytest.raises(LockBusy), audio_lock(timeout=0.1):
        pytest.fail("il secondo lock non doveva essere preso")

    with audio_lock(timeout=0.1):  # rilasciato: ora si prende
        pass


def test_audio_lock_uses_the_same_file_as_exclusive_py(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Chi lancia la prova sotto `exclusive.py audio-blackhole` e chi la lancia da solo si
    escludono a vicenda: stesso file."""
    import fcntl  # solo POSIX: in cima al file romperebbe la raccolta su Windows

    monkeypatch.setenv("CLAUDE_LOCK_DIR", str(tmp_path))
    with open(tmp_path / "audio-blackhole.lock", "a") as other:
        fcntl.flock(other, fcntl.LOCK_EX)

        with pytest.raises(LockBusy), audio_lock(timeout=0.1):
            pass


def test_parse_idle_percent_reads_the_cpu_usage_line_of_top() -> None:
    text = "Processes: 700\nCPU usage: 6.2% user, 9.0% sys, 84.8% idle \nSharedLibs: 1M"

    assert parse_idle_percent(text) == 84.8


def test_parse_idle_percent_without_the_line_is_none() -> None:
    assert parse_idle_percent("niente") is None


def test_check_default_output_accepts_the_same_output(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(blackhole_run, "default_output_name", lambda: "Altoparlanti")

    check_default_output("Altoparlanti")


def test_check_default_output_refuses_a_changed_output(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(blackhole_run, "default_output_name", lambda: "Cuffie")

    with pytest.raises(DefaultOutputChanged):
        check_default_output("Altoparlanti")


PS_OUTPUT = """ 101 /opt/pd/bin/pd -nogui -noadc -stderr -audiooutdev 1 -r 44100 -audiobuf 25 a.pd
 102 /opt/pd/bin/pd -nogui -noadc -stderr -audiooutdev 2 -r 48000 b.pd
 103 /opt/pd/bin/pd -nogui -noprefs -audioindev 0 -audiooutdev 1 c.pd
 104 /opt/pd/bin/pd -nogui -noaudio d.pd
 105 /opt/pd/bin/pd-watchdog
 106 vim notes-audiooutdev-1.txt
"""


def test_parse_blackhole_users_finds_pd_processes_that_open_the_device() -> None:
    found = parse_blackhole_users(PS_OUTPUT, output=1, input_=0)

    assert sorted(found) == [101, 103]


def test_parse_blackhole_users_ignores_the_given_pids() -> None:
    assert sorted(parse_blackhole_users(PS_OUTPUT, output=1, input_=0, ignore={101})) == [103]

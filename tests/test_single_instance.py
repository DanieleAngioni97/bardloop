"""Istanza unica: il lock esclusivo che impedisce un secondo Pd (e un secondo `stop_orphan`)."""

from __future__ import annotations

import subprocess
import sys
import time
import types
from pathlib import Path

import pytest

from lettore.single_instance import InstanceLock


@pytest.fixture
def lock_path(tmp_path: Path) -> Path:
    return tmp_path / "stato" / "istanza.lock"


def test_first_instance_gets_the_lock_and_creates_the_folder(lock_path: Path) -> None:
    lock = InstanceLock(lock_path)

    assert lock.acquire()
    assert lock_path.exists()
    lock.release()


def test_second_instance_does_not_get_the_lock_while_the_first_runs(lock_path: Path) -> None:
    first, second = InstanceLock(lock_path), InstanceLock(lock_path)
    assert first.acquire()

    assert not second.acquire()

    first.release()


def test_lock_is_free_again_after_release(lock_path: Path) -> None:
    first, second = InstanceLock(lock_path), InstanceLock(lock_path)
    first.acquire()
    first.release()

    assert second.acquire()

    second.release()


def test_release_without_acquire_is_harmless(lock_path: Path) -> None:
    InstanceLock(lock_path).release()


def test_lock_is_released_when_the_holder_process_dies(lock_path: Path) -> None:
    """Un'app morta male non lascia un lock vecchio: lo rilascia il sistema operativo."""
    holder = subprocess.Popen(
        [
            sys.executable,
            "-c",
            "import sys, time; from pathlib import Path;"
            "from lettore.single_instance import InstanceLock;"
            "lock = InstanceLock(Path(sys.argv[1])); assert lock.acquire();"
            "print('pronto', flush=True); time.sleep(60)",
            str(lock_path),
        ],
        stdout=subprocess.PIPE,
        text=True,
    )
    try:
        assert holder.stdout is not None
        assert holder.stdout.readline().strip() == "pronto"
        probe = InstanceLock(lock_path)
        assert not probe.acquire()
    finally:
        holder.kill()
        holder.wait()

    # Windows scioglie i lock di un processo morto con un ritardo che dipende dal carico
    # (documentazione di LockFileEx): si aspetta qualche secondo, non per sempre
    deadline = time.monotonic() + 5
    while not probe.acquire():
        assert time.monotonic() < deadline, "il lock del processo morto non si scioglie"
        time.sleep(0.05)
    probe.release()


class FakeMsvcrt(types.SimpleNamespace):
    """Il modulo di Windows: tiene il conto dei lock presi, come farebbe il sistema."""

    LK_NBLCK = 2
    LK_UNLCK = 0

    def __init__(self) -> None:
        super().__init__()
        self.calls: list[tuple[int, int]] = []
        self.busy = False

    def locking(self, fd: int, mode: int, nbytes: int) -> None:
        self.calls.append((mode, nbytes))
        if self.busy and mode == self.LK_NBLCK:
            raise OSError(13, "Permission denied")


@pytest.fixture
def windows(monkeypatch: pytest.MonkeyPatch) -> FakeMsvcrt:
    fake = FakeMsvcrt()
    monkeypatch.setattr(sys, "platform", "win32")
    monkeypatch.setitem(sys.modules, "msvcrt", fake)
    monkeypatch.setitem(sys.modules, "fcntl", None)  # su Windows non esiste
    return fake


def test_on_windows_the_lock_is_a_non_blocking_msvcrt_lock(
    lock_path: Path, windows: FakeMsvcrt
) -> None:
    lock = InstanceLock(lock_path)

    assert lock.acquire()
    lock.release()

    assert windows.calls == [(FakeMsvcrt.LK_NBLCK, 1), (FakeMsvcrt.LK_UNLCK, 1)]


def test_on_windows_a_busy_lock_means_another_instance_is_running(
    lock_path: Path, windows: FakeMsvcrt
) -> None:
    windows.busy = True

    assert not InstanceLock(lock_path).acquire()

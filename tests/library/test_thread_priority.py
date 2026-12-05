"""Priorità del thread di una conversione in sottofondo: più bassa su Windows, e riportata
com'era alla fine (i thread di `asyncio.to_thread` si riusano). Qui un `kernel32` finto."""

from __future__ import annotations

import sys
from typing import Any

import pytest

from lettore.library.thread_priority import lowered_thread_priority

PSEUDO_HANDLE = -1  # GetCurrentThread
BELOW_NORMAL = -1


class FakeKernel32:
    def __init__(self, current: int = 0, fail_set: bool = False) -> None:
        self.priority = current
        self.fail_set = fail_set
        self.calls: list[tuple[str, tuple[Any, ...]]] = []

    def GetCurrentThread(self) -> int:  # noqa: N802
        return PSEUDO_HANDLE

    def GetThreadPriority(self, handle: int) -> int:  # noqa: N802
        self.calls.append(("GetThreadPriority", (handle,)))
        return self.priority

    def SetThreadPriority(self, handle: int, priority: int) -> int:  # noqa: N802
        self.calls.append(("SetThreadPriority", (handle, priority)))
        if self.fail_set:
            return 0
        self.priority = priority
        return 1


@pytest.fixture
def windows(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(sys, "platform", "win32")


def test_priority_is_below_normal_inside_and_restored_after(windows: None) -> None:
    kernel32 = FakeKernel32(current=0)

    with lowered_thread_priority(kernel32):
        assert kernel32.priority == BELOW_NORMAL

    assert kernel32.priority == 0


def test_priority_is_restored_when_the_conversion_fails(windows: None) -> None:
    kernel32 = FakeKernel32(current=1)

    with pytest.raises(RuntimeError), lowered_thread_priority(kernel32):
        raise RuntimeError("conversione fallita")

    assert kernel32.priority == 1


def test_priority_that_windows_refuses_does_not_stop_the_conversion(windows: None) -> None:
    kernel32 = FakeKernel32(fail_set=True)
    ran = False

    with lowered_thread_priority(kernel32):
        ran = True

    assert ran
    assert kernel32.priority == 0


def test_priority_is_left_alone_outside_windows(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(sys, "platform", "darwin")
    kernel32 = FakeKernel32()

    with lowered_thread_priority(kernel32):
        pass

    assert kernel32.calls == []


def test_priority_without_kernel32_does_not_stop_the_conversion(
    windows: None, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Un test su Windows finto, con ctypes senza WinDLL (qui macOS o Linux): niente errori."""
    import ctypes

    monkeypatch.delattr(ctypes, "WinDLL", raising=False)
    ran = False

    with lowered_thread_priority():
        ran = True

    assert ran

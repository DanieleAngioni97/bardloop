"""Chi è il processo con quel PID, su Windows, letto con kernel32 invece che con PowerShell:
simulato con un `kernel32` finto. Con Windows vero una prova sul processo di pytest stesso."""

from __future__ import annotations

import ctypes
import os
import sys
import time
from pathlib import Path
from typing import Any

import pytest

from lettore.engine import winproc

HANDLE = 0x3000
FILETIME_UNIX_EPOCH = 116444736000000000  # 1601-01-01 → 1970-01-01, in 100 ns
STILL_ACTIVE = 259


class FakeKernel32:
    """Le cinque funzioni di kernel32 che servono, con la possibilità di farne fallire una."""

    def __init__(
        self,
        image: str = "C:\\Pd\\bin\\pd.exe",
        started: float = 1_700_000_000.0,
        exit_code: int = STILL_ACTIVE,
        fail: str | None = None,
    ) -> None:
        self.image = image
        self.started = started
        self.exit_code = exit_code
        self.fail = fail
        self.calls: list[tuple[str, tuple[Any, ...]]] = []

    def OpenProcess(self, *args: Any) -> int | None:  # noqa: N802
        self.calls.append(("OpenProcess", args))
        return None if self.fail == "open" else HANDLE

    def GetExitCodeProcess(self, handle: int, code: Any) -> int:  # noqa: N802
        self.calls.append(("GetExitCodeProcess", (handle,)))
        code._obj.value = self.exit_code
        return 0 if self.fail == "exit_code" else 1

    def QueryFullProcessImageNameW(  # noqa: N802
        self, handle: int, flags: int, buffer: Any, size: Any
    ) -> int:
        self.calls.append(("QueryFullProcessImageNameW", (handle, flags)))
        if self.fail == "image":
            return 0
        buffer.value = self.image
        size._obj.value = len(self.image)
        return 1

    def GetProcessTimes(  # noqa: N802
        self, handle: int, creation: Any, exited: Any, kernel: Any, user: Any
    ) -> int:
        self.calls.append(("GetProcessTimes", (handle,)))
        if self.fail == "times":
            return 0
        creation._obj.value = int(self.started * 10_000_000) + FILETIME_UNIX_EPOCH
        return 1

    def CloseHandle(self, *args: Any) -> int:  # noqa: N802
        self.calls.append(("CloseHandle", args))
        return 1

    def names(self) -> list[str]:
        return [name for name, _ in self.calls]


@pytest.fixture
def kernel32(monkeypatch: pytest.MonkeyPatch) -> FakeKernel32:
    fake = FakeKernel32()
    monkeypatch.setattr(winproc, "_kernel32", lambda: fake)
    return fake


def test_process_info_gives_the_executable_path_and_the_start_time(
    kernel32: FakeKernel32,
) -> None:
    info = winproc.process_info(4242)

    assert info is not None
    assert info.image == "C:\\Pd\\bin\\pd.exe"
    assert info.started == pytest.approx(1_700_000_000.0)
    assert kernel32.calls[0][1][1:] == (0, 4242)  # senza ereditare l'handle


def test_process_info_asks_only_for_the_limited_query_right_and_closes_the_handle(
    kernel32: FakeKernel32,
) -> None:
    winproc.process_info(4242)

    assert kernel32.calls[0][1][0] == 0x1000  # PROCESS_QUERY_LIMITED_INFORMATION
    assert kernel32.calls[-1] == ("CloseHandle", (HANDLE,))


def test_process_info_of_a_process_that_cannot_be_opened_is_none(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    fake = FakeKernel32(fail="open")
    monkeypatch.setattr(winproc, "_kernel32", lambda: fake)

    assert winproc.process_info(4242) is None
    assert "CloseHandle" not in fake.names()


def test_process_info_of_an_exited_process_is_none_even_if_its_handle_is_still_open(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Un processo finito ma con un handle aperto altrove si apre ancora: non è vivo."""
    fake = FakeKernel32(exit_code=0)
    monkeypatch.setattr(winproc, "_kernel32", lambda: fake)

    assert winproc.process_info(4242) is None
    assert fake.calls[-1] == ("CloseHandle", (HANDLE,))


@pytest.mark.parametrize("step", ["exit_code", "image", "times"])
def test_process_info_when_a_query_fails_is_none_and_closes_the_handle(
    step: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    fake = FakeKernel32(fail=step)
    monkeypatch.setattr(winproc, "_kernel32", lambda: fake)

    assert winproc.process_info(4242) is None
    assert fake.calls[-1] == ("CloseHandle", (HANDLE,))


def test_process_info_without_kernel32_is_none_not_an_exception(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def missing() -> Any:
        raise OSError("kernel32 c'è solo su Windows")

    monkeypatch.setattr(winproc, "_kernel32", missing)

    assert winproc.process_info(4242) is None


def test_the_real_kernel32_is_never_reached_off_windows(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.delattr(ctypes, "WinDLL", raising=False)

    assert winproc.process_info(os.getpid()) is None


@pytest.mark.skipif(sys.platform != "win32", reason="kernel32 c'è solo su Windows")
def test_process_info_of_this_process_on_windows() -> None:
    info = winproc.process_info(os.getpid())

    assert info is not None
    assert Path(info.image).name.lower().startswith("python")
    assert time.time() - 86400 < info.started <= time.time() + 2


@pytest.mark.skipif(sys.platform != "win32", reason="kernel32 c'è solo su Windows")
def test_process_info_of_a_pid_that_does_not_exist_on_windows() -> None:
    assert winproc.process_info(0x7FFFFFF0) is None

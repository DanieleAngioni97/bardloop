"""Il Job Object di Windows che chiude Pd quando muore l'app, simulato da macOS: un `kernel32`
finto registra le chiamate. Che Windows chiuda davvero Pd resta da provare su un PC Windows."""

from __future__ import annotations

import ctypes
from typing import Any

import pytest

from lettore.engine import winjob

JOB = 0x1000
PROCESS = 0x2000


class FakeKernel32:
    """Le cinque funzioni di kernel32 che servono, con la possibilità di farne fallire una."""

    def __init__(self, fail: str | None = None) -> None:
        self.fail = fail
        self.calls: list[tuple[str, tuple[Any, ...]]] = []

    def CreateJobObjectW(self, *args: Any) -> int | None:  # noqa: N802
        self.calls.append(("CreateJobObjectW", args))
        return None if self.fail == "create" else JOB

    def SetInformationJobObject(self, *args: Any) -> int:  # noqa: N802
        self.calls.append(("SetInformationJobObject", args))
        return 0 if self.fail == "set" else 1

    def OpenProcess(self, *args: Any) -> int | None:  # noqa: N802
        self.calls.append(("OpenProcess", args))
        return None if self.fail == "open" else PROCESS

    def AssignProcessToJobObject(self, *args: Any) -> int:  # noqa: N802
        self.calls.append(("AssignProcessToJobObject", args))
        return 0 if self.fail == "assign" else 1

    def CloseHandle(self, *args: Any) -> int:  # noqa: N802
        self.calls.append(("CloseHandle", args))
        return 1

    def names(self) -> list[str]:
        return [name for name, _ in self.calls]


@pytest.fixture
def kernel32(monkeypatch: pytest.MonkeyPatch) -> FakeKernel32:
    fake = FakeKernel32()
    monkeypatch.setattr(winjob, "_kernel32", lambda: fake)
    monkeypatch.setattr(winjob, "_job", None)
    return fake


def test_extended_limit_structure_has_the_size_windows_expects() -> None:
    """144 byte sui 64 bit (documentazione di JOBOBJECT_EXTENDED_LIMIT_INFORMATION)."""
    if ctypes.sizeof(ctypes.c_void_p) != 8:
        pytest.skip("la dimensione di riferimento è quella a 64 bit")

    assert ctypes.sizeof(winjob.ExtendedLimitInformation) == 144
    assert ctypes.sizeof(winjob.BasicLimitInformation) == 64
    assert ctypes.sizeof(winjob.IoCounters) == 48


def test_binding_a_process_puts_it_in_a_job_that_kills_on_close(kernel32: FakeKernel32) -> None:
    assert winjob.bind_to_app_lifetime(4242) is True

    assert kernel32.names() == [
        "CreateJobObjectW",
        "SetInformationJobObject",
        "OpenProcess",
        "AssignProcessToJobObject",
        "CloseHandle",
    ]
    _, (job, info_class, info_ref, size) = kernel32.calls[1]
    assert job == JOB
    assert info_class == 9  # JobObjectExtendedLimitInformation
    assert info_ref._obj.BasicLimitInformation.LimitFlags == 0x2000  # KILL_ON_JOB_CLOSE
    assert size == ctypes.sizeof(winjob.ExtendedLimitInformation)
    assert kernel32.calls[2][1][2] == 4242
    assert kernel32.calls[3][1] == (JOB, PROCESS)
    assert kernel32.calls[4][1] == (PROCESS,)  # l'handle del processo si restituisce


def test_the_job_is_created_once_and_kept_for_the_whole_life_of_the_app(
    kernel32: FakeKernel32,
) -> None:
    winjob.bind_to_app_lifetime(1)
    winjob.bind_to_app_lifetime(2)

    assert kernel32.names().count("CreateJobObjectW") == 1
    assert kernel32.names().count("SetInformationJobObject") == 1
    assert kernel32.names().count("AssignProcessToJobObject") == 2
    assert "CloseHandle" in kernel32.names()
    assert (JOB,) not in [args for name, args in kernel32.calls if name == "CloseHandle"]


@pytest.mark.parametrize("step", ["create", "set", "open", "assign"])
def test_a_failing_step_is_reported_as_false_and_never_raises(
    step: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    fake = FakeKernel32(fail=step)
    monkeypatch.setattr(winjob, "_kernel32", lambda: fake)
    monkeypatch.setattr(winjob, "_job", None)

    assert winjob.bind_to_app_lifetime(4242) is False


def test_a_failed_assignment_still_closes_the_process_handle(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    fake = FakeKernel32(fail="assign")
    monkeypatch.setattr(winjob, "_kernel32", lambda: fake)
    monkeypatch.setattr(winjob, "_job", None)

    winjob.bind_to_app_lifetime(4242)

    assert fake.calls[-1] == ("CloseHandle", (PROCESS,))


def test_a_job_that_could_not_be_set_up_is_discarded_and_retried(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    fake = FakeKernel32(fail="set")
    monkeypatch.setattr(winjob, "_kernel32", lambda: fake)
    monkeypatch.setattr(winjob, "_job", None)

    winjob.bind_to_app_lifetime(1)
    fake.fail = None
    assert winjob.bind_to_app_lifetime(2) is True

    assert fake.names().count("CreateJobObjectW") == 2
    assert (JOB,) in [args for name, args in fake.calls if name == "CloseHandle"]


def test_without_kernel32_it_is_false_not_an_exception(monkeypatch: pytest.MonkeyPatch) -> None:
    """Fuori da Windows `ctypes.WinDLL` non esiste: nessuna eccezione, solo `False`. Il kernel32
    vero non si tocca nemmeno su Windows: legherebbe un processo qualunque al job."""

    def missing() -> Any:
        raise OSError("kernel32 non disponibile")

    monkeypatch.setattr(winjob, "_kernel32", missing)
    monkeypatch.setattr(winjob, "_job", None)

    assert winjob.bind_to_app_lifetime(4242) is False

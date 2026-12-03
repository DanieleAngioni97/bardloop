"""Su Windows Pd muore insieme all'app: un Job Object con `KILL_ON_JOB_CLOSE`.

Windows non ha l'equivalente di «il figlio muore col padre»: se Python viene ucciso (Gestione
attività, crash), `pd.exe` resta acceso con la porta occupata. Un Job Object con quel limite
chiude tutti i suoi processi quando l'ultimo handle del job si chiude, e l'handle lo chiude il
sistema quando l'app finisce, comunque finisca. Perciò l'handle si tiene aperto per tutta la vita
del processo e non si chiude mai a mano. ctypes, senza dipendenze.
"""

from __future__ import annotations

import ctypes
import logging
from typing import Any

logger = logging.getLogger(__name__)

JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE = 0x2000
JOB_OBJECT_EXTENDED_LIMIT_INFORMATION_CLASS = 9
PROCESS_TERMINATE = 0x0001
PROCESS_SET_QUOTA = 0x0100  # AssignProcessToJobObject vuole SET_QUOTA e TERMINATE


class BasicLimitInformation(ctypes.Structure):
    """JOBOBJECT_BASIC_LIMIT_INFORMATION."""

    _fields_ = [
        ("PerProcessUserTimeLimit", ctypes.c_int64),
        ("PerJobUserTimeLimit", ctypes.c_int64),
        ("LimitFlags", ctypes.c_uint32),
        ("MinimumWorkingSetSize", ctypes.c_size_t),
        ("MaximumWorkingSetSize", ctypes.c_size_t),
        ("ActiveProcessLimit", ctypes.c_uint32),
        ("Affinity", ctypes.c_size_t),
        ("PriorityClass", ctypes.c_uint32),
        ("SchedulingClass", ctypes.c_uint32),
    ]


class IoCounters(ctypes.Structure):
    """IO_COUNTERS."""

    _fields_ = [
        ("ReadOperationCount", ctypes.c_uint64),
        ("WriteOperationCount", ctypes.c_uint64),
        ("OtherOperationCount", ctypes.c_uint64),
        ("ReadTransferCount", ctypes.c_uint64),
        ("WriteTransferCount", ctypes.c_uint64),
        ("OtherTransferCount", ctypes.c_uint64),
    ]


class ExtendedLimitInformation(ctypes.Structure):
    """JOBOBJECT_EXTENDED_LIMIT_INFORMATION."""

    _fields_ = [
        ("BasicLimitInformation", BasicLimitInformation),
        ("IoInfo", IoCounters),
        ("ProcessMemoryLimit", ctypes.c_size_t),
        ("JobMemoryLimit", ctypes.c_size_t),
        ("PeakProcessMemoryUsed", ctypes.c_size_t),
        ("PeakJobMemoryUsed", ctypes.c_size_t),
    ]


_job: int | None = None  # l'handle del job: aperto finché vive l'app


def _kernel32() -> Any:
    """kernel32 con i prototipi delle cinque funzioni; solleva OSError fuori da Windows."""
    win_dll = getattr(ctypes, "WinDLL", None)
    if win_dll is None:
        raise OSError("kernel32 c'è solo su Windows")
    kernel32 = win_dll("kernel32", use_last_error=True)
    handle = ctypes.c_void_p
    kernel32.CreateJobObjectW.argtypes = [ctypes.c_void_p, ctypes.c_wchar_p]
    kernel32.CreateJobObjectW.restype = handle
    kernel32.SetInformationJobObject.argtypes = [
        handle,
        ctypes.c_int,
        ctypes.c_void_p,
        ctypes.c_uint32,
    ]
    kernel32.SetInformationJobObject.restype = ctypes.c_int
    kernel32.OpenProcess.argtypes = [ctypes.c_uint32, ctypes.c_int, ctypes.c_uint32]
    kernel32.OpenProcess.restype = handle
    kernel32.AssignProcessToJobObject.argtypes = [handle, handle]
    kernel32.AssignProcessToJobObject.restype = ctypes.c_int
    kernel32.CloseHandle.argtypes = [handle]
    kernel32.CloseHandle.restype = ctypes.c_int
    return kernel32


def _last_error() -> int:
    get_last_error = getattr(ctypes, "get_last_error", None)
    return get_last_error() if get_last_error else 0


def _create_job(kernel32: Any) -> int | None:
    job = kernel32.CreateJobObjectW(None, None)
    if not job:
        logger.warning("Job Object non creato (errore %s)", _last_error())
        return None
    info = ExtendedLimitInformation()
    info.BasicLimitInformation.LimitFlags = JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE
    ok = kernel32.SetInformationJobObject(
        job,
        JOB_OBJECT_EXTENDED_LIMIT_INFORMATION_CLASS,
        ctypes.byref(info),
        ctypes.sizeof(info),
    )
    if not ok:
        logger.warning("Job Object senza il limite di chiusura (errore %s)", _last_error())
        kernel32.CloseHandle(job)
        return None
    return int(job)


def bind_to_app_lifetime(pid: int) -> bool:
    """Mette il processo `pid` in un Job Object che lo chiude quando l'app finisce.
    False (con un avviso nel log) se non riesce: Pd parte lo stesso, ma può restare orfano."""
    global _job
    try:
        kernel32 = _kernel32()
        if _job is None:
            _job = _create_job(kernel32)
        if _job is None:
            return False
        process = kernel32.OpenProcess(PROCESS_SET_QUOTA | PROCESS_TERMINATE, 0, pid)
        if not process:
            logger.warning(
                "processo %s non aperto per il Job Object (errore %s)", pid, _last_error()
            )
            return False
        try:
            if not kernel32.AssignProcessToJobObject(_job, process):
                logger.warning(
                    "processo %s non assegnato al Job Object (errore %s)", pid, _last_error()
                )
                return False
        finally:
            kernel32.CloseHandle(process)
    except OSError as error:
        logger.warning("Job Object non disponibile: %s", error)
        return False
    return True

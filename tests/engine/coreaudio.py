"""La frequenza di campionamento di un dispositivo audio di macOS, letta e cambiata con CoreAudio.

Solo per i test con BlackHole (`test_blackhole_rate.py`): il lettore non cambia mai la frequenza
di un dispositivo. La lettura è quella di produzione (`lettore.engine.device_rate`); qui si
aggiunge la scrittura.
"""

from __future__ import annotations

import ctypes
import time

from lettore.engine.device_rate import (
    GLOBAL_SCOPE,
    NOMINAL_RATE,
    _Address,
    _frameworks,
    find_device,
    nominal_rate,
)

__all__ = ["find_device", "get_rate", "set_rate"]


def get_rate(device: int) -> int:
    rate = nominal_rate(device)
    assert rate is not None, "CoreAudio: frequenza non leggibile"
    return rate


def set_rate(device: int, rate: int, timeout: float = 5.0) -> None:
    """Imposta la frequenza nominale e aspetta che il dispositivo la riporti."""
    core, _ = _frameworks()
    address = _Address(NOMINAL_RATE, GLOBAL_SCOPE, 0)
    value = ctypes.c_double(rate)
    status = core.AudioObjectSetPropertyData(
        ctypes.c_uint32(device),
        ctypes.byref(address),
        ctypes.c_uint32(0),
        None,
        ctypes.c_uint32(ctypes.sizeof(value)),
        ctypes.byref(value),
    )
    assert status == 0, f"CoreAudio: {rate} Hz non accettata (stato {status})"
    deadline = time.monotonic() + timeout
    while get_rate(device) != rate:
        assert time.monotonic() < deadline, f"il dispositivo non passa a {rate} Hz"
        time.sleep(0.05)

"""La frequenza nominale dell'uscita audio, letta dal sistema, mai cambiata.

`[samplerate~]` di Pd riporta sempre la frequenza chiesta con `-r`, non quella del dispositivo:
se sono diverse, il sistema converte in silenzio (docs/pure-data.md, «Frequenza del dispositivo
audio (macOS)»). La differenza si vede solo leggendo il dispositivo.

- macOS: `kAudioDevicePropertyNominalSampleRate` con CoreAudio via ctypes, come `audio_device`.
- Windows e Linux: non letta, con il motivo (vedi `_UNREADABLE`).
"""

from __future__ import annotations

import ctypes
import ctypes.util
import logging
import sys
from dataclasses import dataclass

logger = logging.getLogger(__name__)


def _code(text: str) -> int:
    """I selettori di CoreAudio sono quattro caratteri letti come intero a 32 bit."""
    return int.from_bytes(text.encode("ascii"), "big")


SYSTEM_OBJECT = 1
UTF8 = 0x08000100
DEVICES = _code("dev#")
DEFAULT_OUTPUT = _code("dOut")
NAME = _code("lnam")
NOMINAL_RATE = _code("nsrt")
GLOBAL_SCOPE = _code("glob")

# Perché la frequenza non si legge fuori da macOS. Windows: l'unica via documentata è COM
# (`IMMDeviceEnumerator` → `IAudioClient::GetMixFormat`), che con ctypes vuole le tabelle dei
# metodi scritte a mano e non si può provare senza un PC Windows; il registro (`MMDevices`) non è
# documentato. Linux: con ALSA/PipeWire la frequenza dipende dal server audio e da `-r`.
_UNREADABLE = {
    "win32": (
        "Windows non permette di leggere la frequenza dell'uscita in modo semplice e sicuro. "
        "La vedi in Impostazioni di Windows > Sistema > Audio > (la tua uscita) > Formato."
    ),
    "linux": (
        "Su Linux la frequenza la decide il server audio (PipeWire o PulseAudio): "
        "il lettore non la legge dal sistema."
    ),
}


@dataclass(frozen=True)
class DeviceRate:
    hz: int | None
    device: str | None  # il nome dell'uscita letta, se si conosce
    note: str | None  # se `hz` è None, perché (in italiano, per l'utente)


class _Address(ctypes.Structure):
    _fields_ = [
        ("selector", ctypes.c_uint32),
        ("scope", ctypes.c_uint32),
        ("element", ctypes.c_uint32),
    ]


def _frameworks() -> tuple[ctypes.CDLL, ctypes.CDLL]:
    core_path = ctypes.util.find_library("CoreAudio")
    cf_path = ctypes.util.find_library("CoreFoundation")
    if core_path is None or cf_path is None:
        raise OSError("CoreAudio non trovato")
    core = ctypes.CDLL(core_path)
    cf = ctypes.CDLL(cf_path)
    cf.CFStringGetCString.argtypes = [
        ctypes.c_void_p,
        ctypes.c_char_p,
        ctypes.c_long,
        ctypes.c_uint32,
    ]
    cf.CFRelease.argtypes = [ctypes.c_void_p]
    return core, cf


def _get(
    core: ctypes.CDLL, obj: int, selector: int, value: ctypes._SimpleCData | ctypes.Array
) -> int:
    """Legge una proprietà globale; 0 se è andata bene."""
    address = _Address(selector, GLOBAL_SCOPE, 0)
    size = ctypes.c_uint32(ctypes.sizeof(value))
    return int(
        core.AudioObjectGetPropertyData(
            ctypes.c_uint32(obj),
            ctypes.byref(address),
            ctypes.c_uint32(0),
            None,
            ctypes.byref(size),
            ctypes.byref(value),
        )
    )


def _device_name(core: ctypes.CDLL, cf: ctypes.CDLL, device: int) -> str | None:
    cf_name = ctypes.c_void_p(None)
    if _get(core, device, NAME, cf_name) != 0 or not cf_name.value:
        return None
    try:
        buffer = ctypes.create_string_buffer(512)
        if not cf.CFStringGetCString(cf_name, buffer, len(buffer), UTF8):
            return None
        return buffer.value.decode("utf-8") or None
    finally:
        cf.CFRelease(cf_name)


def find_device(name: str) -> int | None:
    """L'identificatore CoreAudio del dispositivo che si chiama `name`; None se non c'è."""
    core, cf = _frameworks()
    address = _Address(DEVICES, GLOBAL_SCOPE, 0)
    size = ctypes.c_uint32(0)
    status = core.AudioObjectGetPropertyDataSize(
        ctypes.c_uint32(SYSTEM_OBJECT),
        ctypes.byref(address),
        ctypes.c_uint32(0),
        None,
        ctypes.byref(size),
    )
    if status != 0:
        return None
    ids = (ctypes.c_uint32 * (size.value // 4))()
    if _get(core, SYSTEM_OBJECT, DEVICES, ids) != 0:
        return None
    return next((int(d) for d in ids if _device_name(core, cf, d) == name), None)


def nominal_rate(device: int) -> int | None:
    """La frequenza nominale di un dispositivo CoreAudio, arrotondata a Hz; None se illeggibile."""
    core, _ = _frameworks()
    rate = ctypes.c_double(0)
    if _get(core, device, NOMINAL_RATE, rate) != 0 or rate.value <= 0:
        return None
    return round(rate.value)


def _macos_output_rate(name: str | None) -> DeviceRate:
    try:
        core, cf = _frameworks()
        if name is None:
            default = ctypes.c_uint32(0)
            if _get(core, SYSTEM_OBJECT, DEFAULT_OUTPUT, default) != 0 or default.value == 0:
                return DeviceRate(None, None, "macOS non indica un'uscita audio predefinita.")
            device: int | None = int(default.value)
            name = _device_name(core, cf, int(default.value))
        else:
            device = find_device(name)
        if device is None:
            return DeviceRate(None, name, f"CoreAudio non trova l'uscita «{name}».")
        hz = nominal_rate(device)
    except OSError as error:
        logger.warning("frequenza dell'uscita audio di macOS non leggibile: %s", error)
        return DeviceRate(None, name, f"CoreAudio non risponde ({error}).")
    if hz is None:
        return DeviceRate(None, name, "CoreAudio non ha dato la frequenza dell'uscita.")
    return DeviceRate(hz, name, None)


def output_rate(name: str | None) -> DeviceRate:
    """La frequenza nominale dell'uscita `name`, quella che Pd ha aperto (`EngineProcess.
    output_name`); con None, l'uscita predefinita del sistema. Mai cambia le impostazioni."""
    if sys.platform == "darwin":
        return _macos_output_rate(name)
    note = _UNREADABLE.get("linux" if sys.platform.startswith("linux") else sys.platform)
    return DeviceRate(None, name, note or "Questo sistema non permette di leggere la frequenza.")

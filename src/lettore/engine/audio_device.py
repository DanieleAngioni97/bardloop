"""L'uscita audio scelta in macOS (Impostazioni di Sistema → Suono, o il Centro di Controllo).

Pd da solo apre il primo dispositivo della sua lista, non quello scelto dall'utente: il motore
glielo indica per nome. Letto da CoreAudio con ctypes, senza dipendenze.
"""

from __future__ import annotations

import ctypes
import ctypes.util
import logging
import sys

logger = logging.getLogger(__name__)


def _code(text: str) -> int:
    """I selettori di CoreAudio sono quattro caratteri letti come intero a 32 bit."""
    return int.from_bytes(text.encode("ascii"), "big")


class _Address(ctypes.Structure):
    _fields_ = [
        ("selector", ctypes.c_uint32),
        ("scope", ctypes.c_uint32),
        ("element", ctypes.c_uint32),
    ]


SYSTEM_OBJECT = 1
DEFAULT_OUTPUT = _code("dOut")
NAME = _code("lnam")
GLOBAL_SCOPE = _code("glob")
MAIN_ELEMENT = 0
UTF8 = 0x08000100
ALSA_DEFAULT = "default"


def _property(core: ctypes.CDLL, obj: int, selector: int, value: ctypes._SimpleCData) -> bool:
    address = _Address(selector, GLOBAL_SCOPE, MAIN_ELEMENT)
    size = ctypes.c_uint32(ctypes.sizeof(value))
    status = core.AudioObjectGetPropertyData(
        ctypes.c_uint32(obj),
        ctypes.byref(address),
        ctypes.c_uint32(0),
        None,
        ctypes.byref(size),
        ctypes.byref(value),
    )
    return status == 0


def default_output_name() -> str | None:
    """Il nome dell'uscita che il motore deve cercare nell'elenco di Pd; None se Pd apre già
    l'uscita giusta da solo (o se CoreAudio non risponde: allora si usa quella di Pd).

    - macOS: il nome dell'uscita predefinita, letto da CoreAudio.
    - Linux: «default», il PCM predefinito di ALSA, che passa da PipeWire o PulseAudio. Il motore
      lo aggiunge a Pd con `-alsaadd default`; senza, Pd con `-alsa` apre la scheda 0, spesso
      l'HDMI, in esclusiva (s_audio_alsa.c, `alsa_numbertoname`).
    - Windows: None, senza toccare ctypes. Pd con PortAudio apre il dispositivo 0
      (s_stuff.h: DEFAULTAUDIODEV), il «Sound Mapper» di MME, cioè l'uscita predefinita di
      Windows (vedi `process.command_line`)."""
    if sys.platform.startswith("linux"):
        return ALSA_DEFAULT
    if sys.platform != "darwin":
        return None
    try:
        core = ctypes.CDLL(ctypes.util.find_library("CoreAudio"))
        cf = ctypes.CDLL(ctypes.util.find_library("CoreFoundation"))
        device = ctypes.c_uint32(0)
        if not _property(core, SYSTEM_OBJECT, DEFAULT_OUTPUT, device) or device.value == 0:
            return None
        name = ctypes.c_void_p(None)
        if not _property(core, device.value, NAME, name) or not name.value:
            return None
        try:
            buffer = ctypes.create_string_buffer(512)
            cf.CFStringGetCString.argtypes = [
                ctypes.c_void_p,
                ctypes.c_char_p,
                ctypes.c_long,
                ctypes.c_uint32,
            ]
            if not cf.CFStringGetCString(name, buffer, len(buffer), UTF8):
                return None
            return buffer.value.decode("utf-8") or None
        finally:
            cf.CFRelease.argtypes = [ctypes.c_void_p]
            cf.CFRelease(name)
    except OSError as error:
        logger.warning("uscita audio di macOS non leggibile: %s", error)
        return None

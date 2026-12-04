"""Windows file-name rules shared by the upload checks and the Freesound download names.

A name that Windows cannot create is a file that does not open or copy there, so the app keeps
every sound name inside these rules on any system."""

from __future__ import annotations

import re

# reserved device names, also when followed by an extension ("CON.wav")
WINDOWS_DEVICES = frozenset(
    {
        "con",
        "prn",
        "aux",
        "nul",
        *(f"com{n}" for n in range(1, 10)),
        *(f"lpt{n}" for n in range(1, 10)),
    }
)
# control characters and the characters Windows forbids in a file name
WINDOWS_FORBIDDEN = re.compile(r'[\x00-\x1f<>:"|?*]')


def is_windows_device(name: str) -> bool:
    """True when the part before the first dot is a reserved device ("nul", "COM1 .wav")."""
    return name.split(".", 1)[0].rstrip(" ").lower() in WINDOWS_DEVICES


def is_windows_safe(name: str) -> bool:
    """True when Windows can create a file with this name."""
    if WINDOWS_FORBIDDEN.search(name) or name.endswith((" ", ".")):
        return False
    return not is_windows_device(name)


def avoid_windows_device(name: str) -> str:
    """Adds an underscore to a reserved device name ("CON.wav" becomes "CON_.wav")."""
    if not is_windows_device(name):
        return name
    first, dot, rest = name.partition(".")
    return f"{first.rstrip(' ')}_{dot}{rest}"

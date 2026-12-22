"""Identificativo di un brano: lo slug del suo percorso nella libreria (architettura §5.1)."""

from __future__ import annotations

import re
import unicodedata
from pathlib import PurePosixPath

_SEPARATORS = re.compile(r"[\W_]+")


def track_id(relative_path: str, keep_extension: bool = False) -> str:
    """Minuscole, accenti tolti, ogni sequenza di caratteri non alfanumerici diventa un trattino.

    Gli altri alfabeti (per esempio il cirillico) restano com'è.
    """
    path = PurePosixPath(relative_path)
    text = str(path if keep_extension else path.with_suffix(""))
    decomposed = unicodedata.normalize("NFKD", text)
    plain = "".join(c for c in decomposed if not unicodedata.combining(c))
    lowered = unicodedata.normalize("NFC", plain).lower()
    return _SEPARATORS.sub("-", lowered).strip("-")

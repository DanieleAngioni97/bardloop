"""Brani spostati: chi era un id alla scansione precedente e chi è adesso.

L'id di un brano viene dal percorso (§5.1): veloce, leggibile, ma cambia se il file si sposta.
Alla scansione confrontiamo i brani spariti con quelli nuovi usando dati che il file si porta
dietro senza costi: dimensione e durata (spostamento o rinomina), oppure durata e titolo (tag
riscritti, per esempio dall'app Musica). Niente impronte del contenuto: la scansione normale
non legge un byte in più. Nel dubbio (più candidati) il brano resta scollegato.
"""

from __future__ import annotations

import json
import logging
from dataclasses import dataclass
from pathlib import Path

from lettore.domain.track import Track
from lettore.storage.json_repositories import write_atomic

logger = logging.getLogger(__name__)

SAME_FILE_DURATION_S = 0.01  # stesso file, stessi dati audio: la durata non cambia
RETAGGED_DURATION_S = 0.05  # tag riscritti: la durata stimata può variare di poco


@dataclass(frozen=True)
class Signature:
    """Come riconoscere un brano dopo uno spostamento. `size_b` manca se viene da una scheda."""

    path: str
    size_b: int | None
    duration_s: float
    title: str


def signature(track: Track) -> Signature:
    return Signature(track.path, track.size_b, track.duration_s, track.title)


def _single(candidates: list[Track]) -> Track | None:
    return candidates[0] if len(candidates) == 1 else None


def find_moves(previous: dict[str, Signature], tracks: list[Track]) -> dict[str, str]:
    """Vecchio id → nuovo id per ogni brano sparito che ha uno e un solo erede tra i nuovi."""
    current = {t.id for t in tracks}
    fresh = [t for t in tracks if t.id not in previous]
    moves: dict[str, str] = {}
    for old_id, old in previous.items():
        if old_id in current:
            continue
        free = [t for t in fresh if t.id not in moves.values()]
        same_file = [
            t
            for t in free
            if old.size_b is not None
            and t.size_b == old.size_b
            and abs(t.duration_s - old.duration_s) <= SAME_FILE_DURATION_S
        ]
        same_title = [
            t
            for t in free
            if t.title.casefold() == old.title.casefold()
            and abs(t.duration_s - old.duration_s) <= RETAGGED_DURATION_S
        ]
        heir = _single(same_file) if same_file else _single(same_title)
        if heir is not None:
            moves[old_id] = heir.id
        elif same_file or same_title:
            logger.warning("brano spostato ma ambiguo, resta scollegato: %s", old.path)
    return moves


class TrackIndex:
    """L'ultima scansione, nella cartella dati: serve a riconoscere i brani alla prossima."""

    def __init__(self, path: Path) -> None:
        self.path = path

    def load(self) -> dict[str, Signature]:
        try:
            raw = json.loads(self.path.read_text(encoding="utf-8"))
        except FileNotFoundError:
            return {}
        except (OSError, ValueError) as exc:
            logger.warning("indice dei brani illeggibile (%s), lo ricreo: %s", self.path, exc)
            return {}
        return {
            track_id: Signature(e["percorso"], e["dimensione_b"], e["durata_s"], e["titolo"])
            for track_id, e in raw.items()
        }

    def save(self, tracks: list[Track]) -> None:
        data = {
            t.id: {
                "percorso": t.path,
                "dimensione_b": t.size_b,
                "durata_s": t.duration_s,
                "titolo": t.title,
            }
            for t in tracks
        }
        write_atomic(self.path, json.dumps(data, ensure_ascii=False, indent=1) + "\n")

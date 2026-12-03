"""Sezioni suggerite: battute in cui volume e attacchi cambiano di colpo e restano cambiati.

Per ogni confine di battuta si confrontano le mediane delle 4 battute prima e delle 4 dopo
(la mediana ignora un rigonfiamento di una o due battute): salto di volume (3 dB = 1) più
salto relativo degli attacchi (un rapporto di e^0,2, circa +22%, = 1). Metà dello stesso salto
misurato tra la battuta e quella prima sceglie il confine esatto tra due vicini. Restano i
confini sopra soglia, distanti almeno 4 battute, non nelle prime 4 battute e non dentro la
sfumatura finale (20 dB sotto la battuta più forte).
Messo a punto sui due brani di prova (R6.3): è una bozza, l'utente la corregge nell'editor.
"""

from __future__ import annotations

from collections.abc import Sequence
from typing import Protocol

import numpy as np

WINDOW = 4
DB_UNIT, LOG_ONSET_UNIT = 3.0, 0.2
LOCAL_WEIGHT = 0.5
THRESHOLD = 2.5
MIN_GAP = 4
FIRST_ALLOWED = 4
FADE_BELOW_LOUDEST_DB = 20.0


class BarLike(Protocol):
    index: int
    db: float
    onset: float


def _jump(db_a: float, db_b: float, onset_a: float, onset_b: float) -> float:
    ratio = np.log(max(onset_b, 1e-3) / max(onset_a, 1e-3))
    return abs(db_b - db_a) / DB_UNIT + abs(ratio) / LOG_ONSET_UNIT


def change_scores(bars: Sequence[BarLike]) -> np.ndarray:
    db = np.array([b.db for b in bars])
    onset = np.array([b.onset for b in bars])
    scores = np.zeros(len(bars))
    for n in range(1, len(bars)):
        before, after = slice(max(0, n - WINDOW), n), slice(n, n + WINDOW)
        wide = _jump(
            float(np.median(db[before])),
            float(np.median(db[after])),
            float(np.median(onset[before])),
            float(np.median(onset[after])),
        )
        local = _jump(db[n - 1], db[n], onset[n - 1], onset[n])
        scores[n] = wide + LOCAL_WEIGHT * local
    return scores


def suggest_changes(bars: Sequence[BarLike]) -> list[int]:
    if len(bars) <= FIRST_ALLOWED:
        return []
    scores = change_scores(bars)
    db = np.array([b.db for b in bars])
    fade_level = db.max() - FADE_BELOW_LOUDEST_DB
    allowed = [
        n
        for n in range(FIRST_ALLOWED, len(bars))
        if scores[n] >= THRESHOLD and np.median(db[n : n + WINDOW]) >= fade_level
    ]
    chosen: list[int] = []
    for n in sorted(allowed, key=lambda n: scores[n], reverse=True):
        if all(abs(n - c) >= MIN_GAP for c in chosen):
            chosen.append(n)
    return sorted(bars[n].index for n in chosen)

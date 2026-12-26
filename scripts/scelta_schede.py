"""I brani con scheda su cui `make prova-app` fa i controlli lenti (sezioni, salti, editor).

Tutti i brani con scheda costano decine di minuti e ripetono gli stessi casi; ne bastano tre
diversi: il primo (lo usano anche i controlli su un brano solo), quello con più sezioni e il più
lungo (posizioni alte e confini non tondi). `PROVA_TUTTE_LE_SCHEDE=1` li rimette tutti.
"""

from __future__ import annotations


def schede_di_prova(con_scheda: list[dict], tutte: bool = False) -> list[dict]:
    """Il primo brano, quello con più sezioni e il più lungo, senza doppioni; con `tutte`, tutti."""
    if tutte or not con_scheda:
        return list(con_scheda)
    candidati = [
        con_scheda[0],
        max(con_scheda, key=lambda b: len(b["sezioni"])),
        max(con_scheda, key=lambda b: b["durata_s"]),
    ]
    scelti: list[dict] = []
    for b in candidati:
        if all(b is not s for s in scelti):
            scelti.append(b)
    return scelti

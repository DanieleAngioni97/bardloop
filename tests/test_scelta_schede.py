"""Quali brani con scheda usa `make prova-app` per i controlli lenti (sezioni, salti, editor)."""

from __future__ import annotations

from scripts.scelta_schede import schede_di_prova


def brano(titolo: str, durata_s: float, sezioni: int) -> dict:
    return {"titolo": titolo, "durata_s": durata_s, "sezioni": [f"S{i}" for i in range(sezioni)]}


def test_schede_di_prova_keeps_the_first_then_the_most_sections_and_the_longest() -> None:
    brani = [
        brano("primo", 120.0, 3),
        brano("corto", 60.0, 2),
        brano("tante sezioni", 200.0, 9),
        brano("lungo", 540.0, 4),
        brano("medio", 300.0, 5),
    ]

    scelti = schede_di_prova(brani)

    assert [b["titolo"] for b in scelti] == ["primo", "tante sezioni", "lungo"]


def test_schede_di_prova_does_not_repeat_a_track() -> None:
    brani = [brano("tutto", 540.0, 9), brano("altro", 60.0, 2)]

    assert [b["titolo"] for b in schede_di_prova(brani)] == ["tutto"]


def test_schede_di_prova_takes_them_all_when_asked() -> None:
    brani = [brano(f"b{i}", 100.0 + i, 3) for i in range(6)]

    assert schede_di_prova(brani, tutte=True) == brani

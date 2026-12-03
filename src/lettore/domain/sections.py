"""Grandezze derivate delle sezioni (architettura §4.1) e posizione → sezione (R4.5)."""

from __future__ import annotations

from dataclasses import dataclass

from lettore.domain.sheet import END_NAME, OnEnd, Sheet


@dataclass(frozen=True)
class DerivedSection:
    index: int
    name: str
    pre_start_s: float  # P: inizio della pre-sezione, o I se non c'è
    start_s: float  # I
    end_s: float  # F: P della sezione dopo, o la fine del brano
    on_end: OnEnd
    turn_bars: int | None = None  # giro proprio; senza, quello del brano
    fade_ms: int | None = None  # dissolvenza propria (entrata e loop); senza, quelle del brano

    @property
    def empty(self) -> bool:
        """Corpo vuoto (R4.8): la pre-sezione dopo copre tutto il corpo. Niente loop."""
        return self.end_s <= self.start_s

    @property
    def has_pre(self) -> bool:
        return self.pre_start_s < self.start_s


@dataclass(frozen=True)
class Location:
    index: int
    in_pre: bool


# una coda più corta non si sente: END coincide con la fine del brano
MIN_TAIL_S = 0.1


def derive_sections(sheet: Sheet) -> list[DerivedSection]:
    """Le sezioni della scheda e, se END lascia una coda, la sezione END che la suona."""
    sections = sheet.sections
    out = []
    for i, section in enumerate(sections):
        end = sections[i + 1].pre_start_s if i + 1 < len(sections) else sheet.end_s
        out.append(
            DerivedSection(
                i,
                section.name,
                section.pre_start_s,
                section.start_s,
                end,
                section.on_end,
                section.turn_bars,
                section.fade_ms,
            )
        )
    if sheet.duration_s - sheet.end_s >= MIN_TAIL_S:
        out.append(
            DerivedSection(
                len(out), END_NAME, sheet.end_s, sheet.end_s, sheet.duration_s, "prosegui"
            )
        )
    return out


def locate(derived: list[DerivedSection], t: float) -> Location:
    """La sezione a cui appartiene l'istante t.

    Ogni sezione possiede `[P, P della sezione dopo)`: la pre-sezione di T appartiene a T,
    e un corpo vuoto non possiede nulla. Prima della prima P vale la prima sezione.
    """
    index = 0
    for section in derived:
        if section.pre_start_s <= t:
            index = section.index
    section = derived[index]
    return Location(index, t < section.start_s)

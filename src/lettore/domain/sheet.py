"""La scheda di un brano (architettura §5.1): griglia, dissolvenze e sezioni.

I campi del JSON sono in italiano (alias); gli attributi Python in inglese.
"""

from __future__ import annotations

from typing import Any, Literal, Self

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    field_validator,
    model_validator,
)

from lettore.domain.track import Track

FORMAT_VERSION = 2
OnEnd = Literal["loop", "prosegui"]
END_NAME = "END"  # la coda dopo il segnaposto END: una sezione che nessuno può chiamare così


class _Model(BaseModel):
    model_config = ConfigDict(
        validate_by_name=True,
        validate_by_alias=True,
        serialize_by_alias=True,
        extra="forbid",
        frozen=True,
    )


class TempoMarker(_Model):
    """Un marcatore di tempo, come in Reaper: dalla battuta `bar` (contata dalla prima, che è
    la 0) le battute hanno `beats` battiti a `bpm`. Con `gradual` il tempo va per gradi fino al
    BPM del marcatore dopo; altrimenti resta fisso fino a lì."""

    bar: int = Field(alias="battuta", ge=0)
    bpm: float = Field(gt=0)
    beats: int = Field(alias="battiti", ge=1, le=16)
    gradual: bool = Field(default=False, alias="graduale")


class Grid(_Model):
    """La mappa del tempo (formato 2): la battuta 0 comincia a `first_bar_s`, i marcatori
    dicono tempo e metrica da una battuta in poi. Il primo marcatore sta sulla battuta 0."""

    first_bar_s: float = Field(alias="prima_battuta_s", ge=0)
    markers: tuple[TempoMarker, ...] = Field(alias="marcatori", min_length=1)

    @model_validator(mode="before")
    @classmethod
    def _from_format_1(cls, data: Any) -> Any:
        # formato 1: BPM e battiti di base più ancore (battuta, s); ogni tratto tra due ancore
        # diventa un marcatore con le sue battute negli stessi punti
        if not isinstance(data, dict) or "bpm" not in data:
            return data
        first = data.get("prima_battuta_s", data.get("first_bar_s"))
        beats = data.get("battiti_per_battuta", data.get("beats_per_bar"))
        anchors = data.get("ancore", data.get("anchors")) or ()
        if not isinstance(first, (int, float)) or not isinstance(beats, int):
            return data  # lo dirà la validazione dei campi
        points: list[tuple[int, float]] = [(0, float(first))]
        for anchor in anchors:
            bar, time_s = anchor["battuta"], anchor["s"]
            if bar <= points[-1][0] or time_s <= points[-1][1]:
                raise ValueError(
                    f"ancore fuori ordine: la battuta {bar} a {time_s} s"
                    f" dopo la battuta {points[-1][0]} a {points[-1][1]} s"
                )
            points.append((bar, time_s))
        markers = [
            {
                "battuta": bar,
                "bpm": beats * 60.0 * (next_bar - bar) / (next_s - s),
                "battiti": beats,
            }
            for (bar, s), (next_bar, next_s) in zip(points, points[1:], strict=False)
        ]
        markers.append({"battuta": points[-1][0], "bpm": data["bpm"], "battiti": beats})
        return {"prima_battuta_s": first, "marcatori": markers}

    @model_validator(mode="after")
    def _markers_in_order(self) -> Self:
        if self.markers[0].bar != 0:
            raise ValueError("il primo marcatore sta sulla battuta 0")
        for before, after in zip(self.markers, self.markers[1:], strict=False):
            if after.bar <= before.bar:
                raise ValueError(
                    f"marcatori fuori ordine: la battuta {after.bar} dopo la {before.bar}"
                )
        return self


class Fades(_Model):
    jump: int = Field(default=1000, alias="salto", ge=0)
    loop: int = Field(default=30, ge=0)


class Section(_Model):
    name: str = Field(alias="nome")
    start_s: float = Field(alias="inizio_s", ge=0)
    pre_s: float | None = Field(default=None, ge=0)
    on_end: OnEnd = Field(default="loop", alias="a_fine")
    # facoltativi: senza, vale il giro e la dissolvenza del brano; 0 ms = netta
    turn_bars: int | None = Field(default=None, alias="giro_battute", ge=1)
    fade_ms: int | None = Field(default=None, alias="dissolvenza_ms", ge=0)

    @field_validator("name")
    @classmethod
    def _name_not_blank(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("il nome di una sezione non può essere vuoto")
        if value.strip().upper() == END_NAME:
            raise ValueError(f"{END_NAME} è il nome della fine del brano: scegline un altro")
        return value.strip()

    @property
    def pre_start_s(self) -> float:
        return self.pre_s if self.pre_s is not None else self.start_s


class Sheet(_Model):
    format_version: int = Field(default=FORMAT_VERSION, alias="versione_formato")
    file: str
    title: str = Field(alias="titolo")
    duration_s: float = Field(alias="durata_s", gt=0)
    end_s: float = Field(alias="fine_s", gt=0)
    grid: Grid | None = Field(default=None, alias="griglia")
    fades: Fades = Field(default_factory=Fades, alias="dissolvenze_ms")
    turn_bars: int = Field(default=1, alias="giro_battute", ge=1)  # i cambi aspettano N battute
    sections: tuple[Section, ...] = Field(alias="sezioni")
    note: str | None = None

    @model_validator(mode="before")
    @classmethod
    def _from_format_1(cls, data: Any) -> Any:
        # la griglia si converte da sola (Grid); qui cambia solo il numero del formato
        if isinstance(data, dict) and data.get("versione_formato") == 1:
            return {**data, "versione_formato": FORMAT_VERSION}
        return data

    @model_validator(mode="after")
    def _consistent(self) -> Self:
        if not self.sections:
            raise ValueError("serve almeno una sezione")
        names = [s.name for s in self.sections]
        if len(set(names)) != len(names):
            raise ValueError(f"i nomi delle sezioni devono essere unici: {names}")
        previous: Section | None = None
        for section in self.sections:
            if previous is not None and section.start_s <= previous.start_s:
                raise ValueError(f"sezioni fuori ordine: {section.name} prima di {previous.name}")
            if section.pre_s is not None:
                if section.pre_s >= section.start_s:
                    raise ValueError(f"la pre-sezione di {section.name} deve precederne l'inizio")
                if previous is not None and section.pre_s < previous.pre_start_s:
                    raise ValueError(
                        f"la pre-sezione di {section.name} comincia prima di {previous.name}"
                    )
            previous = section
        last = self.sections[-1].start_s
        if not last < self.end_s <= self.duration_s:
            raise ValueError(
                f"la fine ({self.end_s}) deve stare dopo l'ultima sezione ({last})"
                f" e non oltre la durata ({self.duration_s})"
            )
        return self

    def to_json_dict(self) -> dict[str, Any]:
        """Il dizionario da salvare: campi in italiano; `note` e le scelte facoltative delle
        sezioni solo se ci sono."""
        data = self.model_dump(mode="json", exclude={"note"} if self.note is None else set())
        for section in data["sezioni"]:
            for key in ("giro_battute", "dissolvenza_ms"):
                if section[key] is None:
                    del section[key]
        return data


def new_sheet(track: Track) -> Sheet:
    """Scheda di default (R5.2): una sola sezione INTRO da 0, END alla fine del brano."""
    return Sheet(
        file=track.path,
        title=track.title,
        duration_s=track.duration_s,
        end_s=track.duration_s,
        sections=(Section(name="INTRO", start_s=0.0),),
    )

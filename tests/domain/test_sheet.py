from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest
from pydantic import ValidationError

from lettore.domain.grid import bar_index_at, bar_length_s, bar_start_s, snap_to_bar, to_samples
from lettore.domain.sections import derive_sections, locate
from lettore.domain.sheet import Grid, Sheet, TempoMarker, new_sheet
from lettore.domain.track import Track

# schede di prova: misure di due brani veri, titoli e percorsi anonimi
SCHEDE = Path(__file__).resolve().parents[1] / "fixtures" / "schede"
TRACK_B = SCHEDE / "brano-b.json"
TRACK_A = SCHEDE / "brano-a.json"


def load(path: Path) -> Sheet:
    return Sheet.model_validate_json(path.read_text())


def base(**changes: Any) -> dict[str, Any]:
    data: dict[str, Any] = {
        "versione_formato": 1,
        "file": "a.mp3",
        "titolo": "A",
        "durata_s": 100.0,
        "fine_s": 100.0,
        "griglia": {"bpm": 120.0, "prima_battuta_s": 0.0, "battiti_per_battuta": 4},
        "dissolvenze_ms": {"salto": 1000, "loop": 30},
        "sezioni": [
            {"nome": "INTRO", "inizio_s": 0.0, "pre_s": None, "a_fine": "prosegui"},
            {"nome": "A", "inizio_s": 10.0, "pre_s": None, "a_fine": "loop"},
            {"nome": "B", "inizio_s": 20.0, "pre_s": 18.0, "a_fine": "loop"},
        ],
    }
    data.update(changes)
    return data


def test_real_sheets_load_with_italian_fields() -> None:
    track_b = load(TRACK_B)

    assert track_b.title == "Brano B"
    assert track_b.grid == Grid(
        first_bar_s=0.013, markers=(TempoMarker(bar=0, bpm=140.0, beats=4),)
    )
    assert [s.name for s in track_b.sections] == ["INTRO", "ONDATA", "STEALTH", "SCOPERTI", "CODA"]
    assert track_b.sections[2].pre_s == 56.584 and track_b.sections[2].on_end == "loop"
    assert load(TRACK_A).fades.jump == 1000


def test_format_1_sheet_loads_as_format_2_with_the_same_content() -> None:
    original = json.loads(TRACK_B.read_text())
    assert original["versione_formato"] == 1

    saved = load(TRACK_B).to_json_dict()

    assert saved["versione_formato"] == 2
    assert saved["griglia"] == {
        "prima_battuta_s": 0.013,
        "marcatori": [{"battuta": 0, "bpm": 140.0, "battiti": 4, "graduale": False}],
    }
    unchanged = {k: v for k, v in original.items() if k not in ("versione_formato", "griglia")}
    assert {k: saved[k] for k in unchanged} == unchanged


def test_format_2_sheet_round_trips_to_the_same_json() -> None:
    saved = load(TRACK_B).to_json_dict()

    assert Sheet.model_validate(saved).to_json_dict() == saved


def test_derive_sections_track_b_ends_before_next_pre_section() -> None:
    derived = derive_sections(load(TRACK_B))

    rows = [(d.name, d.pre_start_s, d.start_s, d.end_s, d.empty) for d in derived]
    assert rows == [
        ("INTRO", 0.0, 0.0, 15.442, False),
        ("ONDATA", 15.442, 15.442, 56.584, False),
        ("STEALTH", 56.584, 70.299, 135.442, False),
        ("SCOPERTI", 135.442, 138.870, 193.727, False),
        ("CODA", 193.727, 193.727, 228.362, False),
    ]


def test_derive_sections_pre_covering_previous_body_flags_it_empty() -> None:
    sheet = Sheet.model_validate(
        base(
            sezioni=[
                {"nome": "INTRO", "inizio_s": 0.0, "pre_s": None, "a_fine": "prosegui"},
                {"nome": "A", "inizio_s": 10.0, "pre_s": None, "a_fine": "loop"},
                {"nome": "B", "inizio_s": 20.0, "pre_s": 10.0, "a_fine": "loop"},
            ]
        )
    )

    a = derive_sections(sheet)[1]

    assert (a.start_s, a.end_s, a.empty) == (10.0, 10.0, True)


def test_derive_sections_uses_end_marker_for_last_section() -> None:
    sheet = Sheet.model_validate(base(fine_s=90.0))

    assert derive_sections(sheet)[2].end_s == 90.0


def test_derive_sections_end_before_track_end_adds_playable_end_section() -> None:
    sheet = Sheet.model_validate(base(fine_s=90.0))

    end = derive_sections(sheet)[-1]

    assert (end.index, end.name, end.pre_start_s, end.start_s, end.end_s, end.on_end) == (
        3,
        "END",
        90.0,
        90.0,
        100.0,
        "prosegui",
    )
    assert not end.empty and locate(derive_sections(sheet), 95.0).index == 3


def test_derive_sections_end_at_track_end_adds_no_section() -> None:
    sheet = Sheet.model_validate(base(fine_s=99.95))

    assert [d.name for d in derive_sections(sheet)] == ["INTRO", "A", "B"]


@pytest.mark.parametrize(
    ("t", "expected"),
    [
        (0.0, (0, False)),
        (9.99, (0, False)),
        (10.0, (1, False)),
        (17.99, (1, False)),
        (18.0, (2, True)),  # pre-sezione di B: appartiene a B
        (19.99, (2, True)),
        (20.0, (2, False)),
        (99.0, (2, False)),
        (150.0, (2, False)),
    ],
)
def test_locate_position_in_body_or_pre_section(t: float, expected: tuple[int, bool]) -> None:
    derived = derive_sections(Sheet.model_validate(base()))

    found = locate(derived, t)

    assert (found.index, found.in_pre) == expected


def test_locate_skips_empty_body() -> None:
    sheet = Sheet.model_validate(
        base(
            sezioni=[
                {"nome": "INTRO", "inizio_s": 0.0, "pre_s": None, "a_fine": "prosegui"},
                {"nome": "A", "inizio_s": 10.0, "pre_s": None, "a_fine": "loop"},
                {"nome": "B", "inizio_s": 20.0, "pre_s": 10.0, "a_fine": "loop"},
            ]
        )
    )

    found = locate(derive_sections(sheet), 12.0)

    assert (found.index, found.in_pre) == (2, True)


def test_locate_before_first_section_with_pre_belongs_to_it() -> None:
    sheet = Sheet.model_validate(
        base(
            sezioni=[
                {"nome": "A", "inizio_s": 5.0, "pre_s": 2.0, "a_fine": "loop"},
            ]
        )
    )

    found = locate(derive_sections(sheet), 1.0)

    assert (found.index, found.in_pre) == (0, True)


@pytest.mark.parametrize(
    ("changes", "message"),
    [
        ({"sezioni": []}, "almeno una sezione"),
        (
            {
                "sezioni": [
                    {"nome": "A", "inizio_s": 10.0, "pre_s": None, "a_fine": "loop"},
                    {"nome": "B", "inizio_s": 5.0, "pre_s": None, "a_fine": "loop"},
                ]
            },
            "ordine",
        ),
        (
            {
                "sezioni": [
                    {"nome": "A", "inizio_s": 0.0, "pre_s": None, "a_fine": "loop"},
                    {"nome": "A", "inizio_s": 5.0, "pre_s": None, "a_fine": "loop"},
                ]
            },
            "nomi",
        ),
        (
            {
                "sezioni": [
                    {"nome": "A", "inizio_s": 0.0, "pre_s": None, "a_fine": "loop"},
                    {"nome": "B", "inizio_s": 5.0, "pre_s": 5.0, "a_fine": "loop"},
                ]
            },
            "pre-sezione",
        ),
        (
            {
                "sezioni": [
                    {"nome": "A", "inizio_s": 3.0, "pre_s": 2.0, "a_fine": "loop"},
                    {"nome": "B", "inizio_s": 5.0, "pre_s": 1.0, "a_fine": "loop"},
                ]
            },
            "pre-sezione",
        ),
        ({"sezioni": [{"nome": " ", "inizio_s": 0.0, "pre_s": None, "a_fine": "loop"}]}, "nome"),
        ({"sezioni": [{"nome": "end", "inizio_s": 0.0, "pre_s": None, "a_fine": "loop"}]}, "END"),
        ({"fine_s": 101.0}, "fine"),
        ({"fine_s": 20.0}, "fine"),
        ({"griglia": {"bpm": 0, "prima_battuta_s": 0, "battiti_per_battuta": 4}}, "bpm"),
        (
            {"sezioni": [{"nome": "A", "inizio_s": 0.0, "pre_s": None, "a_fine": "ripeti"}]},
            "a_fine",
        ),
        ({"campo_sconosciuto": 1}, "campo_sconosciuto"),
    ],
)
def test_sheet_validation_rejects_inconsistent_data(changes: dict[str, Any], message: str) -> None:
    with pytest.raises(ValidationError, match=message):
        Sheet.model_validate(base(**changes))


def test_sheet_without_grid_is_valid() -> None:
    assert Sheet.model_validate(base(griglia=None)).grid is None


def test_sheet_without_turn_and_section_fades_uses_track_defaults() -> None:
    sheet = Sheet.model_validate(base())

    assert sheet.turn_bars == 1
    assert [(s.turn_bars, s.fade_ms) for s in sheet.sections] == [(None, None)] * 3


def test_turn_and_section_fades_round_trip_and_absent_ones_stay_absent() -> None:
    data = base(giro_battute=4)
    data["sezioni"][1] |= {"giro_battute": 2, "dissolvenza_ms": 0}
    data["sezioni"][2] |= {"dissolvenza_ms": 250}

    saved = Sheet.model_validate(data).to_json_dict()

    assert saved["giro_battute"] == 4
    assert [(s.get("giro_battute"), s.get("dissolvenza_ms")) for s in saved["sezioni"]] == [
        (None, None),
        (2, 0),
        (None, 250),
    ]
    assert "giro_battute" not in saved["sezioni"][0] and "dissolvenza_ms" not in saved["sezioni"][0]
    assert Sheet.model_validate(saved).to_json_dict() == saved


@pytest.mark.parametrize(
    "changes",
    [
        {"giro_battute": 0},
        {"sezioni": [{"nome": "A", "inizio_s": 0.0, "giro_battute": 0}]},
        {"sezioni": [{"nome": "A", "inizio_s": 0.0, "dissolvenza_ms": -1}]},
    ],
)
def test_turn_below_one_bar_or_negative_fade_is_rejected(changes: dict[str, Any]) -> None:
    with pytest.raises(ValidationError, match="greater than or equal"):
        Sheet.model_validate(base(**changes))


def test_new_sheet_has_intro_at_zero_and_end_at_track_end() -> None:
    track = Track("x", "Album/x.mp3", "X", "Artista", "Album", 123.4)

    sheet = new_sheet(track)

    assert (sheet.file, sheet.title, sheet.duration_s, sheet.end_s) == (
        "Album/x.mp3",
        "X",
        123.4,
        123.4,
    )
    assert [(s.name, s.start_s, s.pre_s, s.on_end) for s in sheet.sections] == [
        ("INTRO", 0.0, None, "loop")
    ]
    assert sheet.grid is None and sheet.fades.jump == 1000 and sheet.fades.loop == 30


def test_grid_bar_math_in_four_four_and_three_four() -> None:
    kang = Grid(bpm=108.0, first_bar_s=2.095, beats_per_bar=4)
    waltz = Grid(bpm=90.0, first_bar_s=0.5, beats_per_bar=3)

    assert bar_length_s(108.0, 4) == pytest.approx(240 / 108)
    assert bar_length_s(90.0, 3) == pytest.approx(2.0)
    assert bar_start_s(kang, 7) == pytest.approx(17.651, abs=0.001)
    assert bar_index_at(kang, 17.651) == 7
    assert bar_index_at(kang, 17.0) == 6
    assert bar_index_at(kang, 0.0) == -1
    assert bar_index_at(waltz, 4.49) == 1


def test_bar_index_tolerates_start_times_rounded_to_milliseconds() -> None:
    kang = Grid(bpm=108.0, first_bar_s=2.095, beats_per_bar=4)

    assert bar_index_at(kang, 53.206) == 23
    assert bar_index_at(kang, 88.762) == 39


def test_snap_to_bar_picks_nearest_boundary() -> None:
    kang = Grid(bpm=108.0, first_bar_s=2.095, beats_per_bar=4)

    assert snap_to_bar(kang, 18.5) == pytest.approx(bar_start_s(kang, 7))
    assert snap_to_bar(kang, 19.0) == pytest.approx(bar_start_s(kang, 8))


def test_snap_to_bar_clamps_negative_bar_to_zero() -> None:
    kang = Grid(bpm=108.0, first_bar_s=2.095, beats_per_bar=4)

    # la battuta -1 comincia a -0,127 s: è la più vicina, ma il brano comincia a 0
    assert snap_to_bar(kang, 0.1) == 0.0


def test_to_samples_rounds_to_nearest() -> None:
    assert to_samples(2.095, 48000) == 100560
    assert to_samples(240 / 108, 48000) == 106667

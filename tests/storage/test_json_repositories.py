from __future__ import annotations

import json
import shutil
from datetime import UTC, datetime
from pathlib import Path

import pytest

from lettore.domain.defaults import CustomColors, Defaults
from lettore.domain.director import Click
from lettore.domain.sheet import Sheet
from lettore.domain.soundboard import Board
from lettore.storage.json_repositories import (
    JsonChangeLogRepository,
    JsonClickRepository,
    JsonDefaultsRepository,
    JsonPlaylistRepository,
    JsonSheetRepository,
    JsonSoundboardRepository,
    check_id,
    write_atomic,
)
from lettore.storage.repositories import ChangeLogEntry, Playlist
from lettore.storage.soundboard_examples import seed_examples

SCHEDE = Path(__file__).resolve().parents[1] / "fixtures" / "schede"
TRACK_A_ID = "brano-a"


@pytest.fixture
def sheets(tmp_path: Path) -> JsonSheetRepository:
    directory = tmp_path / "schede"
    shutil.copytree(SCHEDE, directory)
    return JsonSheetRepository(directory)


def test_sheet_repository_lists_and_loads_real_sheets(sheets: JsonSheetRepository) -> None:
    # le schede di prova ci sono; quelle create dall'utente possono aggiungersi
    assert {"brano-b", TRACK_A_ID} <= set(sheets.list_ids())
    sheet = sheets.get(TRACK_A_ID)
    assert sheet is not None and sheet.title == "Brano A"


def test_saving_a_format_1_sheet_keeps_a_copy_of_the_old_file_once(
    sheets: JsonSheetRepository, tmp_path: Path
) -> None:
    original = (tmp_path / "schede" / f"{TRACK_A_ID}.json").read_text()
    assert json.loads(original)["versione_formato"] == 1
    sheet = sheets.get(TRACK_A_ID)
    assert sheet is not None

    sheets.save(TRACK_A_ID, sheet)
    sheets.save(TRACK_A_ID, sheet.model_copy(update={"title": "Seconda"}))

    copy = tmp_path / "schede" / "formato-1" / f"{TRACK_A_ID}.json"
    assert copy.read_text() == original
    assert (
        json.loads((tmp_path / "schede" / f"{TRACK_A_ID}.json").read_text())["versione_formato"]
        == 2
    )
    assert TRACK_A_ID in sheets.list_ids() and "formato-1" not in sheets.list_ids()


def test_saving_a_new_or_format_2_sheet_makes_no_copy(
    sheets: JsonSheetRepository, tmp_path: Path
) -> None:
    sheet = sheets.get(TRACK_A_ID)
    assert sheet is not None

    sheets.save("nuova", sheet)
    sheets.save("nuova", sheet)

    assert not (tmp_path / "schede" / "formato-1").exists()


def test_sheet_repository_missing_id_returns_none(sheets: JsonSheetRepository) -> None:
    assert sheets.get("non-esiste") is None


def test_sheet_repository_save_round_trips_and_leaves_no_temp_file(
    sheets: JsonSheetRepository, tmp_path: Path
) -> None:
    sheet = sheets.get(TRACK_A_ID)
    assert sheet is not None
    changed = sheet.model_copy(update={"title": "Brano A (prova)"})

    sheets.save(TRACK_A_ID, changed)

    assert sheets.get(TRACK_A_ID) == changed
    files = sorted(p.name for p in (tmp_path / "schede").iterdir() if p.is_file())
    assert all(name.endswith(".json") for name in files)
    stored = json.loads((tmp_path / "schede" / f"{TRACK_A_ID}.json").read_text())
    assert stored["titolo"] == "Brano A (prova)" and "sezioni" in stored


def test_sheet_repository_rejects_unsafe_id(sheets: JsonSheetRepository) -> None:
    sheet = sheets.get(TRACK_A_ID)
    assert sheet is not None
    with pytest.raises(ValueError):
        sheets.save("../fuori", sheet)


def test_sheet_repository_invalid_file_raises_clear_error(tmp_path: Path) -> None:
    (tmp_path / "rotta.json").write_text('{"titolo": 3}')

    with pytest.raises(ValueError, match="rotta"):
        JsonSheetRepository(tmp_path).get("rotta")


def test_change_log_appends_and_lists_newest_first(tmp_path: Path) -> None:
    log = JsonChangeLogRepository(tmp_path / "registro" / "registro.jsonl")
    before = Sheet.model_validate_json((SCHEDE / f"{TRACK_A_ID}.json").read_text())
    after = before.model_copy(update={"title": "Nuovo"})
    first = ChangeLogEntry(datetime(2026, 10, 3, 12, 0, tzinfo=UTC), TRACK_A_ID, None, before)
    second = ChangeLogEntry(datetime(2026, 10, 3, 13, 0, tzinfo=UTC), TRACK_A_ID, before, after)

    log.append(first)
    log.append(second)

    assert log.list() == [second, first]
    lines = (tmp_path / "registro" / "registro.jsonl").read_text().splitlines()
    assert len(lines) == 2
    assert json.loads(lines[1])["dopo"]["titolo"] == "Nuovo"
    assert json.loads(lines[0])["prima"] is None


def test_change_log_empty_when_file_missing(tmp_path: Path) -> None:
    assert JsonChangeLogRepository(tmp_path / "manca.jsonl").list() == []


def test_playlist_repository_crud(tmp_path: Path) -> None:
    repo = JsonPlaylistRepository(tmp_path / "playlist")
    playlist = Playlist(id="stealth", name="Stealth", tracks=(TRACK_A_ID, "altro"))

    repo.save(playlist)

    assert repo.get("stealth") == playlist
    assert repo.list() == [playlist]
    stored = json.loads((tmp_path / "playlist" / "stealth.json").read_text())
    assert stored == {"id": "stealth", "nome": "Stealth", "brani": [TRACK_A_ID, "altro"]}
    repo.delete("stealth")
    assert repo.get("stealth") is None and repo.list() == []


def test_click_repository_defaults_saves_and_survives_a_broken_file(tmp_path: Path) -> None:
    repo = JsonClickRepository(tmp_path / "clic.json")
    assert repo.get() == Click()

    repo.save(Click(True, 0.8, "bip"))
    assert json.loads((tmp_path / "clic.json").read_text()) == {
        "acceso": True,
        "volume": 0.8,
        "suono": "bip",
    }
    assert JsonClickRepository(tmp_path / "clic.json").get() == Click(True, 0.8, "bip")

    (tmp_path / "clic.json").write_text('{"acceso": "forse", "suono": "campanaccio"}')
    assert repo.get() == Click()


def test_defaults_repository_saves_and_survives_a_broken_file(tmp_path: Path) -> None:
    repo = JsonDefaultsRepository(tmp_path / "predefiniti.json")
    assert repo.get() == Defaults()
    assert (Defaults().dissolvenza_brani_ms, Defaults().musica_sotto_colpi) == (3000, 0.5)

    changed = Defaults(dissolvenza_brani_ms=1500, volume_soundboard=0.7)
    repo.save(changed)
    assert json.loads((tmp_path / "predefiniti.json").read_text())["dissolvenza_brani_ms"] == 1500
    assert JsonDefaultsRepository(tmp_path / "predefiniti.json").get() == changed

    (tmp_path / "predefiniti.json").write_text("{non è json")
    assert repo.get() == Defaults()
    (tmp_path / "predefiniti.json").write_text('{"musica_sotto_colpi": 7}')
    assert repo.get() == Defaults()


def test_defaults_color_is_normalized_to_lowercase_six_digits() -> None:
    colors = CustomColors(fondo="#FF0000", primario="#0f8", secondario="#ABCDEF")

    assert (colors.fondo, colors.primario, colors.secondario) == ("#ff0000", "#00ff88", "#abcdef")


def test_defaults_repository_keeps_the_valid_values_around_a_bad_color(tmp_path: Path) -> None:
    path = tmp_path / "predefiniti.json"
    colors = {"fondo": "#FF0000", "primario": "#0f8", "secondario": "rosso"}
    path.write_text(
        json.dumps({"dissolvenza_brani_ms": 1500, "tema": "personale", "colori_personali": colors})
    )

    defaults = JsonDefaultsRepository(path).get()

    assert defaults.dissolvenza_brani_ms == 1500 and defaults.tema == "personale"
    assert defaults.colori_personali == CustomColors(
        fondo="#ff0000", primario="#00ff88", secondario=CustomColors().secondario
    )


def test_defaults_repository_keeps_the_other_values_around_an_out_of_range_one(
    tmp_path: Path,
) -> None:
    path = tmp_path / "predefiniti.json"
    path.write_text('{"dissolvenza_brani_ms": 1500, "musica_sotto_colpi": 7}')

    assert JsonDefaultsRepository(path).get() == Defaults(dissolvenza_brani_ms=1500)


# --- soundboard --------------------------------------------------------------------------


def _board(board_id: str, name: str) -> Board:
    return Board(id=board_id, nome=name, gruppi=["Suoni"], suoni=[], scene=[], ducking=True)


def test_soundboard_round_trip_and_list_by_name(tmp_path: Path) -> None:
    repo = JsonSoundboardRepository(tmp_path / "tavole")
    repo.save(_board("b", "Zeta"))
    repo.save(_board("a", "Alfa"))

    assert repo.get("a") == _board("a", "Alfa")
    assert [b.name for b in repo.list()] == ["Alfa", "Zeta"]
    data = json.loads((tmp_path / "tavole" / "a.json").read_text())
    assert data["versione"] == 2 and data["nome"] == "Alfa"


def _v1_text(*ids: str) -> str:
    sounds = [
        {
            "id": i,
            "nome": i,
            "tipo": "colpo",
            "gruppo": "Suoni",
            "varianti": [{"file": f"{i}.wav", "durata_s": 1.0}],
        }
        for i in ids
    ]
    board = {"versione": 1, "id": "v", "nome": "Vecchia", "gruppi": ["Suoni"], "suoni": sounds}
    return json.dumps(board, indent=2) + "\n"


def test_soundboard_v1_file_is_read_with_the_keys_it_had_by_position(tmp_path: Path) -> None:
    folder = tmp_path / "tavole"
    folder.mkdir()
    (folder / "v.json").write_text(_v1_text("a", "b", "c"), encoding="utf-8")

    board = JsonSoundboardRepository(folder).get("v")

    assert board is not None
    assert [s.key for s in board.sounds] == ["1", "2", "3"]
    assert [b.id for b in JsonSoundboardRepository(folder).list()] == ["v"]


def test_soundboard_v1_file_is_left_alone_until_it_is_saved(tmp_path: Path) -> None:
    folder = tmp_path / "tavole"
    folder.mkdir()
    (folder / "v.json").write_text(_v1_text("a"), encoding="utf-8")

    JsonSoundboardRepository(folder).get("v")

    assert (folder / "v.json").read_text(encoding="utf-8") == _v1_text("a")
    assert not (folder / "v.v1.bak").exists()


def test_soundboard_saving_a_v1_file_keeps_a_v1_bak_copy_next_to_it(tmp_path: Path) -> None:
    folder = tmp_path / "tavole"
    folder.mkdir()
    (folder / "v.json").write_text(_v1_text("a", "b"), encoding="utf-8")
    repo = JsonSoundboardRepository(folder)
    board = repo.get("v")
    assert board is not None

    repo.save(board)

    assert (folder / "v.v1.bak").read_text(encoding="utf-8") == _v1_text("a", "b")
    saved = json.loads((folder / "v.json").read_text(encoding="utf-8"))
    assert saved["versione"] == 2
    assert [s["tasto"] for s in saved["suoni"]] == ["1", "2"]


def test_soundboard_the_v1_bak_is_not_overwritten_by_later_saves(tmp_path: Path) -> None:
    folder = tmp_path / "tavole"
    folder.mkdir()
    (folder / "v.json").write_text(_v1_text("a"), encoding="utf-8")
    repo = JsonSoundboardRepository(folder)
    board = repo.get("v")
    assert board is not None

    repo.save(board)
    repo.save(board.model_copy(update={"name": "Nuova"}))

    assert (folder / "v.v1.bak").read_text(encoding="utf-8") == _v1_text("a")
    assert [b.name for b in repo.list()] == ["Nuova"]  # il .bak non è una soundboard


def test_soundboard_saving_a_v2_file_leaves_no_bak(tmp_path: Path) -> None:
    folder = tmp_path / "tavole"
    repo = JsonSoundboardRepository(folder)

    repo.save(_board("a", "Alfa"))
    repo.save(_board("a", "Alfa 2"))

    assert not list(folder.glob("*.bak"))


def test_soundboard_list_skips_an_unreadable_file(tmp_path: Path) -> None:
    repo = JsonSoundboardRepository(tmp_path / "tavole")
    repo.save(_board("a", "Alfa"))
    (tmp_path / "tavole" / "rotta.json").write_text("{")

    assert [b.id for b in repo.list()] == ["a"]
    assert repo.get("rotta") is None


def test_soundboard_delete_and_bad_id(tmp_path: Path) -> None:
    repo = JsonSoundboardRepository(tmp_path / "tavole")
    repo.save(_board("a", "Alfa"))
    repo.delete("a")

    assert repo.get("a") is None
    with pytest.raises(ValueError):
        repo.get("../fuori")


def test_soundboard_examples_are_seeded_once_with_the_files_present(tmp_path: Path) -> None:
    sounds = tmp_path / "soundboard"
    sounds.mkdir()
    for name in ("Sparo 1.wav", "Brusio di locanda.wav"):
        (sounds / name).write_bytes(b"")
    repo = JsonSoundboardRepository(sounds / "tavole")

    seed_examples(repo, sounds)
    boards = {b.id: b for b in repo.list()}
    assert set(boards) == {"taverna-del-drago", "assedio-di-rocca-nera"}
    assert {b.setting for b in boards.values()} == {"Fantasy"}
    files = {v.file for b in boards.values() for s in b.sounds for v in s.variants}
    assert files == {"Sparo 1.wav", "Brusio di locanda.wav"}
    assert all(
        set(sc.sounds) <= {s.id for s in b.sounds} for b in boards.values() for sc in b.scenes
    )

    repo.delete("taverna-del-drago")
    seed_examples(repo, sounds)
    assert [b.id for b in repo.list()] == ["assedio-di-rocca-nera"]


def test_soundboard_examples_are_not_seeded_without_sounds(tmp_path: Path) -> None:
    repo = JsonSoundboardRepository(tmp_path / "soundboard" / "tavole")

    seed_examples(repo, tmp_path / "soundboard")
    assert repo.list() == []


def test_defaults_repository_drops_an_audio_value_this_app_cannot_use(tmp_path: Path) -> None:
    path = tmp_path / "predefiniti.json"
    path.write_text(
        json.dumps({"frequenza_hz": 12345, "api_audio": "asio", "buffer_ms": 120, "tema": "neon"})
    )

    defaults = JsonDefaultsRepository(path).get()

    assert (defaults.frequenza_hz, defaults.api_audio) == (None, "predefinita")
    assert (defaults.buffer_ms, defaults.tema) == (120, "neon")


def _legacy_defaults(tmp_path: Path, **saved: object) -> Defaults:
    """Un file scritto prima della Qualità: salvava sempre `frequenza_hz`, anche di fabbrica."""
    path = tmp_path / "predefiniti.json"
    path.write_text(json.dumps({"api_audio": "predefinita", "buffer_ms": None, **saved}))
    return JsonDefaultsRepository(path).get()


def test_a_legacy_file_with_the_factory_rate_follows_the_quality_level(tmp_path: Path) -> None:
    defaults = _legacy_defaults(tmp_path, frequenza_hz=48000)

    assert (defaults.qualita, defaults.frequenza_hz) == ("bassa", None)


@pytest.mark.parametrize("rate", [44100, 88200, 96000])
def test_a_legacy_file_with_a_chosen_rate_keeps_it(tmp_path: Path, rate: int) -> None:
    defaults = _legacy_defaults(tmp_path, frequenza_hz=rate, buffer_ms=120)

    assert (defaults.frequenza_hz, defaults.buffer_ms) == (rate, 120)
    assert defaults.qualita == "bassa"


def test_a_legacy_file_without_audio_values_loads_with_the_default_level(tmp_path: Path) -> None:
    path = tmp_path / "predefiniti.json"
    path.write_text(json.dumps({"tema": "neon"}))

    defaults = JsonDefaultsRepository(path).get()

    assert (defaults.qualita, defaults.frequenza_hz, defaults.tema) == ("bassa", None, "neon")


def test_a_file_with_the_quality_keeps_an_explicit_48000(tmp_path: Path) -> None:
    path = tmp_path / "predefiniti.json"
    path.write_text(json.dumps({"qualita": "bassa", "frequenza_hz": 48000}))

    defaults = JsonDefaultsRepository(path).get()

    assert (defaults.qualita, defaults.frequenza_hz) == ("bassa", 48000)


def test_an_unknown_quality_in_the_file_falls_back_to_the_default_level(tmp_path: Path) -> None:
    path = tmp_path / "predefiniti.json"
    path.write_text(json.dumps({"qualita": "ultra", "tema": "neon"}))

    defaults = JsonDefaultsRepository(path).get()

    assert (defaults.qualita, defaults.tema) == ("bassa", "neon")


def test_saving_and_loading_the_quality_round_trips(tmp_path: Path) -> None:
    repo = JsonDefaultsRepository(tmp_path / "predefiniti.json")
    repo.save(Defaults(qualita="normale", frequenza_hz=48000))

    assert repo.get() == Defaults(qualita="normale", frequenza_hz=48000)


@pytest.mark.parametrize("item_id", ["brano\n", "../fuori", "a/b", ""])
def test_check_id_rejects_unsafe_ids(item_id: str) -> None:
    with pytest.raises(ValueError, match="id non valido"):
        check_id(item_id)


def test_check_id_accepts_word_characters_and_dashes() -> None:
    assert check_id("album-brano_2") == "album-brano_2"


def test_write_atomic_uses_a_different_temporary_name_each_time(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # due richieste che scrivono lo stesso file non devono pestarsi il file temporaneo
    temporary: list[str] = []
    real_replace = Path.replace

    def spy(self: Path, target: Path) -> Path:
        temporary.append(self.name)
        return real_replace(self, target)

    monkeypatch.setattr(Path, "replace", spy)
    target = tmp_path / "x.json"

    write_atomic(target, "uno")
    write_atomic(target, "due")

    assert target.read_text(encoding="utf-8") == "due"
    assert len(set(temporary)) == 2
    assert sorted(p.name for p in tmp_path.iterdir()) == ["x.json"]

"""La patch di Pd con un percorso non ASCII su Windows (profilo «C:\\Users\\Zoë»).

`pd.exe` è compilato con MinGW e legge `main(argc, argv)`: gli argomenti arrivano nella code page
ANSI, ma Pd li tratta come UTF-8 (`s_path.c`, `sys_open`): «ë» (0xEB in cp1252) non è UTF-8 valido
e la patch non si apre. Il motore passa quindi un percorso ASCII: il nome breve 8.3 o, se Windows
non lo dà, una copia delle patch in una cartella ASCII. Qui Windows è finto (`sys.platform` e le
funzioni di kernel32); la prova col Pd vero è in `tests/engine/test_pd_windows_real.py`.
"""

from __future__ import annotations

import asyncio
import subprocess
import sys
from pathlib import Path

import pytest

from lettore.engine import process as process_module
from lettore.engine import winpath
from lettore.engine.process import EngineConfig, EngineProcess


@pytest.fixture
def windows(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> Path:
    """Windows finto, senza nome breve (8.3 disattivato); ritorna `%PROGRAMDATA%`."""
    monkeypatch.setattr(sys, "platform", "win32")
    monkeypatch.setattr(winpath, "short_path", lambda path: None)
    program_data = tmp_path / "ProgramData"
    program_data.mkdir()
    monkeypatch.setenv("PROGRAMDATA", str(program_data))
    return program_data


def make_patches(root: Path, folder: str = "Zoë") -> Path:
    """Una cartella con la patch e una sua astrazione, come `engine/`; ritorna la patch."""
    engine = root / "Users" / folder / "engine"
    engine.mkdir(parents=True)
    (engine / "motore.pd").write_text("#N canvas 0 0 10 10 12;\n")
    (engine / "voce~.pd").write_text("#N canvas 0 0 10 10 12;\n")
    (engine / "leggimi.txt").write_text("non è una patch")
    return engine / "motore.pd"


def test_ascii_patch_leaves_an_ascii_path_alone(
    windows: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    patch = make_patches(tmp_path, "Mario")
    monkeypatch.setattr(winpath, "short_path", lambda path: pytest.fail("non serve"))

    assert winpath.ascii_patch(patch) == patch
    assert not any(windows.iterdir())  # nessuna copia


def test_ascii_patch_uses_the_short_name_when_windows_gives_an_ascii_one(
    windows: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    patch = make_patches(tmp_path)
    alias = tmp_path / "Users" / "ZOE~1"  # il nome 8.3 della cartella di prima
    alias.mkdir(parents=True)
    (alias / "motore.pd").write_text("")
    asked: list[str] = []

    def short(path: str) -> str:
        asked.append(path)
        return str(alias / "motore.pd")

    monkeypatch.setattr(winpath, "short_path", short)

    assert winpath.ascii_patch(patch) == alias / "motore.pd"
    assert asked == [str(patch)]
    assert not any(windows.iterdir())


@pytest.mark.parametrize("short", [None, "same"])
def test_ascii_patch_copies_the_patches_to_an_ascii_folder_without_a_short_name(
    short: str | None, windows: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """8.3 disattivato: `GetShortPathNameW` ridà il percorso lungo, o niente."""
    patch = make_patches(tmp_path)
    monkeypatch.setattr(winpath, "short_path", lambda path: str(patch) if short == "same" else None)

    found = winpath.ascii_patch(patch)

    assert str(found).isascii()
    assert found.name == "motore.pd" and found.parent.parent == windows
    assert found.read_text() == patch.read_text()
    assert (found.parent / "voce~.pd").is_file()  # le astrazioni accanto alla patch
    assert not (found.parent / "leggimi.txt").exists()  # solo le patch


def test_ascii_patch_copy_follows_the_source_when_it_changes(windows: Path, tmp_path: Path) -> None:
    patch = make_patches(tmp_path)
    first = winpath.ascii_patch(patch)
    assert str(first).isascii()
    patch.write_text("#N canvas 1 1 10 10 12;\n")

    assert winpath.ascii_patch(patch) == first
    assert first.read_text() == "#N canvas 1 1 10 10 12;\n"


def test_ascii_patch_copies_of_two_users_do_not_share_a_folder(
    windows: Path, tmp_path: Path
) -> None:
    """ProgramData non è di nessuno: la cartella di un utente non deve bloccare l'altro."""
    one = winpath.ascii_patch(make_patches(tmp_path, "Zoë"))
    two = winpath.ascii_patch(make_patches(tmp_path, "José"))

    assert str(one).isascii() and str(two).isascii()
    assert one.parent != two.parent


@pytest.mark.parametrize("program_data", [None, "C:\\Dati\\Zoë"])
def test_ascii_patch_without_an_ascii_program_data_says_so(
    program_data: str | None, windows: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    patch = make_patches(tmp_path)
    if program_data is None:
        monkeypatch.delenv("PROGRAMDATA")
    else:
        monkeypatch.setenv("PROGRAMDATA", program_data)

    with pytest.raises(winpath.AsciiPathUnavailable, match="non ASCII"):
        winpath.ascii_patch(patch)


def test_ascii_patch_elsewhere_than_windows_changes_nothing(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(sys, "platform", "darwin")
    patch = make_patches(tmp_path)

    assert winpath.ascii_patch(patch) == patch


def test_short_path_outside_windows_is_none() -> None:
    assert winpath.short_path(str(Path("/tmp/x"))) is None


def test_command_line_takes_the_patch_it_is_given(windows: Path) -> None:
    line = EngineConfig(patch=Path("C:/Users/Zoë/motore.pd")).command_line(
        Path("C:/Pd/bin/pd.com"), 3010, patch=Path("C:/ProgramData/x/motore.pd")
    )

    assert line[-1] == str(Path("C:/ProgramData/x/motore.pd"))


def test_engine_start_on_windows_gives_pd_an_ascii_patch(
    windows: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    patch = make_patches(tmp_path)
    monkeypatch.setattr(subprocess, "CREATE_NO_WINDOW", 0x08000000, raising=False)
    seen: list[str] = []

    async def fake_spawn(*line: str, **kwargs: object) -> None:
        seen.extend(line)
        raise RuntimeError("fermo qui: niente processo vero")

    monkeypatch.setattr(asyncio, "create_subprocess_exec", fake_spawn)
    pd = tmp_path / "pd.com"
    pd.write_text("")
    engine = EngineProcess(EngineConfig(pd_path=pd, patch=patch, no_audio=True))

    with pytest.raises(RuntimeError, match="fermo qui"):
        asyncio.run(engine.start())

    assert seen[-1].isascii()
    assert Path(seen[-1]).read_text() == patch.read_text()
    assert engine.command_line is not None and engine.command_line[-1] == seen[-1]


def test_engine_start_on_windows_with_no_ascii_folder_is_unavailable_not_a_crash(
    windows: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    patch = make_patches(tmp_path)
    monkeypatch.delenv("PROGRAMDATA")
    monkeypatch.setattr(subprocess, "CREATE_NO_WINDOW", 0x08000000, raising=False)
    monkeypatch.setattr(
        asyncio, "create_subprocess_exec", lambda *a, **k: pytest.fail("Pd non deve partire")
    )
    pd = tmp_path / "pd.com"
    pd.write_text("")
    engine = EngineProcess(EngineConfig(pd_path=pd, patch=patch, no_audio=True))

    with pytest.raises(process_module.EngineUnavailable, match="non ASCII"):
        asyncio.run(engine.start())

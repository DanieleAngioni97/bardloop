from __future__ import annotations

import subprocess
from pathlib import Path

import pytest

from scripts.installa_app import istanze, sostituisci, togli_nomi_precedenti


def app(path: Path, versione: str) -> Path:
    (path / "Contents" / "MacOS").mkdir(parents=True)
    (path / "Contents" / "MacOS" / "Undertone").write_text(versione)
    (path / "Contents" / "collegamento").symlink_to("MacOS")
    return path


def test_sostituisci_puts_the_old_app_in_the_trash(tmp_path: Path) -> None:
    nuova = app(tmp_path / "dist" / "Undertone.app", "nuova")
    installata = app(tmp_path / "Applications" / "Undertone.app", "vecchia")
    cestino = tmp_path / "Cestino"
    cestino.mkdir()

    vecchia = sostituisci(nuova, installata, cestino)

    assert (installata / "Contents" / "MacOS" / "Undertone").read_text() == "nuova"
    assert (installata / "Contents" / "collegamento").is_symlink()
    assert vecchia is not None and vecchia.parent == cestino
    assert (vecchia / "Contents" / "MacOS" / "Undertone").read_text() == "vecchia"


def test_sostituisci_installs_when_missing(tmp_path: Path) -> None:
    nuova = app(tmp_path / "dist" / "Undertone.app", "nuova")
    installata = tmp_path / "Applications" / "Undertone.app"
    (tmp_path / "Applications").mkdir()

    assert sostituisci(nuova, installata, tmp_path) is None
    assert (installata / "Contents" / "MacOS" / "Undertone").read_text() == "nuova"


def test_istanze_reads_the_bundle_path(monkeypatch: pytest.MonkeyPatch) -> None:
    uscita = (
        "101 /Applications/Undertone.app/Contents/MacOS/Undertone\n"
        "202 /x/dist/Undertone.app/Contents/MacOS/Undertone -psn\n"
        "303 /Applications/Lettore Adattivo.app/Contents/MacOS/Lettore Adattivo\n"
    )
    monkeypatch.setattr(
        subprocess, "run", lambda *a, **k: subprocess.CompletedProcess(a, 0, uscita, "")
    )

    assert istanze() == {
        101: Path("/Applications/Undertone.app"),
        202: Path("/x/dist/Undertone.app"),
        303: Path("/Applications/Lettore Adattivo.app"),
    }


def test_togli_nomi_precedenti_moves_the_old_app_to_the_trash(tmp_path: Path) -> None:
    applicazioni = tmp_path / "Applications"
    vecchia = app(applicazioni / "Lettore Adattivo.app", "vecchia")
    cestino = tmp_path / "Cestino"
    cestino.mkdir()

    spostate = togli_nomi_precedenti(applicazioni, cestino)

    assert not vecchia.exists()
    assert len(spostate) == 1 and spostate[0].parent == cestino
    assert spostate[0].name.startswith("Lettore Adattivo ")


def test_togli_nomi_precedenti_moves_every_old_name(tmp_path: Path) -> None:
    applicazioni = tmp_path / "Applications"
    app(applicazioni / "Undertone.app", "vecchia")
    app(applicazioni / "Lettore Adattivo.app", "più vecchia")
    attuale = app(applicazioni / "Bardloop.app", "attuale")
    cestino = tmp_path / "Cestino"
    cestino.mkdir()

    spostate = togli_nomi_precedenti(applicazioni, cestino)

    assert sorted(s.name.split(" ")[0] for s in spostate) == ["Lettore", "Undertone"]
    assert attuale.exists()


def test_togli_nomi_precedenti_without_old_app(tmp_path: Path) -> None:
    assert togli_nomi_precedenti(tmp_path, tmp_path) == []

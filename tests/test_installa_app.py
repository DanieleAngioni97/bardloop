from __future__ import annotations

import subprocess
import sys
from pathlib import Path

import pytest

from scripts.installa_app import istanze, sostituisci, togli_nomi_precedenti

# lo script installa solo l'app macOS: /Applications, il Cestino, i collegamenti simbolici
pytestmark = pytest.mark.skipif(sys.platform != "darwin", reason="l'installazione è solo macOS")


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


def test_chiudi_app_leaves_copies_outside_applications_alone(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    from scripts import installa_app

    applicazioni = tmp_path / "Applications"
    di_un_worktree = Path("/x/.claude/worktrees/agente/dist/Bardloop.app")
    aperte = {101: applicazioni / "Bardloop.app", 202: di_un_worktree}
    chiuse: list[str] = []

    def quit_app(comando: list[str], **_: object) -> subprocess.CompletedProcess[str]:
        chiuse.append(comando[-1])
        aperte.pop(101, None)
        return subprocess.CompletedProcess(comando, 0, "", "")

    monkeypatch.setattr(installa_app, "APPLICAZIONI", applicazioni)
    monkeypatch.setattr(installa_app, "istanze", lambda: dict(aperte))
    monkeypatch.setattr(installa_app.subprocess, "run", quit_app)

    installa_app.chiudi_app()

    assert chiuse == [f'quit app "{applicazioni / "Bardloop.app"}"']
    assert aperte == {202: di_un_worktree}
    assert not installa_app.app_aperta()


def test_richiedi_app_chiusa_stops_without_closing_an_open_installed_copy(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    from scripts import installa_app

    applicazioni = tmp_path / "Applications"
    chiamate: list[list[str]] = []
    monkeypatch.setattr(installa_app, "APPLICAZIONI", applicazioni)
    monkeypatch.setattr(installa_app, "istanze", lambda: {101: applicazioni / "Bardloop.app"})
    monkeypatch.setattr(installa_app.subprocess, "run", lambda c, **_: chiamate.append(c))

    with pytest.raises(SystemExit, match="Cmd\\+Q"):
        installa_app.richiedi_app_chiusa()

    assert chiamate == []


def test_richiedi_app_chiusa_passes_when_only_worktree_copies_are_open(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    from scripts import installa_app

    di_un_worktree = Path("/x/.claude/worktrees/agente/dist/Bardloop.app")
    monkeypatch.setattr(installa_app, "APPLICAZIONI", tmp_path / "Applications")
    monkeypatch.setattr(installa_app, "istanze", lambda: {202: di_un_worktree})

    installa_app.richiedi_app_chiusa()


def test_main_stops_before_replacing_when_the_app_is_opened_during_the_build(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """La build dura un minuto: Bardloop può essere stata riaperta nel frattempo."""
    from scripts import installa_app

    applicazioni = tmp_path / "Applications"
    aperte: dict[int, Path] = {}
    toccate: list[str] = []

    def run(comando: list[str], **_: object) -> subprocess.CompletedProcess[str]:
        if comando[:2] == ["make", "app"]:
            aperte[101] = applicazioni / "Bardloop.app"  # la persona la riapre durante la build
        return subprocess.CompletedProcess(comando, 0, "", "")

    monkeypatch.setattr(installa_app, "APPLICAZIONI", applicazioni)
    monkeypatch.setattr(installa_app, "istanze", lambda: dict(aperte))
    monkeypatch.setattr(installa_app.subprocess, "run", run)
    monkeypatch.setattr(
        installa_app, "togli_nomi_precedenti", lambda *a: toccate.append("nomi") or []
    )
    monkeypatch.setattr(installa_app, "sostituisci", lambda *a: toccate.append("sostituisci"))

    with pytest.raises(SystemExit, match="Cmd\\+Q"):
        installa_app.main()

    assert toccate == []

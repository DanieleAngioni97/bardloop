from __future__ import annotations

import json
from pathlib import Path

import pytest

from scripts.pubblica import (
    NameLeak,
    check_names,
    export,
    names_from_file_path,
    private_names,
    select_paths,
)


def test_names_from_file_path_keep_album_artist_and_title() -> None:
    names = names_from_file_path("Colonna Sonora/cd2/04 - Gran Compositore - Notte al porto.mp3")

    assert names == {"Colonna Sonora", "Gran Compositore", "Notte al porto"}


def test_names_from_file_path_drop_track_numbers_and_short_parts() -> None:
    assert names_from_file_path("Disco/1-02 Rose di ferro.mp3") == {"Disco", "Rose di ferro"}
    assert names_from_file_path("ABC - Lunga strada/07 Mare.flac") == {"Lunga strada", "Mare"}


def test_private_names_collect_sheets_local_tracks_audio_and_extra_list(tmp_path: Path) -> None:
    sheets = tmp_path / "schede"
    sheets.mkdir()
    (sheets / "x.json").write_text(
        json.dumps({"titolo": "Notte al porto", "file": "Colonna Sonora/04 - Notte al porto.mp3"})
    )
    (sheets / "rotta.json").write_text("{non json")
    local = tmp_path / "brani-locali.toml"
    local.write_text('[a]\npercorso = "Album Segreto/01 - Uno.mp3"\nartista = "Autrice Vera"\n')
    audio = tmp_path / "audio"
    (audio / "Raccolta Privata").mkdir(parents=True)
    (audio / "Raccolta Privata" / "02 - Pioggia lenta.mp3").write_bytes(b"")
    (audio / ".soundboard-esempi").mkdir()
    (audio / ".soundboard-esempi" / "Lupo che ulula.ogg").write_bytes(b"")
    extra = tmp_path / "nomi-privati.txt"
    extra.write_text("# commento\nGioco Famoso\n!Notte al porto\n\n")

    names = private_names([sheets], local, audio, extra)

    assert {"Colonna Sonora", "Album Segreto", "Autrice Vera", "Raccolta Privata"} <= names
    assert {"Pioggia lenta", "Gioco Famoso"} <= names
    assert "Notte al porto" not in names  # «!» lo permette
    assert "Lupo che ulula" not in names  # suoni d'esempio, non musica


def test_check_names_finds_whole_words_without_case(tmp_path: Path) -> None:
    files = {
        "README.md": b"Prova con GIOCO famoso e altro\n",
        "src/a.py": b"lupone = 1  # non e' Lupo\n",
        "icona.icns": b"\x00\xffGioco Famoso",
    }

    leaks = check_names(files, {"Gioco Famoso", "Lupo"})

    assert leaks == [
        NameLeak("README.md", 1, "Gioco Famoso"),
        NameLeak("src/a.py", 1, "Lupo"),
    ]


def test_select_paths_keeps_listed_prefixes_and_drops_excluded() -> None:
    tracked = ["src/a.py", "docs/guida/uso.md", "docs/piani/m10.md", "scripts/x.py", "README.md"]
    rules = ["src/", "docs/guida/", "scripts/", "README.md", "!scripts/x.py"]

    assert select_paths(tracked, rules) == ["README.md", "docs/guida/uso.md", "src/a.py"]


def test_export_replaces_the_tree_but_keeps_git(tmp_path: Path) -> None:
    target = tmp_path / "pubblico"
    (target / ".git").mkdir(parents=True)
    (target / ".git" / "HEAD").write_text("ref")
    (target / "vecchio.txt").write_text("da togliere")

    export({"src/a.py": b"print()\n", "README.md": b"# Bardloop\n"}, target)

    assert (target / ".git" / "HEAD").read_text() == "ref"
    assert not (target / "vecchio.txt").exists()
    assert (target / "src" / "a.py").read_bytes() == b"print()\n"


def test_export_refuses_a_folder_that_is_not_a_repo(tmp_path: Path) -> None:
    with pytest.raises(FileNotFoundError):
        export({"a": b""}, tmp_path / "nulla")


def test_public_gitignore_drops_none_of_the_published_files(tmp_path: Path) -> None:
    """Il .gitignore del repo pubblico non deve escludere file da pubblicare (era successo con
    `soundboard/`, che prendeva anche frontend/src/components/soundboard)."""
    import subprocess

    from scripts.pubblica import ROOT, RULES, read_rules, select_paths

    # solo i percorsi: `committed_files` leggerebbe anche il contenuto, con un `git show` per file
    tracked = subprocess.run(
        ["git", "ls-tree", "-r", "--name-only", "HEAD"],
        cwd=ROOT,
        check=True,
        capture_output=True,
        text=True,
    ).stdout.splitlines()
    published = select_paths(tracked, read_rules(RULES))
    subprocess.run(["git", "init", "-q", str(tmp_path)], check=True)
    (tmp_path / ".gitignore").write_bytes((ROOT / "packaging" / "pubblico.gitignore").read_bytes())
    ignored = subprocess.run(
        ["git", "check-ignore", "--no-index", "--stdin"],
        cwd=tmp_path,
        input="\n".join(published),
        capture_output=True,
        text=True,
        check=False,
    ).stdout.split()

    assert ignored == []

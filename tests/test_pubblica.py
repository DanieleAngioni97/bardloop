from __future__ import annotations

import json
import re
import subprocess
from collections.abc import Callable
from pathlib import Path

import pytest

from scripts.pubblica import (
    PUBLIC_REMOTE,
    PUBLIC_REPO,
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


def test_private_dev_folders_never_reach_the_showcase() -> None:
    from scripts.pubblica import RULES, read_rules

    tracked = [
        "src/lettore/api/app.py",
        "src/lettore/privato/__init__.py",
        "frontend/src/privato/Commenti.tsx",
        "tests/privato/test_versioni.py",
    ]

    assert select_paths(tracked, read_rules(RULES)) == ["src/lettore/api/app.py"]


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


OWNER, NAME = PUBLIC_REPO.split("/")
WORK_REMOTE = f"git@github.com:{OWNER}/{NAME}-dev.git"  # il repo di lavoro privato
WRONG_REMOTES = [
    WORK_REMOTE,
    f"https://github.com/{OWNER}/{NAME}-dev.git",
    f"https://github.com/{OWNER}/{NAME}-lavoro.git",
    f"https://github.com/{OWNER.lower()}/{NAME}-Lavoro",
    f"git@github.com:SomeoneElse/{NAME}.git",
    f"https://github.com/{OWNER}/{NAME}-privata.git",
    f"https://gitlab.com/{OWNER}/{NAME}.git",
]


@pytest.fixture
def git_env(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Git isolato dalla configurazione dell'utente (firma, hook globali, nome e posta)."""
    config = tmp_path / "gitconfig-vuoto"
    config.write_text("")
    monkeypatch.setenv("GIT_CONFIG_GLOBAL", str(config))
    monkeypatch.setenv("GIT_CONFIG_SYSTEM", str(config))
    monkeypatch.setenv("GIT_CONFIG_NOSYSTEM", "1")
    for who in ("AUTHOR", "COMMITTER"):
        monkeypatch.setenv(f"GIT_{who}_NAME", "Prova")
        monkeypatch.setenv(f"GIT_{who}_EMAIL", "prova@example.com")


def _git(folder: Path, *args: str) -> str:
    return subprocess.run(
        ["git", *args], cwd=folder, check=True, capture_output=True, text=True
    ).stdout.strip()


def _init_with_remote(folder: Path, url: str) -> None:
    folder.mkdir(parents=True)
    _git(folder, "init", "-q", "-b", "main")
    if url:
        _git(folder, "remote", "add", "origin", url)


@pytest.mark.parametrize(
    "url",
    [
        f"git@github.com:{PUBLIC_REPO}.git",
        f"https://github.com/{PUBLIC_REPO}.git",
        f"https://github.com/{PUBLIC_REPO}",
        f"https://github.com/{PUBLIC_REPO.upper()}/",
        f"ssh://git@github.com/{PUBLIC_REPO}.git",
    ],
)
def test_remote_repo_reads_owner_and_name_from_ssh_and_https_urls(url: str) -> None:
    from scripts.pubblica import remote_repo

    assert remote_repo(url) == PUBLIC_REPO.lower()


def test_ensure_target_initializes_a_missing_folder_on_main_with_the_showcase_remote(
    tmp_path: Path, git_env: None
) -> None:
    from scripts.pubblica import ensure_target

    target = tmp_path / ".pubblico"

    ensure_target(target)

    assert _git(target, "branch", "--show-current") == "main"
    assert _git(target, "remote") == "origin"
    assert _git(target, "remote", "get-url", "origin") == PUBLIC_REMOTE
    assert PUBLIC_REMOTE.endswith(f":{PUBLIC_REPO}.git")
    assert _git(target, "rev-list", "--all", "--count") == "0"  # nessun fetch, nessun commit


def test_ensure_target_initializes_an_empty_existing_folder(tmp_path: Path, git_env: None) -> None:
    from scripts.pubblica import ensure_target

    target = tmp_path / ".pubblico"
    target.mkdir()

    ensure_target(target)

    assert _git(target, "remote", "get-url", "origin") == PUBLIC_REMOTE


def test_ensure_target_accepts_a_clone_of_the_showcase_and_changes_nothing(
    tmp_path: Path, git_env: None
) -> None:
    from scripts.pubblica import ensure_target

    url = f"https://github.com/{PUBLIC_REPO}.git"
    target = tmp_path / ".pubblico"
    _init_with_remote(target, url)

    ensure_target(target)

    assert _git(target, "remote", "get-url", "origin") == url


def test_ensure_target_adds_the_remote_to_a_repo_that_has_none(
    tmp_path: Path, git_env: None
) -> None:
    from scripts.pubblica import ensure_target

    target = tmp_path / ".pubblico"
    _init_with_remote(target, "")

    ensure_target(target)

    assert _git(target, "remote", "get-url", "origin") == PUBLIC_REMOTE


@pytest.mark.parametrize("url", WRONG_REMOTES)
def test_ensure_target_refuses_a_remote_that_is_not_the_showcase(
    tmp_path: Path, git_env: None, url: str
) -> None:
    from scripts.pubblica import WrongRemoteError, ensure_target

    target = tmp_path / ".pubblico"
    _init_with_remote(target, url)

    with pytest.raises(WrongRemoteError, match=re.escape(PUBLIC_REPO)):
        ensure_target(target)

    assert _git(target, "remote", "get-url", "origin") == url


def test_ensure_target_refuses_when_any_other_remote_points_to_the_private_repo(
    tmp_path: Path, git_env: None
) -> None:
    from scripts.pubblica import WrongRemoteError, ensure_target

    target = tmp_path / ".pubblico"
    _init_with_remote(target, PUBLIC_REMOTE)
    _git(target, "remote", "add", "privato", WORK_REMOTE)

    with pytest.raises(WrongRemoteError):
        ensure_target(target)


def test_ensure_target_refuses_a_folder_with_files_that_is_not_a_repo(
    tmp_path: Path, git_env: None
) -> None:
    from scripts.pubblica import ensure_target

    target = tmp_path / ".pubblico"
    target.mkdir()
    (target / "altro.txt").write_text("mio")

    with pytest.raises(FileExistsError):
        ensure_target(target)

    assert (target / "altro.txt").read_text() == "mio"
    assert not (target / ".git").exists()


def test_publish_copies_the_files_and_makes_one_commit_without_pushing(
    tmp_path: Path, git_env: None
) -> None:
    from scripts.pubblica import publish

    target = tmp_path / ".pubblico"
    files = {"src/a.py": b"print()\n", "README.md": b"# Bardloop\n"}

    changed = publish(files, target, "release: 1.2.3")

    assert changed is True
    assert (target / "src" / "a.py").read_bytes() == b"print()\n"
    assert _git(target, "log", "--format=%s") == "release: 1.2.3"
    assert _git(target, "branch", "--show-current") == "main"
    assert _git(target, "branch", "-r") == ""  # nessun push né fetch: nessun ramo remoto


def test_publish_a_second_time_with_the_same_files_makes_no_commit(
    tmp_path: Path, git_env: None
) -> None:
    from scripts.pubblica import publish

    target = tmp_path / ".pubblico"
    files = {"README.md": b"# Bardloop\n"}
    publish(files, target, "release: 1.2.3")

    assert publish(files, target, "chore: sync 1.2.3") is False
    assert _git(target, "rev-list", "--count", "HEAD") == "1"


def test_publish_to_the_private_repo_writes_nothing(tmp_path: Path, git_env: None) -> None:
    from scripts.pubblica import WrongRemoteError, publish

    target = tmp_path / ".pubblico"
    _init_with_remote(target, WORK_REMOTE)
    (target / "vecchio.txt").write_text("resta")

    with pytest.raises(WrongRemoteError):
        publish({"src/a.py": b"x"}, target, "release: 1.2.3")

    assert (target / "vecchio.txt").read_text() == "resta"
    assert not (target / "src").exists()
    assert _git(target, "rev-list", "--all", "--count") == "0"


@pytest.fixture
def run_main(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, git_env: None) -> Callable[..., int]:
    """`main()` su una destinazione temporanea e file finti, con un solo nome privato."""
    from scripts import pubblica

    monkeypatch.setattr(pubblica, "TARGET", tmp_path / ".pubblico")
    monkeypatch.setattr(pubblica, "committed_files", lambda _rules: {"src/a.py": b"x = 1\n"})
    monkeypatch.setattr(pubblica, "private_names", lambda *_args: {"Notte al porto"})

    def run(*args: str) -> int:
        monkeypatch.setattr("sys.argv", ["pubblica.py", *args])
        return pubblica.main()

    return run


def test_main_publishes_a_copy_without_private_files_and_prints_the_push_command(
    tmp_path: Path, run_main: Callable[..., int], caplog: pytest.LogCaptureFixture
) -> None:
    from scripts.pubblica import VERSION

    with caplog.at_level("INFO", logger="pubblica"):
        code = run_main()

    target = tmp_path / ".pubblico"
    assert code == 0
    published = sorted(
        path.relative_to(target).as_posix()
        for path in target.rglob("*")
        if path.is_file() and ".git" not in path.relative_to(target).parts
    )
    assert published == [".gitignore", "src/a.py"]
    assert _git(target, "log", "--format=%s") == f"chore: sync {VERSION}"
    assert "git -C .pubblico push origin main" in caplog.text
    assert _git(target, "branch", "-r") == ""


def test_main_uses_the_message_it_is_given(tmp_path: Path, run_main: Callable[..., int]) -> None:
    assert run_main("--messaggio", "release: 9.9.9") == 0

    assert _git(tmp_path / ".pubblico", "log", "--format=%s") == "release: 9.9.9"


def test_main_stops_on_a_private_name_before_creating_the_folder(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, run_main: Callable[..., int]
) -> None:
    from scripts import pubblica

    monkeypatch.setattr(
        pubblica, "committed_files", lambda _rules: {"README.md": b"Ascolta Notte al porto\n"}
    )

    assert run_main() != 0
    assert not (tmp_path / ".pubblico").exists()


def test_main_check_only_creates_nothing(tmp_path: Path, run_main: Callable[..., int]) -> None:
    assert run_main("--solo-controllo") == 0
    assert not (tmp_path / ".pubblico").exists()


def test_main_refuses_a_target_that_points_to_the_private_repo(
    tmp_path: Path, run_main: Callable[..., int], caplog: pytest.LogCaptureFixture
) -> None:
    target = tmp_path / ".pubblico"
    _init_with_remote(target, WORK_REMOTE)

    with caplog.at_level("ERROR", logger="pubblica"):
        code = run_main()

    assert code != 0
    assert PUBLIC_REPO in caplog.text
    assert not (target / "src").exists()
    assert _git(target, "rev-list", "--all", "--count") == "0"


PRIVATE_PATHS = [
    ".ariadne/",
    ".claude/",
    "CLAUDE.md",
    "schede/",
    "playlist/",
    "registro/",
    "riferimenti/",
    "docs/decisioni.md",
    "docs/requisiti.md",
    "docs/architettura.md",
    "docs/da-verificare.md",
    "docs/piani/",
    # strumenti di sviluppo privati: maestri AI, MCP orecchie, misura dell'analisi
    "tools/",
    ".mcp.json",
    "sviluppo.mk",
    "scripts/misura_analisi.py",
    "tests/test_misura_analisi.py",
    "scripts/golden_set.py",
    "tests/test_golden_set.py",
    "docs/analisi-misura.md",
    "docs/analisi-stato-dell-arte.md",
]


def _tracked_paths() -> list[str]:
    from scripts.pubblica import ROOT

    return subprocess.run(
        ["git", "ls-tree", "-r", "--name-only", "HEAD"],
        cwd=ROOT,
        check=True,
        capture_output=True,
        text=True,
    ).stdout.splitlines()


def _is_private(path: str) -> bool:
    return any(path == p or (p.endswith("/") and path.startswith(p)) for p in PRIVATE_PATHS)


def test_whitelist_leaves_the_thread_the_claude_folder_and_work_notes_out() -> None:
    from scripts.pubblica import RULES, read_rules, select_paths

    published = select_paths(_tracked_paths(), read_rules(RULES))

    assert [path for path in published if _is_private(path)] == []


def test_public_makefile_does_not_name_the_private_dev_tools() -> None:
    from scripts.pubblica import ROOT

    makefile = (ROOT / "Makefile").read_text(encoding="utf-8")

    assert [w for w in ("tools/orecchie", "misura_analisi", "maestri") if w in makefile] == []


def test_whitelist_does_not_even_name_the_private_paths() -> None:
    from scripts.pubblica import RULES, read_rules

    included = [r for r in read_rules(RULES) if not r.startswith("!")]

    assert [r for r in included if _is_private(r) or r.startswith((".ariadne", ".claude"))] == []


def test_whitelist_selects_nothing_private_from_a_synthetic_tree() -> None:
    from scripts.pubblica import RULES, read_rules, select_paths

    tracked = [
        ".ariadne/graph.json",
        ".claude/settings.json",
        ".claude/worktrees/x/a.py",
        "CLAUDE.md",
        "schede/brano.json",
        "docs/decisioni.md",
        "src/lettore/app.py",
        "README.md",
    ]

    assert select_paths(tracked, read_rules(RULES)) == ["README.md", "src/lettore/app.py"]


def test_whitelist_leaves_the_private_dev_scripts_out_of_a_synthetic_tree() -> None:
    from scripts.pubblica import RULES, read_rules, select_paths

    tracked = [
        "scripts/misura_analisi.py",
        "tests/test_misura_analisi.py",
        "scripts/golden_set.py",
        "tests/test_golden_set.py",
        "scripts/doctor.py",
    ]

    assert select_paths(tracked, read_rules(RULES)) == ["scripts/doctor.py"]


def test_whitelist_publishes_nvmrc_because_the_ci_reads_it() -> None:
    from scripts.pubblica import ROOT, RULES, read_rules, select_paths

    workflows = "".join(p.read_text() for p in (ROOT / ".github" / "workflows").glob("*.yml"))
    assert ".nvmrc" in workflows
    assert ".nvmrc" in select_paths(_tracked_paths(), read_rules(RULES))

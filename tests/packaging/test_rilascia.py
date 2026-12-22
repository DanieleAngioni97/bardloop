from __future__ import annotations

import hashlib
import json
import subprocess
from pathlib import Path

import pytest
from pacchetti import ASSETS, write_checksum

from scripts import pubblica, rilascia
from scripts.rilascia import ReleaseError

WINDOWS = ASSETS["windows"]
MAC = ASSETS["mac-arm64"]
SHA = "a" * 40
SHOWCASE = pubblica.PUBLIC_REPO


@pytest.fixture(autouse=True)
def public_copy(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """Una `.pubblico/` già inizializzata, fuori dal checkout vero."""
    public = tmp_path / ".pubblico"
    (public / ".git").mkdir(parents=True)
    monkeypatch.setattr(rilascia, "PUBLIC", public)
    return public


class FakeRunner:
    """Risponde ai comandi per prefisso e li registra; un comando senza risposta è un errore."""

    def __init__(self, answers: dict[tuple[str, ...], object]) -> None:
        self.answers = answers
        self.calls: list[list[str]] = []

    def __call__(self, command: list[str], cwd: Path) -> subprocess.CompletedProcess[str]:
        self.calls.append(command)
        for prefix, answer in sorted(self.answers.items(), key=lambda item: -len(item[0])):
            if tuple(command[: len(prefix)]) == prefix:
                if callable(answer):
                    answer = answer(command)
                code, out = answer if isinstance(answer, tuple) else (0, answer)
                return subprocess.CompletedProcess(command, code, out, "")
        raise AssertionError(f"comando inatteso: {command}")

    def ran(self, *prefix: str) -> bool:
        return any(tuple(call[: len(prefix)]) == prefix for call in self.calls)


def _pyproject(tmp_path: Path, version: str = "0.1.1") -> Path:
    path = tmp_path / "pyproject.toml"
    path.write_text(f'[project]\nname = "lettore"\nversion = "{version}"\n')
    return path


def _prepare_answers() -> dict[tuple[str, ...], object]:
    return {
        ("git", "status", "--porcelain"): "",
        ("git", "branch", "--show-current"): "main\n",
        ("gh", "release", "view"): (1, ""),
        ("uv", "run", "python", "scripts/pubblica.py"): "",
    }


def test_project_version_reads_pyproject(tmp_path: Path) -> None:
    assert rilascia.project_version(_pyproject(tmp_path, "2.3.4")) == "2.3.4"


def test_prepare_refuses_a_version_different_from_pyproject(tmp_path: Path) -> None:
    run = FakeRunner(_prepare_answers())

    with pytest.raises(ReleaseError, match=r"0\.1\.1"):
        rilascia.prepare("0.2.0", run, _pyproject(tmp_path))

    assert not run.ran("uv", "run", "python", "scripts/pubblica.py")


def test_prepare_refuses_uncommitted_changes(tmp_path: Path) -> None:
    run = FakeRunner(_prepare_answers())
    run.answers[("git", "status", "--porcelain")] = " M src/lettore/app.py\n"

    with pytest.raises(ReleaseError, match="non committate"):
        rilascia.prepare("0.1.1", run, _pyproject(tmp_path))


def test_prepare_refuses_a_public_copy_off_main(tmp_path: Path) -> None:
    run = FakeRunner(_prepare_answers())
    run.answers[("git", "branch", "--show-current")] = "prova-ci\n"

    with pytest.raises(ReleaseError, match="main"):
        rilascia.prepare("0.1.1", run, _pyproject(tmp_path))


def test_prepare_refuses_a_release_that_already_exists(tmp_path: Path) -> None:
    run = FakeRunner(_prepare_answers())
    run.answers[("gh", "release", "view")] = (0, "v0.1.1")

    with pytest.raises(ReleaseError, match="esiste già"):
        rilascia.prepare("0.1.1", run, _pyproject(tmp_path))


def test_prepare_commits_the_public_copy_and_leaves_the_push_to_a_confirmed_command(
    tmp_path: Path,
) -> None:
    run = FakeRunner(_prepare_answers())

    next_steps = rilascia.prepare("0.1.1", run, _pyproject(tmp_path))

    publish = [c for c in run.calls if c[:4] == ["uv", "run", "python", "scripts/pubblica.py"]]
    assert publish == [
        ["uv", "run", "python", "scripts/pubblica.py", "--messaggio", "release: 0.1.1"]
    ]
    assert not any("push" in call for call in run.calls)
    assert next_steps == [
        "git -C .pubblico push origin main",
        "make rilascia-pacchetti VERSIONE=0.1.1",
    ]


def _package_answers(dist: Path, *, runs_before: list[dict]) -> dict:
    """Una CI finta: prima del lancio ci sono `runs_before`; il run 99 sul commit SHA compare
    solo al secondo elenco dopo il lancio, come su GitHub, che lo mostra dopo qualche secondo."""
    lists_after_launch = {"count": -1}

    def run_list(_command: list[str]) -> str:
        runs = list(runs_before)
        if lists_after_launch["count"] >= 0:
            lists_after_launch["count"] += 1
            if lists_after_launch["count"] >= 2:
                runs.insert(0, {"databaseId": 99, "headSha": SHA})
        return json.dumps(runs)

    def workflow_run(_command: list[str]) -> str:
        lists_after_launch["count"] = 0
        return ""

    def download(command: list[str]) -> str:
        folder = Path(command[command.index("--dir") + 1])
        folder.mkdir(parents=True, exist_ok=True)
        (folder / WINDOWS).write_bytes(b"exe")
        write_checksum(folder / WINDOWS)
        return ""

    def make_release(_command: list[str]) -> str:
        dist.mkdir(parents=True, exist_ok=True)
        (dist / MAC).write_bytes(b"dmg")
        write_checksum(dist / MAC)
        return ""

    return {
        ("git", "fetch"): "",
        ("git", "rev-parse", "HEAD"): SHA + "\n",
        ("git", "rev-parse", "origin/main"): SHA + "\n",
        ("gh", "release", "view"): (1, ""),
        ("gh", "run", "list"): run_list,
        ("gh", "workflow", "run"): workflow_run,
        ("gh", "run", "watch"): "",
        ("gh", "run", "download"): download,
        ("make", "release"): make_release,
        ("hdiutil",): "",
        ("ditto",): "",
        ("codesign",): "",
        ("uv", "run", "python", "scripts/prova_pacchetto.py"): "",
    }


def _build(tmp_path: Path, run: FakeRunner) -> tuple[list[str], Path]:
    folder = tmp_path / "rilascio"
    steps = rilascia.build_packages(
        "0.1.1",
        run,
        _pyproject(tmp_path),
        dist=tmp_path / "dist",
        folder=folder,
        workdir=tmp_path / "prova",
        machine="arm64",
        wait=lambda: None,
    )
    return steps, folder


def test_build_packages_refuses_a_public_copy_that_is_not_pushed(tmp_path: Path) -> None:
    run = FakeRunner(_package_answers(tmp_path / "dist", runs_before=[]))
    run.answers[("git", "rev-parse", "origin/main")] = "b" * 40 + "\n"

    with pytest.raises(ReleaseError, match="push"):
        _build(tmp_path, run)

    assert not run.ran("gh", "workflow", "run")


def test_build_packages_refuses_an_intel_mac(tmp_path: Path) -> None:
    run = FakeRunner(_package_answers(tmp_path / "dist", runs_before=[]))

    with pytest.raises(ReleaseError, match="Apple Silicon"):
        rilascia.build_packages(
            "0.1.1",
            run,
            _pyproject(tmp_path),
            dist=tmp_path / "dist",
            folder=tmp_path / "rilascio",
            workdir=tmp_path / "prova",
            machine="x86_64",
            wait=lambda: None,
        )


def test_build_packages_waits_for_the_new_run_not_an_old_one_on_the_same_commit(
    tmp_path: Path,
) -> None:
    old = {"databaseId": 7, "headSha": SHA}
    run = FakeRunner(_package_answers(tmp_path / "dist", runs_before=[old]))

    _build(tmp_path, run)

    watched = [c for c in run.calls if c[:3] == ["gh", "run", "watch"]]
    assert [c[3] for c in watched] == ["99"]
    assert "--exit-status" in watched[0]
    downloaded = [c for c in run.calls if c[:3] == ["gh", "run", "download"]]
    assert downloaded[0][3] == "99"
    assert downloaded[0][downloaded[0].index("--name") + 1] == WINDOWS


def test_build_packages_launches_the_workflow_on_main_of_the_public_repo(tmp_path: Path) -> None:
    run = FakeRunner(_package_answers(tmp_path / "dist", runs_before=[]))

    _build(tmp_path, run)

    launch = next(c for c in run.calls if c[:3] == ["gh", "workflow", "run"])
    assert launch[3] == "build.yml"
    assert launch[launch.index("--repo") + 1] == SHOWCASE
    assert launch[launch.index("--ref") + 1] == "main"


def test_build_packages_tries_the_dmg_as_the_user_opens_it(tmp_path: Path) -> None:
    run = FakeRunner(_package_answers(tmp_path / "dist", runs_before=[]))

    _, folder = _build(tmp_path, run)

    order = [c[0] if c[0] != "uv" else c[3] for c in run.calls]
    tail = order[order.index("make") :]
    assert tail[:5] == ["make", "hdiutil", "ditto", "hdiutil", "codesign"]
    assert "scripts/prova_pacchetto.py" in tail
    assert any(c[:2] == ["hdiutil", "detach"] for c in run.calls)
    assert (folder / MAC).read_bytes() == b"dmg"


def test_build_packages_returns_the_release_command_and_never_publishes(tmp_path: Path) -> None:
    run = FakeRunner(_package_answers(tmp_path / "dist", runs_before=[]))

    steps, folder = _build(tmp_path, run)

    assert not run.ran("gh", "release", "create")
    assert not any("push" in call for call in run.calls)
    assert len(steps) == 1
    assert steps[0].startswith("gh release create v0.1.1 ")


def test_verify_checksum_accepts_a_matching_file(tmp_path: Path) -> None:
    package = tmp_path / WINDOWS
    package.write_bytes(b"exe")
    write_checksum(package)

    rilascia.verify_checksum(package)


def test_verify_checksum_refuses_a_changed_file(tmp_path: Path) -> None:
    package = tmp_path / WINDOWS
    package.write_bytes(b"exe")
    write_checksum(package)
    package.write_bytes(b"altro")

    with pytest.raises(ReleaseError, match=WINDOWS):
        rilascia.verify_checksum(package)


def test_verify_checksum_refuses_a_checksum_for_another_name(tmp_path: Path) -> None:
    package = tmp_path / WINDOWS
    package.write_bytes(b"exe")
    digest = hashlib.sha256(b"exe").hexdigest()
    (tmp_path / f"{WINDOWS}.sha256").write_text(f"{digest}  altro.exe\n")

    with pytest.raises(ReleaseError, match="altro.exe"):
        rilascia.verify_checksum(package)


def test_release_command_publishes_exe_dmg_and_checksums_as_latest(tmp_path: Path) -> None:
    command = rilascia.release_command("0.1.1", tmp_path)

    assert command[:4] == ["gh", "release", "create", "v0.1.1"]
    files = [Path(arg).name for arg in command if arg.startswith(str(tmp_path))]
    assert sorted(files) == sorted([WINDOWS, f"{WINDOWS}.sha256", MAC, f"{MAC}.sha256"])
    assert command[command.index("--repo") + 1] == SHOWCASE
    assert command[command.index("--target") + 1] == "main"
    assert command[command.index("--title") + 1] == "Bardloop 0.1.1"
    assert "--latest" in command
    assert "--draft" not in command


def test_prepare_ignores_the_ariadne_thread_that_updates_itself(tmp_path: Path) -> None:
    # il filo non va mai nel repo pubblico e il keeper lo riscrive a ogni turno
    run = FakeRunner(_prepare_answers())
    run.answers[("git", "status", "--porcelain")] = (
        " M .ariadne/graph.jsonl\n M .ariadne/log.jsonl\n"
    )

    rilascia.prepare("0.1.1", run, _pyproject(tmp_path))

    assert run.ran("uv", "run", "python", "scripts/pubblica.py")


def test_release_repo_is_the_public_showcase_and_publishing_is_not_suspended() -> None:
    assert rilascia.REPO == pubblica.PUBLIC_REPO
    assert not hasattr(rilascia, "PUBLISHING_SUSPENDED")


def test_prepare_on_a_missing_public_copy_lets_pubblica_create_it(
    tmp_path: Path, public_copy: Path
) -> None:
    (public_copy / ".git").rmdir()
    public_copy.rmdir()
    run = FakeRunner(_prepare_answers())

    next_steps = rilascia.prepare("0.1.1", run, _pyproject(tmp_path))

    assert run.ran("uv", "run", "python", "scripts/pubblica.py")
    assert next_steps[0] == "git -C .pubblico push origin main"

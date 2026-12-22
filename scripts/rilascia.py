"""`make rilascia`: prepara una release di Bardloop con exe e dmg provati.

Pubblica sulla vetrina pubblica (dal 2026-12-22; nome in `PUBLIC_REPO` di scripts/pubblica.py);
il repo di lavoro resta privato e non riceve mai release né CI di rilascio.

Due fasi, e i due passi che si vedono da fuori restano comandi a parte, così la conferma
(regole `ask` dei settings) scatta ogni volta:

1. `make rilascia VERSIONE=x.y.z` (`prepara`): versione uguale a `pyproject.toml`, nessuna
   modifica non committata, `.pubblico` (se esiste) su `main`, release non ancora esistente; poi
   `make pubblica`, che crea `.pubblico` se manca. Stampa il push di `.pubblico`.
2. `make rilascia-pacchetti VERSIONE=x.y.z` (`pacchetti`): controlla che il push ci sia, lancia
   la build Windows sulla CI della vetrina, la aspetta e scarica l'exe; costruisce il dmg con
   `make release` e lo prova come lo apre l'utente; controlla le impronte. Stampa il comando
   `gh release create`.

Tutto finisce in `dist/rilascio-x.y.z/`.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import logging
import platform
import shlex
import shutil
import subprocess
import sys
import tempfile
import time
import tomllib
from collections.abc import Callable
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "packaging"))

from pacchetti import ASSETS, checksum_name  # noqa: E402

sys.path.insert(0, str(ROOT))
from scripts.pubblica import PUBLIC_REPO  # noqa: E402

logger = logging.getLogger("rilascia")

# La vetrina pubblica: il nome sta in un solo posto, `PUBLIC_REPO` di scripts/pubblica.py.
REPO = PUBLIC_REPO
PUBLIC = ROOT / ".pubblico"
PYPROJECT = ROOT / "pyproject.toml"
WORKFLOW = "build.yml"
PACKAGES = (ASSETS["windows"], ASSETS["mac-arm64"])
RUN_SEARCH_ATTEMPTS = 20  # il run lanciato compare nell'elenco dopo qualche secondo

Runner = Callable[[list[str], Path], "subprocess.CompletedProcess[str]"]


class ReleaseError(Exception):
    """Un controllo fallito: il rilascio si ferma e il messaggio dice perché."""


def run_command(command: list[str], cwd: Path) -> subprocess.CompletedProcess[str]:
    logger.info("$ %s", shlex.join(command))
    return subprocess.run(command, cwd=cwd, capture_output=True, text=True, check=False)


def _ok(run: Runner, command: list[str], cwd: Path = ROOT) -> str:
    result = run(command, cwd)
    if result.returncode != 0:
        raise ReleaseError(f"«{shlex.join(command)}» è fallito:\n{result.stdout}{result.stderr}")
    return result.stdout


def project_version(pyproject: Path) -> str:
    return tomllib.loads(pyproject.read_text())["project"]["version"]


def _check_version(version: str, pyproject: Path) -> None:
    current = project_version(pyproject)
    if version != current:
        raise ReleaseError(
            f"VERSIONE={version}, ma pyproject.toml dice {current}: "
            "aggiorna pyproject.toml e committa, poi rilancia"
        )


def _check_release_missing(version: str, run: Runner) -> None:
    if run(["gh", "release", "view", f"v{version}", "--repo", REPO], ROOT).returncode == 0:
        raise ReleaseError(f"la release v{version} esiste già su {REPO}")


def _is_thread(status_line: str) -> bool:
    """Il filo ariadne: il keeper lo riscrive a ogni turno e non va mai nel repo pubblico."""
    return status_line[3:].startswith(".ariadne/")


def prepare(version: str, run: Runner, pyproject: Path = PYPROJECT) -> list[str]:
    """Controlli e commit nella vetrina. Restituisce i comandi successivi."""
    _check_version(version, pyproject)
    # `.pubblico` manca alla prima pubblicazione: la crea `make pubblica`, nulla da controllare
    folders = [(ROOT, "questo repo")]
    if (PUBLIC / ".git").exists():
        folders.append((PUBLIC, ".pubblico"))
    for folder, name in folders:
        changed = _ok(run, ["git", "status", "--porcelain"], folder).splitlines()
        if [line for line in changed if not _is_thread(line)]:
            raise ReleaseError(f"modifiche non committate in {name}")
    if (PUBLIC / ".git").exists():
        branch = _ok(run, ["git", "branch", "--show-current"], PUBLIC).strip()
        if branch != "main":
            raise ReleaseError(f".pubblico è sul branch {branch}: passa a main")
    _check_release_missing(version, run)
    _ok(run, ["uv", "run", "python", "scripts/pubblica.py", "--messaggio", f"release: {version}"])
    return ["git -C .pubblico push origin main", f"make rilascia-pacchetti VERSIONE={version}"]


def _run_ids(run: Runner, sha: str | None = None) -> list[int]:
    listed = _ok(
        run,
        [
            "gh", "run", "list", "--repo", REPO, "--workflow", WORKFLOW,
            "--event", "workflow_dispatch", "--branch", "main", "--limit", "20",
            "--json", "databaseId,headSha",
        ],
    )  # fmt: skip
    return [r["databaseId"] for r in json.loads(listed) if sha is None or r["headSha"] == sha]


def _launch_build(run: Runner, sha: str, wait: Callable[[], None]) -> int:
    """Lancia la build sulla CI e restituisce il suo run: uno nuovo, non uno vecchio sullo stesso
    commit."""
    before = set(_run_ids(run))
    _ok(run, ["gh", "workflow", "run", WORKFLOW, "--repo", REPO, "--ref", "main"])
    for _ in range(RUN_SEARCH_ATTEMPTS):
        new = [i for i in _run_ids(run, sha) if i not in before]
        if new:
            return new[0]
        wait()
    raise ReleaseError(f"il run di {WORKFLOW} lanciato su {sha[:7]} non compare su GitHub")


def _try_dmg(run: Runner, dmg: Path, workdir: Path) -> None:
    """Come la apre l'utente: monta il dmg, copia l'app, smonta, verifica la firma, la avvia."""
    mount = workdir / "dmg"
    app = workdir / "installato" / "Bardloop.app"
    mount.mkdir(parents=True, exist_ok=True)
    app.parent.mkdir(parents=True, exist_ok=True)
    _ok(run, ["hdiutil", "attach", "-nobrowse", "-readonly", "-mountpoint", str(mount), str(dmg)])
    try:
        _ok(run, ["ditto", str(mount / "Bardloop.app"), str(app)])
    finally:
        _ok(run, ["hdiutil", "detach", str(mount)])
    _ok(run, ["codesign", "--verify", "--deep", "--strict", str(app)])
    _ok(run, ["uv", "run", "python", "scripts/prova_pacchetto.py", str(app)])


def verify_checksum(package: Path) -> None:
    """L'impronta `.sha256` accanto al pacchetto deve nominarlo e corrispondere al contenuto."""
    digest, _, name = checksum_path(package).read_text().strip().partition("  ")
    if name != package.name:
        raise ReleaseError(f"{checksum_path(package).name} parla di {name}, non di {package.name}")
    actual = hashlib.sha256(package.read_bytes()).hexdigest()
    if digest != actual:
        raise ReleaseError(f"l'impronta di {package.name} non corrisponde al file")


def checksum_path(package: Path) -> Path:
    return package.with_name(checksum_name(package.name))


def release_command(version: str, folder: Path) -> list[str]:
    files = [str(folder / name) for p in PACKAGES for name in (p, checksum_name(p))]
    notes = (
        f"Bardloop {version}. Come installarla: "
        f"https://github.com/{REPO}/blob/main/docs/guida/installazione.md"
    )
    return [
        "gh", "release", "create", f"v{version}", *files,
        "--repo", REPO, "--target", "main", "--title", f"Bardloop {version}",
        "--notes", notes, "--latest",
    ]  # fmt: skip


def build_packages(
    version: str,
    run: Runner,
    pyproject: Path = PYPROJECT,
    *,
    dist: Path = ROOT / "dist",
    folder: Path,
    workdir: Path,
    machine: str,
    wait: Callable[[], None],
) -> list[str]:
    """Exe dalla CI e dmg da qui, provati e con le impronte. Restituisce il comando di release."""
    _check_version(version, pyproject)
    if machine != "arm64":
        raise ReleaseError("il dmg si costruisce su un Mac Apple Silicon")
    _windows_from_ci(version, run, folder, wait)

    _ok(run, ["make", "release"])
    mac = ASSETS["mac-arm64"]
    for name in (mac, checksum_name(mac)):
        shutil.copy2(dist / name, folder / name)
    _try_dmg(run, folder / mac, workdir)

    for package in PACKAGES:
        verify_checksum(folder / package)
    return [shlex.join(release_command(version, folder))]


def _windows_from_ci(version: str, run: Runner, folder: Path, wait: Callable[[], None]) -> None:
    """Build Windows sulla CI della vetrina, attesa e download dell'exe in `folder`."""
    _ok(run, ["git", "fetch", "-q", "origin"], PUBLIC)
    sha = _ok(run, ["git", "rev-parse", "HEAD"], PUBLIC).strip()
    if sha != _ok(run, ["git", "rev-parse", "origin/main"], PUBLIC).strip():
        raise ReleaseError(".pubblico non coincide con GitHub: manca il push di main")
    _check_release_missing(version, run)

    run_id = _launch_build(run, sha, wait)
    logger.info("build Windows: https://github.com/%s/actions/runs/%d", REPO, run_id)
    run_ref = [str(run_id), "--repo", REPO]
    _ok(run, ["gh", "run", "watch", *run_ref, "--exit-status", "--interval", "30"])
    if folder.exists():
        shutil.rmtree(folder)
    download = [
        "gh",
        "run",
        "download",
        *run_ref,
        "--name",
        ASSETS["windows"],
        "--dir",
        str(folder),
    ]
    _ok(run, download)


def main(argv: list[str] | None = None) -> int:
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("fase", choices=["prepara", "pacchetti"])
    parser.add_argument("versione")
    args = parser.parse_args(argv)
    try:
        if args.fase == "prepara":
            steps = prepare(args.versione, run_command)
        else:
            with tempfile.TemporaryDirectory(prefix="rilascio-") as workdir:
                steps = build_packages(
                    args.versione,
                    run_command,
                    folder=ROOT / "dist" / f"rilascio-{args.versione}",
                    workdir=Path(workdir),
                    machine=platform.machine(),
                    wait=lambda: time.sleep(3),
                )
    except ReleaseError as error:
        logger.error("rilascio fermato: %s", error)
        return 1
    if steps:
        logger.info("pronto. Prossimi comandi, uno per volta:")
        for step in steps:
            logger.info("  %s", step)
    else:
        logger.info("fatto: nessun comando successivo")
    return 0


if __name__ == "__main__":
    sys.exit(main())

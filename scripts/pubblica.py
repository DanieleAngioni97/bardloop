"""`make pubblica`: copia la parte pubblica del progetto nel repo vetrina, senza nomi di brani.

Questo repo resta il repo di lavoro, privato: filo, note e schede citano brani e artisti veri.
La vetrina pubblica (`PUBLIC_REPO`, un solo posto per il nome) riceve solo i file committati
elencati in `packaging/pubblico.txt`, dentro `.pubblico/` (collegata alla vetrina, ignorata da
git; se manca lo script la crea, senza fetch né push). Prima di scrivere, lo script cerca in
ogni file di testo i nomi privati: titoli e percorsi delle schede, `tests/brani-locali.toml`,
i file in `audio/` e `nomi-privati.txt`. Se ne trova uno si ferma e dice dove. Si rifiuta se un
remote di `.pubblico/` punta a qualcosa che non sia la vetrina (in particolare al repo di
lavoro). Fa un solo commit per pubblicazione, con la sola versione nel messaggio. Non fa push:
lo fa la persona, o Claude con il suo ok.
"""

from __future__ import annotations

import argparse
import json
import logging
import re
import shutil
import subprocess
import sys
import tomllib
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from lettore.config import Paths  # noqa: E402
from lettore.version import VERSION  # noqa: E402

logger = logging.getLogger("pubblica")

# Il repo di lavoro è privato dal 2026-12-08; dal 2026-12-22 il codice pulito esce verso la vetrina
# pubblica (docs/decisioni.md). Il nome della vetrina sta solo qui: `rilascia.py` e i test lo
# leggono da questa costante.
PUBLIC_REPO = "DanieleAngioni97/bardloop"
PUBLIC_REMOTE = f"git@github.com:{PUBLIC_REPO}.git"
REMOTE_URL = re.compile(r"github\.com[:/]+([^/\s]+)/([^/\s]+?)(?:\.git)?/*$", re.IGNORECASE)
REMOTE_SETTING = r"^remote\..+\.(url|pushurl)$"

RULES = ROOT / "packaging" / "pubblico.txt"
TARGET = ROOT / ".pubblico"
LOCAL_TRACKS = ROOT / "tests" / "brani-locali.toml"
EXTRA_NAMES = ROOT / "nomi-privati.txt"
AUDIO = ROOT / "audio"
MIN_LENGTH = 4  # nomi più corti (sigle, numeri di disco) darebbero solo falsi allarmi
TRACK_NUMBER = re.compile(r"^(?:\d+[-.]?)+\s*")
DISC = re.compile(r"^(?:cd|disc|disco)\s*\d+$", re.IGNORECASE)


@dataclass(frozen=True)
class NameLeak:
    path: str
    line: int
    name: str


def names_from_file_path(relative: str) -> set[str]:
    """Album, artista e titolo da un percorso come «Album/cd1/04 - Artista - Titolo.mp3»."""
    names = set()
    parts = Path(relative).with_suffix("").parts
    for part in parts:
        for piece in part.split(" - "):
            piece = TRACK_NUMBER.sub("", piece).strip()
            if len(piece) >= MIN_LENGTH and not DISC.match(piece):
                names.add(piece)
    return names


def _sheet_names(directory: Path) -> set[str]:
    names = set()
    for sheet in directory.glob("**/*.json"):
        try:
            data = json.loads(sheet.read_text())
        except (json.JSONDecodeError, UnicodeDecodeError):
            logger.warning("scheda illeggibile, salto: %s", sheet)
            continue
        if not isinstance(data, dict):
            continue
        title = str(data.get("titolo", "")).strip()
        if len(title) >= MIN_LENGTH:
            names.add(title)
        if data.get("file"):
            names |= names_from_file_path(str(data["file"]))
    return names


def private_names(
    sheet_dirs: Iterable[Path], local_tracks: Path, audio: Path, extra: Path
) -> set[str]:
    names: set[str] = set()
    for directory in sheet_dirs:
        if directory.is_dir():
            names |= _sheet_names(directory)
    if local_tracks.exists():
        for entry in tomllib.loads(local_tracks.read_text()).values():
            names |= names_from_file_path(str(entry.get("percorso", "")))
            for key in ("titolo", "artista"):
                value = str(entry.get(key, "")).strip()
                if len(value) >= MIN_LENGTH:
                    names.add(value)
    if audio.is_dir():
        for path in audio.rglob("*"):
            relative = path.relative_to(audio)
            if path.is_file() and not any(p.startswith(".") for p in relative.parts):
                names |= names_from_file_path(str(relative))
    allowed = set()
    if extra.exists():
        for line in extra.read_text().splitlines():
            line = line.strip()
            if not line or line.startswith("#"):
                continue
            if line.startswith("!"):
                allowed.add(line[1:].strip().casefold())
            else:
                names.add(line)
    return {n for n in names if n.casefold() not in allowed}


def check_names(files: Mapping[str, bytes], names: Iterable[str]) -> list[NameLeak]:
    """Ogni nome trovato come parola intera, senza badare a maiuscole; i file binari si saltano."""
    patterns = [
        (name, re.compile(rf"(?<!\w){re.escape(name)}(?!\w)", re.IGNORECASE))
        for name in sorted(set(names))
    ]
    leaks = []
    for path, content in sorted(files.items()):
        try:
            text = content.decode("utf-8")
        except UnicodeDecodeError:
            continue
        for number, line in enumerate(text.splitlines(), start=1):
            leaks += [NameLeak(path, number, name) for name, p in patterns if p.search(line)]
    return leaks


def select_paths(tracked: Iterable[str], rules: Iterable[str]) -> list[str]:
    """Una regola è un file o una cartella (con «/» finale); «!» davanti la esclude."""
    include = [r for r in rules if not r.startswith("!")]
    exclude = {r[1:] for r in rules if r.startswith("!")}

    def matches(path: str, rule: str) -> bool:
        return path.startswith(rule) if rule.endswith("/") else path == rule

    return sorted(
        p
        for p in tracked
        if any(matches(p, r) for r in include) and not any(matches(p, r) for r in exclude)
    )


def export(files: Mapping[str, bytes], target: Path) -> None:
    """Sostituisce tutto il contenuto di `target` tranne `.git` con `files`."""
    if not (target / ".git").exists():
        raise FileNotFoundError(f"{target} non è un clone del repo pubblico")
    for child in target.iterdir():
        if child.name == ".git":
            continue
        if child.is_dir() and not child.is_symlink():
            shutil.rmtree(child)
        else:
            child.unlink()
    for path, content in files.items():
        destination = target / path
        destination.parent.mkdir(parents=True, exist_ok=True)
        destination.write_bytes(content)


def _git(*args: str, cwd: Path = ROOT) -> str:
    return subprocess.run(
        ["git", *args], cwd=cwd, check=True, capture_output=True, text=True
    ).stdout


class WrongRemoteError(Exception):
    """La cartella di destinazione punta a un repo diverso dalla vetrina."""


def remote_repo(url: str) -> str:
    """«owner/repo» in minuscolo da un URL GitHub (ssh o https); vuoto per ogni altra forma."""
    match = REMOTE_URL.search(url.strip())
    return f"{match[1]}/{match[2]}".lower() if match else ""


def _remote_urls(target: Path) -> dict[str, str]:
    """Ogni `remote.<nome>.url` e `remote.<nome>.pushurl` del repo, con la chiave della riga."""
    listed = subprocess.run(
        ["git", "config", "--get-regexp", REMOTE_SETTING],
        cwd=target,
        check=False,
        capture_output=True,
        text=True,
    ).stdout
    return dict(line.split(maxsplit=1) for line in listed.splitlines() if " " in line)


def ensure_target(target: Path) -> None:
    """Prepara `.pubblico/`: se manca la inizializza (branch main, origin sulla vetrina), senza
    fetch né push; se c'è, ogni suo remote deve essere la vetrina, altrimenti si ferma."""
    if not (target / ".git").exists():
        if target.exists() and any(target.iterdir()):
            raise FileExistsError(f"{target} non è vuota e non è un repo git: non la tocco")
        target.mkdir(parents=True, exist_ok=True)
        _git("init", "-q", "-b", "main", cwd=target)
    urls = _remote_urls(target)
    wrong = {key: url for key, url in urls.items() if remote_repo(url) != PUBLIC_REPO.lower()}
    if wrong:
        found = ", ".join(f"{key} = {url}" for key, url in sorted(wrong.items()))
        raise WrongRemoteError(
            f"{target} deve puntare solo a {PUBLIC_REPO}, non a: {found}. "
            "Il repo di lavoro non riceve mai la copia: sposta o elimina la cartella."
        )
    if "remote.origin.url" not in urls:
        _git("remote", "add", "origin", PUBLIC_REMOTE, cwd=target)


def publish(files: Mapping[str, bytes], target: Path, message: str) -> bool:
    """Copia `files` in `target` e fa un solo commit (mai push). False se non c'è nulla di nuovo."""
    ensure_target(target)
    export(files, target)
    _git("add", "-A", cwd=target)
    if not _git("status", "--porcelain", cwd=target).strip():
        return False
    _git("commit", "-q", "-m", message, cwd=target)
    return True


def committed_files(rules: list[str]) -> dict[str, bytes]:
    """I file committati in HEAD: ciò che non è committato non esce mai."""
    tracked = _git("ls-tree", "-r", "--name-only", "HEAD").splitlines()
    files = {}
    for path in select_paths(tracked, rules):
        files[path] = subprocess.run(
            ["git", "show", f"HEAD:{path}"], cwd=ROOT, check=True, capture_output=True
        ).stdout
    return files


def read_rules(path: Path) -> list[str]:
    lines = (line.strip() for line in path.read_text().splitlines())
    return [line for line in lines if line and not line.startswith("#")]


def main() -> int:
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument(
        "--messaggio", help="messaggio del commit nella vetrina (default: «chore: sync <versione>»)"
    )
    parser.add_argument("--solo-controllo", action="store_true", help="controlla e basta")
    args = parser.parse_args()

    files = committed_files(read_rules(RULES))
    # il .gitignore della vetrina è il suo, non quello di lavoro
    files[".gitignore"] = (ROOT / "packaging" / "pubblico.gitignore").read_bytes()
    sheet_dirs = [Paths.from_env(bundled=False).sheets, Paths.from_env(bundled=True).sheets]
    names = private_names(sheet_dirs, LOCAL_TRACKS, AUDIO, EXTRA_NAMES)
    leaks = check_names(files, names)
    logger.info("%d file, %d nomi privati controllati", len(files), len(names))
    if leaks:
        for leak in leaks:
            logger.error("%s:%d contiene «%s»", leak.path, leak.line, leak.name)
        logger.error("pubblicazione fermata: %d nomi privati trovati", len(leaks))
        return 1
    if args.solo_controllo:
        logger.info("nessun nome privato")
        return 0
    message = args.messaggio or f"chore: sync {VERSION}"
    try:
        committed = publish(files, TARGET, message)
    except (WrongRemoteError, FileExistsError) as error:
        logger.error("pubblicazione fermata: %s", error)
        return 1
    if not committed:
        logger.info("nessuna modifica da pubblicare")
        return 0
    logger.info(
        "commit pronto in %s: «%s». Push, da lanciare a mano: git -C %s push origin main",
        TARGET.name,
        message,
        TARGET.name,
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())

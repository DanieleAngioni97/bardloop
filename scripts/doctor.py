"""`make doctor`: dice cosa manca per sviluppare e provare Bardloop su questo computer.

Una riga per controllo, con l'esito e, se manca qualcosa, il comando per sistemarlo.
Codice di uscita 0 se c'è tutto l'obbligatorio (le voci «avviso» e «facoltativo» non contano).
Solo libreria standard, e compatibile con il Python di sistema (anche vecchio): gira prima di
`uv sync`. Pure Data si cerca con `lettore.engine.process.find_pd`, la stessa funzione del
codice dell'app: serve l'ambiente Python del progetto, e se manca il controllo resta
«da verificare» (lo dice anche il controllo delle dipendenze Python).
"""

from __future__ import annotations

import argparse
import os
import re
import shutil
import subprocess
import sys
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path

OK = "ok"
MISSING = "manca"
WARNING = "avviso"
OPTIONAL = "facoltativo"
UNKNOWN = "da verificare"

PROJECT = Path(__file__).resolve().parents[1]

PYTHON_REQUIREMENT = ">=3.12"
TESTED_PD = (0, 56)
TESTED_PD_TEXT = "0.56-5"
COMMAND_TIMEOUT = 120

INSTALL_SCRIPT = {
    "macos": "make install",
    "linux": "bash scripts/installa_sviluppo.sh",
    "windows": "powershell -ExecutionPolicy Bypass -File scripts\\installa_sviluppo.ps1",
}
PLAYWRIGHT_INSTALL = "uv run --with playwright playwright install chromium"


@dataclass(frozen=True)
class Result:
    name: str
    status: str
    detail: str
    fix: str = ""


@dataclass
class Environment:
    """Tutto ciò che i controlli leggono dal computer: i test lo sostituiscono con uno finto."""

    system: str  # "macos", "linux" o "windows"
    project: Path
    home: Path
    environ: Mapping[str, str]
    which: Callable[[str], str | None]
    run: Callable[[Sequence[str], Path | None], tuple[int, str]]
    exists: Callable[[Path], bool]
    list_dir: Callable[[Path], list[str]]
    find_pd: Callable[[], Path | None] | None  # None: l'ambiente Python del progetto manca
    pd_version: Callable[[Path], str | None] | None


def current_system() -> str:
    if sys.platform == "win32":
        return "windows"
    if sys.platform == "darwin":
        return "macos"
    return "linux"


def run_command(command: Sequence[str], cwd: Path | None = None) -> tuple[int, str]:
    """Esito e testo di un comando; 127 se non parte o non risponde."""
    try:
        done = subprocess.run(
            list(command),
            cwd=cwd,
            capture_output=True,
            text=True,
            errors="replace",
            timeout=COMMAND_TIMEOUT,
            check=False,
        )
    except (OSError, subprocess.SubprocessError):
        return 127, ""
    return done.returncode, (done.stdout or "") + (done.stderr or "")


def _version_tuple(text: str) -> tuple[int, ...]:
    found = re.search(r"(\d+)\.(\d+)(?:[.-](\d+))?", text)
    if not found:
        return ()
    return tuple(int(part) for part in found.groups() if part is not None)


def _first_line(text: str) -> str:
    lines = text.strip().splitlines()
    return lines[0].strip() if lines else ""


def check_python(env: Environment) -> Result:
    name = "Python"
    if not env.which("uv"):
        return Result(
            name,
            UNKNOWN,
            "lo sceglie uv, che manca",
            "installa uv (vedi sotto); uv scarica da solo Python 3.12 se serve",
        )
    code, output = env.run(["uv", "python", "find", PYTHON_REQUIREMENT], env.project)
    if code == 0 and output.strip():
        return Result(name, OK, f"{_first_line(output)} (serve {PYTHON_REQUIREMENT})")
    return Result(
        name,
        WARNING,
        f"nessun Python {PYTHON_REQUIREMENT} sul computer",
        "uv sync (uv lo scarica da solo, serve internet)",
    )


def _uv_fix(system: str) -> str:
    return {
        "macos": "brew install uv",
        "linux": "curl -LsSf https://astral.sh/uv/install.sh | sh",
        "windows": "winget install --id=astral-sh.uv -e",
    }[system]


def check_uv(env: Environment) -> Result:
    if not env.which("uv"):
        return Result("uv", MISSING, "non trovato", _uv_fix(env.system))
    _, output = env.run(["uv", "--version"], None)
    return Result("uv", OK, _first_line(output) or "trovato")


def _node_supported(version: tuple[int, ...]) -> bool:
    """Come `engines` di vite in frontend/package-lock.json: ^20.19.0 || ^22.12.0 || >=24.0.0."""
    major, minor = (version + (0, 0))[:2]
    return major >= 24 or (major == 22 and minor >= 12) or (major == 20 and minor >= 19)


def _node_fix(system: str) -> str:
    return {
        "macos": "brew install node",
        "linux": "bash scripts/installa_sviluppo.sh (se Node è troppo vecchio, lo dice lo script)",
        "windows": "winget install --id=OpenJS.NodeJS.LTS -e",
    }[system]


def check_node(env: Environment) -> Result:
    name = "Node.js"
    if not env.which("node"):
        return Result(name, MISSING, "non trovato", _node_fix(env.system))
    _, output = env.run(["node", "--version"], None)
    version = _first_line(output)
    if not _node_supported(_version_tuple(version)):
        return Result(
            name,
            MISSING,
            f"{version or 'versione sconosciuta'}: serve la 20.19, la 22.12 o la 24 e successive",
            _node_fix(env.system),
        )
    pinned = _pinned_node_major(env.project)
    if pinned is not None and _version_tuple(version)[:1] != (pinned,):
        return Result(
            name,
            WARNING,
            f"{version}: la CI usa la {pinned} (.nvmrc); con un'altra versione un test può "
            "passare qui e fallire là",
            _node_fix(env.system),
        )
    return Result(name, OK, version)


def _pinned_node_major(project: Path) -> int | None:
    """La versione principale di Node in `.nvmrc`, la stessa che usa la CI."""
    try:
        text = (project / ".nvmrc").read_text(encoding="utf-8").strip().lstrip("v")
    except OSError:
        return None
    major = text.split(".")[0]
    return int(major) if major.isdigit() else None


def check_npm(env: Environment) -> Result:
    if not env.which("npm"):
        return Result("npm", MISSING, "non trovato", _node_fix(env.system))
    _, output = env.run(["npm", "--version"], None)
    return Result("npm", OK, _first_line(output) or "trovato")


def _pd_fix(system: str) -> str:
    return {
        "macos": "brew install --cask pd",
        "linux": "bash scripts/installa_sviluppo.sh",
        "windows": f"winget install --id MillerPuckette.PureData --version {TESTED_PD_TEXT}",
    }[system]


def _linux_package_pd_version(env: Environment) -> str | None:
    """La versione del pacchetto di Pd, dove `pd -version` non scrive niente."""
    queries = (
        ("dpkg-query", ["dpkg-query", "-W", "-f=${Version}", "puredata-core"]),
        ("pacman", ["pacman", "-Q", "pd"]),
    )
    for program, command in queries:
        if env.which(program):
            code, output = env.run(command, None)
            if code == 0 and _version_tuple(output):
                return ".".join(str(part) for part in _version_tuple(output))
    return None


def check_pd(env: Environment) -> Result:
    name = "Pure Data"
    if env.find_pd is None:
        return Result(
            name,
            UNKNOWN,
            "la ricerca usa il codice dell'app, che serve l'ambiente Python del progetto",
            "uv sync, poi rilancia il controllo",
        )
    pd = env.find_pd()
    if pd is None:
        return Result(name, MISSING, "non trovato", _pd_fix(env.system))
    version = env.pd_version(pd) if env.pd_version else None
    if version is None and env.system == "linux":
        version = _linux_package_pd_version(env)
    if version is None:
        return Result(name, OK, f"{pd} (versione non rilevabile)")
    if _version_tuple(version)[:2] < TESTED_PD:
        fix = _pd_fix(env.system)
        if env.system == "linux":
            fix = (
                "uv run python packaging/prepara_pd.py linux ~/pd-bardloop (compila Pd 0.56-5), "
                "poi export PD_BIN=~/pd-bardloop/pd-0.56-5-linux/bin/pd"
            )
        detail = f"{pd}, versione {version}: il motore è provato con la {TESTED_PD_TEXT}"
        return Result(name, WARNING, detail, fix)
    return Result(name, OK, f"{pd}, versione {version}")


def check_python_dependencies(env: Environment) -> Result:
    name = "Dipendenze Python"
    if not env.which("uv"):
        return Result(name, UNKNOWN, "serve uv per controllarle", "installa uv, poi uv sync")
    code, _ = env.run(["uv", "sync", "--check"], env.project)
    if code == 0:
        return Result(name, OK, "ambiente allineato a uv.lock")
    return Result(name, MISSING, "l'ambiente Python non è allineato a uv.lock", "uv sync")


def check_node_modules(env: Environment) -> Result:
    name = "Dipendenze dell'interfaccia"
    bin_dir = env.project / "frontend" / "node_modules" / ".bin"
    if any(env.exists(bin_dir / tool) for tool in ("vitest", "vitest.cmd")):
        return Result(name, OK, "frontend/node_modules presente")
    return Result(name, MISSING, "frontend/node_modules mancante", "npm ci --prefix frontend")


def _playwright_cache(env: Environment) -> Path:
    custom = env.environ.get("PLAYWRIGHT_BROWSERS_PATH")
    if custom and custom != "0":
        return Path(custom)
    if env.system == "macos":
        return env.home / "Library" / "Caches" / "ms-playwright"
    if env.system == "windows":
        local = env.environ.get("LOCALAPPDATA")
        base = Path(local) if local else env.home / "AppData" / "Local"
        return base / "ms-playwright"
    cache = env.environ.get("XDG_CACHE_HOME")
    return (Path(cache) if cache else env.home / ".cache") / "ms-playwright"


def check_chromium(env: Environment) -> Result:
    name = "Chromium di Playwright"
    cache = _playwright_cache(env)
    found = [
        entry
        for entry in env.list_dir(cache)
        if entry.startswith(("chromium-", "chromium_headless_shell-"))
    ]
    if found:
        return Result(name, OK, f"{cache} ({sorted(found)[-1]})")
    return Result(name, MISSING, f"nessun Chromium in {cache}", PLAYWRIGHT_INSTALL)


def _linux_virtual_audio(env: Environment) -> bool:
    if env.which("lsmod"):
        _, modules = env.run(["lsmod"], None)
        if any(line.split()[:1] == ["snd_aloop"] for line in modules.splitlines()):
            return True
    if env.which("pactl"):
        # un null sink creato a mano o da uno script è un modulo; il finto «auto_null» che
        # PipeWire mette quando non c'è una scheda non lo è
        code, modules = env.run(["pactl", "list", "short", "modules"], None)
        return code == 0 and "module-null-sink" in modules
    return False


def check_virtual_audio(env: Environment) -> Result:
    if env.system == "macos":
        name, fix = "BlackHole 2ch", "brew install --cask blackhole-2ch"
        driver = Path("HAL") / "BlackHole2ch.driver"
        folders = (
            Path("/Library/Audio/Plug-Ins"),
            env.home / "Library" / "Audio" / "Plug-Ins",
        )
        found = any(env.exists(folder / driver) for folder in folders)
    elif env.system == "linux":
        name = "snd-aloop o null sink di PipeWire"
        fix = (
            "sudo modprobe snd-aloop, oppure "
            "pactl load-module module-null-sink sink_name=bardloop_prova"
        )
        found = _linux_virtual_audio(env)
    else:
        name = "VB-Cable"
        fix = "scarica il driver da https://vb-audio.com/Cable/ (poi riavvia Windows)"
        listing = ["Get-CimInstance Win32_SoundDevice | Select-Object -ExpandProperty Name"]
        code, devices = env.run(["powershell", "-NoProfile", "-Command", *listing], None)
        found = code == 0 and any(word in devices.lower() for word in ("vb-audio", "cable"))
    title = "Scheda audio virtuale (prove con audio vero)"
    if found:
        return Result(title, OK, f"{name} trovata")
    return Result(
        title, OPTIONAL, f"{name} non trovata: serve solo per le prove con audio vero", fix
    )


CHECKS: tuple[Callable[[Environment], Result], ...] = (
    check_python,
    check_uv,
    check_node,
    check_npm,
    check_pd,
    check_python_dependencies,
    check_node_modules,
    check_chromium,
    check_virtual_audio,
)


def run_checks(env: Environment) -> list[Result]:
    return [check(env) for check in CHECKS]


def exit_code(results: Sequence[Result]) -> int:
    return 1 if any(result.status == MISSING for result in results) else 0


LABELS = {
    OK: "ok",
    MISSING: "MANCA",
    WARNING: "avviso",
    OPTIONAL: "facoltativo",
    UNKNOWN: "da verificare",
}


def format_report(results: Sequence[Result]) -> str:
    lines = []
    for result in results:
        lines.append(f"  {LABELS[result.status]:<13} {result.name}: {result.detail}")
        if result.fix and result.status != OK:
            lines.append(f"  {'':<13} per sistemare: {result.fix}")
    missing = sum(1 for result in results if result.status == MISSING)
    if missing == 0:
        lines.append("C'è tutto l'obbligatorio.")
    elif missing == 1:
        lines.append("Manca 1 cosa obbligatoria: sistemala e rilancia il controllo.")
    else:
        lines.append(f"Mancano {missing} cose obbligatorie: sistemale e rilancia il controllo.")
    return "\n".join(lines)


def _project_helpers() -> tuple[Callable[[], Path | None], Callable[[Path], str | None]] | None:
    """`find_pd` e `pd_version_from` del codice dell'app, o None se mancano le sue dipendenze."""
    src = str(PROJECT / "src")
    if src not in sys.path:
        sys.path.insert(0, src)
    try:
        from lettore.engine.process import find_pd, pd_version_from
    except (ImportError, SyntaxError):
        return None
    return find_pd, pd_version_from


def _venv_python() -> Path:
    folder = "Scripts" if sys.platform == "win32" else "bin"
    return PROJECT / ".venv" / folder / ("python.exe" if sys.platform == "win32" else "python")


def build_environment(project: Path) -> Environment:
    helpers = _project_helpers()

    def list_dir(path: Path) -> list[str]:
        try:
            return os.listdir(path)
        except OSError:
            return []

    return Environment(
        system=current_system(),
        project=project,
        home=Path.home(),
        environ=os.environ,
        which=lambda name: shutil.which(name),
        run=run_command,
        exists=lambda path: path.exists(),
        list_dir=list_dir,
        find_pd=helpers[0] if helpers else None,
        pd_version=helpers[1] if helpers else None,
    )


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Controlla cosa manca per sviluppare Bardloop.")
    parser.add_argument("--progetto", type=Path, default=PROJECT, help="cartella del progetto")
    args = parser.parse_args(argv)
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(errors="replace")
    env = build_environment(args.progetto)
    if env.find_pd is None and not os.environ.get("BARDLOOP_DOCTOR_REEXEC"):
        # fuori dal venv i moduli dell'app non si importano: si rilancia con quello del progetto
        venv_python = _venv_python()
        if venv_python.is_file() and Path(sys.executable) != venv_python:
            again = {**os.environ, "BARDLOOP_DOCTOR_REEXEC": "1"}
            command = [str(venv_python), str(Path(__file__).resolve()), *sys.argv[1:]]
            return subprocess.call(command, env=again)
    results = run_checks(env)
    print(f"Controllo dell'ambiente di sviluppo ({env.system}), cartella {env.project}")
    print(format_report(results))
    return exit_code(results)


if __name__ == "__main__":
    sys.exit(main())

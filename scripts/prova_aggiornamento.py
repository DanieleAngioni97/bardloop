"""Prova vera dell'aggiornamento automatico sul Mac, senza GitHub e senza audio.

Prende `dist/Bardloop.app` e `dist/Bardloop-mac-arm64.dmg` (prima: `make release`), copia l'app
in `dist/prova-aggiornamento/`, serve in locale una release finta (`v9.9.9`) con il dmg e la sua
impronta, avvia l'app copiata senza audio con `LETTORE_AGGIORNAMENTI_URL` verso quel server,
chiede l'aggiornamento come il pulsante «Aggiorna» e controlla che:

- l'API passi da `scarica` a `riavvio`;
- l'app esca, il bundle venga sostituito (Info.plist nuovo) e la firma resti valida;
- l'app nuova si riapra dallo stesso percorso, senza `.nuova` né `.vecchia` rimasti.

L'app riaperta parte con `open`, quindi con l'ambiente normale: nessun brano suona, la prova la
chiude subito con Cmd+Q. Bardloop installata deve essere chiusa (istanza unica).
"""

from __future__ import annotations

import functools
import json
import logging
import os
import shutil
import subprocess
import sys
import tempfile
import threading
import time
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.request import Request, urlopen

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

from prova_pacchetto import ask_app_to_quit, package_environment  # noqa: E402

logger = logging.getLogger("prova_aggiornamento")

APP = ROOT / "dist" / "Bardloop.app"
DMG = ROOT / "dist" / "Bardloop-mac-arm64.dmg"
WORK = ROOT / "dist" / "prova-aggiornamento"
FAKE_VERSION = "9.9.9"
TIMEOUT_S = 120


class ProvaFallita(Exception):
    pass


def _pids_of(bundle: Path) -> list[int]:
    found = subprocess.run(
        ["pgrep", "-f", str(bundle / "Contents" / "MacOS")], capture_output=True, text=True
    )
    return [int(p) for p in found.stdout.split()]


def _wait(what: str, condition, timeout_s: float = TIMEOUT_S):  # noqa: ANN001, ANN202
    deadline = time.monotonic() + timeout_s
    while time.monotonic() < deadline:
        if value := condition():
            return value
        time.sleep(0.25)
    raise ProvaFallita(f"tempo scaduto: {what}")


def _api(port: int, path: str, method: str = "GET") -> dict:
    request = Request(f"http://127.0.0.1:{port}{path}", method=method)  # noqa: S310
    with urlopen(request, timeout=5) as reply:  # noqa: S310
        return json.loads(reply.read())


def _serve_release(folder: Path) -> ThreadingHTTPServer:
    """Release finta su 127.0.0.1: `latest.json` come l'API di GitHub, più dmg e impronta."""
    shutil.copy2(DMG, folder / DMG.name)
    shutil.copy2(DMG.with_name(DMG.name + ".sha256"), folder / (DMG.name + ".sha256"))
    handler = functools.partial(SimpleHTTPRequestHandler, directory=str(folder))
    server = ThreadingHTTPServer(("127.0.0.1", 0), handler)
    base = f"http://127.0.0.1:{server.server_address[1]}"
    assets = [
        {
            "name": name,
            "browser_download_url": f"{base}/{name}",
            "size": (folder / name).stat().st_size,
        }
        for name in (DMG.name, DMG.name + ".sha256")
    ]
    release = {"tag_name": f"v{FAKE_VERSION}", "html_url": f"{base}/pagina", "assets": assets}
    (folder / "latest.json").write_text(json.dumps(release))
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return server


def run() -> list[str]:
    if not APP.exists() or not DMG.exists():
        raise ProvaFallita("mancano dist/Bardloop.app o il dmg: lancia prima make release")
    if subprocess.run(["pgrep", "-x", "Bardloop"], capture_output=True).returncode == 0:
        raise ProvaFallita("Bardloop è aperta: chiudila con Cmd+Q e rilancia")
    if WORK.exists():
        shutil.rmtree(WORK)
    WORK.mkdir(parents=True)
    bundle = WORK / "Bardloop.app"
    subprocess.run(["ditto", str(APP), str(bundle)], check=True)
    plist = bundle / "Contents" / "Info.plist"
    old_inode = plist.stat().st_ino
    report: list[str] = []

    with tempfile.TemporaryDirectory(prefix="prova-agg-") as folder:
        work = Path(folder)
        (work / "musica").mkdir()
        (work / "srv").mkdir()
        server = _serve_release(work / "srv")
        env = package_environment(os.environ, work, sys.platform)
        env["LETTORE_AGGIORNAMENTI_URL"] = (
            f"http://127.0.0.1:{server.server_address[1]}/latest.json"
        )
        port_file = Path(env["BARDLOOP_PORT_FILE"])
        output = (work / "uscita.txt").open("wb")
        old = subprocess.Popen(
            [str(bundle / "Contents" / "MacOS" / "Bardloop")],
            env=env,
            stdout=output,
            stderr=subprocess.STDOUT,
            stdin=subprocess.DEVNULL,
        )
        try:
            port = int(
                _wait("porta del server", lambda: port_file.exists() and port_file.read_text())
            )
            info = _wait(
                "controllo aggiornamenti",
                lambda: (i := _api(port, "/api/aggiornamento")).get("controllato") and i,
            )
            report.append(f"avviso: {info}")
            if not (info["disponibile"] and info["installabile"]):
                raise ProvaFallita(f"aggiornamento non offerto: {info}")
            _api(port, "/api/aggiornamento/installa", "POST")
            phases: list[str] = []

            def restarting() -> bool:
                try:
                    phase = _api(port, "/api/aggiornamento/stato")["fase"]
                except OSError:
                    return False
                if not phases or phases[-1] != phase:
                    phases.append(phase)
                if phase == "errore":
                    raise ProvaFallita(f"errore dell'aggiornamento: {phases}")
                return phase == "riavvio"

            _wait("fase riavvio", restarting)
            report.append(f"fasi viste: {' → '.join(phases)}")
            _wait("uscita dell'app vecchia", lambda: old.poll() is not None)
            report.append(f"app vecchia uscita con codice {old.returncode}")
            _wait("bundle sostituito", lambda: plist.exists() and plist.stat().st_ino != old_inode)
            new_pids = _wait("app nuova aperta", lambda: _pids_of(bundle))
            report.append(f"app nuova aperta dallo stesso percorso (PID {new_pids[0]})")
        finally:
            if old.poll() is None:
                old.terminate()
            server.shutdown()
            output.close()

    signature = subprocess.run(
        ["codesign", "--verify", "--deep", "--strict", str(bundle)], capture_output=True, text=True
    )
    if signature.returncode != 0:
        raise ProvaFallita(f"firma non valida dopo l'aggiornamento: {signature.stderr}")
    report.append("firma valida")
    leftovers = [p.name for p in WORK.iterdir() if p.name != "Bardloop.app"]
    if leftovers:
        raise ProvaFallita(f"file rimasti accanto al bundle: {leftovers}")
    report.append("nessuna copia .nuova o .vecchia rimasta")
    return report


def close_new_app() -> None:
    bundle = WORK / "Bardloop.app"
    if _pids_of(bundle) and not ask_app_to_quit(bundle):
        for pid in _pids_of(bundle):
            os.kill(pid, 15)
    _wait("chiusura dell'app nuova", lambda: not _pids_of(bundle), 30)


def main() -> int:
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    try:
        for line in run():
            logger.info("ok  %s", line)
    except ProvaFallita as error:
        logger.error("PROVA FALLITA: %s", error)
        return 1
    finally:
        close_new_app()
    logger.info("aggiornamento provato: sostituzione e riavvio funzionano")
    return 0


if __name__ == "__main__":
    sys.exit(main())

"""`make installa`: ricostruisce l'app e sostituisce la copia in Applicazioni.

Se l'app installata è aperta si ferma e chiede di chiuderla con Cmd+Q: non la chiude da sé,
perché potrebbe avere modifiche non salvate. La copia vecchia va nel Cestino, non viene
cancellata.
"""

from __future__ import annotations

import logging
import shutil
import subprocess
import sys
import time
from datetime import datetime
from pathlib import Path

logger = logging.getLogger("installa_app")

PROGETTO = Path(__file__).resolve().parents[1]
NOME = "Bardloop"
NOMI_PRECEDENTI = ("Undertone", "Lettore Adattivo")
NUOVA = PROGETTO / "dist" / f"{NOME}.app"
APPLICAZIONI = Path("/Applications")
INSTALLATA = APPLICAZIONI / f"{NOME}.app"
CESTINO = Path.home() / ".Trash"
PROCESSI = tuple(f"{n}.app/Contents/MacOS/{n}" for n in (NOME, *NOMI_PRECEDENTI))
ATTESA_CHIUSURA_S = 20


def istanze() -> dict[int, Path]:
    """Le copie dell'app in esecuzione (installata o in dist), con il percorso del pacchetto."""
    trovate = {}
    for processo in PROCESSI:
        uscita = subprocess.run(["pgrep", "-fl", processo], capture_output=True, text=True).stdout
        for riga in uscita.splitlines():
            pid, _, comando = riga.partition(" ")
            if processo in comando:
                trovate[int(pid)] = Path(comando.split(".app/", 1)[0] + ".app")
    return trovate


def installate() -> set[Path]:
    """Le copie aperte che stanno in Applicazioni. Quelle in dist/ (di questo repo o del
    worktree di un agent che sta provando la sua build) non si toccano."""
    return {p for p in istanze().values() if p.parent == APPLICAZIONI}


def app_aperta() -> bool:
    return bool(installate())


def richiedi_app_chiusa() -> None:
    """Si ferma se Bardloop installata è aperta: la chiude la persona, con Cmd+Q, perché
    potrebbe avere modifiche non salvate. Le copie in dist/ dei worktree non contano."""
    if app_aperta():
        raise SystemExit("Bardloop è aperta: chiudila con Cmd+Q, poi rilancia il comando")


def chiudi_app() -> None:
    """Chiede alle copie aperte in Applicazioni di uscire, come Cmd+Q, e aspetta che spariscano.

    Per percorso e non per nome: con il nome macOS può scegliere (e aprire) un'altra copia.
    """
    pacchetti = installate()
    if not pacchetti:
        return
    for pacchetto in pacchetti:
        logger.info("chiudo l'app aperta: %s", pacchetto)
        subprocess.run(["osascript", "-e", f'quit app "{pacchetto}"'], check=False)
    scadenza = time.monotonic() + ATTESA_CHIUSURA_S
    while app_aperta():
        if time.monotonic() > scadenza:
            raise RuntimeError(f"l'app non si è chiusa in {ATTESA_CHIUSURA_S} s: chiudila a mano")
        time.sleep(0.5)


def al_cestino(pacchetto: Path, cestino: Path) -> Path:
    """Sposta il pacchetto nel Cestino con data e ora nel nome; restituisce dove è finito."""
    destinazione = cestino / f"{pacchetto.stem} {datetime.now():%Y-%m-%d %H.%M.%S}.app"
    shutil.move(pacchetto, destinazione)
    return destinazione


def togli_nomi_precedenti(applicazioni: Path, cestino: Path) -> list[Path]:
    """Le copie installate con un nome di prima vanno nel Cestino: l'app è una sola."""
    vecchie = [applicazioni / f"{n}.app" for n in NOMI_PRECEDENTI]
    return [al_cestino(v, cestino) for v in vecchie if v.exists()]


def sostituisci(nuova: Path, installata: Path, cestino: Path) -> Path | None:
    """Mette la copia installata nel Cestino (se c'è) e copia la nuova; restituisce la vecchia."""
    vecchia = al_cestino(installata, cestino) if installata.exists() else None
    # ditto conserva collegamenti, permessi e attributi del pacchetto
    subprocess.run(["ditto", str(nuova), str(installata)], check=True)
    return vecchia


def main() -> int:
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    richiedi_app_chiusa()
    logger.info("ricostruisco l'app (circa un minuto)")
    subprocess.run(["make", "app"], cwd=PROGETTO, check=True)
    # la build dura un minuto: nel frattempo la persona può aver riaperto l'app
    richiedi_app_chiusa()
    for spostata in togli_nomi_precedenti(APPLICAZIONI, CESTINO):
        logger.info("la copia con il nome di prima è nel Cestino: %s", spostata.name)
    vecchia = sostituisci(NUOVA, INSTALLATA, CESTINO)
    if vecchia is not None:
        logger.info("la versione precedente è nel Cestino: %s", vecchia.name)
    logger.info("installata in %s", INSTALLATA)
    return 0


if __name__ == "__main__":
    sys.exit(main())

"""Punto d'ingresso: `uv run lettore` avvia il server, `uv run lettore analizza <file>` la bozza,
`uv run lettore controlla` verifica che ci sia tutto, `uv run lettore app` apre la finestra,
`uv run lettore importa <cartella>` copia brani nella libreria."""

from __future__ import annotations

import argparse
import json
import logging
import sys
from pathlib import Path

import uvicorn

from lettore.analysis.tempo import analyze_file, draft_sheet
from lettore.api.app import DEFAULT_FRONTEND_DIR, create_app
from lettore.checks import Check, blocked, run_checks
from lettore.config import Paths
from lettore.desktop import run_app
from lettore.engine.process import EngineConfig
from lettore.library.importer import import_folder
from lettore.library.scan import read_track
from lettore.storage.json_repositories import JsonSheetRepository

logger = logging.getLogger(__name__)

HOST = "127.0.0.1"
PORT = 8766


def _analyze(args: argparse.Namespace) -> int:
    library = Paths.from_env().library.resolve()
    path = Path(args.file).resolve()
    if not path.is_relative_to(library):
        logger.error("il file deve stare nella libreria (%s)", library)
        return 2
    track = read_track(library, path)
    if track is None:
        logger.error("file audio illeggibile: %s", path)
        return 2
    sheet = draft_sheet(track, analyze_file(path))
    if not args.salva:
        sys.stdout.write(json.dumps(sheet.to_json_dict(), ensure_ascii=False, indent=2) + "\n")
        return 0
    repo = JsonSheetRepository(Path(args.schede))
    if track.id in repo.list_ids() and not args.forza:
        logger.error("la scheda %s esiste già: usa --forza per sostituirla", track.id)
        return 1
    repo.save(track.id, sheet)
    logger.info("bozza salvata in %s/%s.json", args.schede, track.id)
    return 0


def _import(args: argparse.Namespace) -> int:
    source = Path(args.cartella).expanduser().resolve()
    if not source.is_dir():
        logger.error("cartella inesistente: %s", source)
        return 2
    library = Paths.from_env().library
    copied = import_folder(source, library, dry_run=args.prova)
    verb = "copierei" if args.prova else "copiato"
    for origin, dest in copied:
        sys.stdout.write(f"{verb}: {origin.relative_to(source)} → {dest.relative_to(library)}\n")
    logger.info("%d brani %s in %s", len(copied), verb, library)
    return 0


def _checks() -> list[Check]:
    return run_checks(Paths.from_env(), EngineConfig.from_env(), DEFAULT_FRONTEND_DIR, PORT)


def _print_checks(checks: list[Check]) -> int:
    for check in checks:
        state = "ok" if check.ok else "NO"
        line = f"{state:>2}  {check.name}: {check.detail}"
        if not check.ok and check.fix:
            line += f"\n      → {check.fix}"
        sys.stdout.write(line + "\n")
    return 0 if all(check.ok for check in checks) else 1


def _serve() -> int:
    checks = _checks()
    for check in checks:
        if not check.ok:
            logger.warning("%s: %s. %s", check.name, check.detail, check.fix)
    if blocked(checks):
        logger.error("l'app non parte: risolvi i problemi qui sopra (uv run lettore controlla)")
        return 2
    uvicorn.run(create_app(), host=HOST, port=PORT)
    return 0


def main(argv: list[str] | None = None) -> int:
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s: %(message)s")
    parser = argparse.ArgumentParser(prog="lettore", description="Bardloop")
    commands = parser.add_subparsers(dest="comando")
    analyze = commands.add_parser("analizza", help="bozza di scheda di un brano (R6)")
    analyze.add_argument("file", help="file audio dentro la libreria")
    analyze.add_argument("--salva", action="store_true", help="salva la bozza in schede/")
    analyze.add_argument("--forza", action="store_true", help="sostituisce una scheda esistente")
    analyze.add_argument("--schede", default=str(Paths.from_env().sheets), help=argparse.SUPPRESS)
    commands.add_parser("controlla", help="verifica Pd, conversione, interfaccia, cartelle e porta")
    commands.add_parser(
        "app", help="apre il lettore come app: in una finestra, su Linux nel browser"
    )
    importa = commands.add_parser("importa", help="copia i brani di una cartella nella libreria")
    importa.add_argument("cartella", help="cartella con i file audio da importare")
    importa.add_argument(
        "--prova", action="store_true", help="mostra cosa copierebbe, senza copiare"
    )
    args = parser.parse_args(argv)
    if args.comando == "analizza":
        return _analyze(args)
    if args.comando == "controlla":
        return _print_checks(_checks())
    if args.comando == "importa":
        return _import(args)
    if args.comando == "app":
        return run_app()
    return _serve()


if __name__ == "__main__":
    sys.exit(main())

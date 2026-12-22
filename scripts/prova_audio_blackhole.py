"""Il motore suona dentro BlackHole 2ch, si registra ciò che esce e si contano buchi e crepitii.

Uso: make prova-audio-blackhole
     uv run python scripts/prova_audio_blackhole.py [--frequenze 48000,44100]
         [--buffer 25,50,80,120] [--carichi 0,10] [--secondi 20] [--ripetizioni 1]
         [--uscita CARTELLA]

ECCEZIONE VOLUTA alla regola «mai suoni dalle casse»: suona SOLO in BlackHole (dispositivo
virtuale). Parte soltanto se BlackHole è nell'elenco di Pd (`tests/engine/blackhole.py`), mai
sull'uscita predefinita; prende il lock `audio-blackhole` (una prova alla volta, anche tra
worktree), rimette la frequenza di BlackHole com'era e chiude Pd e i processi di carico.

Per ogni combinazione di frequenza, buffer di Pd (`-audiobuf`) e carico (processi che occupano un
core ciascuno, avviati e chiusi dallo script) stampa una riga della tabella e salva `risultati.csv`,
le registrazioni e i tratti peggiori (PNG se matplotlib c'è già, altrimenti CSV).
Spiegazione e risultati: docs/pure-data.md, «Underrun: la prova con BlackHole».
"""

from __future__ import annotations

import argparse
import csv
import logging
import os
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from tests.engine import coreaudio  # noqa: E402
from tests.engine.blackhole_run import (  # noqa: E402
    RunResult,
    RunSpec,
    audio_lock,
    check_default_output,
    default_output_name,
    find_blackhole,
    run_once,
    wait_for_calm,
)
from tests.engine.glitches import save_worst  # noqa: E402
from tests.engine.pdharness import require_pd  # noqa: E402

DEFAULT_OUT = ROOT / ".claude" / "tmp" / "prova-audio-blackhole"
CELL_ATTEMPTS = 3  # una prova disturbata (un altro Pd su BlackHole) si ripete


@dataclass(frozen=True)
class Row:
    rate: int
    buffer_ms: int
    load: int
    repetition: int
    idle_percent: float | None
    load_average: float
    events: int
    gaps: int
    jumps: int
    longest_gap_ms: float
    audio_lost: int
    interference: str
    coreaudiod_mb: int  # quanto è cresciuto coreaudiod (picco): vedi `tests/engine/audio_guard.py`

    @classmethod
    def of(cls, result: RunResult, repetition: int) -> Row:
        a = result.analysis
        return cls(
            result.spec.rate,
            result.spec.buffer_ms,
            result.spec.load,
            repetition,
            result.idle_percent,
            round(result.load_average, 1),
            a.events,
            len(a.gaps),
            len(a.jumps),
            round(a.longest_gap_ms(), 1),
            result.audio_lost,
            "; ".join(result.interference),
            round(result.coreaudiod_growth_bytes / 2**20),
        )


def format_table(rows: list[Row]) -> str:
    """Tabella markdown: una riga per prova."""
    head = (
        "| Hz | buffer ms | carico | prova | CPU libera % | load | eventi | buchi | salti "
        "| buco max ms | disturbi | coreaudiod MB |\n"
        "|---|---|---|---|---|---|---|---|---|---|---|---|"
    )
    lines = [
        f"| {r.rate} | {r.buffer_ms} | {r.load} | {r.repetition} | "
        f"{'' if r.idle_percent is None else f'{r.idle_percent:.0f}'} | {r.load_average} | "
        f"{r.events} | {r.gaps} | {r.jumps} | {r.longest_gap_ms} | {r.interference or '-'} | "
        f"{r.coreaudiod_mb} |"
        for r in rows
    ]
    return "\n".join([head, *lines])


def minimum_buffers(rows: list[Row]) -> dict[tuple[int, int], int | None]:
    """Per (frequenza, carico): il buffer più piccolo con zero eventi in tutte le sue prove, e
    per tutti i buffer più grandi; None se nemmeno il più grande provato è pulito."""
    out: dict[tuple[int, int], int | None] = {}
    for rate, load in sorted({(r.rate, r.load) for r in rows}):
        by_buffer: dict[int, int] = {}
        for r in rows:
            if (r.rate, r.load) == (rate, load):
                by_buffer[r.buffer_ms] = by_buffer.get(r.buffer_ms, 0) + r.events
        clean = None
        for buffer_ms in sorted(by_buffer, reverse=True):
            if by_buffer[buffer_ms] != 0:
                break
            clean = buffer_ms
        out[(rate, load)] = clean
    return out


def format_minimums(rows: list[Row]) -> str:
    lines = ["| Hz | carico | buffer minimo senza eventi |", "|---|---|---|"]
    for (rate, load), buffer_ms in minimum_buffers(rows).items():
        found = "nessuno tra quelli provati" if buffer_ms is None else f"{buffer_ms} ms"
        lines.append(f"| {rate} | {load} | {found} |")
    return "\n".join(lines)


def write_csv(rows: list[Row], path: Path) -> None:
    with path.open("w", newline="") as handle:
        writer = csv.writer(handle)
        fields = list(Row.__dataclass_fields__)
        writer.writerow(fields)
        writer.writerows([[getattr(r, name) for name in fields] for r in rows])


def ints(text: str) -> list[int]:
    return [int(part) for part in text.split(",") if part]


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    cores = os.cpu_count() or 4
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("--frequenze", type=ints, default=[48000, 44100])
    parser.add_argument("--buffer", type=ints, default=[25, 50, 80, 120])
    parser.add_argument("--carichi", type=ints, default=[0, cores], help="processi di carico")
    parser.add_argument("--secondi", type=float, default=20.0)
    parser.add_argument("--ripetizioni", type=int, default=1)
    parser.add_argument("--uscita", type=Path, default=DEFAULT_OUT)
    parser.add_argument(
        "--cpu-libera", type=float, default=70.0, help="CPU libera minima (%%) per iniziare"
    )
    parser.add_argument("--attesa-calma", type=float, default=300.0, help="secondi massimi")
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    pd = Path(require_pd())
    args.uscita.mkdir(parents=True, exist_ok=True)
    rows: list[Row] = []
    default_before = default_output_name()
    with audio_lock():
        blackhole = find_blackhole(pd)  # se BlackHole non c'è, si ferma qui
        original_rate = coreaudio.get_rate(blackhole.core_audio_id)
        print(
            f"BlackHole: uscita {blackhole.output}, ingresso {blackhole.input}; uscita "
            f"predefinita del sistema (non toccata): {default_before}"
        )
        try:
            # prima le prove a CPU libera: dopo un carico la macchina si calma lentamente
            for load in sorted(args.carichi):
                for rate in args.frequenze:
                    for buffer_ms in args.buffer:
                        for repetition in range(1, args.ripetizioni + 1):
                            spec = RunSpec(rate, buffer_ms, load, args.secondi)
                            if load == 0:
                                wait_for_calm(args.cpu_libera, args.attesa_calma)
                            result = None
                            for _ in range(CELL_ATTEMPTS):
                                result = run_once(pd, blackhole, spec, args.uscita)
                                if not result.interference:
                                    break
                            assert result is not None
                            result.wav.unlink(missing_ok=True)  # il disco è prezioso: restano i CSV
                            row = Row.of(result, repetition)
                            rows.append(row)
                            print(format_table([row]).splitlines()[-1], flush=True)
                            if result.analysis.events:
                                save_worst(
                                    result.analysis,
                                    result.signal,
                                    args.uscita / f"peggiori-{rate}-{buffer_ms}ms-carico{load}",
                                )
        finally:
            coreaudio.set_rate(blackhole.core_audio_id, original_rate)
            write_csv(rows, args.uscita / "risultati.csv")
    check_default_output(default_before)
    print("\n" + format_table(rows) + "\n\n" + format_minimums(rows))
    leftovers = subprocess.run(
        ["ps", "-eo", "pid=,command="], capture_output=True, text=True, check=False
    ).stdout
    if "while True: pass" in leftovers:
        print("ATTENZIONE: restano processi di carico", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())

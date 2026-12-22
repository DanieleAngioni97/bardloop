"""Misura quanto costa l'analisi del tempo al crescere della durata del brano.

Uso: systemd-run --user --scope -p CPUQuota=25% -p MemoryMax=2G -- \\
         uv run python scripts/banco_analisi.py [--durate 1,3,6,12] [--lunga]
         [--file BRANO [--file BRANO ...]] [--modo analisi|mappa|entrambi] [--top 20]
         [--bpm 120] [--seed 1] [--cache CARTELLA] [--uscita CARTELLA]

Per ogni durata (minuti; `--lunga` aggiunge 30, `--file` usa brani veri e ne legge la durata)
genera un WAV ritmico a blocchi in `~/.cache/bardloop-bench/analisi` (mai in /tmp, che è tmpfs,
cioè memoria; un file già presente si riusa) e lo analizza in due sottoprocessi, uno alla
volta, con `os.nice(10)`:

- «reale»: `analyze_file` com'è (il thread dell'inviluppo fine corre in parallelo), con tempo reale,
  tempo di CPU e picco di memoria (`ru_maxrss`);
- «profilo»: le stesse chiamate sotto `cProfile`, con l'inviluppo fine eseguito nel thread
  principale (cProfile non vede gli altri thread), così il costo di ogni funzione è visibile.
  Il profilo gonfia le funzioni che fanno molte chiamate piccole: i secondi per funzione servono
  per i rapporti e per l'esponente, non come tempi assoluti.

`--modo mappa` misura invece `analyze` più `analyze_tempo_map` (la mappa del tempo, che
`analyze_file` non esegue); il tempo comprende anche l'analisi. `entrambi` fa le due prove.

L'esponente di crescita di ogni funzione è la pendenza della retta tra log(durata) e
log(tempo cumulativo), ai minimi quadrati: 1 è lineare, 2 quadratico. Funzioni sotto i 10 ms
non hanno esponente (rumore del timer). Il brano è un battito sintetico a tempo fisso: i
percorsi che scattano solo con tempo instabile (correzioni della mappa) non vengono esercitati.

Stampa le tabelle e salva `totali.csv`, `funzioni.csv` ed `esponenti.csv` in
`.claude/tmp/banco-analisi/` (la cartella porta un `.gitignore` con `*`: la radice del repo non
ignora `.claude/tmp`). Se la memoria finisce, il sottoprocesso muore e il banco si ferma a quella
durata stampando ciò che ha misurato.
"""

from __future__ import annotations

import argparse
import csv
import io
import json
import math
import os
import shutil
import subprocess
import sys
import time
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]

DEFAULT_CACHE = Path.home() / ".cache" / "bardloop-bench" / "analisi"
DEFAULT_OUT = ROOT / ".claude" / "tmp" / "banco-analisi"
NICENESS = 10
RATE = 48000  # come i brani veri: l'analisi li ricampiona a 22050 e 44100 Hz
BLOCK_SECONDS = 1  # un blocco per volta: la memoria della generazione non dipende dalla durata
MIN_FREE_BYTES = 5 * 10**9  # spazio che deve restare libero a generazione finita
MIN_RELIABLE_S = 0.01  # sotto questo tempo l'esponente è rumore del timer
LONG_MINUTES = 30.0
MODES = ("analisi", "mappa")


class BenchError(RuntimeError):
    """Un sottoprocesso di misura è fallito (memoria finita, eccezione nell'analisi)."""


@dataclass(frozen=True)
class FunctionTime:
    name: str
    calls: int
    tottime: float  # secondi nella funzione, senza le chiamate figlie
    cumtime: float  # secondi nella funzione e in ciò che chiama


@dataclass
class CaseResult:
    mode: str
    minutes: float
    wall_s: float
    cpu_s: float
    peak_mb: float | None
    start_mb: float | None  # picco dopo gli import: la base che l'analisi non causa
    profile_wall_s: float
    functions: list[FunctionTime] = field(default_factory=list)


# --- statistica e formattazione (pure) ---


def fit_exponent(sizes: Sequence[float], values: Sequence[float | None]) -> float | None:
    """Pendenza di log(valore) su log(dimensione), ai minimi quadrati; salta valori mancanti o
    non positivi. None se restano meno di due dimensioni diverse."""
    points = [
        (math.log(n), math.log(v))
        for n, v in zip(sizes, values, strict=True)
        if v is not None and v > 0 and n > 0
    ]
    if len({x for x, _ in points}) < 2:
        return None
    mean_x = sum(x for x, _ in points) / len(points)
    mean_y = sum(y for _, y in points) / len(points)
    spread = sum((x - mean_x) ** 2 for x, _ in points)
    return sum((x - mean_x) * (y - mean_y) for x, y in points) / spread


def parse_minutes(text: str) -> tuple[float, ...]:
    return tuple(float(part) for part in text.split(",") if part.strip())


def _cell(value: object) -> str:
    if value is None:
        return "-"
    if isinstance(value, float):
        return f"{value:.2f}"
    return str(value)


def format_table(headers: Sequence[str], rows: Sequence[Sequence[object]]) -> str:
    """Tabella a colonne allineate: la prima a sinistra, le altre a destra."""
    cells = [[_cell(c) for c in row] for row in rows]
    widths = [max(len(h), *(len(r[i]) for r in cells)) for i, h in enumerate(headers)]

    def line(parts: Sequence[str]) -> str:
        rest = (p.rjust(w) for p, w in zip(parts[1:], widths[1:], strict=True))
        return "  ".join([parts[0].ljust(widths[0]), *rest])

    return "\n".join(
        [line(list(headers)), "  ".join("-" * w for w in widths), *(line(r) for r in cells)]
    )


def csv_text(headers: Sequence[str], rows: Sequence[Sequence[object]]) -> str:
    buffer = io.StringIO()
    writer = csv.writer(buffer, lineterminator="\n")
    writer.writerow(headers)
    writer.writerows(["" if c is None else c for c in row] for row in rows)
    return buffer.getvalue()


def short_name(filename: str, line: int, name: str) -> str:
    """`analysis/tempo.py:79(_comb)` per il codice del pacchetto, `file.py:riga(nome)` per il
    resto, il solo nome per le funzioni native (che pstats dà con file «~»)."""
    path = filename.replace("\\", "/")
    if path == "~":
        return name
    base = path.rsplit("/lettore/", 1)[1] if "/lettore/" in path else path.rsplit("/", 1)[-1]
    return f"{base}:{line}({name})"


def summarize_profile(
    stats: Mapping[tuple[str, int, str], tuple], top_others: int = 10
) -> list[FunctionTime]:
    """Le funzioni del pacchetto `lettore` (per tempo cumulativo) e le `top_others` più pesanti
    tra le altre (per tempo proprio): le chiavi sono quelle di `pstats.Stats.stats`."""
    mine: list[FunctionTime] = []
    others: list[FunctionTime] = []
    for (filename, line, name), (_cc, calls, tottime, cumtime, *_rest) in stats.items():
        item = FunctionTime(short_name(filename, line, name), calls, tottime, cumtime)
        (mine if "/lettore/" in filename.replace("\\", "/") else others).append(item)
    mine.sort(key=lambda f: f.cumtime, reverse=True)
    others.sort(key=lambda f: f.tottime, reverse=True)
    return mine + others[:top_others]


# --- risultati ---


def _minutes_label(minutes: float) -> str:
    return f"{minutes:g}"


def _exponent(results: Sequence[CaseResult], pick) -> float | None:  # type: ignore[no-untyped-def]
    sizes = [r.minutes * 60 for r in results]
    values = [pick(r) for r in results]
    return fit_exponent(
        sizes, [v if v is not None and v >= MIN_RELIABLE_S else None for v in values]
    )


def _by_mode(results: Sequence[CaseResult]) -> dict[str, list[CaseResult]]:
    grouped: dict[str, list[CaseResult]] = {}
    for r in sorted(results, key=lambda r: r.minutes):
        grouped.setdefault(r.mode, []).append(r)
    return grouped


TOTAL_HEADERS = ["modo", "minuti", "tempo s", "cpu s", "picco MB", "base MB", "profilo s"]


def total_rows(results: Sequence[CaseResult]) -> list[list[object]]:
    """Una riga per prova e, per modo, una riga «esponente» (tempo, CPU, picco)."""
    rows: list[list[object]] = []
    for mode, group in _by_mode(results).items():
        rows += [
            [
                mode,
                _minutes_label(r.minutes),
                r.wall_s,
                r.cpu_s,
                r.peak_mb,
                r.start_mb,
                r.profile_wall_s,
            ]
            for r in group
        ]
        rows.append(
            [
                f"{mode} esp.",
                "",
                _exponent(group, lambda r: r.wall_s),
                _exponent(group, lambda r: r.cpu_s),
                _exponent(group, lambda r: r.peak_mb),
                None,
                _exponent(group, lambda r: r.profile_wall_s),
            ]
        )
    return rows


def function_exponents(group: Sequence[CaseResult]) -> dict[str, tuple[float | None, float | None]]:
    """Esponente di tempo cumulativo e di tempo proprio, per funzione."""
    names = {f.name for r in group for f in r.functions}
    out = {}
    for name in names:

        def pick(r: CaseResult, field_name: str, name: str = name) -> float | None:
            hit = next((f for f in r.functions if f.name == name), None)
            return getattr(hit, field_name) if hit else None

        out[name] = (
            _exponent(group, lambda r, n=name: pick(r, "cumtime", n)),
            _exponent(group, lambda r, n=name: pick(r, "tottime", n)),
        )
    return out


FUNCTION_HEADERS = [
    "funzione",
    "chiamate",
    "cum s",
    "proprio s",
    "% profilo",
    "esp. cum",
    "esp. proprio",
]


def function_rows(group: Sequence[CaseResult], top: int) -> list[list[object]]:
    """Le `top` funzioni più costose alla durata maggiore, con gli esponenti su tutte le durate."""
    longest = group[-1]
    exponents = function_exponents(group)
    ranked = sorted(longest.functions, key=lambda f: f.cumtime, reverse=True)[:top]
    return [
        [
            f.name,
            f.calls,
            f.cumtime,
            f.tottime,
            100 * f.cumtime / longest.profile_wall_s if longest.profile_wall_s else None,
            *exponents[f.name],
        ]
        for f in ranked
    ]


def save_csv(out: Path, results: Sequence[CaseResult]) -> None:
    out.mkdir(parents=True, exist_ok=True)
    gitignore = out / ".gitignore"
    if not gitignore.exists():
        gitignore.write_text("*\n")  # la radice del repo non ignora .claude/tmp
    ordered = sorted(results, key=lambda r: (r.mode, r.minutes))
    (out / "totali.csv").write_text(
        csv_text(
            ["modo", "minuti", "tempo_s", "cpu_s", "picco_mb", "avvio_mb", "profilo_s"],
            [
                [
                    r.mode,
                    _minutes_label(r.minutes),
                    round(r.wall_s, 3),
                    round(r.cpu_s, 3),
                    None if r.peak_mb is None else round(r.peak_mb, 1),
                    None if r.start_mb is None else round(r.start_mb, 1),
                    round(r.profile_wall_s, 3),
                ]
                for r in ordered
            ],
        )
    )
    (out / "funzioni.csv").write_text(
        csv_text(
            ["modo", "minuti", "funzione", "chiamate", "proprio_s", "cumulativo_s"],
            [
                [
                    r.mode,
                    _minutes_label(r.minutes),
                    f.name,
                    f.calls,
                    round(f.tottime, 4),
                    round(f.cumtime, 4),
                ]
                for r in ordered
                for f in r.functions
            ],
        )
    )
    exponent_rows = []
    for mode, group in _by_mode(results).items():
        for name, (cum, own) in sorted(function_exponents(group).items()):
            exponent_rows.append(
                [
                    mode,
                    name,
                    None if cum is None else round(cum, 2),
                    None if own is None else round(own, 2),
                ]
            )
    (out / "esponenti.csv").write_text(
        csv_text(["modo", "funzione", "esp_cumulativo", "esp_proprio"], exponent_rows)
    )


def render(results: Sequence[CaseResult], top: int) -> str:
    parts = ["Tempo e memoria per durata", format_table(TOTAL_HEADERS, total_rows(results))]
    for mode, group in _by_mode(results).items():
        parts += [
            "",
            f"Funzioni, modo {mode}, a {_minutes_label(group[-1].minutes)} minuti "
            f"(profilo, esponenti su {len(group)} durate)",
            format_table(FUNCTION_HEADERS, function_rows(group, top)),
        ]
    return "\n".join(parts)


# --- audio sintetico ---


def check_space(estimate: int, free_bytes: int) -> None:
    if free_bytes - estimate < MIN_FREE_BYTES:
        raise BenchError(
            f"spazio libero {free_bytes / 1e9:.1f} GB: dopo {estimate / 1e9:.2f} GB di audio "
            f"resterebbe sotto i {MIN_FREE_BYTES / 1e9:.0f} GB di riserva"
        )


def generate_audio(target: Path, seconds: int, bpm: int, seed: int, rate: int = RATE) -> None:
    """WAV stereo a 16 bit di `seconds` secondi, scritto a blocchi di un secondo su `.part` e
    rinominato a file finito (un file presente è sempre completo). Cassa e charleston a `bpm`,
    un accordo lento e un filo di rumore, dalla stessa sintesi di `genera_libreria`."""
    import wave

    import numpy as np

    sys.path.insert(0, str(ROOT))
    from scripts.genera_libreria import TrackSpec, synth_blocks

    spec = TrackSpec("Banco", "Analisi", 1, "Ritmo", seconds, bpm, seed)
    target.parent.mkdir(parents=True, exist_ok=True)
    temporary = target.with_name(target.name + ".part")
    try:
        with wave.open(str(temporary), "wb") as w:
            w.setnchannels(2)
            w.setsampwidth(2)
            w.setframerate(rate)
            for block in synth_blocks(spec, rate):
                pcm = np.clip(block.T * 32767, -32768, 32767).astype("<i2")
                w.writeframes(pcm.tobytes())
        temporary.replace(target)
    finally:
        temporary.unlink(missing_ok=True)


def audio_for(minutes: float, cache: Path, bpm: int, seed: int) -> Path:
    seconds = round(minutes * 60)
    target = cache / f"ritmo-{seconds}s-{bpm}bpm-s{seed}.wav"
    if not target.exists():
        check_space(seconds * RATE * 4, shutil.disk_usage(_existing_parent(cache)).free)
        print(f"genero {target.name}", flush=True)
        generate_audio(target, seconds, bpm, seed)
    return target


def _existing_parent(path: Path) -> Path:
    while not path.exists():
        path = path.parent
    return path


# --- sottoprocessi di misura ---


def _maxrss_mb() -> float | None:
    """Picco di memoria residente del processo, in MB (None dove manca `resource`, cioè Windows)."""
    try:
        import resource
    except ImportError:
        return None
    peak = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
    return peak / (1024 * 1024 if sys.platform == "darwin" else 1024)  # macOS in byte, Linux in KB


class _InlineExecutor:
    """Al posto di `ThreadPoolExecutor` sotto profilo: cProfile vede solo il thread che lo
    accende, quindi il lavoro del thread dell'inviluppo fine sparirebbe dal profilo."""

    def __init__(self, max_workers: int = 1) -> None:
        pass

    def __enter__(self) -> _InlineExecutor:
        return self

    def __exit__(self, *exc: object) -> None:
        return None

    def submit(self, function, *args):  # type: ignore[no-untyped-def]
        from concurrent.futures import Future

        future: Future = Future()
        future.set_result(function(*args))
        return future


def _run(mode: str, path: Path) -> None:
    """Il lavoro misurato: l'analisi del tempo, o analisi più mappa del tempo."""
    from lettore.analysis import tempo, tempo_map
    from lettore.analysis.audio import load_mono

    if mode == "analisi":
        tempo.analyze_file(path)
        return
    y = load_mono(path, tempo.COARSE_RATE)
    analysis = tempo.analyze(y, load_mono(path, tempo.FINE_RATE))
    tempo_map.analyze_tempo_map(y, tempo.steady_grid(analysis))


def worker(kind: str, mode: str, path: Path) -> dict[str, object]:
    """Corpo del sottoprocesso: «reale» misura tempo e memoria, «profilo» le funzioni."""
    from lettore.analysis import tempo

    start_mb = _maxrss_mb()
    if kind == "reale":
        cpu_start, wall_start = time.process_time(), time.perf_counter()
        _run(mode, path)
        return {
            "wall_s": time.perf_counter() - wall_start,
            "cpu_s": time.process_time() - cpu_start,
            "peak_mb": _maxrss_mb(),
            "start_mb": start_mb,
        }
    import cProfile
    import pstats

    tempo.ThreadPoolExecutor = _InlineExecutor  # type: ignore[misc,assignment]
    profiler = cProfile.Profile()
    wall_start = time.perf_counter()
    profiler.enable()
    _run(mode, path)
    profiler.disable()
    wall_s = time.perf_counter() - wall_start
    stats = pstats.Stats(profiler).stats  # type: ignore[attr-defined]
    functions = summarize_profile(stats)
    return {
        "profile_wall_s": wall_s,
        "functions": [[f.name, f.calls, f.tottime, f.cumtime] for f in functions],
    }


def run_worker(kind: str, mode: str, path: Path) -> dict[str, object]:
    command = [
        sys.executable,
        str(Path(__file__).resolve()),
        "--worker",
        kind,
        "--modo",
        mode,
        "--file",
        str(path),
    ]
    done = subprocess.run(command, capture_output=True, text=True, check=False)
    if done.returncode != 0:
        tail = (done.stderr.strip().splitlines() or ["nessun messaggio"])[-1]
        raise BenchError(f"{kind}/{mode} su {path.name}: codice {done.returncode} ({tail})")
    return json.loads(done.stdout.strip().splitlines()[-1])


def measure(mode: str, minutes: float, path: Path) -> CaseResult:
    real = run_worker("reale", mode, path)
    profile = run_worker("profilo", mode, path)
    return CaseResult(
        mode=mode,
        minutes=minutes,
        wall_s=float(real["wall_s"]),  # type: ignore[arg-type]
        cpu_s=float(real["cpu_s"]),  # type: ignore[arg-type]
        peak_mb=real["peak_mb"],  # type: ignore[arg-type]
        start_mb=real["start_mb"],  # type: ignore[arg-type]
        profile_wall_s=float(profile["profile_wall_s"]),  # type: ignore[arg-type]
        functions=[
            FunctionTime(n, int(c), float(t), float(u)) for n, c, t, u in profile["functions"]
        ],  # type: ignore[attr-defined]
    )


# --- punto d'ingresso ---


def _audio_minutes(path: Path) -> float:
    import soundfile

    return soundfile.info(str(path)).duration / 60


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument(
        "--durate", default="1,3,6,12", help="minuti dei brani sintetici (1,3,6,12)"
    )
    parser.add_argument(
        "--lunga", action="store_true", help=f"aggiunge un brano da {LONG_MINUTES:g} minuti"
    )
    parser.add_argument("--file", type=Path, action="append", help="brano vero (ripetibile)")
    parser.add_argument("--modo", choices=(*MODES, "entrambi"), default="analisi")
    parser.add_argument("--top", type=int, default=20, help="funzioni per tabella (20)")
    parser.add_argument("--bpm", type=int, default=120)
    parser.add_argument("--seed", type=int, default=1)
    parser.add_argument("--cache", type=Path, default=DEFAULT_CACHE, help="dove vive l'audio")
    parser.add_argument("--uscita", type=Path, default=DEFAULT_OUT, help="dove vanno i CSV")
    parser.add_argument("--worker", choices=("reale", "profilo"), help=argparse.SUPPRESS)
    args = parser.parse_args(argv)

    if args.worker:  # sottoprocesso: una sola prova, il risultato in JSON sull'ultima riga
        print(json.dumps(worker(args.worker, args.modo, args.file[0])), flush=True)
        return 0

    if hasattr(os, "nice"):  # non su Windows
        os.nice(NICENESS)
    modes = MODES if args.modo == "entrambi" else (args.modo,)
    if args.file:
        cases = [(_audio_minutes(p), p) for p in args.file]
    else:
        durations = [*parse_minutes(args.durate), *([LONG_MINUTES] if args.lunga else [])]
        cases = []
        for minutes in sorted(set(durations)):
            cases.append((minutes, audio_for(minutes, args.cache, args.bpm, args.seed)))

    results: list[CaseResult] = []
    failure: BenchError | None = None
    try:
        for minutes, path in cases:
            for mode in modes:
                print(f"misuro {mode} su {_minutes_label(round(minutes, 3))} min", flush=True)
                results.append(measure(mode, minutes, path))
                save_csv(args.uscita, results)  # i dati restano anche se una durata lunga muore
    except BenchError as exc:
        failure = exc
    if results:
        print()
        print(render(results, args.top))
        print(f"\nCSV in {args.uscita}")
    if failure:
        print(f"fermato: {failure}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

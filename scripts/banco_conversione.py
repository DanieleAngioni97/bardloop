"""Misura il costo del prefetch di Bardloop per durata del brano: conversione in WAV e picchi.

Uso, sempre sotto un tetto di CPU e memoria (la prova non deve intasare la macchina):
     systemd-run --user --scope -p CPUQuota=25% -p MemoryMax=2G -- \\
         uv run python scripts/banco_conversione.py CARTELLA [--max N] [--uscita CARTELLA]
     systemd-run --user --scope -p CPUQuota=25% -p MemoryMax=2G -- \\
         uv run python scripts/banco_conversione.py --genera [--durate 1,3,6,12] [--formato mp3]

`CARTELLA` è una libreria di file audio (anche in sottocartelle). Con `--genera` lo script crea da
sé pochi file compressi (durate in minuti, `mp3`, `m4a` o `flac`) in
`~/.cache/bardloop-bench/conversione` e li riusa se ci sono già. Mai in `/tmp`: è in RAM.

Per ogni file misura, con la stessa chiamata del prefetch (`WavCache.wav_for`, `api/service.py`
`_convert_blocking`) e poi `peaks_of_wav` (la forma d'onda, che il prefetch NON calcola: la chiede
l'interfaccia): tempo reale e tempo CPU (utente + sistema, processo e figli), picco di memoria
(`ru_maxrss`) e dimensione del WAV. Ogni file si misura in un sottoprocesso nuovo, così il picco
è quello del singolo file, e con una cache temporanea dedicata sotto `~/.cache/bardloop-bench/`
(mai quella vera dell'app), ripulita a fine prova.

Stampa una tabella e salva `risultati.csv` in `.claude/tmp/banco-conversione/`. «s/min» sono i
secondi di conversione per minuto di audio: si confronta con la durata della transizione tra brani.
Il picco di memoria comprende l'interprete con numpy e soundfile (`base MB` nel CSV).

Rifiuta di partire con meno di 2 GB di memoria disponibile; parte con `os.nice(10)`. Nessun suono.
Solo Linux e macOS (usa `resource`).
"""

from __future__ import annotations

import argparse
import csv
import dataclasses
import hashlib
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
import wave
from dataclasses import asdict, dataclass
from pathlib import Path

import numpy as np

from lettore.domain.track import Track
from lettore.library.cache import WavCache, peaks_of_wav
from lettore.library.decode import supported_extensions

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_RATE = 48000  # il caso peggiore (Qualità Alta), come in banco_motore.py
BENCH_DIR = Path.home() / ".cache" / "bardloop-bench"
GENERATED_DIR = BENCH_DIR / "conversione"
DEFAULT_OUT = ROOT / ".claude" / "tmp" / "banco-conversione"
DEFAULT_MINUTES = (1, 3, 6, 12)
MIN_AVAILABLE_BYTES = 2 * 1024**3
PEAKS_PER_SECOND = 100  # come `WavCache.waveform_for`
SOURCE_RATE = 44100  # i file generati: diversa da quella del motore, così si ricampiona
BIT_RATE = 192_000
FORMATS = {"mp3": "mp3", "m4a": "aac", "flac": "flac"}  # estensione → codec di av
_RSS_UNIT = 1 if sys.platform == "darwin" else 1024  # ru_maxrss: byte su macOS, KiB su Linux


@dataclass(frozen=True)
class Measure:
    file: str
    audio_s: float
    convert_s: float
    convert_cpu_s: float
    peaks_s: float
    peaks_cpu_s: float
    base_mb: float
    peak_mb: float
    wav_mb: float

    @property
    def convert_per_minute(self) -> float:
        return seconds_per_minute(self.convert_s, self.audio_s)

    @property
    def peaks_per_minute(self) -> float:
        return seconds_per_minute(self.peaks_s, self.audio_s)


def seconds_per_minute(seconds: float, audio_s: float) -> float:
    """Secondi di lavoro per ogni minuto di audio."""
    return seconds / (audio_s / 60) if audio_s > 0 else 0.0


# --- tabella e CSV ---------------------------------------------------------------------------


def _minutes(audio_s: float) -> str:
    whole = round(audio_s)
    return f"{whole // 60}:{whole % 60:02d}"


def format_table(rows: list[Measure]) -> str:
    header = (
        f"{'file':<28} {'durata':>7} {'conv s':>8} {'CPU s':>8} {'picchi s':>9} "
        f"{'picco MB':>9} {'WAV MB':>8} {'s/min':>7}"
    )
    lines = [header]
    for row in rows:
        lines.append(
            f"{row.file[:28]:<28} {_minutes(row.audio_s):>7} {row.convert_s:>8.2f} "
            f"{row.convert_cpu_s:>8.2f} {row.peaks_s:>9.2f} {row.peak_mb:>9.1f} "
            f"{row.wav_mb:>8.1f} {row.convert_per_minute:>7.2f}"
        )
    return "\n".join(lines)


def write_csv(rows: list[Measure], target: Path) -> None:
    target.parent.mkdir(parents=True, exist_ok=True)
    fields = [f.name for f in dataclasses.fields(Measure)] + [
        "convert_s_per_min",
        "peaks_s_per_min",
    ]
    with target.open("w", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=fields)
        writer.writeheader()
        for row in rows:
            writer.writerow(
                {
                    **asdict(row),
                    "convert_s_per_min": round(row.convert_per_minute, 4),
                    "peaks_s_per_min": round(row.peaks_per_minute, 4),
                }
            )


# --- memoria ---------------------------------------------------------------------------------


def available_bytes(meminfo: str) -> int | None:
    """`MemAvailable` del testo di /proc/meminfo, in byte; None se non c'è."""
    for line in meminfo.splitlines():
        if line.startswith("MemAvailable:"):
            return int(line.split()[1]) * 1024
    return None


def check_memory(meminfo: str | None) -> None:
    """Esce se la memoria disponibile è sotto la soglia; senza informazioni prosegue."""
    available = available_bytes(meminfo) if meminfo is not None else None
    if available is not None and available < MIN_AVAILABLE_BYTES:
        raise SystemExit(
            f"Memoria disponibile {available / 1024**3:.1f} GB, sotto i "
            f"{MIN_AVAILABLE_BYTES / 1024**3:.0f} GB: la prova non parte."
        )


def _read_meminfo() -> str | None:
    try:
        return Path("/proc/meminfo").read_text()
    except OSError:
        return None


# --- generazione dei file di prova -----------------------------------------------------------


def generate_file(target: Path, seconds: float, fmt: str | None = None) -> Path:
    """Scrive `target` (compresso, stereo, 44,1 kHz) lungo `seconds`, a blocchi di un secondo:
    la memoria non dipende dalla durata. Un impasto di toni e rumore, non silenzio, perché il
    codificatore lavori come su un brano."""
    import av

    codec = FORMATS[fmt or target.suffix.lstrip(".")]
    target.parent.mkdir(parents=True, exist_ok=True)
    rng = np.random.default_rng(7)
    freqs = np.array([110.0, 220.0, 330.0, 440.0, 880.0, 1760.0])
    total = round(seconds * SOURCE_RATE)
    with av.open(str(target), "w") as container:
        stream = container.add_stream(codec, rate=SOURCE_RATE, layout="stereo")
        if codec != "flac":
            stream.bit_rate = BIT_RATE
        written = 0
        while written < total:
            count = min(SOURCE_RATE, total - written)
            t = (written + np.arange(count)) / SOURCE_RATE
            tones = np.sin(2 * np.pi * freqs[:, None] * t) * 0.08
            left = tones.sum(axis=0) + rng.normal(0, 0.02, count)
            right = tones[::-1].sum(axis=0) + rng.normal(0, 0.02, count)
            data = np.clip(np.stack([left, right]), -1, 1).astype(np.float32)
            frame = av.AudioFrame.from_ndarray(data, format="fltp", layout="stereo")
            frame.sample_rate = SOURCE_RATE
            frame.pts = written
            for packet in stream.encode(frame):
                container.mux(packet)
            written += count
        for packet in stream.encode(None):
            container.mux(packet)
    return target


def generate_library(minutes: list[float], fmt: str, folder: Path = GENERATED_DIR) -> list[Path]:
    files = []
    for length in minutes:
        target = folder / f"prova-{length:g}min.{fmt}"
        if not target.exists():
            print(f"genero {target} ({length:g} min)...", flush=True)
            generate_file(target, length * 60)
        files.append(target)
    return files


# --- misura ----------------------------------------------------------------------------------


def _cpu_seconds() -> float:
    """CPU (utente + sistema) del processo e dei figli, se il decodificatore ne lancia."""
    import resource  # solo POSIX: dentro la funzione (tests/test_portabilita.py)

    own = resource.getrusage(resource.RUSAGE_SELF)
    kids = resource.getrusage(resource.RUSAGE_CHILDREN)
    return own.ru_utime + own.ru_stime + kids.ru_utime + kids.ru_stime


def _peak_mb() -> float:
    import resource  # solo POSIX: dentro la funzione (tests/test_portabilita.py)

    own = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
    kids = resource.getrusage(resource.RUSAGE_CHILDREN).ru_maxrss
    return max(own, kids) * _RSS_UNIT / 1e6


def measure_file(source: Path, cache_root: Path) -> Measure:
    """Converte `source` come fa il prefetch, poi ne calcola i picchi; misura entrambi i passi.
    Il picco di memoria è quello del processo intero: per un valore per file, un processo per file
    (`measure_in_subprocess`)."""
    track = Track(
        id=hashlib.sha1(source.name.encode()).hexdigest()[:12],
        path=source.name,
        title=source.stem,
        artist="",
        album="",
        duration_s=0.0,
    )
    cache = WavCache(cache_root, DEFAULT_RATE)
    base_mb = _peak_mb()

    started, cpu = time.perf_counter(), _cpu_seconds()
    wav = cache.wav_for(track, source.parent)
    convert_s, convert_cpu_s = time.perf_counter() - started, _cpu_seconds() - cpu
    with wave.open(str(wav)) as handle:
        audio_s = handle.getnframes() / handle.getframerate()

    started, cpu = time.perf_counter(), _cpu_seconds()
    peaks_of_wav(wav, PEAKS_PER_SECOND)
    peaks_s, peaks_cpu_s = time.perf_counter() - started, _cpu_seconds() - cpu

    return Measure(
        file=source.name,
        audio_s=audio_s,
        convert_s=convert_s,
        convert_cpu_s=convert_cpu_s,
        peaks_s=peaks_s,
        peaks_cpu_s=peaks_cpu_s,
        base_mb=base_mb,
        peak_mb=_peak_mb(),
        wav_mb=wav.stat().st_size / 1e6,
    )


def measure_in_subprocess(source: Path, cache_root: Path) -> Measure:
    """`measure_file` in un processo nuovo: il picco di memoria è quello di quel solo file."""
    result = subprocess.run(
        [sys.executable, str(Path(__file__).resolve()), "--misura-uno", str(source)]
        + ["--cache", str(cache_root)],
        capture_output=True,
        text=True,
        check=False,
    )
    if result.returncode != 0:
        raise RuntimeError(f"{source.name}: misura fallita\n{result.stderr.strip()}")
    return Measure(**json.loads(result.stdout.strip().splitlines()[-1]))


def find_audio(folder: Path) -> list[Path]:
    extensions = supported_extensions()
    return sorted(p for p in folder.rglob("*") if p.is_file() and p.suffix.lower() in extensions)


# --- principale ------------------------------------------------------------------------------


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("cartella", nargs="?", type=Path, help="libreria di file audio")
    parser.add_argument("--genera", action="store_true", help="crea i file di prova")
    parser.add_argument("--durate", default=",".join(map(str, DEFAULT_MINUTES)), help="minuti")
    parser.add_argument("--formato", choices=sorted(FORMATS), default="mp3")
    parser.add_argument("--max", type=int, default=None, help="al più questi file della cartella")
    parser.add_argument("--uscita", type=Path, default=DEFAULT_OUT, help="cartella del CSV")
    parser.add_argument("--misura-uno", type=Path, help=argparse.SUPPRESS)  # uso interno
    parser.add_argument("--cache", type=Path, help=argparse.SUPPRESS)
    args = parser.parse_args(argv)
    if args.misura_uno is None and not args.genera and args.cartella is None:
        parser.error("serve una CARTELLA oppure --genera")
    return args


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    if args.misura_uno is not None:  # il figlio: una misura in JSON sull'ultima riga
        print(json.dumps(asdict(measure_file(args.misura_uno, args.cache))))
        return 0

    check_memory(_read_meminfo())
    os.nice(10)
    if args.genera:
        files = generate_library([float(x) for x in args.durate.split(",")], args.formato)
    else:
        files = find_audio(args.cartella)
    if args.max is not None:
        files = files[: args.max]
    if not files:
        print("Nessun file audio da misurare.", file=sys.stderr)
        return 1

    BENCH_DIR.mkdir(parents=True, exist_ok=True)
    work = Path(tempfile.mkdtemp(prefix="cache-", dir=BENCH_DIR))
    rows: list[Measure] = []
    try:
        for number, source in enumerate(files):
            cache = work / str(number)
            try:
                rows.append(measure_in_subprocess(source, cache))
            finally:
                shutil.rmtree(cache, ignore_errors=True)
            print(format_table(rows[-1:]).splitlines()[-1], flush=True)
    finally:
        shutil.rmtree(work, ignore_errors=True)

    print()
    print(format_table(rows))
    write_csv(rows, args.uscita / "risultati.csv")
    (args.uscita / ".gitignore").write_text("*\n")  # i risultati non vanno in git
    print(f"\nCSV: {args.uscita / 'risultati.csv'}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

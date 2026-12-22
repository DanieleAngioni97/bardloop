"""Genera una libreria musicale finta, deterministica, per misurare scansione, prefetch e motore.

Uso: uv run python scripts/genera_libreria.py [--album 10] [--brani 12]
         [--durata-min 180] [--durata-max 720] [--lunghi 20,30] [--seed 1]
         [--uscita CARTELLA] [--max-gb 2] [--bitrate 128] [--frequenza 48000]

Scrive solo file, nessun suono esce: cartelle Artista/Album/NN Titolo.mp3 con i tag (artista,
album, titolo, numero di traccia) che `scan_library` legge. Coi default: 10 album da 12 brani di
3-12 minuti (durate dal seed) più l'album «Lunghi» con due brani da 20 e 30 minuti, circa 1 GB.
`--lunghi ""` toglie l'album dei lunghi; `--durata-min` e `--durata-max` sono in secondi.

Formato: MP3 a 128 kbit/s stereo, codificato con PyAV (libmp3lame, nel wheel di `av`) e letto
dalla scansione con libsndfile. Il contenuto è un battito a tempo (cassa e charleston, BPM diverso
per brano), un accordo lento e un filo di rumore.

Per non intasare la macchina: un solo processo, `os.nice(10)`, generazione a blocchi di un secondo
(mai un brano intero in memoria), file scritto su `.part` e rinominato a brano finito. Una seconda
esecuzione salta i brani già presenti. Rifiuta di partire se la stima supera `--max-gb` o se lo
spazio libero, a generazione finita, scenderebbe sotto 20 GB. Uscita di default in
`~/.cache/bardloop-bench/libreria`: mai in /tmp, che è tmpfs, cioè memoria.
"""

from __future__ import annotations

import argparse
import os
import shutil
import sys
from collections.abc import Callable, Iterator, Sequence
from dataclasses import dataclass
from pathlib import Path

import av
import numpy as np

DEFAULT_OUT = Path.home() / ".cache" / "bardloop-bench" / "libreria"
MIN_FREE_BYTES = 20 * 10**9  # spazio che deve restare libero a generazione finita
OVERHEAD = 1.02  # tag e intestazioni sopra i byte del flusso
BLOCK_SECONDS = 1  # un blocco di audio per volta: la memoria non dipende dalla durata
BPM_RANGE = (70, 170)
NICENESS = 10
LONG_ALBUM = "Lunghi"
LONG_ARTIST = "Artista Lunghi"
# accordi (Hz): la fondamentale e due note sopra, scelti dal seed del brano
_CHORDS = ((110.0, 138.6, 164.8), (98.0, 123.5, 146.8), (87.3, 110.0, 130.8), (110.0, 130.8, 164.8))


class SpaceError(RuntimeError):
    """La generazione chiesta è troppo grande o lascerebbe poco spazio libero."""


@dataclass(frozen=True)
class TrackSpec:
    artist: str
    album: str
    number: int
    title: str
    duration_s: int
    bpm: int
    seed: int

    @property
    def relative_path(self) -> Path:
        return Path(self.artist) / self.album / f"{self.number:02d} {self.title}.mp3"


def plan_library(
    albums: int = 10,
    tracks: int = 12,
    min_s: int = 180,
    max_s: int = 720,
    long_minutes: Sequence[int] = (20, 30),
    seed: int = 1,
) -> list[TrackSpec]:
    """L'elenco dei brani: stesso seed, stessi nomi, durate e tempi. Due album per artista."""
    rng = np.random.default_rng(seed)
    plan: list[TrackSpec] = []
    for album in range(1, albums + 1):
        artist = f"Artista {(album + 1) // 2:02d}"
        for number in range(1, tracks + 1):
            plan.append(
                TrackSpec(
                    artist=artist,
                    album=f"Album {album:02d}",
                    number=number,
                    title=f"Brano {album:02d}-{number:02d}",
                    duration_s=int(rng.integers(min_s, max_s + 1)),
                    bpm=int(rng.integers(BPM_RANGE[0], BPM_RANGE[1] + 1)),
                    seed=int(rng.integers(0, 2**31)),
                )
            )
    for number, minutes in enumerate(long_minutes, start=1):
        plan.append(
            TrackSpec(
                artist=LONG_ARTIST,
                album=LONG_ALBUM,
                number=number,
                title=f"Brano lungo {minutes} minuti",
                duration_s=minutes * 60,
                bpm=int(rng.integers(BPM_RANGE[0], BPM_RANGE[1] + 1)),
                seed=int(rng.integers(0, 2**31)),
            )
        )
    return plan


def estimate_bytes(plan: Sequence[TrackSpec], bitrate_kbps: int) -> int:
    """Byte che il piano occupa: durata per bitrate, più i tag."""
    return int(sum(t.duration_s for t in plan) * bitrate_kbps * 125 * OVERHEAD)


def check_space(estimate: int, free_bytes: int, max_gb: float) -> None:
    """Solleva SpaceError se la stima supera il tetto o lo spazio libero scende sotto 20 GB."""
    if estimate > max_gb * 10**9:
        raise SpaceError(
            f"la stima ({estimate / 1e9:.2f} GB) supera il tetto di --max-gb ({max_gb:g} GB)"
        )
    if free_bytes - estimate < MIN_FREE_BYTES:
        raise SpaceError(
            f"spazio libero {free_bytes / 1e9:.1f} GB: dopo {estimate / 1e9:.2f} GB di file "
            f"resterebbe sotto i {MIN_FREE_BYTES / 1e9:.0f} GB di riserva"
        )


def synth_blocks(spec: TrackSpec, rate: int) -> Iterator[np.ndarray]:
    """Audio del brano a blocchi di un secondo, float32 (2, campioni), continui tra blocchi."""
    rng = np.random.default_rng(spec.seed)
    chord = _CHORDS[spec.seed % len(_CHORDS)]
    period = max(1, round(rate * 60 / spec.bpm))
    total = spec.duration_s * rate
    block = BLOCK_SECONDS * rate
    for start in range(0, total, block):
        n = min(block, total - start)
        t = np.arange(start, start + n, dtype=np.int64)
        seconds = t / rate
        tau = (t % period) / rate  # tempo dall'ultimo battito
        kick = np.exp(-tau * 28) * np.sin(2 * np.pi * 52 * tau * (1 + 2.5 * np.exp(-tau * 45)))
        tau_off = ((t + period // 2) % period) / rate  # il controtempo
        hat = np.exp(-tau_off * 70) * rng.standard_normal(n) * 0.25
        swell = 0.6 + 0.4 * np.sin(2 * np.pi * seconds / 16)
        tones = sum(np.sin(2 * np.pi * f * seconds) for f in chord) * swell / len(chord)
        tones_r = sum(np.sin(2 * np.pi * f * 1.003 * seconds) for f in chord) * swell / len(chord)
        left = 0.55 * kick + 0.5 * hat + 0.22 * tones + 0.01 * rng.standard_normal(n)
        right = 0.55 * kick - 0.5 * hat + 0.22 * tones_r + 0.01 * rng.standard_normal(n)
        yield np.clip(np.stack([left, right]), -1.0, 1.0).astype(np.float32)


def write_track(spec: TrackSpec, target: Path, rate: int, bitrate_kbps: int) -> None:
    """Codifica il brano in MP3 su `target` (il percorso del file temporaneo)."""
    with av.open(str(target), "w", format="mp3") as container:
        container.metadata.update(
            {
                "title": spec.title,
                "artist": spec.artist,
                "album": spec.album,
                "track": str(spec.number),
            }
        )
        stream = container.add_stream("libmp3lame", rate=rate, layout="stereo")
        stream.bit_rate = bitrate_kbps * 1000
        fifo = av.AudioFifo()
        pts = 0

        def encode(frame: av.AudioFrame | None) -> None:
            for packet in stream.encode(frame):
                container.mux(packet)

        def drain(flush: bool) -> None:
            nonlocal pts
            size = stream.codec_context.frame_size
            while (frame := fifo.read(size, partial=flush)) is not None:
                frame.pts = pts
                pts += frame.samples
                encode(frame)

        for samples in synth_blocks(spec, rate):
            frame = av.AudioFrame.from_ndarray(samples, format="fltp", layout="stereo")
            frame.sample_rate = rate
            fifo.write(frame)
            drain(flush=False)
        drain(flush=True)
        encode(None)


def _free_bytes(path: Path) -> int:
    probe = path
    while not probe.exists():
        probe = probe.parent
    return shutil.disk_usage(probe).free


def generate(
    plan: Sequence[TrackSpec],
    out: Path,
    rate: int = 48000,
    bitrate_kbps: int = 128,
    max_gb: float = 2.0,
    free_bytes: Callable[[Path], int] = _free_bytes,
    log: Callable[[str], None] = lambda _: None,
) -> int:
    """Scrive i brani mancanti sotto `out`; restituisce quanti ne ha scritti.

    Il tetto conta tutto il piano, lo spazio libero solo ciò che manca. Ogni file nasce come
    `.part` e prende il nome vero a scrittura finita, quindi un file presente è sempre completo.
    """
    check_space(estimate_bytes(plan, bitrate_kbps), free_bytes(out), max_gb)  # tetto sul piano
    missing = [t for t in plan if not (out / t.relative_path).exists()]
    check_space(estimate_bytes(missing, bitrate_kbps), free_bytes(out), max_gb)
    for done, spec in enumerate(missing, start=1):
        final = out / spec.relative_path
        temporary = final.with_name(final.name + ".part")
        final.parent.mkdir(parents=True, exist_ok=True)
        try:
            write_track(spec, temporary, rate, bitrate_kbps)
            temporary.replace(final)
        finally:
            temporary.unlink(missing_ok=True)
        log(f"[{done}/{len(missing)}] {spec.relative_path.as_posix()} ({spec.duration_s} s)")
    return len(missing)


def parse_minutes(text: str) -> tuple[int, ...]:
    return tuple(int(part) for part in text.split(",") if part.strip())


def main(argv: Sequence[str] | None = None, free_bytes: Callable[[Path], int] = _free_bytes) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--album", type=int, default=10, help="numero di album (10)")
    parser.add_argument("--brani", type=int, default=12, help="brani per album (12)")
    parser.add_argument("--durata-min", type=int, default=180, help="secondi, minimo (180)")
    parser.add_argument("--durata-max", type=int, default=720, help="secondi, massimo (720)")
    parser.add_argument(
        "--lunghi", default="20,30", help="minuti dei brani lunghi; vuoto = nessuno"
    )
    parser.add_argument("--seed", type=int, default=1)
    parser.add_argument("--uscita", type=Path, default=DEFAULT_OUT, help="cartella della libreria")
    parser.add_argument("--max-gb", type=float, default=2.0, help="tetto della stima (2)")
    parser.add_argument("--bitrate", type=int, default=128, help="kbit/s dell'MP3 (128)")
    parser.add_argument("--frequenza", type=int, default=48000, choices=(44100, 48000))
    args = parser.parse_args(argv)
    if args.durata_min > args.durata_max:
        parser.error("--durata-min è maggiore di --durata-max")

    if hasattr(os, "nice"):  # non su Windows
        os.nice(NICENESS)
    plan = plan_library(
        args.album,
        args.brani,
        args.durata_min,
        args.durata_max,
        parse_minutes(args.lunghi),
        args.seed,
    )
    estimate = estimate_bytes(plan, args.bitrate)
    minutes = sum(t.duration_s for t in plan) / 60
    print(
        f"{len(plan)} brani, {minutes:.0f} minuti, stima {estimate / 1e9:.2f} GB in {args.uscita}",
        flush=True,
    )
    try:
        written = generate(
            plan,
            args.uscita,
            args.frequenza,
            args.bitrate,
            args.max_gb,
            free_bytes,
            log=lambda line: print(line, flush=True),
        )
    except SpaceError as exc:
        print(f"rifiutato: {exc}", file=sys.stderr)
        return 1
    print(f"fatto: {written} brani scritti, {len(plan) - written} già presenti")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

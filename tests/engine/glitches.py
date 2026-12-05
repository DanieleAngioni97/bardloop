"""Buchi e crepitii in una registrazione del motore (underrun)."""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path

import numpy as np


class NoSignal(ValueError):
    """La registrazione non contiene la sinusoide attesa."""


@dataclass(frozen=True)
class Glitch:
    kind: str  # "gap" (tratto a zero) o "jump" (discontinuità)
    start: int  # indice del campione nella registrazione
    length: int  # campioni: la durata del buco, o l'ampiezza dell'evento per un salto
    strength: float  # buco: 1.0; salto: picco del residuo, in frazione dell'ampiezza


@dataclass(frozen=True)
class Analysis:
    rate: int
    frames: int  # campioni analizzati (senza i margini)
    first: int  # indice del primo campione analizzato
    amplitude: float
    gaps: list[Glitch] = field(default_factory=list)
    jumps: list[Glitch] = field(default_factory=list)

    @property
    def events(self) -> int:
        return len(self.gaps) + len(self.jumps)

    def worst(self, count: int = 5) -> list[Glitch]:
        """I buchi più lunghi, poi i salti più forti."""
        gaps = sorted(self.gaps, key=lambda g: -g.length)
        jumps = sorted(self.jumps, key=lambda g: -g.strength)
        return [*gaps, *jumps][:count]

    def longest_gap_ms(self) -> float:
        return max((g.length for g in self.gaps), default=0) * 1000 / self.rate

    def summary(self) -> str:
        gaps = f"{len(self.gaps)} buchi"
        if self.gaps:
            gaps += f" (il più lungo {_decimal(self.longest_gap_ms())} ms)"
        jumps = f"{len(self.jumps)} salti"
        if self.jumps:
            strongest = max(j.strength for j in self.jumps)
            jumps += f" (il più forte {strongest:.0%} dell'ampiezza)"
        return f"{self.frames / self.rate:.1f} s analizzati: {gaps}, {jumps}"


def _decimal(value: float) -> str:
    return f"{value:.1f}".replace(".", ",")


def _runs(mask: np.ndarray) -> list[tuple[int, int]]:
    """Gli intervalli `[inizio, fine)` in cui `mask` è vera."""
    edges = np.diff(np.concatenate([[0], mask.astype(np.int8), [0]]))
    return list(zip(np.flatnonzero(edges == 1), np.flatnonzero(edges == -1), strict=True))


def analyse(
    signal: np.ndarray,
    rate: int,
    margin_s: float = 1.0,
    min_gap: int = 8,
    jump_threshold: float = 0.02,
    cluster: int = 64,
) -> Analysis:
    """Cerca buchi e salti in una sinusoide registrata (un canale).

    - Si analizza solo il tratto in cui il tono c'è, meno `margin_s` per parte: l'avvio e
      l'arresto del motore non sono underrun.
    - Buco: almeno `min_gap` campioni consecutivi quasi a zero (un passaggio per lo zero della
      sinusoide ne dura uno).
    - Salto: il residuo della predizione lineare `x[n+1] - 2 cos(w) x[n] + x[n-1]`, che per una
      sinusoide pura è zero, supera `jump_threshold` volte l'ampiezza. Un buffer ripetuto, un
      campione perso o un click lo fanno scattare; una gobba lenta d'ampiezza (la somma di due voci
      in una dissolvenza) no. Un buffer ripetuto di un numero intero di periodi non si vede, e non
      si sente. Salti vicini (`cluster` campioni) sono un solo evento; quelli ai bordi di un buco
      appartengono al buco.
    """
    x = np.asarray(signal, dtype=np.float64)
    peak = float(np.abs(x).max()) if x.size else 0.0
    loud = np.flatnonzero(np.abs(x) > 0.1 * peak) if peak > 1e-4 else np.array([], dtype=int)
    margin = round(margin_s * rate)
    if loud.size == 0 or loud[-1] - loud[0] <= 2 * margin + 16:
        raise NoSignal("nella registrazione non c'è abbastanza tono da analizzare")
    first = int(loud[0]) + margin
    region = x[first : int(loud[-1]) + 1 - margin]
    amplitude = float(np.sqrt(2 * np.mean(region**2)))  # picco di una sinusoide dal valore efficace

    silent = np.abs(region) < 1e-3 * amplitude
    gaps = [
        Glitch("gap", first + int(a), int(b - a), 1.0) for a, b in _runs(silent) if b - a >= min_gap
    ]

    middle = region[1:-1]
    cos_w = float(np.dot(region[2:] + region[:-2], middle) / (2 * np.dot(middle, middle)))
    residual = np.abs(region[2:] - 2 * cos_w * middle + region[:-2])
    hits = np.flatnonzero(residual > jump_threshold * amplitude) + 1
    covered = np.zeros(region.size, dtype=bool)
    for gap in gaps:
        covered[max(gap.start - first - 2, 0) : gap.start - first + gap.length + 2] = True
    hits = hits[~covered[hits]]
    jumps: list[Glitch] = []
    if hits.size:
        starts = np.concatenate([[0], np.flatnonzero(np.diff(hits) > cluster) + 1])
        ends = np.concatenate([starts[1:], [hits.size]])
        for a, b in zip(starts, ends, strict=True):
            group = hits[a:b]
            strength = float(residual[group - 1].max() / amplitude)
            jumps.append(
                Glitch("jump", first + int(group[0]), int(group[-1] - group[0] + 1), strength)
            )
    return Analysis(rate, region.size, first, amplitude, gaps, jumps)


def save_worst(
    analysis: Analysis, signal: np.ndarray, directory: Path, count: int = 5, context: int = 256
) -> list[Path]:
    """La forma d'onda intorno ai `count` eventi peggiori: un PNG ciascuno se matplotlib c'è
    già, altrimenti un CSV (`sample,time_s,value`). Non si installa nulla."""
    try:
        import matplotlib

        matplotlib.use("Agg")
        from matplotlib import pyplot
    except ImportError:
        pyplot = None
    directory.mkdir(parents=True, exist_ok=True)
    files: list[Path] = []
    for number, glitch in enumerate(analysis.worst(count), start=1):
        a = max(glitch.start - context, 0)
        b = min(glitch.start + glitch.length + context, len(signal))
        times = np.arange(a, b) / analysis.rate
        stem = directory / f"evento-{number}-{glitch.kind}-{glitch.start}"
        if pyplot is None:
            path = stem.with_suffix(".csv")
            rows = (
                f"{a + i},{t:.6f},{v:.7f}"
                for i, (t, v) in enumerate(zip(times, signal[a:b], strict=True))
            )
            path.write_text("sample,time_s,value\n" + "\n".join(rows) + "\n")
        else:
            figure, axes = pyplot.subplots(figsize=(8, 3))
            axes.plot(times, signal[a:b], linewidth=0.8)
            axes.set_xlabel("s")
            path = stem.with_suffix(".png")
            figure.savefig(path, dpi=110)
            pyplot.close(figure)
        files.append(path)
    return files

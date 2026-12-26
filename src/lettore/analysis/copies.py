"""Il tempo dal righello delle copie (m19.9.26).

Nella musica fatta in una DAW molte battute sono copie esatte. Se la battuta i e la battuta j sono
copie, l'inviluppo dell'una, spostato della loro distanza, ricade su quello dell'altra: la
correlazione incrociata dà la distanza vera con la precisione del frame (1,45 ms), su decine di
secondi. Dalla griglia di partenza: coppie di battute simili → distanza vera → retta robusta
distanza = n_battute · durata della battuta → BPM; il BPM tondo vince se sta nella tolleranza della
retta (come Mixxx). Poi la fase, cercata solo vicino a quella di partenza, e il «uno».
Vale per i brani a tempo unico; i cambi di tempo sono della mappa a tratti (`coherence`).
"""

from __future__ import annotations

import numpy as np

from lettore.analysis.critic import BAND_FPS, FINE_FPS, Signals, bar_starts
from lettore.analysis.phase import best_phase, downbeat_choice, fixed_grid
from lettore.domain.sheet import Grid

SEARCH_S = 0.12  # quanto lontano dalla distanza prevista si cerca
MIN_SIM = 0.85  # somiglianza minima dell'impronta per dire «copia»
MIN_CORR = 0.6  # correlazione minima per fidarsi di una distanza
MIN_PAIRS = 5
MIN_APART = 4  # battute tra due copie
MAX_PAIRS = 150
ROUND_TOL_S = 0.004  # il BPM tondo si prende se sposta le distanze misurate di meno di 4 ms
ROUND_REL = 0.002  # e se non cambia il BPM di più dello 0,2 %
PHASE_SPAN = 0.25  # la fase col tempo nuovo si cerca entro ¼ di battito dalla vecchia


def fingerprints(signals: Signals, bars: np.ndarray) -> np.ndarray:
    """Per battuta: le bande in dB medie su due metà, normalizzate (vettore unitario)."""
    db, _ = signals.bands
    fps = BAND_FPS
    rows = []
    for a, b in zip(bars[:-1], bars[1:], strict=True):
        seg = db[:, int(a * fps) : max(int(a * fps) + 1, int(b * fps))]
        h = seg.shape[1] // 2 or 1
        v = np.r_[
            seg[:, :h].mean(axis=1), seg[:, h:].mean(axis=1) if seg.shape[1] > 1 else seg[:, 0]
        ]
        v = v - v.mean()
        rows.append(v / (np.linalg.norm(v) + 1e-9))
    return np.asarray(rows)


def lag(
    env: np.ndarray, fps: float, a: float, b: float, length: float, search_s: float = SEARCH_S
) -> tuple[float, float]:
    """Lo spostamento (s) che porta il tratto [a, a+length] su quello vicino a b (entro
    ±`search_s`), e la correlazione. Fuori dal segnale: (nan, 0)."""
    n = int(length * fps)
    ia, ib = int(round(a * fps)), int(round(b * fps))
    r = int(search_s * fps)
    if ia < 0 or ib - r < 0 or ib + r + n >= len(env) or ia + n >= len(env):
        return float("nan"), 0.0
    x = env[ia : ia + n].astype(np.float64)
    x -= x.mean()
    seg = env[ib - r : ib + r + n].astype(np.float64)
    # un coefficiente di correlazione per ogni spostamento, tutti insieme: il numeratore è la
    # correlazione incrociata (con la FFT; x ha media 0, quindi la media di y non conta), la
    # norma di y centrata viene dalle somme cumulate
    size = 1 << (len(seg) - 1).bit_length()
    num = np.fft.irfft(np.fft.rfft(seg, size) * np.fft.rfft(x, size).conj(), size)[: 2 * r + 1]
    s1 = np.concatenate(([0.0], np.cumsum(seg)))
    s2 = np.concatenate(([0.0], np.cumsum(seg * seg)))
    sum1, sum2 = s1[n : n + 2 * r + 1] - s1[: 2 * r + 1], s2[n : n + 2 * r + 1] - s2[: 2 * r + 1]
    norm_y = np.sqrt(np.maximum(sum2 - sum1 * sum1 / n, 0.0))
    cs = num / (np.linalg.norm(x) * norm_y + 1e-9)
    k = int(np.argmax(cs))
    best_c = float(cs[k])
    if 0 < k < len(cs) - 1:  # vertice della parabola
        den = cs[k - 1] - 2 * cs[k] + cs[k + 1]
        frac = 0.5 * (cs[k - 1] - cs[k + 1]) / den if den else 0.0
    else:
        frac = 0.0
    return (ib + (k - r) + float(frac) - ia) / fps, best_c


def pairs(signals: Signals, bars: np.ndarray) -> list[tuple[int, float]]:
    """(battute di distanza, secondi misurati) per le coppie di copie trovate."""
    fp = fingerprints(signals, bars)
    sim = fp @ fp.T
    n = len(fp)
    cand = [
        (sim[i, j] + sim[i + 1, j + 1], i, j)
        for i in range(n - 2)
        for j in range(i + MIN_APART, n - 2)
        if sim[i, j] >= MIN_SIM and sim[i + 1, j + 1] >= MIN_SIM
    ]
    cand.sort(reverse=True)
    env = signals.fine
    out: list[tuple[int, float]] = []
    used: set[tuple[int, int]] = set()
    for _, i, j in cand:
        if len(out) >= MAX_PAIRS:
            break
        if (i // 2, j // 2) in used:  # coppie quasi uguali: una basta
            continue
        used.add((i // 2, j // 2))
        d, c = lag(env, FINE_FPS, bars[i], bars[j], bars[i + 2] - bars[i])
        if c >= MIN_CORR and not np.isnan(d):
            out.append((j - i, d))
    return out


def bar_length(found: list[tuple[int, float]], guess: float) -> tuple[float, float] | None:
    """Durata della battuta (s) dalla retta robusta distanza = n · durata, e lo scarto mediano (s).
    None con meno di MIN_PAIRS coppie vicine a `guess`."""
    if len(found) < MIN_PAIRS:
        return None
    n = np.array([f[0] for f in found], float)
    d = np.array([f[1] for f in found])
    ok = np.abs(d / n - guess) < 0.25 * guess / 4  # entro un quarto di battito
    if ok.sum() < MIN_PAIRS:
        return None
    n, d = n[ok], d[ok]
    length = float(np.sum(n * d) / np.sum(n * n))
    for _ in range(3):  # via gli scarti oltre 3 volte la mediana
        res = np.abs(d - n * length)
        keep = res <= max(0.003, 3 * np.median(res))
        length = float(np.sum(n[keep] * d[keep]) / np.sum(n[keep] ** 2))
    return length, float(np.median(np.abs(d - n * length)))


def rounded(bpm: float, beats: int, found: list[tuple[int, float]]) -> float:
    """Il BPM tondo (intero, poi ,5 ,25 ,1 ,05 ,01) più grosso che regge le distanze misurate."""
    n = np.array([f[0] for f in found], float)
    d = np.array([f[1] for f in found])
    for step in (1.0, 0.5, 0.25, 0.1, 0.05, 0.01):
        cand = round(bpm / step) * step
        length = beats * 60.0 / cand
        if np.median(np.abs(d - n * length)) <= ROUND_TOL_S and abs(cand - bpm) / bpm < ROUND_REL:
            return cand
    return round(bpm, 4)


def ruler_grid(signals: Signals, grid: Grid) -> Grid:
    """`grid` (tempo fisso) col tempo del righello delle copie, la fase cercata vicino a quella di
    partenza e il «uno» di nuovo. Senza copie a sufficienza, `grid` com'è."""
    marker = grid.markers[0]
    found = pairs(signals, bar_starts(grid, signals.duration_s))
    fit = bar_length(found, marker.beats * 60.0 / marker.bpm)
    if fit is None:
        return grid
    bpm = rounded(marker.beats * 60.0 / fit[0], marker.beats, found)
    phase = best_phase(signals, bpm, grid.first_bar_s, span=PHASE_SPAN)
    meter, k, _ = downbeat_choice(signals, bpm, phase)
    beat = 60.0 / bpm
    return fixed_grid(bpm, phase % beat + k * beat, meter)

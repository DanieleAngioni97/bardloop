"""Misure per la ricerca m8.2 (docs/ricerche/analisi-ritmica.md): come cambia il tempo in un brano.

Uso: uv run python scripts/misura_tempo.py <brano.mp3> <scheda.json> [--battiti-per-battuta N]

Stampa quattro misure, tutte in numpy puro sull'inviluppo degli attacchi dell'app:
1. tempogramma di Fourier (finestra 8 s, passo 1 s): BPM locale e forza delle ottave;
2. battiti trovati con la programmazione dinamica di Ellis, guidata dal BPM locale;
3. scarto tra la griglia della scheda e i battiti trovati, battuta per battuta;
4. mappa del tempo a tratti (costante o rampa) ricavata dai battiti con una DP sui segmenti.
Script di ricerca: non fa parte dell'app.
"""

from __future__ import annotations

import argparse
import json
from dataclasses import dataclass
from pathlib import Path

import numpy as np

from lettore.analysis.audio import load_mono
from lettore.analysis.tempo import _onset_envelope
from lettore.domain.grid import bar_start_s
from lettore.domain.sheet import Grid

RATE, HOP = 22050, 128
FPS = RATE / HOP
WINDOW_S, STEP_S = 8.0, 1.0
BPM_AXIS = np.arange(40.0, 800.0, 0.25)  # fino a 4× il battito più veloce, per le armoniche
TIGHTNESS = 100.0  # penalità della DP sul log-rapporto tra intervallo e periodo atteso


def tempogram(env: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """|Fourier a finestre| dell'inviluppo: righe = BPM_AXIS, colonne = un istante ogni STEP_S."""
    win = int(WINDOW_S * FPS)
    hann = np.hanning(win)
    centers = np.arange(win // 2, len(env) - win // 2, int(STEP_S * FPS))
    t = np.arange(win) / FPS
    basis = np.exp(-2j * np.pi * (BPM_AXIS[:, None] / 60.0) * t[None, :])
    frames = np.stack(
        [(env[c - win // 2 : c - win // 2 + win] - env.mean()) * hann for c in centers]
    )
    return np.abs(basis @ frames.T), centers / FPS


def local_bpm_argmax(tg: np.ndarray, ref_bpm: float, span: float = 0.15) -> np.ndarray:
    """BPM locale = picco della colonna in ±15 % attorno al riferimento (evita i salti d'ottava)."""
    band = np.flatnonzero(np.abs(BPM_AXIS / ref_bpm - 1) <= span)
    return BPM_AXIS[band][np.argmax(tg[band], axis=0)]


def harmonic_tempogram(tg: np.ndarray, harmonics: tuple[int, ...] = (1, 2, 4)) -> np.ndarray:
    """Somma, per ogni BPM, il tempogramma al BPM e ai suoi multipli (battito, ottavi, sedicesimi):
    il picco dei sedicesimi è più stretto in BPM e rende più precisa la stima del battito."""
    out = np.zeros_like(tg)
    for k in harmonics:
        for j in range(tg.shape[1]):
            out[:, j] += np.interp(BPM_AXIS * k, BPM_AXIS, tg[:, j], right=0.0)
    return out


def local_bpm_viterbi(
    tg: np.ndarray, ref_bpm: float, span: float = 0.2, jump: float = 100.0
) -> np.ndarray:
    """Percorso di BPM più probabile nel tempogramma: premia l'energia, penalizza i salti
    (costo `jump` per unità di log-BPM al secondo). Segue rampe lente, rifiuta i picchi isolati."""
    band = np.flatnonzero(np.abs(BPM_AXIS / ref_bpm - 1) <= span)
    obs = tg[band] / (tg[band].max(axis=0, keepdims=True) + 1e-12)
    logb = np.log(BPM_AXIS[band])
    trans = jump * np.abs(logb[:, None] - logb[None, :]) * STEP_S
    score = obs[:, 0].copy()
    back = np.zeros(obs.shape, dtype=int)
    for j in range(1, obs.shape[1]):
        cand = score[None, :] - trans
        back[:, j] = np.argmax(cand, axis=1)
        score = obs[:, j] + cand[np.arange(len(band)), back[:, j]]
    path = [int(np.argmax(score))]
    for j in range(obs.shape[1] - 1, 0, -1):
        path.append(int(back[path[-1], j]))
    return BPM_AXIS[band][path[::-1]]


def track_beats(env: np.ndarray, period_frames: np.ndarray) -> np.ndarray:
    """DP di Ellis (2007) con periodo atteso che cambia nel tempo; restituisce i frame dei
    battiti."""
    n = len(env)
    norm = env / (env.std() + 1e-12)
    score = norm.copy()
    back = -np.ones(n, dtype=int)
    for t in range(n):
        p = period_frames[t]
        lo, hi = int(t - 2 * p), int(t - p / 2)
        if hi <= 0:
            continue
        prev = np.arange(max(0, lo), hi)
        cand = score[prev] - TIGHTNESS * np.log((t - prev) / p) ** 2
        k = int(np.argmax(cand))
        score[t] = norm[t] + cand[k]
        back[t] = prev[k]
    # ultimo battito: il massimo locale migliore nell'ultimo periodo
    tail = np.arange(max(0, n - int(period_frames[-1])), n)
    t = int(tail[np.argmax(score[tail])])
    beats = [t]
    while back[t] >= 0:
        t = int(back[t])
        beats.append(t)
    return np.array(beats[::-1])


def grid_times(sheet: dict, beats_per_bar: int, n_bars: int) -> np.ndarray:
    """Inizio di ogni battuta secondo la scheda, con la stessa griglia dell'app (formato 1 o 2)."""
    grid = Grid.model_validate(sheet["griglia"])
    out = [bar_start_s(grid, bar) for bar in range(n_bars)]
    # la scheda conta battute da battiti_per_battuta; qui servono battute da beats_per_bar
    ratio = grid.markers[0].beats / beats_per_bar
    if ratio == 1:
        return np.array(out)
    fine = []
    for a, b in zip(out[:-1], out[1:], strict=False):
        fine += list(np.linspace(a, b, int(round(ratio)), endpoint=False))
    return np.array(fine)


@dataclass
class Piece:
    first: int  # indice del battito
    last: int
    ramp: bool
    bpm_start: float
    bpm_end: float
    rms_ms: float


def piecewise_map(times: np.ndarray, beats_per_bar: int, penalty: float) -> list[Piece]:
    """Battiti → tratti a BPM costante (retta in battito→tempo) o a rampa (parabola).
    DP sui segmenti con inizio sulle battute; costo = errore quadratico + penalità per tratto,
    doppia per una rampa. È la versione minima di una regressione segmentata."""
    starts = list(range(0, len(times) - beats_per_bar, beats_per_bar)) + [len(times) - 1]
    idx = np.arange(len(times), dtype=float)

    def fit(a: int, b: int, deg: int) -> tuple[float, np.ndarray]:
        x, y = idx[a : b + 1], times[a : b + 1]
        coef = np.polyfit(x - x[0], y, deg)
        res = y - np.polyval(coef, x - x[0])
        return float(np.sum(res**2)), coef

    m = len(starts)
    best = np.full(m, np.inf)
    best[0] = 0.0
    choice: list[tuple[int, bool] | None] = [None] * m
    for j in range(1, m):
        for i in range(max(0, j - 64), j):
            a, b = starts[i], starts[j]
            if b - a < 2 * beats_per_bar:
                continue
            for ramp in (False, True):
                sse, _ = fit(a, b, 2 if ramp else 1)
                cost = best[i] + sse + penalty * (2 if ramp else 1)
                if cost < best[j]:
                    best[j], choice[j] = cost, (i, ramp)
    pieces = []
    j = m - 1
    while j > 0:
        i, ramp = choice[j]
        a, b = starts[i], starts[j]
        sse, coef = fit(a, b, 2 if ramp else 1)
        n = b - a
        slope0 = coef[-2]  # secondi per battito all'inizio
        slope1 = coef[-2] + (2 * coef[0] * n if ramp else 0.0)
        pieces.append(Piece(a, b, ramp, 60 / slope0, 60 / slope1, 1000 * np.sqrt(sse / (n + 1))))
        j = i
    return pieces[::-1]


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("audio", type=Path)
    ap.add_argument("scheda", type=Path)
    ap.add_argument("--battiti-per-battuta", type=int, default=4)
    ap.add_argument("--rif-bpm", type=float, help="BPM del battito; di default quello della scheda")
    args = ap.parse_args()
    sheet = json.loads(args.scheda.read_text())
    bpb = args.battiti_per_battuta
    ref = args.rif_bpm or sheet["griglia"]["bpm"]
    sections = [(s["nome"], s["inizio_s"]) for s in sheet["sezioni"]]

    env = _onset_envelope(load_mono(args.audio, RATE), RATE, HOP)
    tg, tg_t = tempogram(env)

    print(f"# {args.audio.name}: griglia della scheda {sheet['griglia']}")
    print(f"sezioni: {sections}")
    print("\n## 1. Forza delle ottave (media sul brano, picco nel ±3 %)")
    mean_tg = tg.mean(axis=1)
    for mult in (0.5, 1, 2):
        band = np.abs(BPM_AXIS / (ref * mult) - 1) <= 0.03
        if band.any():
            print(f"  {ref * mult:7.2f} BPM: {mean_tg[band].max():8.2f}")

    raw = local_bpm_argmax(tg, ref)
    htg = harmonic_tempogram(tg)
    harm = local_bpm_argmax(htg, ref)
    bpm_t = local_bpm_viterbi(htg, ref)
    print(
        f"\n## 1b. BPM locale (finestra {WINDOW_S:g} s), ogni 4 s: picco | picco armonico | Viterbi"
    )
    for t, r, h, v in list(zip(tg_t, raw, harm, bpm_t, strict=True))[::4]:
        sec = [n for n, s in sections if s <= t][-1] if any(s <= t for _, s in sections) else "-"
        print(f"  {t:6.1f} s  {r:7.2f} | {h:7.2f} | {v:7.2f} BPM  [{sec}]")

    period = np.interp(np.arange(len(env)) / FPS, tg_t, FPS * 60 / bpm_t)
    beats = track_beats(env, period) / FPS
    ibi = np.diff(beats)
    print(f"\n## 2. Battiti trovati: {len(beats)}, dal {beats[0]:.3f} al {beats[-1]:.3f} s")
    print("  BPM per battuta (mediana degli intervalli), una battuta ogni riga:")
    for k in range(0, len(ibi) - bpb + 1, bpb):
        seg = ibi[k : k + bpb]
        print(f"  battito {k:4d} a {beats[k]:7.3f} s: {60 / np.median(seg):7.2f} BPM")

    n_bars = int((beats[-1] - sheet["griglia"]["prima_battuta_s"]) * ref / 60 / bpb) + 2
    grid = grid_times(sheet, bpb, n_bars + 1)
    print("\n## 3. Scarto griglia → battito più vicino (ms; + = la musica arriva dopo la griglia)")
    for bar, g in enumerate(grid):
        if g > beats[-1]:
            break
        off = 1000 * (beats[np.argmin(np.abs(beats - g))] - g)
        print(f"  battuta {bar:3d} a {g:7.3f} s: {off:+7.1f} ms")

    print("\n## 4. Mappa del tempo a tratti (penalità 0,02 s² per tratto)")
    for p in piecewise_map(beats, bpb, 0.02):
        kind = "rampa" if p.ramp else "fisso"
        print(
            f"  battiti {p.first:4d}–{p.last:4d} ({beats[p.first]:7.2f}–{beats[p.last]:7.2f} s): "
            f"{kind} {p.bpm_start:7.2f} → {p.bpm_end:7.2f} BPM, scarto rms {p.rms_ms:5.1f} ms"
        )


if __name__ == "__main__":
    main()

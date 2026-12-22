"""Inviluppo degli attacchi e autocorrelazione con numpy, come librosa 1.0 con i suoi default.

`onset_strength` rifà `librosa.onset.onset_strength(y=y, sr=rate, hop_length=hop)`:
spettrogramma mel (finestra di Hann da 2048 campioni, 128 bande, scala e normalizzazione di
Slaney), potenza in dB con soglia a 80 dB sotto il massimo, aumento positivo da un frame al
successivo, media sulle bande. Toglie librosa, e con lei numba e llvmlite, dal pacchetto dell'app.
"""

from __future__ import annotations

from collections.abc import Iterator
from functools import cache

import numpy as np

N_FFT = 2048
N_MELS = 128
TOP_DB = 80.0
AMIN = 1e-10
_BLOCK_FRAMES = 512  # frame per blocco dello spettrogramma: ~15 MB di picco, a 44,1 kHz


def _hz_to_mel(hz: np.ndarray) -> np.ndarray:
    """Scala di Slaney: lineare fino a 1 kHz, logaritmica sopra."""
    f_sp, min_log_hz = 200.0 / 3, 1000.0
    min_log_mel, logstep = min_log_hz / f_sp, np.log(6.4) / 27.0
    mel = hz / f_sp
    high = hz >= min_log_hz
    mel[high] = min_log_mel + np.log(hz[high] / min_log_hz) / logstep
    return mel


def _mel_to_hz(mel: np.ndarray) -> np.ndarray:
    f_sp, min_log_hz = 200.0 / 3, 1000.0
    min_log_mel, logstep = min_log_hz / f_sp, np.log(6.4) / 27.0
    hz = f_sp * mel
    high = mel >= min_log_mel
    hz[high] = min_log_hz * np.exp(logstep * (mel[high] - min_log_mel))
    return hz


@cache
def _mel_filters(rate: int) -> np.ndarray:
    """Filtri triangolari da 0 Hz a rate/2, ognuno con area unitaria (norma di Slaney). Si
    calcola una volta per frequenza (sola lettura: la cache la condividono tutti i chiamanti)."""
    fft_hz = np.fft.rfftfreq(N_FFT, 1.0 / rate)
    edges = _mel_to_hz(np.linspace(0.0, _hz_to_mel(np.array([rate / 2.0]))[0], N_MELS + 2))
    widths = np.diff(edges)
    ramps = edges[:, None] - fft_hz[None, :]
    lower = -ramps[:-2] / widths[:-1, None]
    upper = ramps[2:] / widths[1:, None]
    weights = np.maximum(0.0, np.minimum(lower, upper))
    weights *= (2.0 / (edges[2:] - edges[:-2]))[:, None]
    weights = weights.astype(np.float32)
    weights.flags.writeable = False
    return weights


@cache
def _mel_support(rate: int) -> tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray]:
    """I soli pesi non nulli della banca (l'1,5 % di 128 × 1025), filtro per filtro: le bin, i
    pesi, dove comincia ogni filtro e quali filtri hanno almeno un peso."""
    rows, bins = np.nonzero(_mel_filters(rate))  # per riga, poi per bin
    used, starts = np.unique(rows, return_index=True)
    return bins, _mel_filters(rate)[rows, bins], starts, used


def _apply_mel(power: np.ndarray, rate: int) -> np.ndarray:
    """La banca mel applicata a `power` (frame × bin): un frame per riga, una banda per colonna.
    Somma solo i pesi non nulli, ordine delle bin come nel prodotto denso."""
    bins, values, starts, used = _mel_support(rate)
    out = np.zeros((power.shape[0], N_MELS), dtype=np.float32)
    out[:, used] = np.add.reduceat(power.take(bins, axis=1) * values, starts, axis=1)
    return out


def _power_blocks(y: np.ndarray, hop: int) -> Iterator[tuple[int, np.ndarray]]:
    """|STFT|² centrata (bordi a zero), un frame ogni `hop` campioni, a blocchi di
    `_BLOCK_FRAMES` frame: (primo frame, blocco frame × bin). Frame per finestra, FFT e potenza
    non esistono mai interi insieme: un blocco pesa pochi MB, qualunque sia la durata."""
    padded = np.pad(np.asarray(y, dtype=np.float32), N_FFT // 2)
    frames = np.lib.stride_tricks.sliding_window_view(padded, N_FFT)[::hop]
    window = (0.5 - 0.5 * np.cos(2 * np.pi * np.arange(N_FFT) / N_FFT)).astype(np.float32)
    for first in range(0, len(frames), _BLOCK_FRAMES):
        spectrum = np.fft.rfft(frames[first : first + _BLOCK_FRAMES] * window, axis=1)
        yield first, np.abs(spectrum) ** 2


def onset_strength(y: np.ndarray, rate: int, hop: int) -> np.ndarray:
    """Quanto cresce l'energia, banda per banda, a ogni frame: alto dove c'è un attacco."""
    count = 1 + len(y) // hop  # frame di una STFT centrata, uno ogni `hop` campioni
    db = np.empty((N_MELS, count), dtype=np.float32)
    for first, power in _power_blocks(y, hop):
        mel = _apply_mel(power, rate).T
        db[:, first : first + mel.shape[1]] = 10.0 * np.log10(np.maximum(AMIN, mel))
    np.maximum(db, db.max() - TOP_DB, out=db)
    rise = np.empty(count - 1, dtype=np.float32)
    for first in range(0, count - 1, _BLOCK_FRAMES):
        last = min(first + _BLOCK_FRAMES, count - 1)
        rise[first:last] = np.maximum(0.0, db[:, first + 1 : last + 1] - db[:, first:last]).mean(
            axis=0
        )
    shift = 1 + N_FFT // (2 * hop)  # il frame t confronta t con t-1, centrato come librosa
    return np.pad(rise, (shift, 0))[:count]


def autocorrelate(x: np.ndarray) -> np.ndarray:
    """Autocorrelazione per ritardi da 0 a len(x)-1, via FFT."""
    n = len(x)
    size = 1 << (2 * n - 1).bit_length()
    power = np.abs(np.fft.rfft(x, size)) ** 2
    return np.fft.irfft(power, size)[:n]

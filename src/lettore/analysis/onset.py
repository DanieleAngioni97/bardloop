"""Inviluppo degli attacchi e autocorrelazione con numpy, come librosa 1.0 con i suoi default.

`onset_strength` rifà `librosa.onset.onset_strength(y=y, sr=rate, hop_length=hop)`:
spettrogramma mel (finestra di Hann da 2048 campioni, 128 bande, scala e normalizzazione di
Slaney), potenza in dB con soglia a 80 dB sotto il massimo, aumento positivo da un frame al
successivo, media sulle bande. Toglie librosa, e con lei numba e llvmlite, dal pacchetto dell'app.
"""

from __future__ import annotations

import numpy as np

N_FFT = 2048
N_MELS = 128
TOP_DB = 80.0
AMIN = 1e-10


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


def _mel_filters(rate: int) -> np.ndarray:
    """Filtri triangolari da 0 Hz a rate/2, ognuno con area unitaria (norma di Slaney)."""
    fft_hz = np.fft.rfftfreq(N_FFT, 1.0 / rate)
    edges = _mel_to_hz(np.linspace(0.0, _hz_to_mel(np.array([rate / 2.0]))[0], N_MELS + 2))
    widths = np.diff(edges)
    ramps = edges[:, None] - fft_hz[None, :]
    lower = -ramps[:-2] / widths[:-1, None]
    upper = ramps[2:] / widths[1:, None]
    weights = np.maximum(0.0, np.minimum(lower, upper))
    weights *= (2.0 / (edges[2:] - edges[:-2]))[:, None]
    return weights.astype(np.float32)


def _power_spectrogram(y: np.ndarray, hop: int) -> np.ndarray:
    """|STFT|² centrata (bordi a zero), una colonna ogni `hop` campioni."""
    padded = np.pad(y.astype(np.float32), N_FFT // 2)
    frames = np.lib.stride_tricks.sliding_window_view(padded, N_FFT)[::hop]
    window = (0.5 - 0.5 * np.cos(2 * np.pi * np.arange(N_FFT) / N_FFT)).astype(np.float32)
    spectrum = np.fft.rfft(frames * window, axis=1)
    return (np.abs(spectrum) ** 2).T


def onset_strength(y: np.ndarray, rate: int, hop: int) -> np.ndarray:
    """Quanto cresce l'energia, banda per banda, a ogni frame: alto dove c'è un attacco."""
    mel = _mel_filters(rate) @ _power_spectrogram(y, hop)
    db = 10.0 * np.log10(np.maximum(AMIN, mel))
    db = np.maximum(db, db.max() - TOP_DB)
    rise = np.maximum(0.0, db[:, 1:] - db[:, :-1]).mean(axis=0)
    shift = 1 + N_FFT // (2 * hop)  # il frame t confronta t con t-1, centrato come librosa
    return np.pad(rise, (shift, 0))[: db.shape[1]]


def autocorrelate(x: np.ndarray) -> np.ndarray:
    """Autocorrelazione per ritardi da 0 a len(x)-1, via FFT."""
    n = len(x)
    size = 1 << (2 * n - 1).bit_length()
    power = np.abs(np.fft.rfft(x, size)) ** 2
    return np.fft.irfft(power, size)[:n]

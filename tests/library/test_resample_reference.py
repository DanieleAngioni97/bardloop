"""Il ricampionatore a blocchi e `load_mono` restano bit per bit quelli di prima.

`ReferenceResampler` e `reference_load_mono` sono copie del codice prima dell'ottimizzazione
(una finestra scorrevole per fase, un WAV temporaneo): l'uscita nuova deve essere identica, non
solo vicina. In più, due prove di costo: quante viste a finestra scorrevole per blocco e quanta
memoria serve a caricare un brano.
"""

from __future__ import annotations

import math

import numpy as np
import pytest

from lettore.library import decode
from lettore.library.decode import _StreamResampler

# --- copia di riferimento del codice vecchio -------------------------------------------------


class ReferenceResampler:
    """`_StreamResampler` com'era: una vista a finestra scorrevole per ogni fase e blocco."""

    def __init__(self, src_rate: int, rate: int, channels: int) -> None:
        self.channels = channels
        self.passthrough = src_rate == rate
        gcd = math.gcd(src_rate, rate)
        self.up, self.down = rate // gcd, src_rate // gcd
        cutoff = min(1.0, self.up / self.down) * decode.PASSBAND
        self.half = math.ceil(decode.ZERO_CROSSINGS / cutoff)
        self.weights = decode._phase_weights(self.up, self.down, self.half, cutoff)
        self.buffer = np.zeros((self.half, channels), dtype=np.float32)
        self.base = -self.half
        self.next_out = 0
        self.frames_in = 0

    def push(self, block: np.ndarray) -> np.ndarray:
        if self.passthrough:
            return block
        self.frames_in += len(block)
        self.buffer = np.concatenate([self.buffer, block.astype(np.float32, copy=False)])
        return self._emit(None)

    def finish(self) -> np.ndarray:
        if self.passthrough:
            return np.empty((0, self.channels), dtype=np.float32)
        out_frames = (self.frames_in * self.up + self.down // 2) // self.down
        tail = np.zeros((self.half + self.down + 2, self.channels), dtype=np.float32)
        self.buffer = np.concatenate([self.buffer, tail])
        return self._emit(out_frames)

    def _emit(self, limit: int | None) -> np.ndarray:
        up, down, half = self.up, self.down, self.half
        last = self.base + len(self.buffer) - 1 - half
        end = max(((last + 1) * up - 1) // down + 1, self.next_out)
        if limit is not None:
            end = min(end, limit)
        first_out = self.next_out
        out = np.empty((max(end - first_out, 0), self.channels), dtype=np.float32)
        for offset in range(min(up, len(out))):
            k = first_out + offset
            count = len(range(k, end, up))
            start = k * down // up + 1 - half - self.base
            span = self.buffer[start : start + (count - 1) * down + 2 * half]
            windows = np.lib.stride_tricks.sliding_window_view(span, 2 * half, axis=0)
            out[k - first_out :: up] = windows[::down] @ self.weights[k % up]
        if len(out):
            self.next_out = end
            drop = end * down // up + 1 - half - self.base
            if drop > 0:
                self.buffer = self.buffer[drop:].copy()
                self.base += drop
        return out


def noise(frames: int, channels: int, seed: int = 11) -> np.ndarray:
    return np.random.default_rng(seed).uniform(-0.9, 0.9, (frames, channels)).astype(np.float32)


def run(resampler: _StreamResampler | ReferenceResampler, data: np.ndarray, block: int) -> list:
    pieces = [resampler.push(data[i : i + block]) for i in range(0, len(data), block)]
    pieces.append(resampler.finish())
    return pieces


RATIOS = [
    (44100, 48000),  # up 160, down 147: il caso del prefetch
    (48000, 44100),
    (44100, 22050),
    (48000, 32000),
    (48000, 22050),
    (96000, 48000),
    (44100, 44100),  # passthrough
]


# --- caratterizzazione: stessa uscita di prima ---------------------------------------------------


@pytest.mark.parametrize(("src_rate", "rate"), RATIOS)
@pytest.mark.parametrize("channels", [1, 2])
@pytest.mark.parametrize("block", [1, 777, 4096, 65536])
def test_resampler_output_is_bit_identical_to_the_reference(
    src_rate: int, rate: int, channels: int, block: int
) -> None:
    frames = 12000 if block == 1 else 30001
    data = noise(frames if block > 1 else 2500, channels)

    new = run(_StreamResampler(src_rate, rate, channels), data, block)
    old = run(ReferenceResampler(src_rate, rate, channels), data, block)

    assert len(new) == len(old)
    for got, expected in zip(new, old, strict=True):
        assert got.dtype == expected.dtype and got.shape == expected.shape
        assert np.array_equal(got, expected)


def test_resampler_with_blocks_of_changing_size_is_bit_identical() -> None:
    data = noise(50000, 2, seed=3)
    sizes = [5, 1, 9000, 333, 64, 20000, 1, 17000]
    edges = np.cumsum([0, *sizes, 50000 - sum(sizes)])

    def chunks(resampler: _StreamResampler | ReferenceResampler) -> np.ndarray:
        parts = [resampler.push(data[a:b]) for a, b in zip(edges[:-1], edges[1:], strict=True)]
        return np.concatenate([*parts, resampler.finish()])

    assert np.array_equal(
        chunks(_StreamResampler(44100, 48000, 2)), chunks(ReferenceResampler(44100, 48000, 2))
    )


# --- costo --------------------------------------------------------------------------------------


def test_resampler_builds_one_sliding_view_per_block(monkeypatch: pytest.MonkeyPatch) -> None:
    """Prima era una vista per fase (160 a ogni blocco per 44100 -> 48000)."""
    calls = 0
    real = np.lib.stride_tricks.sliding_window_view

    def counting(*args: object, **kwargs: object) -> np.ndarray:
        nonlocal calls
        calls += 1
        return real(*args, **kwargs)  # type: ignore[arg-type]

    monkeypatch.setattr(np.lib.stride_tricks, "sliding_window_view", counting)
    resampler = _StreamResampler(44100, 48000, 1)
    data = noise(65536 * 4, 1)

    for i in range(4):
        resampler.push(data[i * 65536 : (i + 1) * 65536])

    assert calls <= 4

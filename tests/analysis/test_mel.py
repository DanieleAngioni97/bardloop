"""La banca mel è quasi tutta zeri (un triangolo su poche bin per filtro): si calcola una volta
per frequenza e si applica solo dove ha pesi, con lo stesso risultato del prodotto denso."""

from __future__ import annotations

import numpy as np
import pytest

from lettore.analysis.onset import N_FFT, N_MELS, _apply_mel, _mel_filters


@pytest.mark.parametrize("rate", [8000, 16000, 22050, 44100, 48000])
def test_apply_mel_matches_the_dense_product(rate: int) -> None:
    power = np.random.default_rng(4).random((37, N_FFT // 2 + 1)).astype(np.float32)

    dense = power @ _mel_filters(rate).T
    sparse = _apply_mel(power, rate)

    assert sparse.shape == (37, N_MELS)
    assert sparse.dtype == np.float32
    np.testing.assert_allclose(sparse, dense, rtol=1e-5, atol=1e-6)


def test_mel_filters_are_computed_once_per_rate() -> None:
    assert _mel_filters(22050) is _mel_filters(22050)
    assert _mel_filters(22050) is not _mel_filters(44100)


def test_mel_filters_cannot_be_changed_by_a_caller() -> None:
    assert not _mel_filters(22050).flags.writeable

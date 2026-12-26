"""Il «uno»: quale dei quattro battiti apre la battuta, per posizione nella battuta.

Il «più forte dei quattro» sbaglia spesso: sul «uno» non sempre c'è l'attacco più netto, ma
quasi sempre c'è qualcosa che cambia (una cassa, un nuovo accordo, un altro timbro). Per ogni
battito della griglia si misurano tre segni di cambiamento (Davies e Plumbley 2006, differenza
spettrale tra battiti vicini; Krebs, Böck e Widmer 2013, inviluppo in due bande, sotto e sopra
250 Hz):

- **spettro**: quanto le bande (24, da 30 Hz a 10 kHz) del battito dopo differiscono da quelle
  del battito prima;
- **spettro grave**: lo stesso, sulle sole bande sotto 250 Hz (cassa, basso);
- **attacco grave**: il massimo, attorno al battito, dell'aumento di energia sotto 250 Hz.

Ogni segno si riduce a punteggi z sui battiti del brano; la fase vincente è quella i cui battiti
(uno ogni quattro) hanno il punteggio medio più alto, sommando i tre segni. Il voto è su tutto il
brano: un'intro senza cassa o una battuta isolata non decidono. Solo numpy, nessun parametro
addestrato; misure contro il maestro neurale e motivi delle scelte in docs/decisioni.md
(2026-12-22).
"""

from __future__ import annotations

import numpy as np

from lettore.analysis.onset import N_FFT, _power_blocks

HOP = 256  # frame dello spettrogramma a bande
LOW_EDGES = (30.0, 60.0, 90.0, 120.0, 160.0, 200.0, 250.0)  # sei bande sotto 250 Hz
HIGH_BANDS = 18  # bande logaritmiche da 250 Hz a 10 kHz
TOP_DB = 80.0  # soglia sotto il massimo, come per l'inviluppo degli attacchi
LEAD_S = 0.06  # l'inviluppo ritarda sull'attacco vero: il confronto prima/dopo taglia più presto
COMPARE_MAX_S = 0.5  # finestra di confronto prima/dopo: un battito, al massimo mezzo secondo
ATTACK_BEFORE_S, ATTACK_AFTER_S = 0.06, 0.04  # attorno al battito, dove cercare l'attacco grave
_EPS = 1e-9


def _band_db(y: np.ndarray, rate: int) -> tuple[np.ndarray, int]:
    """Energia in dB per banda e per frame (bande × frame) e quante bande stanno sotto 250 Hz."""
    top = min(10000.0, rate / 2 - 1)
    edges = np.r_[LOW_EDGES, np.geomspace(LOW_EDGES[-1], top, HIGH_BANDS + 1)[1:]]
    bins = np.searchsorted(np.fft.rfftfreq(N_FFT, 1.0 / rate), edges)
    bins = np.maximum.accumulate(np.maximum(bins, np.arange(len(bins)) + 1))  # almeno un bin
    db = np.empty((len(edges) - 1, 1 + len(y) // HOP), dtype=np.float32)
    for first, power in _power_blocks(y, HOP):
        total = np.cumsum(np.pad(power, ((0, 0), (1, 0))), axis=1)
        energy = total[:, bins[1:]] - total[:, bins[:-1]]
        db[:, first : first + len(energy)] = 10.0 * np.log10(np.maximum(1e-10, energy.T))
    np.maximum(db, db.max() - TOP_DB, out=db)
    return db, len(LOW_EDGES) - 1


def _mean_between(
    total: np.ndarray, hop_s: float, start: np.ndarray, stop: np.ndarray
) -> np.ndarray:
    """Media dei frame tra `start` e `stop` (secondi), per ogni coppia: (coppie × bande).
    `total` è la somma cumulata dei frame, con uno zero in testa."""
    last = total.shape[1] - 1
    a = np.clip(np.round(start / hop_s).astype(int), 0, last - 1)
    b = np.clip(np.round(stop / hop_s).astype(int), a + 1, last)
    return ((total[:, b] - total[:, a]) / (b - a)).T


def _z(values: np.ndarray) -> np.ndarray:
    return (values - values.mean()) / (values.std() + _EPS)


def downbeat_scores(
    y: np.ndarray, rate: int, period: float, beat_phase: float, beats: int = 4
) -> np.ndarray:
    """Punteggio di ognuna delle `beats` posizioni: la posizione `k` è il battito `k`, `k + beats`,
    … contando dal primo battito della griglia (`beat_phase`, secondi). Più alto = più «uno»."""
    db, n_low = _band_db(y, rate)
    return scores_from_bands(db, n_low, HOP / rate, period, beat_phase, beats)


def scores_from_bands(
    db: np.ndarray, n_low: int, hop_s: float, period: float, beat_phase: float, beats: int = 4
) -> np.ndarray:
    """`downbeat_scores` a partire dalle bande in dB (bande × frame, `n_low` sotto 250 Hz)."""
    beat = period / beats
    duration = db.shape[1] * hop_s
    # a tempo lento il battito prima porta ancora la coda di una cassa
    span = min(beat, COMPARE_MAX_S)
    index = np.arange(int(np.ceil((duration - beat_phase) / beat)))
    times = beat_phase + index * beat
    cut = times - LEAD_S  # dove comincia l'attacco vero: confine tra il prima e il dopo
    # serve una finestra intera prima e una dopo: i bordi del brano non votano
    inside = (cut - span >= 0) & (cut + span <= duration)
    if inside.sum() < 2 * beats:
        return np.zeros(beats)
    index, times, cut = index[inside], times[inside], cut[inside]
    total = np.pad(np.cumsum(db, axis=1, dtype=np.float64), ((0, 0), (1, 0)))
    after = _mean_between(total, hop_s, cut, cut + span)
    before = _mean_between(total, hop_s, cut - span, cut)
    change = np.abs(after - before)
    rise = np.maximum(0.0, np.diff(db[:n_low], axis=1, prepend=db[:n_low, :1])).sum(axis=0)
    attack = np.array(
        [
            rise[
                max(0, int((t - ATTACK_BEFORE_S) / hop_s)) : int((t + ATTACK_AFTER_S) / hop_s) + 1
            ].max()
            for t in times
        ]
    )
    signs = _z(change.mean(axis=1)) + _z(change[:, :n_low].mean(axis=1)) + _z(attack)
    return np.array([signs[index % beats == k].mean() for k in range(beats)])


def choose_downbeat(
    y: np.ndarray, rate: int, period: float, beat_phase: float, beats: int = 4
) -> tuple[float, float]:
    """L'istante del «uno» (secondi, da 0 a `period`) e la sicurezza: 1 più il margine del primo
    punteggio sul secondo (in unità z), quindi 1 se sono pari o se il brano è troppo corto."""
    scores = downbeat_scores(y, rate, period, beat_phase, beats)
    order = np.argsort(-scores, kind="stable")  # a parità vince il primo battito
    confidence = float(1.0 + scores[order[0]] - scores[order[1]])
    return (beat_phase + order[0] * period / beats) % period, confidence

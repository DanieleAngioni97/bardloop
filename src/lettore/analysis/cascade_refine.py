"""Cascata prudente (m19.9.18.10): la griglia di una scheda già confermata a orecchio, corretta
solo dove le prove sono forti. `analyze_cascade` rifà la griglia da capo e, su una scheda buona,
la peggiora (fase sbagliata di decine di millisecondi, accelerandi fatti a mano che spariscono);
qui si parte dalla griglia dell'utente e la si cambia solo dove i colpi veri la contraddicono.

1. Un tratto è un marcatore fisso di almeno MIN_BARS battute, o più marcatori fissi di seguito
   a tempi entro SAME_TEMPO (un ritocco dell'utente, non un cambio di tempo) che insieme le
   fanno. I marcatori ravvicinati a tempi diversi (una rampa battuta per battuta, un'introduzione
   di poche battute), le rampe graduali e i cambi di metrica non sono tratti: restano come sono,
   con gli stessi indici di battuta e gli stessi BPM.
2. Le prove di un tratto sono gli attacchi veri vicino ai suoi battiti (`_confirmed_attack`) e
   agli inizi delle sezioni dell'utente (`_start_attack`): per ognuno lo scarto dell'attacco dal
   battito della griglia. Una retta robusta (scarto contro numero di battito) deve spiegarne
   almeno MIN_CLEAN entro CLEAN_S (o MIN_ANCHORS entro ANCHOR_S, se sono i soli inizi di
   sezione) e MIN_INLIERS del totale, su almeno MIN_SPAN del tratto: un fruscio, un polso
   irregolare o pochi colpi non sono una prova.
3. Si cambia solo se la retta stacca la griglia di almeno SYSTEMATIC_S (25 ms: sulle schede
   confermate a orecchio gli attacchi sui suoni lunghi stanno fino a 19 ms dalla griglia) e
   mai di un quarto di battito o più, che sarebbe un altro battito: allora solo un sospetto.
4. La correzione dà al tratto tempo e fase della retta (ogni marcatore del tratto cambia della
   stessa durata di battito, così i ritocchi dell'utente restano). Le battute dopo di lui
   seguono (la griglia è cumulativa: restano gli stessi marcatori e BPM, si spostano di quanto
   il tratto ha guadagnato o perso). L'inizio del tratto è la battuta prima che si accorcia o
   allunga (`_set_bar_tempo`), se è una battuta fissa non preceduta da una rampa. Si decide sulla
   griglia dell'utente, si corregge su quella già corretta dai tratti prima.
5. Le sezioni si spostano solo con le loro battute (stessa battuta, stesso punto della battuta);
   quelle prima del primo «uno» e quelle che non cambiano restano dove sono. Nessun
   `intro_with_pickup`.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass

import numpy as np

from lettore.analysis.cascade_map import (
    CascadeMap,
    _beats_before,
    _confirmed_attack,
    _reference_beats,
    _start_attack,
)
from lettore.analysis.tempo_map import RATE, Suspect
from lettore.domain.grid import bar_index_at, bar_start_s
from lettore.domain.sheet import Grid, Section, TempoMarker

# i tratti
MIN_BARS = 8  # sotto, il marcatore è fatto a mano (un'introduzione, una rampa battuta per battuta)
SAME_TEMPO = 0.005  # marcatori di seguito entro lo 0,5 % sono un tratto solo

# le prove
REACH_S = 0.15  # uno scarto oltre 150 ms non è del battito vicino
# prove nette: tanti attacchi sui battiti e agli inizi di sezione, tutti sulla stessa retta
CLEAN_S = 0.005  # un punto entro 5 ms dalla retta la conferma
MIN_CLEAN = 12  # i punti che la confermano
# prove dei soli inizi di sezione: pochi colpi, ma netti. I battiti da soli no: sui suoni lunghi
# l'attacco sta fino a 30 ms oltre il battito vero, e la griglia giusta sembra sbagliata
ANCHOR_S = 0.012  # un ancoraggio entro 12 ms dalla retta la conferma
MIN_ANCHORS = 4  # con meno la retta passa per quasi tutti i punti, e non prova nulla
MIN_INLIERS = 0.7  # la parte dei punti che la retta deve spiegare
MIN_SPAN = 0.25  # la parte del tratto che i punti confermati devono coprire
ITERATIONS = 3  # prove nette: la retta si rifà sulla griglia corretta, ora i colpi lontani entrano

# quando cambiare
SYSTEMATIC_S = 0.025  # la retta stacca la griglia di almeno 25 ms in qualche punto
QUARTER_BEAT = 0.25  # mai di un quarto di battito o più
MAX_TEMPO_CHANGE = 0.01  # né il tempo di più dell'1 %

# l'inizio del tratto
JUNCTION_MIN_S = 0.003  # sotto 3 ms di scarto l'inizio resta dov'è
JUNCTION_FREE_S = 0.020  # dove la battuta prima non si può toccare, l'inizio resta entro 20 ms
JUNCTION_BAR = (0.75, 1.25)  # la battuta prima si accorcia o allunga al più di un quarto


@dataclass(frozen=True)
class _Piece:
    """Un tratto della griglia di partenza: dalla battuta `first` a `end` (esclusa), coi marcatori
    fissi che lo fanno (le battute dove cominciano)."""

    first: int
    end: int
    beats: int
    starts: tuple[int, ...]


@dataclass(frozen=True)
class _Line:
    """Lo scarto dell'attacco dal battito, in funzione del numero del battito: `intercept +
    slope · beat`, e i battiti e gli scarti che la confermano."""

    slope: float
    intercept: float
    index: np.ndarray
    offsets: np.ndarray

    def at(self, beat: float | np.ndarray) -> float | np.ndarray:
        return self.intercept + self.slope * beat


def _pieces(grid: Grid, duration_s: float) -> list[_Piece]:
    """I tratti da correggere: marcatori fissi di seguito, a tempi entro SAME_TEMPO e con la stessa
    metrica, che insieme fanno almeno MIN_BARS battute dentro il brano."""
    last = bar_index_at(grid, duration_s) + 1
    spans = [
        (marker, last if following is None else following.bar)
        for marker, following in zip(grid.markers, [*grid.markers[1:], None], strict=True)
    ]
    groups: list[list[tuple[TempoMarker, int]]] = []
    for marker, end in spans:
        if marker.bar >= last or marker.gradual:
            groups.append([])  # una rampa o la fine del brano spezza il tratto
            continue
        if groups and groups[-1]:
            before = groups[-1][-1][0]
            if before.beats == marker.beats and abs(marker.bpm / before.bpm - 1) <= SAME_TEMPO:
                groups[-1].append((marker, end))
                continue
        groups.append([(marker, end)])
    return [
        _Piece(g[0][0].bar, g[-1][1], g[0][0].beats, tuple(m.bar for m, _ in g))
        for g in groups
        if g and g[-1][1] - g[0][0].bar >= MIN_BARS
    ]


_Points = tuple[np.ndarray, np.ndarray]  # numeri dei battiti e scarti dell'attacco, in secondi


def _evidence(
    y: np.ndarray, rate: int, grid: Grid, sections: Sequence[Section], piece: _Piece
) -> tuple[_Points, _Points]:
    """Gli attacchi veri vicino ai battiti del tratto: per ognuno il numero del battito e lo
    scarto dell'attacco dal battito. Prima quelli sui battiti (confermati cercandoli da loro
    stessi) e quelli agli inizi di sezione insieme, poi i soli inizi di sezione dell'utente,
    che stanno sui colpi netti."""
    beats = _reference_beats(grid, len(y) / rate)
    first, end = _beats_before(grid, piece.first), _beats_before(grid, piece.end)
    inside = (beats.index >= first) & (beats.index < end)
    index, times = beats.index[inside], beats.time_s[inside]
    on_beats: dict[int, float] = {}
    for k, when in zip(index, times, strict=True):
        attack = _confirmed_attack(y, rate, float(when))
        if attack is not None and abs(attack - when) <= REACH_S:
            on_beats[int(k)] = attack - float(when)
    on_sections: dict[int, float] = {}
    for section in sections:
        if len(times) == 0 or not times[0] - REACH_S <= section.start_s <= times[-1] + REACH_S:
            continue
        attack = _start_attack(y, rate, section.start_s)
        if attack is None:
            continue
        nearest = int(np.argmin(np.abs(times - attack)))
        if abs(attack - times[nearest]) <= REACH_S:
            on_sections[int(index[nearest])] = attack - float(times[nearest])

    def points(found: dict[int, float]) -> _Points:
        keys = sorted(found)
        return np.array(keys, dtype=np.float64), np.array([found[k] for k in keys])

    return points(on_beats | on_sections), points(on_sections)


def _fit(points: _Points, tolerance_s: float, min_points: int) -> _Line | None:
    """La retta robusta degli scarti (mediana delle pendenze tra coppie), rifatta ai minimi
    quadrati sui punti entro `tolerance_s` da lei. `None` se non la confermano almeno
    `min_points` punti e MIN_INLIERS del totale."""
    index, offsets = points
    n = len(index)
    if n < min_points:
        return None
    first, second = np.triu_indices(n, 1)
    apart = index[second] != index[first]
    slopes = (offsets[second] - offsets[first])[apart] / (index[second] - index[first])[apart]
    if len(slopes) == 0:
        return None
    slope = float(np.median(slopes))
    intercept = float(np.median(offsets - slope * index))
    near = np.abs(offsets - (intercept + slope * index)) <= tolerance_s
    if near.sum() < max(min_points, MIN_INLIERS * n) or np.ptp(index[near]) == 0:
        return None
    slope, intercept = (float(c) for c in np.polyfit(index[near], offsets[near], 1))
    return _Line(slope, intercept, index[near], offsets[near])


def _strongest(
    y: np.ndarray, rate: int, grid: Grid, sections: Sequence[Section], piece: _Piece
) -> tuple[_Line, bool] | None:
    """La retta delle prove del tratto e se sono nette (si possono rifare sulla griglia
    corretta), o `None` se nessuna delle due serie di prove regge."""
    mixed, anchors = _evidence(y, rate, grid, sections, piece)
    if (line := _fit(mixed, CLEAN_S, MIN_CLEAN)) is not None:
        return line, True
    if (line := _fit(anchors, ANCHOR_S, MIN_ANCHORS)) is not None:
        return line, False
    return None


def _set_bar_tempo(grid: Grid, bar: int, bpm: float) -> Grid | None:
    """La griglia con la sola battuta `bar` a `bpm`, le altre com'erano. `None` se la battuta sta
    in una rampa graduale, o se il marcatore che la apre è l'arrivo di una rampa (cambiarne il BPM
    cambierebbe la rampa)."""
    markers = list(grid.markers)
    at = max(i for i, m in enumerate(markers) if m.bar <= bar)
    region = markers[at]
    if region.gradual or (region.bar == bar and at > 0 and markers[at - 1].gradual):
        return None
    ends = markers[at + 1].bar if at + 1 < len(markers) else None
    new = [TempoMarker(bar=bar, bpm=bpm, beats=region.beats)]
    if ends is None or bar + 1 < ends:
        new.append(region.model_copy(update={"bar": bar + 1}))
    head = markers[:at] + ([region] if region.bar < bar else [])
    return Grid(first_bar_s=grid.first_bar_s, markers=tuple(head + new + markers[at + 1 :]))


def _with_line(grid: Grid, piece: _Piece, start_s: float, slope_s: float) -> Grid | None:
    """La griglia col tratto che comincia a `start_s` (la sua prima battuta) e ogni battito più
    lungo di `slope_s` secondi. `None` se l'inizio non si può portare lì."""
    markers = [
        m.model_copy(update={"bpm": 60.0 / (60.0 / m.bpm + slope_s)})
        if m.bar in piece.starts
        else m
        for m in grid.markers
    ]
    if piece.first == 0:
        return Grid(first_bar_s=start_s, markers=tuple(markers)) if start_s >= 0.0 else None
    moved = Grid(first_bar_s=grid.first_bar_s, markers=tuple(markers))
    gap = start_s - bar_start_s(moved, piece.first)
    if abs(gap) < JUNCTION_MIN_S:
        return moved
    before = bar_start_s(moved, piece.first - 1)
    normal = bar_start_s(moved, piece.first) - before
    length = start_s - before
    if not JUNCTION_BAR[0] * normal < length < JUNCTION_BAR[1] * normal:
        return None
    joined = _set_bar_tempo(moved, piece.first - 1, 60.0 * piece.beats / length)
    # dopo una rampa la battuta prima non si tocca: se l'inizio sbaglia poco, il tempo basta
    return joined if joined is not None or abs(gap) > JUNCTION_FREE_S else moved


def _span_s(grid: Grid, piece: _Piece) -> tuple[float, float]:
    return bar_start_s(grid, piece.first), bar_start_s(grid, piece.end)


def _refine_piece(
    y: np.ndarray,
    rate: int,
    reference: Grid,
    grid: Grid,
    sections: Sequence[Section],
    piece: _Piece,
) -> tuple[Grid, Suspect | None]:
    """Il tratto corretto, se le prove sono forti. Si decide sulla griglia dell'utente
    (`reference`: è lei che le prove devono contraddire), si corregge su `grid`, che ha già le
    correzioni dei tratti prima. Restituisce la griglia (la stessa se non c'è nulla da cambiare)
    e un sospetto se le prove dicono un cambio che non si fa da soli."""
    marker = next(m for m in reference.markers if m.bar == piece.first)
    period = 60.0 / marker.bpm
    start_s, end_s = _span_s(reference, piece)
    first_beat = _beats_before(reference, piece.first)
    end_beat = _beats_before(reference, piece.end)
    found = _strongest(y, rate, reference, sections, piece)
    if found is None:
        return grid, None
    line = found[0]
    covered = (line.index[-1] - line.index[0]) / (end_beat - first_beat)
    seen = np.asarray(line.at(line.index))
    if covered < MIN_SPAN or float(np.max(np.abs(seen))) < SYSTEMATIC_S:
        return grid, None
    edges = np.asarray(line.at(np.array([first_beat, end_beat], dtype=np.float64)))
    if float(np.max(np.abs(edges))) >= QUARTER_BEAT * period:
        note = (
            f"Gli attacchi stanno {round(float(np.max(np.abs(edges))) * 1000)} ms dalla griglia, "
            "un quarto di battito o più: non si corregge da solo, da controllare a orecchio"
        )
        return grid, Suspect(round(start_s, 3), round(end_s, 3), "battiti", note)
    if grid != reference:  # i tratti prima hanno già spostato questo: le prove si rifanno
        found = _strongest(y, rate, grid, sections, piece)
        if found is None:
            return grid, None
    line, clean = found

    current = grid
    for step in range(ITERATIONS):
        marker = next(m for m in current.markers if m.bar == piece.first)
        period = 60.0 / marker.bpm
        new_period = period + line.slope
        new_start = bar_start_s(current, piece.first) + float(line.at(first_beat))
        if abs(new_period / period - 1) > MAX_TEMPO_CHANGE:
            return grid, None
        changed = _with_line(current, piece, new_start, line.slope)
        if changed is None:
            note = (
                "Gli attacchi chiedono di spostare l'inizio del tratto, che non si può: controlla"
            )
            return grid, Suspect(round(start_s, 3), round(end_s, 3), "battiti", note)
        current = changed
        if not clean or step + 1 == ITERATIONS:
            break
        again = _strongest(y, rate, current, sections, piece)
        if (
            again is None
            or not again[1]
            or float(np.max(np.abs(again[0].at(again[0].index)))) < 0.001
        ):
            break
        line = again[0]
    return current, None


def _carry(reference: Grid, grid: Grid, when_s: float) -> float:
    """Dove va un istante della scheda sulla griglia nuova: la stessa battuta, lo stesso punto
    della battuta. Resta com'è prima del primo «uno» e dove le due battute non cambiano."""
    if when_s < reference.first_bar_s - 0.005:
        return when_s
    n = bar_index_at(reference, when_s)
    old = bar_start_s(reference, n), bar_start_s(reference, n + 1)
    new = bar_start_s(grid, n), bar_start_s(grid, n + 1)
    if abs(new[0] - old[0]) < 1e-9 and abs(new[1] - old[1]) < 1e-9:
        return when_s
    return max(0.0, new[0] + (when_s - old[0]) / (old[1] - old[0]) * (new[1] - new[0]))


def _move_sections(reference: Grid, grid: Grid, sections: Sequence[Section]) -> tuple[Section, ...]:
    moved = []
    for section in sections:
        update = {"start_s": _carry(reference, grid, section.start_s)}
        if section.pre_s is not None:
            update["pre_s"] = _carry(reference, grid, section.pre_s)
        moved.append(section.model_copy(update=update))
    return tuple(moved)


def refine_cascade(
    y: np.ndarray, reference: Grid, sections: Sequence[Section], rate: int = RATE
) -> CascadeMap:
    """La griglia di una scheda già confermata a orecchio, corretta solo dove le prove sono forti
    (vedi il modulo). `y` è mono a `rate`; `reference` e `sections` sono quelli della scheda.
    Restituisce la griglia, le sezioni sulle sue battute e i sospetti (cambi che le prove
    chiedono ma che non si fanno da soli). Senza prove forti restituisce la scheda com'è."""
    grid = reference
    suspects: list[Suspect] = []
    for piece in _pieces(reference, len(y) / rate):
        grid, suspect = _refine_piece(y, rate, reference, grid, sections, piece)
        if suspect is not None:
            suspects.append(suspect)
    if grid == reference:
        return CascadeMap(reference, tuple(sections), tuple(suspects))
    return CascadeMap(grid, _move_sections(reference, grid, sections), tuple(suspects))

"""La finestra circolare dei deck: memoria fissa, brani più lunghi della finestra, salti lontani.

Ogni voce di un deck tiene una tabella di W campioni (`finestra <n>`: n pezzi da 96000) invece
del brano intero: il campione q del brano sta all'indice q mod W e i pezzi si caricano a mano a
mano che servono.
"""

from __future__ import annotations

import socket
import subprocess
import sys
import time
from collections.abc import Iterator
from pathlib import Path

import pytest

from lettore.engine.process import EngineConfig
from tests.engine.conftest import RATE, SHORT_FRAMES
from tests.engine.pdharness import (
    ENGINE_DIR,
    MAX_LAG,
    assert_silent,
    lag_in_window,
    render,
    require_pd,
    write_position_wav,
)
from tests.engine.test_motore_tempo_reale import Engine

# margine dopo un comando o una dissolvenza: il ritardo ammesso più un blocco
GUARD = MAX_LAG + 64
MS = RATE // 1000
PIECE = 96000  # un pezzo di caricamento
MINUTES = 12


def at(ms: float) -> int:
    return round(ms * MS)


# ---------------------------------------------------------------- memoria fissa


def free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def rss_mb(pid: int) -> float:
    for line in Path(f"/proc/{pid}/status").read_text().splitlines():
        if line.startswith("VmRSS:"):
            return int(line.split()[1]) / 1024
    raise AssertionError("VmRSS non trovato")


@pytest.fixture(scope="module")
def twelve_minutes_wav(tmp_path_factory: pytest.TempPathFactory) -> Path:
    path = tmp_path_factory.mktemp("wav") / "dodici-minuti-48000.wav"
    write_position_wav(path, MINUTES * 60 * RATE, RATE)
    return path


@pytest.fixture
def running_engine() -> Iterator[tuple[Engine, int]]:
    """Pd vero (senza audio) comandato via TCP; restituisce il client e il pid."""
    port = free_port()
    proc = subprocess.Popen(
        [
            require_pd(),
            "-nogui",
            "-noaudio",
            "-noadc",
            "-stderr",
            "-r",
            str(RATE),
            "-send",
            f"motore-porta {port}",
            str(ENGINE_DIR / "motore.pd"),
        ],
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    try:
        client = Engine(port)
        yield client, proc.pid
        client.sock.close()
    finally:
        proc.terminate()
        proc.wait(timeout=5)


@pytest.mark.skipif(sys.platform != "linux", reason="la memoria si legge da /proc")
def test_finestra_fissa_non_cresce(
    running_engine: tuple[Engine, int], twelve_minutes_wav: Path
) -> None:
    client, pid = running_engine
    client.send("ping 1")
    client.wait_for("pong", 5)
    time.sleep(0.5)
    idle = rss_mb(pid)

    client.send(f"carica 0 {twelve_minutes_wav}")
    assert client.wait_for("caricato", 30)[1:3] == ["0", str(MINUTES * 60 * RATE)]
    client.send("suona 0 0 0")
    client.receive(2.0)
    # un salto in fondo al brano: la finestra scorre sul resto, senza ingrandirsi
    client.send(f"suona 0 {(MINUTES * 60 - 5) * RATE} 0")
    client.receive(2.0)
    loaded = rss_mb(pid)

    print(f"RSS a vuoto {idle:.0f} MB, dopo un brano da {MINUTES} minuti {loaded:.0f} MB")
    assert idle < 150, f"a vuoto {idle:.0f} MB"
    assert loaded < 150, f"dopo il brano {loaded:.0f} MB"
    assert loaded - idle < 25, f"la memoria cresce di {loaded - idle:.0f} MB"


# ---------------------------------------------------------------- finestra più piccola del brano


SMALL = "finestra 3"  # 3 pezzi = 288000 campioni = 6 s, contro i 20 s del brano di prova


def test_brano_piu_lungo_di_W_suona_esatto(tmp_path: Path, short_wav: Path) -> None:
    r = render(
        tmp_path,
        [(0, SMALL), (10, f"carica 0 {short_wav}"), (100, "suona 0 0 0")],
        21500,
    )

    # ogni campione di 20 s esce al suo posto: la finestra gira più di tre volte
    lag_in_window(r.positions(), (at(100) + GUARD, at(100) + SHORT_FRAMES - GUARD), GUARD)
    assert [e.args for e in r.named("finestra") if e.args[0] == "0"][-1] == ("0", str(3 * PIECE))
    assert [e.args for e in r.named("caricato")] == [("0", str(SHORT_FRAMES), str(RATE))]
    assert [e.args for e in r.named("fine")] == [("0",)]
    assert_silent(r, (at(100) + SHORT_FRAMES + GUARD, at(21500)))
    assert r.named("avviso") == [], "il brano deve arrivare in finestra senza caricare di sorpresa"


def test_salto_subito_lontano_e_esatto(tmp_path: Path, short_wav: Path) -> None:
    far, back = 701_234, 5_000  # fuori dalla finestra e non multipli di un pezzo
    r = render(
        tmp_path,
        [
            (0, SMALL),
            (10, f"carica 0 {short_wav}"),
            (100, "suona 0 0 0"),
            (1500, f"alla-battuta 0 {far} 0 0 0"),
            (4500, f"alla-battuta 0 {back} 0 0 0"),
        ],
        7000,
    )

    pos = r.positions()
    lag_in_window(pos, (at(100) + GUARD, at(1500)), GUARD)
    lag_in_window(pos, (at(1500) + GUARD, at(4500)), far + GUARD)
    lag_in_window(pos, (at(4500) + GUARD, at(7000)), back + GUARD)
    # nessuno dei due salti era in finestra: il motore lo dice, e suona lo stesso
    warnings = [e for e in r.named("avviso") if e.args == ("0", "carica-sincrona")]
    assert [round(e.time_ms) for e in warnings][:1] == [1500]
    assert len(r.named("salto")) == 2


def test_salto_programmato_non_carica_di_sorpresa(tmp_path: Path, short_wav: Path) -> None:
    # alla battuta il motore ha già il pezzo di arrivo sulla voce libera: niente carica sincrona
    r = render(
        tmp_path,
        [
            (0, SMALL),
            (10, f"carica 0 {short_wav}"),
            (50, "griglia 0 4800 24000"),
            (100, "suona 0 0 0"),
            (710, "alla-battuta 0 576000 0 0 0"),
        ],
        3200,
    )

    pos = r.positions()
    lag_in_window(pos, (at(100) + GUARD, at(1200)), GUARD)
    lag_in_window(pos, (at(1200) + GUARD, at(3200)), 576000 + GUARD)
    assert [e.args for e in r.named("salto")] == [("0", "52800", "576000")]
    assert r.named("avviso") == []


def test_loop_piu_lungo_di_W_giri_esatti(tmp_path: Path, short_wav: Path) -> None:
    # il loop dura 10 s e la finestra 6: si legge in avanti durante il giro e il capo si ricarica
    loop_in, loop_out = 96_000, 576_000
    r = render(
        tmp_path,
        [
            (0, SMALL),
            (10, f"carica 0 {short_wav}"),
            (50, f"loop 0 {loop_in} {loop_out}"),
            (100, "suona 0 0 0"),
        ],
        24000,
    )

    pos = r.positions()
    first_wrap = 100 + loop_out // MS
    lags = [lag_in_window(pos, (at(100) + GUARD, at(first_wrap)), GUARD)]
    for wrap_ms in (first_wrap, first_wrap + (loop_out - loop_in) // MS):
        a = at(wrap_ms) + at(30) + GUARD
        lags.append(lag_in_window(pos, (a, at(wrap_ms + 1900)), loop_in + (a - at(wrap_ms))))
    assert len(set(lags)) == 1, f"il ritardo cambia a ogni giro: {lags}"
    assert [e.args for e in r.named("salto")] == [("0", str(loop_out), str(loop_in))] * 2
    assert r.named("avviso") == [], "il capo del loop era già sulla voce libera"


def test_pausa_breve_e_riprendi(tmp_path: Path, short_wav: Path) -> None:
    r = render(
        tmp_path,
        [
            (0, SMALL),
            (10, f"carica 0 {short_wav}"),
            (100, "suona 0 700000 0"),
            (700, "pausa 0"),
            (720, "riprendi 0"),
        ],
        2000,
    )

    pos = r.positions()
    lag_in_window(pos, (at(100) + GUARD, at(700)), 700000 + GUARD)
    # 700 ms dopo l'avvio la posizione è 700000 + 28800; la ripresa riparte da lì, dopo 50 ms
    lag_in_window(pos, (at(820) + GUARD, at(2000)), 728800 + at(100) + GUARD)


def test_finestra_a_deck_in_riproduzione_si_ignora(tmp_path: Path, short_wav: Path) -> None:
    r = render(
        tmp_path,
        [
            (0, SMALL),
            (10, f"carica 0 {short_wav}"),
            (100, "suona 0 0 0"),
            (1000, "finestra 15"),
        ],
        9000,
    )

    # con la finestra di 6 s cambiata a metà il brano si romperebbe: resta esatto fino a 9 s
    lag_in_window(r.positions(), (at(100) + GUARD, at(9000)), GUARD)
    assert [e.args for e in r.named("finestra") if e.args[0] == "0"][-1] == ("0", str(3 * PIECE))


def test_finestra_predefinita_e_trenta_secondi_e_il_minimo_e_tre_pezzi(tmp_path: Path) -> None:
    r = render(tmp_path, [(10, "finestra 1")], 100)

    first = [e.args for e in r.named("finestra")]
    assert ("0", str(15 * PIECE)) in first and ("1", str(15 * PIECE)) in first
    assert first[-2:] == [("1", str(3 * PIECE)), ("0", str(3 * PIECE))]


def test_brano_oltre_la_finestra_predefinita_suona_esatto(tmp_path: Path, long_wav: Path) -> None:
    # 36 s di un brano da 5 minuti: la finestra di 30 s gira una volta, a partire da metà brano
    start = 120 * RATE + 1000  # a metà di un pezzo: ne servono due
    r = render(tmp_path, [(0, f"carica 0 {long_wav}"), (100, f"suona 0 {start} 0")], 37000)

    lag_in_window(r.positions(), (at(100) + GUARD, at(36100)), start + GUARD)
    warnings = r.named("avviso")
    assert {e.args for e in warnings} == {("0", "carica-sincrona")}
    assert round(warnings[0].time_ms) == 100 and warnings[-1].time_ms < 101


def test_prepara_porta_in_finestra_il_punto_d_ingresso(tmp_path: Path, long_wav: Path) -> None:
    # come sopra, ma il punto d'ingresso lontano è annunciato dopo `carica`: la voce libera lo
    # precarica e `suona` lo trova già in finestra
    start = 120 * RATE + 1000
    r = render(
        tmp_path,
        [
            (0, f"carica 0 {long_wav}"),
            (5, f"prepara 0 {start}"),
            (500, f"suona 0 {start} 0"),
        ],
        2000,
    )

    lag_in_window(r.positions(), (at(500) + GUARD, at(2000)), start + GUARD)
    assert r.named("avviso") == [], "il punto d'ingresso doveva essere già in memoria"
    assert len(r.named("caricato")) == 1


def test_prepara_dopo_caricato_precarica_comunque(tmp_path: Path, long_wav: Path) -> None:
    # il precarico da 0 è già finito quando arriva `prepara`: il caricatore riparte
    start = 200 * RATE + 5000
    r = render(
        tmp_path,
        [
            (0, f"carica 0 {long_wav}"),
            (300, f"prepara 0 {start}"),
            (900, f"suona 0 {start} 0"),
        ],
        2500,
    )

    lag_in_window(r.positions(), (at(900) + GUARD, at(2500)), start + GUARD)
    assert r.named("avviso") == []


def test_prepara_a_deck_in_riproduzione_si_ignora(tmp_path: Path, short_wav: Path) -> None:
    r = render(
        tmp_path,
        [
            (0, SMALL),
            (10, f"carica 0 {short_wav}"),
            (100, "suona 0 0 0"),
            (1000, "prepara 0 701234"),
        ],
        4000,
    )

    lag_in_window(r.positions(), (at(100) + GUARD, at(4000)), GUARD)
    assert r.named("avviso") == []


def test_prepara_oltre_la_fine_o_di_un_altro_deck_non_fa_danni(
    tmp_path: Path, short_wav: Path
) -> None:
    r = render(
        tmp_path,
        [
            (10, f"carica 0 {short_wav}"),
            (20, "prepara 0 99999999"),
            (30, "prepara 1 5000"),
            (100, "suona 0 0 0"),
        ],
        1500,
    )

    lag_in_window(r.positions(), (at(100) + GUARD, at(1500)), GUARD)


@pytest.mark.skipif(sys.platform != "linux", reason="la memoria si legge da /proc")
def test_la_finestra_della_riga_di_comando_arriva_ai_deck() -> None:
    def idle_rss(window_pieces: int | None) -> float:
        config = EngineConfig(no_audio=True, rate=RATE, window_pieces=window_pieces)
        proc = subprocess.Popen(
            config.command_line(Path(require_pd()), free_port()),
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
        try:
            time.sleep(1.5)
            return rss_mb(proc.pid)
        finally:
            proc.terminate()
            proc.wait(timeout=5)

    default, small = idle_rss(None), idle_rss(3)

    # 4 tabelle × 2 deck: 15 pezzi (46 MB per deck) contro 3 (9 MB per deck)
    print(f"RSS a vuoto: finestra di Pd {default:.0f} MB, `finestra 3` all'avvio {small:.0f} MB")
    assert default - small > 40, f"{default:.0f} MB contro {small:.0f} MB"

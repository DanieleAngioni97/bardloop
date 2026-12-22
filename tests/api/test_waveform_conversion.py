"""La forma d'onda chiesta mentre il prefetch converte lo stesso brano aspetta quella conversione:
niente seconda conversione dello stesso file (lavoro doppio su un PC lento)."""

from __future__ import annotations

import threading
from pathlib import Path
from typing import Any

from lettore.library.decode import ConversionError

from .conftest import WITH_SHEET, WITHOUT_SHEET, Harness, write_wav


class SlowDecoder:
    """Conta le conversioni per file; quelle di `slow_name` restano ferme finché `gate` non
    si apre, così il test sceglie quando il prefetch finisce."""

    def __init__(self, slow_name: str) -> None:
        self.slow_name = slow_name
        self.calls: list[str] = []
        self.lock = threading.Lock()
        self.gate = threading.Event()
        self.first_started = threading.Event()
        self.second_started = threading.Event()

    def to_wav(self, source: Path, target: Path, rate: int, channels: int) -> None:
        with self.lock:
            self.calls.append(source.name)
            slow_calls = self.calls.count(self.slow_name)
        if source.name == self.slow_name:
            (self.first_started if slow_calls == 1 else self.second_started).set()
            self.gate.wait(5)
        write_wav(target, 1.0, rate)


def service_of(api: Harness) -> Any:
    return api.client.app.state.service  # type: ignore[attr-defined]


def test_waveform_during_prefetch_converts_the_track_once(api: Harness) -> None:
    service = service_of(api)
    decoder = SlowDecoder("Con scheda.wav")
    service.cache._decoder = decoder
    results: list[Any] = []

    def ask() -> None:
        results.append(api.client.get(f"/api/brani/{WITH_SHEET}/forma-onda"))

    # il brano scelto è il primo: il secondo parte in anticipo e resta fermo nel decoder
    api.act("suona-coda", {"ids": [WITHOUT_SHEET, WITH_SHEET], "indice": 0})
    assert decoder.first_started.wait(5)
    asking = threading.Thread(target=ask)
    asking.start()
    try:
        # senza coalescenza la richiesta avvia una seconda conversione dello stesso file
        decoder.second_started.wait(0.5)
    finally:
        decoder.gate.set()
        asking.join(10)

    assert not asking.is_alive()
    assert results[0].status_code == 200
    assert decoder.calls.count("Con scheda.wav") == 1


def test_waveform_response_is_json_with_the_cached_peaks(api: Harness) -> None:
    response = api.client.get(f"/api/brani/{WITH_SHEET}/forma-onda?punti=1000")

    service = service_of(api)
    track = service.tracks[WITH_SHEET]
    expected = service.cache.waveform_for(track, service.paths.library, 1000)
    assert response.headers["content-type"].startswith("application/json")
    assert response.json() == {"punti_al_secondo": 1000, "picchi": expected}
    assert expected  # il brano di prova ha dei picchi


def test_waveform_of_an_unconvertible_track_is_422(api: Harness) -> None:
    class Failing:
        def to_wav(self, source: Path, target: Path, rate: int, channels: int) -> None:
            raise ConversionError("finto errore")

    service_of(api).cache._decoder = Failing()

    assert api.client.get(f"/api/brani/{WITH_SHEET}/forma-onda").status_code == 422

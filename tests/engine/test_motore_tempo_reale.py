"""Il motore Pd in tempo reale, comandato via TCP come farà il backend (senza audio)."""

from __future__ import annotations

import os
import shutil
import socket
import statistics
import subprocess
import time
from collections.abc import Iterator
from pathlib import Path

import pytest

from tests.engine.pdharness import ENGINE_DIR, require_pd


def free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


class Engine:
    def __init__(self, port: int) -> None:
        deadline = time.monotonic() + 5
        while True:
            try:
                self.sock = socket.create_connection(("127.0.0.1", port), timeout=1)
                break
            except ConnectionRefusedError:
                if time.monotonic() > deadline:
                    raise
                time.sleep(0.05)
        self.buffer = b""

    def send(self, command: str) -> None:
        self.sock.sendall(f"{command};\n".encode())

    def receive(self, timeout: float, until: str | None = None) -> list[tuple[float, list[str]]]:
        """Messaggi arrivati entro `timeout` secondi (o fino al primo `until`), con l'istante."""
        out: list[tuple[float, list[str]]] = []
        deadline = time.monotonic() + timeout
        while (left := deadline - time.monotonic()) > 0:
            if until is not None and any(words[0] == until for _, words in out):
                break
            self.sock.settimeout(left)
            try:
                chunk = self.sock.recv(65536)
            except TimeoutError:
                break
            now = time.monotonic()
            self.buffer += chunk
            *messages, self.buffer = self.buffer.split(b";")
            out += [(now, m.decode().split()) for m in messages if m.strip()]
        return out

    def wait_for(self, name: str, timeout: float) -> list[str]:
        for _, words in self.receive(timeout, until=name):
            if words[0] == name:
                return words
        raise AssertionError(f"nessun evento {name} entro {timeout} s")


@pytest.fixture
def engine() -> Iterator[tuple[Engine, int]]:
    port = free_port()
    proc = subprocess.Popen(
        [
            require_pd(),
            "-nogui",
            "-noaudio",
            "-noadc",
            "-stderr",
            "-send",
            f"motore-porta {port}",
            str(ENGINE_DIR / "motore.pd"),
        ],
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    try:
        client = Engine(port)
        yield client, port
        client.sock.close()
    finally:
        proc.terminate()
        proc.wait(timeout=5)


def test_ping_round_trip_is_fast(engine: tuple[Engine, int]) -> None:
    client, _ = engine
    times = []
    for n in range(100):
        start = time.perf_counter()
        client.send(f"ping {n}")
        assert client.wait_for("pong", 1) == ["pong", str(n)]
        times.append((time.perf_counter() - start) * 1000)

    print(f"ping: mediana {statistics.median(times):.2f} ms, massimo {max(times):.2f} ms")
    assert statistics.median(times) < 10


@pytest.mark.skipif(shutil.which("lsof") is None, reason="serve lsof (macOS, Linux)")
def test_listens_only_on_localhost(engine: tuple[Engine, int]) -> None:
    _, port = engine
    out = subprocess.run(
        ["lsof", "-nP", f"-iTCP:{port}", "-sTCP:LISTEN"], capture_output=True, text=True
    ).stdout

    assert f"127.0.0.1:{port}" in out, out
    assert f"*:{port}" not in out, out


@pytest.mark.serie
@pytest.mark.skipif(
    os.environ.get("CI") == "true",
    reason="misura tempi reali: sui runner condivisi di GitHub il carico la rende inaffidabile",
)
def test_loading_second_deck_does_not_stall_the_first(
    engine: tuple[Engine, int], short_wav: Path, long_wav: Path
) -> None:
    client, _ = engine
    client.send(f"carica 0 {short_wav}")
    client.wait_for("caricato", 5)
    client.send("suona 0 0 0")
    client.receive(0.3)

    client.send(f"carica 1 {long_wav}")
    messages = client.receive(2.0)

    arrivals = [t for t, words in messages if words[:2] == ["pos", "0"]]
    assert any(words[:2] == ["caricato", "1"] for _, words in messages), "deck 1 non caricato"
    gaps = [(b - a) * 1000 for a, b in zip(arrivals, arrivals[1:], strict=False)]
    print(f"intervallo tra gli eventi pos durante il caricamento: massimo {max(gaps):.1f} ms")
    assert max(gaps) < 75, f"il deck 0 si è fermato per {max(gaps):.0f} ms"

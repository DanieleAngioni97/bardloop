"""Strumenti per provare il motore Pd senza interfaccia e senza casse.

Il motore gira con `pd -batch` dentro una patch di prova che manda i comandi a tempi fissi,
registra l'uscita con `tabwrite~` (non con `writesf~`, vedi docs/pure-data.md) e stampa gli
eventi con il loro tempo logico.

I WAV sintetici codificano la posizione in ogni campione: il canale sinistro porta il resto
della posizione modulo 4096, il destro il quoziente, entrambi a passi di 16 unità. Così dai
campioni registrati si ricava quale campione del brano stava suonando.
"""

from __future__ import annotations

import array
import glob
import math
import os
import re
import struct
import subprocess
import sys
import wave
from dataclasses import dataclass
from pathlib import Path, PurePath

import pytest

from lettore.engine import winproc

PROJECT_DIR = Path(__file__).resolve().parents[2]
# LETTORE_ENGINE_DIR punta i test a una copia del motore (prove di mutazione)
ENGINE_DIR = Path(os.environ.get("LETTORE_ENGINE_DIR", PROJECT_DIR / "engine"))

STEP = 16
BLOCK = 4096
FULL_SCALE = 32768
# tabplay~ parte all'inizio del blocco in cui cade il comando: il brano può uscire fino a un
# blocco in anticipo, e fino a tre blocchi in ritardo (throw~/catch~, s~/r~).
MIN_LAG = -64
MAX_LAG = 192


def find_pd() -> str | None:
    if env := os.environ.get("PD_BIN"):
        return env
    found = sorted(glob.glob("/Applications/Pd-*.app/Contents/Resources/bin/pd"))
    return found[-1] if found else None


def require_pd() -> str:
    pd = find_pd()
    if pd is None:
        pytest.skip("Pd vanilla non installato (brew install --cask pd)")
    return pd


def process_is_gone(pid: int) -> bool:
    """Il processo non esiste più. Mai `os.kill(pid, 0)` su Windows: con un PID che non c'è dà
    `OSError` (WinError 87), non `ProcessLookupError`, e con uno che c'è lo termina."""
    if sys.platform == "win32":
        return winproc.process_info(pid) is None
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return True
    return False


def write_position_wav(path: Path, frames: int, rate: int) -> None:
    """WAV stereo a 16 bit in cui ogni campione dice la propria posizione."""
    left_block = array.array("h", [i * STEP - FULL_SCALE for i in range(BLOCK)])
    data = array.array("h", bytes(4 * frames))
    for start in range(0, frames, BLOCK):
        n = min(BLOCK, frames - start)
        right = (start // BLOCK) % BLOCK * STEP - FULL_SCALE
        data[2 * start : 2 * (start + n) : 2] = left_block[:n]
        data[2 * start + 1 : 2 * (start + n) : 2] = array.array("h", [right]) * n
    with wave.open(str(path), "wb") as w:
        w.setnchannels(2)
        w.setsampwidth(2)
        w.setframerate(rate)
        w.writeframes(data.tobytes())


def write_sine_wav(path: Path, frames: int, rate: int, freq: float, amplitude: float) -> None:
    """Sinusoide stereo: liscia, quindi ogni click si vede come un salto tra due campioni."""
    step = 2 * math.pi * freq / rate
    mono = array.array(
        "h", (round(amplitude * FULL_SCALE * math.sin(i * step)) for i in range(frames))
    )
    data = array.array("h", bytes(4 * frames))
    data[0::2] = mono
    data[1::2] = mono
    with wave.open(str(path), "wb") as w:
        w.setnchannels(2)
        w.setsampwidth(2)
        w.setframerate(rate)
        w.writeframes(data.tobytes())


def max_step(channel: array.array, window: tuple[int, int]) -> int:
    """Salto più grande tra due campioni consecutivi nella finestra."""
    a, b = window
    return max(abs(channel[i + 1] - channel[i]) for i in range(a, b - 1))


def _level(value: int) -> int | None:
    """Gradino (0..4095) di un campione, se è a una unità al massimo da un multiplo di 16."""
    q, r = divmod(int(value) + FULL_SCALE, STEP)
    if r <= 1:
        return q % BLOCK
    if r >= STEP - 1:
        return (q + 1) % BLOCK
    return None


def decode_positions(left: array.array, right: array.array) -> list[int | None]:
    """Posizione del brano per ogni campione registrato; None dove il segnale non è pulito."""
    out: list[int | None] = []
    for lo, hi in zip(left, right, strict=True):
        lo_q, hi_q = _level(lo), _level(hi)
        out.append(None if lo_q is None or hi_q is None else hi_q * BLOCK + lo_q)
    return out


def read_wav(path: Path) -> tuple[int, array.array, array.array]:
    with wave.open(str(path), "rb") as w:
        assert w.getsampwidth() == 2 and w.getnchannels() == 2
        rate = w.getframerate()
        frames = array.array("h", w.readframes(w.getnframes()))
    return rate, frames[0::2], frames[1::2]


def read_float_wav(path: Path) -> tuple[int, array.array, array.array]:
    """WAV stereo in virgola mobile a 32 bit, riportato in unità di un campione a 16 bit.

    La registrazione si salva in virgola mobile perché `soundfiler write` a 16 bit riduce
    l'intero file se un campione supera 1 (succede sommando due voci in una dissolvenza).
    """
    data = path.read_bytes()
    assert data[:4] == b"RIFF" and data[8:12] == b"WAVE"
    pos, rate, samples = 12, 0, b""
    while pos < len(data):
        tag, size = data[pos : pos + 4], struct.unpack("<I", data[pos + 4 : pos + 8])[0]
        body = data[pos + 8 : pos + 8 + size]
        if tag == b"fmt ":
            channels, rate, _, _, bits = struct.unpack("<HIIHH", body[2:16])
            assert channels == 2 and bits == 32
        elif tag == b"data":
            samples = body
        pos += 8 + size + (size & 1)
    values = array.array("f", samples)
    ints = array.array("i", (round(v * FULL_SCALE) for v in values))
    return rate, ints[0::2], ints[1::2]


@dataclass(frozen=True)
class Event:
    time_ms: float
    name: str
    args: tuple[str, ...]


@dataclass
class Render:
    rate: int
    left: array.array
    right: array.array
    events: list[Event]

    def ms(self, value: float) -> int:
        """Millisecondi di registrazione → indice del campione."""
        return round(value * self.rate / 1000)

    def positions(self) -> list[int | None]:
        return decode_positions(self.left, self.right)

    def named(self, name: str) -> list[Event]:
        return [e for e in self.events if e.name == name]


EVENT_LINE = re.compile(r"^evento: (\S+) (\S+)(.*)$")


def parse_events(stderr: str) -> list[Event]:
    events = []
    for line in stderr.splitlines():
        if m := EVENT_LINE.match(line.strip()):
            events.append(Event(float(m[1]), m[2], tuple(m[3].split())))
    return events


def _pd_path(value: object) -> str:
    """Percorso (o comando che ne contiene) nella forma di Pd: «/» anche su Windows.

    In una patch `\\` è un escape e Pd lo toglie: «C:\\Users\\x» arriva come «C:Usersx».
    """
    text = value.as_posix() if isinstance(value, PurePath) else str(value)
    return text.replace("\\", "/")


def harness(commands: list[tuple[float, str]], stop_ms: int, out_wav: Path, rate: int) -> str:
    """Patch di prova: ogni comando (testo FUDI senza `;`) parte al suo tempo in ms.

    I battiti del clic (`[s motore-clic]`) escono come eventi `clic <deck> <uno>`.
    """
    size = stop_ms * rate // 1000
    lines = [
        "#N canvas 0 0 700 500 12;",
        f"#X declare -path {_pd_path(ENGINE_DIR)};",
        "#X obj 10 10 motore;",  # 0
        "#X obj 10 60 tabwrite~ rec-L;",  # 1
        "#X obj 150 60 tabwrite~ rec-R;",  # 2
        f"#X obj 300 10 table rec-L {size};",  # 3
        f"#X obj 400 10 table rec-R {size};",  # 4
        "#X obj 500 10 soundfiler;",  # 5
        "#X obj 10 120 loadbang;",  # 6
        "#X obj 10 150 t b b b;",  # 7
        "#X msg 150 180 \\; pd dsp 1;",  # 8
        "#X obj 300 120 r motore-evento;",  # 9
        "#X obj 300 150 t a b;",  # 10
        "#X obj 400 180 timer;",  # 11
        "#X obj 300 210 list prepend;",  # 12
        "#X obj 300 240 print evento;",  # 13
        "#X obj 600 120 r motore-clic;",  # 14
        "#X obj 600 150 list prepend clic;",  # 15
        "#X obj 600 180 s motore-evento;",  # 16
    ]
    conns = [
        (0, 0, 1, 0),
        (0, 1, 2, 0),
        (6, 0, 7, 0),
        (7, 2, 8, 0),
        (7, 1, 11, 0),
        (7, 1, 1, 0),
        (7, 1, 2, 0),
        (9, 0, 10, 0),
        (10, 1, 11, 1),
        (11, 0, 12, 1),
        (10, 0, 12, 0),
        (12, 0, 13, 0),
        (14, 0, 15, 0),
        (15, 0, 16, 0),
    ]
    for delay_ms, command in [*commands, (stop_ms, "")]:
        n = len(lines) - 2  # le righe canvas e declare non sono oggetti
        lines.append(f"#X obj 500 {100 + n * 10} delay {delay_ms};")
        if command:
            lines.append(f"#X msg 500 {120 + n * 10} \\; motore-comando {_pd_path(command)};")
        else:
            lines.append(
                f"#X msg 500 {120 + n * 10} write -bytes 4 -rate {rate} "
                f"{_pd_path(out_wav)} rec-L rec-R \\; pd quit;"
            )
            conns.append((n + 1, 0, 5, 0))
        conns += [(7, 0, n, 0), (n, 0, n + 1, 0)]
    lines += [f"#X connect {a} {ao} {b} {bi};" for a, ao, b, bi in conns]
    return "\n".join(lines) + "\n"


def render(
    tmp_path: Path,
    commands: list[tuple[float, str]],
    stop_ms: int,
    rate: int = 48000,
    allow_errors: bool = False,
) -> Render:
    """Suona il motore con Pd in modalità -batch e restituisce uscita ed eventi."""
    pd = require_pd()
    out_wav = tmp_path / "out.wav"
    patch = tmp_path / "harness.pd"
    patch.write_text(harness(commands, stop_ms, out_wav, rate), newline="\n")
    result = subprocess.run(
        [pd, "-nogui", "-noaudio", "-batch", "-stderr", "-r", str(rate), str(patch)],
        capture_output=True,
        text=True,
        timeout=120,
        check=False,
    )
    assert "couldn't create" not in result.stderr, result.stderr
    if not allow_errors:
        assert "error" not in result.stderr.lower(), result.stderr
    out_rate, left, right = read_float_wav(out_wav)
    assert out_rate == rate
    return Render(rate, left, right, parse_events(result.stderr))


def lag_in_window(positions: list[int | None], window: tuple[int, int], src_start: int) -> int:
    """Verifica che in [a, b) il brano esca dritto da `src_start`, con un ritardo ammesso.

    Restituisce il ritardo in campioni (positivo se il brano è indietro rispetto all'atteso).
    """
    a, b = window
    assert 0 <= a < b <= len(positions), window
    first = positions[a]
    assert first is not None, f"finestra {window}: segnale non pulito all'inizio"
    lag = src_start - first
    assert MIN_LAG <= lag <= MAX_LAG, f"finestra {window}: atteso {src_start}, esce {first}"
    for i in range(a, b):
        expected = first + (i - a)
        assert positions[i] == expected, (
            f"finestra {window}: al campione {i} esce {positions[i]}, atteso {expected}"
        )
    return lag


def assert_silent(render_: Render, window: tuple[int, int]) -> None:
    a, b = window
    worst = max(max(abs(v) for v in ch[a:b]) for ch in (render_.left, render_.right))
    assert worst == 0, f"finestra {window}: atteso silenzio, picco {worst}"

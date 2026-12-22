"""Suonare il motore dentro BlackHole 2ch, registrarlo e misurare i buchi: le protezioni.

Eccezione voluta dall'utente alla regola «mai suoni dalle casse»: questo strumento suona SOLO
dentro BlackHole 2ch (un dispositivo virtuale, niente esce dalle casse) per riprodurre sul Mac gli
underrun visti su un PC Windows lento. Tutto ciò che apre l'audio passa da qui, e qui si ferma se
BlackHole non è trovato per nome nell'elenco di Pd: mai l'uscita predefinita, mai il microfono.
"""

from __future__ import annotations

from collections.abc import Iterator, Mapping
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path
from unittest import mock

from lettore.engine import process
from lettore.engine.process import DEFAULT_API, EngineConfig, output_index
from lettore.engine.protocol import _path_atom

DEVICE = "BlackHole 2ch"
REAL_AUDIO_ENV = "LETTORE_TEST_AUDIO_REALE"
RECORDER_PATCH = Path(__file__).with_name("registratore-blackhole.pd")


class BlackHoleUnavailable(RuntimeError):
    """BlackHole non c'è nell'elenco di Pd (o l'elenco non si legge): lo strumento non parte."""


class NotBlackHole(RuntimeError):
    """Qualcosa avrebbe aperto un dispositivo che non è BlackHole: Pd non viene avviato."""


@dataclass(frozen=True)
class BlackHole:
    core_audio_id: int
    output: int  # il numero per `-audiooutdev`
    input: int  # il numero per `-audioindev` (la numerazione degli ingressi è un'altra)
    listing: str  # l'elenco di `pd -listdev` da cui vengono i numeri


def real_audio_enabled(environ: Mapping[str, str]) -> bool:
    """Le prove con audio vero girano solo se chiesto: mai nella suite normale."""
    return environ.get(REAL_AUDIO_ENV) == "1"


INPUT_LIST_HEADER = "audio input devices:"


def input_index(listing: str, name: str) -> int | None:
    """Il numero dell'ingresso `name` nell'elenco di `pd -listdev` (macOS: «Core Audio: nome»).
    Gli ingressi hanno una numerazione loro, diversa da quella delle uscite."""
    in_inputs = False
    for line in listing.splitlines():
        if line.startswith(INPUT_LIST_HEADER):
            in_inputs = True
            continue
        if not in_inputs:
            continue
        number, dot, device = line.partition(". ")
        if not dot or not number.isdigit():
            break  # finito l'elenco degli ingressi
        if device == f"Core Audio: {name}":
            return int(number)
    return None


def resolve(listing: str, core_audio_id: int) -> BlackHole:
    """BlackHole come lo numera Pd, in ingresso e in uscita. Se manca, o l'elenco è vuoto
    (`pd -listdev` scaduto sotto carico), `BlackHoleUnavailable`: non si ripiega su niente."""
    output = output_index(listing, DEVICE)
    input_ = input_index(listing, DEVICE)
    if output is None or input_ is None:
        raise BlackHoleUnavailable(
            f"{DEVICE} non risulta tra gli ingressi e le uscite di Pd: Pd non viene avviato"
        )
    return BlackHole(core_audio_id, output, input_, listing)


@dataclass(frozen=True)
class BlackHoleConfig(EngineConfig):
    """Il motore può aprire un'uscita sola: quella di BlackHole.

    `command_line` è l'ultimo passaggio prima di lanciare Pd: se l'uscita scelta non è quella di
    BlackHole (le casse, nessuna, o nessun audio) rifiuta, e Pd non parte."""

    blackhole_output: int = -1

    def command_line(
        self, pd: Path, port: int, output: int | None = None, patch: Path | None = None
    ) -> list[str]:
        if self.no_audio or self.effective_api() != DEFAULT_API or output != self.blackhole_output:
            raise NotBlackHole(
                f"uscita {output!r} al posto di {DEVICE} ({self.blackhole_output}): Pd non parte"
            )
        line = super().command_line(pd, port, output, patch)
        if line[line.index("-audiooutdev") + 1] != str(self.blackhole_output):
            raise NotBlackHole("la riga di comando non nomina l'uscita di BlackHole")
        return line


@contextmanager
def engine_on_blackhole(blackhole: BlackHole) -> Iterator[None]:
    """Il motore sceglie BlackHole come uscita, non quella predefinita del sistema, e legge
    l'elenco dei dispositivi preso prima (a macchina calma): `pd -listdev` sotto carico può
    scadere, e senza elenco il motore ripiegherebbe su un'uscita che non si sa quale sia."""

    def listing(*args: object, **kwargs: object) -> str:
        return blackhole.listing

    with (
        mock.patch.object(process, "default_output_name", lambda: DEVICE),
        mock.patch.object(process, "list_devices", listing),
    ):
        yield


def recorder_command(
    pd: Path, patch: Path, blackhole: BlackHole, rate: int, audiobuf_ms: int, send: str = ""
) -> list[str]:
    """Pd che ascolta BlackHole: ingresso e uscita indicati per numero, mai quelli predefiniti
    (il microfono predefinito potrebbe essere quello degli AirPods, vedi docs/pure-data.md)."""
    line = [
        str(pd),
        "-nogui",
        "-stderr",
        "-noprefs",
        "-audioindev",
        str(blackhole.input),
        "-audiooutdev",
        str(blackhole.output),
        "-r",
        str(rate),
        "-audiobuf",
        str(audiobuf_ms),
    ]
    if send:
        line += ["-send", send]
    return [*line, str(patch)]


def record_message(frames: int, milliseconds: int, out: Path) -> str:
    """Il messaggio `-send` che fa registrare `frames` campioni al registratore e scrivere `out`."""
    return f"registra {frames} {milliseconds} {_path_atom(out)}"

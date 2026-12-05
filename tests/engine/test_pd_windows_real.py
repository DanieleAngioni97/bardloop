"""Il Pd vero del pacchetto per Windows (pd-0.56-5.msw.zip), sulla CI `windows-latest`.

Provano ciò che i test con Windows finto non possono dire, e che il motore dà per letto nei
sorgenti di Pd (docs/pure-data.md, «Windows»):

- il `pd.dll` ufficiale ha le host API WASAPI e ASIO di PortAudio e non MME (nessun «Sound
  Mapper»): per questo la API predefinita è MMIO (`-mmio`);
- `pd.com` (programma a console) e `pd.exe` (GUI) scrivono `-listdev` sulla pipe?
- una patch in una cartella accentata si apre solo col percorso ASCII di `winpath`.

Nessun suono: `-noaudio`. Il Pd si cerca accanto a `PD_BIN` (che la CI imposta su `pd.exe`) o in
`BARDLOOP_PD_DIR/bin`; senza, i test si saltano. Il file è `slow` (tests/conftest.py): la CI
esegue tutta la suite, `make test-rapido` lo salta.
"""

from __future__ import annotations

import os
import re
import subprocess
import sys
from pathlib import Path

import pytest

from lettore.engine import winpath
from lettore.engine.process import decode_pd_output, no_console

TIMEOUT_S = 30.0
ON_WINDOWS = pytest.mark.skipif(sys.platform != "win32", reason="Pd per Windows: solo su Windows")


def pd_bin_folder() -> Path | None:
    """La cartella `bin` del Pd per Windows, con `pd.exe`, `pd.com` e `pd.dll`."""
    candidates = []
    if env := os.environ.get("PD_BIN"):
        candidates.append(Path(env).parent)
    if folder := os.environ.get("BARDLOOP_PD_DIR"):
        candidates.append(Path(folder) / "bin")
    return next((c for c in candidates if (c / "pd.dll").is_file()), None)


@pytest.fixture
def pd_bin() -> Path:
    folder = pd_bin_folder()
    if folder is None:
        pytest.skip("il Pd per Windows non c'è (PD_BIN o BARDLOOP_PD_DIR: packaging/prepara_pd.py)")
    return folder


def run_pd(pd: Path, *arguments: str) -> tuple[int, str]:
    """Pd con gli argomenti, come fa il motore: stdout e stderr su pipe, nessuna finestra.
    Ritorna il codice di uscita e tutto il testo che Pd ha scritto su stdout e stderr."""
    result = subprocess.run(
        [str(pd), "-nogui", "-noadc", "-noprefs", "-stderr", *arguments],
        capture_output=True,
        timeout=TIMEOUT_S,
        check=False,
        **no_console(),
    )
    return result.returncode, decode_pd_output(result.stderr + result.stdout)


# --- che host API ha il pd.dll ufficiale ---


def test_the_official_pd_dll_has_wasapi_and_asio_but_no_mme(pd_bin: Path) -> None:
    """Perché il motore su Windows chiede `-mmio` e non `-portaudio`: se un Pd futuro avesse MME
    (`PA_USE_WMME` in `src/makefile.mingw`), la scelta va rivista (docs/decisioni.md)."""
    dll = (pd_bin / "pd.dll").read_bytes()

    assert b"Windows WASAPI" in dll
    assert re.search(rb"\bMME\b", dll) is None  # «A_GIMME» non conta: serve la parola intera
    assert b"Sound Mapper" not in dll and b"Mapper suoni" not in dll
    assert b"-mmio" in dll  # l'API di Pd a sé, quella che il motore chiede


# --- pd.com e pd.exe sulla pipe ---


@ON_WINDOWS
def test_pd_com_writes_the_device_list_to_the_pipe(pd_bin: Path) -> None:
    code, text = run_pd(pd_bin / "pd.com", "-noaudio", "-listdev", "-send", "pd quit")

    assert code == 0, text
    assert "API number" in text


@ON_WINDOWS
def test_pd_com_lists_the_mmio_devices(pd_bin: Path) -> None:
    """Con `-mmio` Pd elenca i dispositivi di MMIO e finisce con «API number» (anche senza
    schede audio: «no audio output devices found»)."""
    code, text = run_pd(pd_bin / "pd.com", "-noaudio", "-mmio", "-listdev", "-send", "pd quit")

    assert code == 0, text
    assert "API number" in text


@ON_WINDOWS
def test_pd_exe_on_the_pipe_is_measured_not_assumed(
    pd_bin: Path, record_property: pytest.RecordProperty
) -> None:
    """pd.exe ha il subsystem GUI: non si sa se `-listdev` arrivi sulla pipe. Il test misura e
    registra il risultato (`api_number_on_pipe` nel rapporto JUnit); l'unica asserzione è che
    Pd finisca da solo, senza restare appeso."""
    code, text = run_pd(pd_bin / "pd.exe", "-noaudio", "-listdev", "-send", "pd quit")

    record_property("api_number_on_pipe", "API number" in text)
    record_property("exit_code", code)
    print(f"pd.exe: codice {code}, API number sulla pipe: {'API number' in text}\n{text}")
    assert isinstance(code, int)


# --- la patch in una cartella accentata ---

PATCH = (
    "#N canvas 0 0 450 300 12;\n"
    "#X obj 10 10 loadbang;\n"
    "#X obj 10 50 print ok;\n"
    "#X connect 0 0 1 0;\n"
)


@ON_WINDOWS
def test_a_patch_in_an_accented_folder_opens_with_the_ascii_path(
    pd_bin: Path, tmp_path: Path, record_property: pytest.RecordProperty
) -> None:
    folder = tmp_path / "Zoë Renée Müller" / "engine"
    folder.mkdir(parents=True)
    patch = folder / "prova.pd"
    patch.write_text(PATCH)

    ascii_path = winpath.ascii_patch(patch)
    code, text = run_pd(pd_bin / "pd.com", "-noaudio", "-send", "pd quit", str(ascii_path))

    record_property("strategy", "short name" if ascii_path.parent == folder else "copy")
    record_property("ascii_path", str(ascii_path))
    assert str(ascii_path).isascii()
    assert "ok: bang" in text, text
    assert code == 0, text


@ON_WINDOWS
def test_a_patch_in_an_accented_folder_without_the_fix_is_measured(
    pd_bin: Path, tmp_path: Path, record_property: pytest.RecordProperty
) -> None:
    """Il problema che `winpath` evita: Pd riceve il percorso accentato nella code page ANSI.
    Misurato, non asserito: la CI dice se è vero (`opens_without_fix` nel rapporto JUnit)."""
    folder = tmp_path / "Zoë"
    folder.mkdir()
    patch = folder / "prova.pd"
    patch.write_text(PATCH)

    _, text = run_pd(pd_bin / "pd.com", "-noaudio", "-send", "pd quit", str(patch))

    record_property("opens_without_fix", "ok: bang" in text)
    print(f"senza correzione, la patch si apre: {'ok: bang' in text}\n{text}")

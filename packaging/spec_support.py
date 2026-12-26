"""Le parti di `lettore.spec` che si possono provare senza PyInstaller.

Lo spec gira dentro PyInstaller e non si può importare; qui sta la logica: dove prendere Pd su
ogni sistema, che cosa copiarne nel pacchetto, le informazioni di versione di Windows.
"""

from __future__ import annotations

import re
from collections.abc import Mapping
from pathlib import Path

# cartella di Pd da mettere nel pacchetto (in CI); in locale su Mac basta Pd in /Applications
PD_DIR_VARIABLE = "BARDLOOP_PD_DIR"
# dentro il pacchetto Pd sta in pd/bin: find_pd() lo cerca in resources_dir()/pd/bin/pd
PD_DESTINATION = "pd/bin"
# con "1" gli strumenti privati di sviluppo (src/lettore/privato) restano fuori: `make release`
PRIVATE_OFF_VARIABLE = "BARDLOOP_SENZA_PRIVATO"

Entries = list[tuple[str, str]]


def pd_executable(system: str) -> str:
    return "pd.exe" if system == "win32" else "pd"


def _is_pd_root(folder: Path, system: str) -> bool:
    return (folder / "bin" / pd_executable(system)).is_file()


def pd_root(
    system: str, environ: Mapping[str, str], applications: Path = Path("/Applications")
) -> Path:
    """La cartella di Pd con `bin/pd` (o `bin/pd.exe`) e `LICENSE.txt`.

    `BARDLOOP_PD_DIR` vince: una cartella fatta così, oppure (su Mac) una che contiene `Pd-*.app`.
    Senza variabile, solo su Mac, l'ultimo `Pd-*.app` di Applicazioni.
    """
    variable = environ.get(PD_DIR_VARIABLE)
    if variable:
        folder = Path(variable)
        candidates = [folder]
        if system == "darwin":
            candidates += sorted(folder.glob("Pd-*.app/Contents/Resources"), reverse=True)
        for candidate in candidates:
            if _is_pd_root(candidate, system):
                return candidate
        raise SystemExit(
            f"{PD_DIR_VARIABLE}={variable}: non trovo bin/{pd_executable(system)} "
            "(packaging/prepara_pd.py prepara la cartella giusta)"
        )
    if system == "darwin":
        apps = sorted(applications.glob("Pd-*.app/Contents/Resources"))
        if apps:
            return apps[-1]
    raise SystemExit(
        f"Pure Data non trovato: scaricalo da msp.ucsd.edu oppure indica la cartella "
        f"con {PD_DIR_VARIABLE} (packaging/prepara_pd.py la prepara)"
    )


def pd_payload(system: str, root: Path) -> tuple[Entries, Entries]:
    """(binaries, datas) di PyInstaller per Pd.

    Su Mac il binario va tra i `binaries`: PyInstaller lo firma con il resto dell'app. Su Windows
    e Linux sono dati: PyInstaller non deve toccare né le DLL di Pd né le sue dipendenze (su Linux
    resta quello compilato in CI, legato solo a librerie di sistema).
    """
    license_file = (str(root / "LICENSE.txt"), "pd")
    if system == "darwin":
        return [(str(root / "bin" / "pd"), PD_DESTINATION)], [license_file]
    if system == "win32":
        # pd.com (console) è il Pd che il motore avvia: pd.exe è GUI e non garantisce stderr
        if not (root / "bin" / "pd.com").is_file():
            missing = root / "bin" / "pd.com"
            raise SystemExit(f"{missing} manca: il motore su Windows parte con pd.com")
        return [], [(str(root / "bin"), PD_DESTINATION), license_file]
    return [], [(str(root / "bin" / "pd"), PD_DESTINATION), license_file]


def hidden_imports(system: str) -> list[str]:
    """Moduli che il codice importa dentro le funzioni: si nominano, senza fidarsi dell'analisi.

    I decoder di `decode.py`: su Mac decodifica `afconvert`, su Windows Media Foundation (ctypes,
    nella libreria standard); PyAV (FFmpeg) c'è solo su Linux. I controlli multimediali di
    sistema (`media_controls.backend_factory_for`) importano il backend della piattaforma.
    """
    if system.startswith("linux"):
        return ["soundfile", "av"]
    if system == "darwin":
        return ["soundfile", "lettore.media_controls.macos", "MediaPlayer"]
    if system == "win32":
        return [
            "soundfile",
            "lettore.media_controls.windows",
            "winrt.windows.media",
            "winrt.windows.media.playback",
            "winrt.windows.storage.streams",
            "winrt.windows.foundation",
            "winrt.windows.foundation.collections",
        ]
    return ["soundfile"]


def private_imports(src: Path, environ: Mapping[str, str]) -> list[str]:
    """Gli strumenti privati di sviluppo, se la cartella c'è e non è un rilascio: `app.py` li
    importa per nome a runtime, quindi l'analisi di PyInstaller da sola non li vedrebbe."""
    package = src / "lettore" / "privato"
    if environ.get(PRIVATE_OFF_VARIABLE) == "1" or not (package / "__init__.py").is_file():
        return []
    modules = sorted(f.stem for f in package.glob("*.py") if f.stem != "__init__")
    return ["lettore.privato", *(f"lettore.privato.{name}" for name in modules)]


def excluded_modules(system: str) -> list[str]:
    """Su Linux l'interfaccia si apre nel browser: pywebview (GTK, WebKit) resta fuori."""
    return ["webview"] if system.startswith("linux") else []


def version_tuple(version: str) -> tuple[int, int, int, int]:
    """«0.1.0» diventa (0, 1, 0, 0): le informazioni di versione di Windows vogliono 4 numeri."""
    numbers = [int(m.group()) for part in version.split(".")[:4] if (m := re.match(r"\d+", part))]
    return tuple((numbers + [0, 0, 0, 0])[:4])  # type: ignore[return-value]


def windows_version_info(version: str) -> str:
    """Il file di versione che PyInstaller scrive nell'exe (Proprietà > Dettagli).

    Un exe con nome, editore e versione compilati insospettisce meno Defender e SmartScreen.
    """
    numbers = version_tuple(version)
    strings = {
        "CompanyName": "Daniele Angioni",
        "FileDescription": "Bardloop",
        "FileVersion": version,
        "InternalName": "Bardloop",
        "LegalCopyright": "Copyright 2026 Daniele Angioni. All rights reserved.",
        "OriginalFilename": "Bardloop.exe",
        "ProductName": "Bardloop",
        "ProductVersion": version,
    }
    rows = ",\n          ".join(f"StringStruct({k!r}, {v!r})" for k, v in strings.items())
    return f"""VSVersionInfo(
  ffi=FixedFileInfo(
    filevers={numbers},
    prodvers={numbers},
    mask=0x3f,
    flags=0x0,
    OS=0x40004,
    fileType=0x1,
    subtype=0x0,
    date=(0, 0)
  ),
  kids=[
    StringFileInfo([
      StringTable('040904B0', [
          {rows}
      ])
    ]),
    VarFileInfo([VarStruct('Translation', [1033, 1200])])
  ]
)
"""

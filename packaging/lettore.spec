# Spec di PyInstaller: `make app` produce dist/Bardloop.app su macOS; su Windows e Linux produce
# la cartella dist/Bardloop (con Bardloop.exe o Bardloop) da cui si costruiscono Setup.exe e AppImage.
# Modalità cartella (onedir) ovunque: avvio rapido, nessun file temporaneo, e meno falsi positivi
# degli antivirus rispetto al file unico. Niente UPX, per lo stesso motivo.
# I percorsi sono relativi alla radice del progetto, una cartella sopra questo file.

import os
import sys
import tomllib
from pathlib import Path

from PyInstaller.utils.hooks import copy_metadata

ROOT = Path(SPECPATH).parent  # noqa: F821 - SPECPATH lo fornisce PyInstaller
sys.path.insert(0, str(ROOT / "packaging"))

import spec_support  # noqa: E402

NAME = "Bardloop"
# la versione sta solo in pyproject.toml; i metadati servono a lettore.version dentro l'app
VERSION = tomllib.loads((ROOT / "pyproject.toml").read_text())["project"]["version"]
# Pd viaggia dentro l'app (lettore.engine.process.find_pd lo cerca in pd/bin/pd). Su Mac in
# locale viene da /Applications; in CI da BARDLOOP_PD_DIR (packaging/prepara_pd.py)
PD_ROOT = spec_support.pd_root(sys.platform, os.environ)
PD_BINARIES, PD_DATAS = spec_support.pd_payload(sys.platform, PD_ROOT)

a = Analysis(  # noqa: F821
    [str(ROOT / "packaging" / "avvio.py")],
    pathex=[str(ROOT / "src")],
    binaries=PD_BINARIES,
    hiddenimports=[
        *spec_support.hidden_imports(sys.platform),
        *spec_support.private_imports(ROOT / "src", os.environ),
    ],
    excludes=spec_support.excluded_modules(sys.platform),
    datas=[
        *PD_DATAS,
        (str(ROOT / "frontend" / "dist"), "frontend/dist"),
        (str(ROOT / "engine" / "*.pd"), "engine"),
        *copy_metadata("lettore"),
    ],
)
pyz = PYZ(a.pure)  # noqa: F821
exe_options = {}
if sys.platform == "win32":
    # nome, editore e versione nelle proprietà dell'exe: insospettiscono meno Defender e SmartScreen
    version_file = ROOT / "build" / "version-info.txt"
    version_file.parent.mkdir(exist_ok=True)
    version_file.write_text(spec_support.windows_version_info(VERSION), encoding="utf-8")
    exe_options = {
        "icon": str(ROOT / "packaging" / "Bardloop.ico"),  # da icona.svg: scripts/crea_icone_portabili.py
        "version": str(version_file),
    }
exe = EXE(  # noqa: F821
    pyz,
    a.scripts,
    exclude_binaries=True,
    name=NAME,
    console=False,
    argv_emulation=False,
    upx=False,
    **exe_options,
)
coll = COLLECT(exe, a.binaries, a.datas, upx=False, name=NAME)  # noqa: F821
if sys.platform == "darwin":
    app = BUNDLE(  # noqa: F821
        coll,
        name=f"{NAME}.app",
        icon=str(ROOT / "packaging" / "Bardloop.icns"),  # da icona.svg: scripts/crea_icona.py
        # identificativo di prima: macOS ricorda permessi e posto nel Dock
        bundle_identifier="it.danieleangioni.lettore-adattivo",
        version=VERSION,
        info_plist={
            "NSPrincipalClass": "NSApplication",  # schermo retina
            "NSHighResolutionCapable": True,
            "LSMinimumSystemVersion": "13.0",
        },
    )

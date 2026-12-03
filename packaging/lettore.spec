# Spec di PyInstaller per l'app macOS: `make app` produce dist/Bardloop.app.
# Modalità cartella (onedir): avvio rapido e nessun file temporaneo, al contrario del file unico.
# I percorsi sono relativi alla radice del progetto, una cartella sopra questo file.

import tomllib
from pathlib import Path

from PyInstaller.utils.hooks import copy_metadata

ROOT = Path(SPECPATH).parent  # noqa: F821 - SPECPATH lo fornisce PyInstaller
NAME = "Bardloop"
# la versione sta solo in pyproject.toml; i metadati servono a lettore.version dentro l'app
VERSION = tomllib.loads((ROOT / "pyproject.toml").read_text())["project"]["version"]

a = Analysis(  # noqa: F821
    [str(ROOT / "packaging" / "avvio.py")],
    pathex=[str(ROOT / "src")],
    datas=[
        (str(ROOT / "frontend" / "dist"), "frontend/dist"),
        (str(ROOT / "engine" / "*.pd"), "engine"),
        *copy_metadata("lettore"),
    ],
)
pyz = PYZ(a.pure)  # noqa: F821
exe = EXE(  # noqa: F821
    pyz,
    a.scripts,
    exclude_binaries=True,
    name=NAME,
    console=False,
    argv_emulation=False,
    upx=False,
)
coll = COLLECT(exe, a.binaries, a.datas, upx=False, name=NAME)  # noqa: F821
app = BUNDLE(  # noqa: F821
    coll,
    name=f"{NAME}.app",
    icon=str(ROOT / "packaging" / "Bardloop.icns"),  # da packaging/icona.svg: scripts/crea_icona.py
    # identificativo di prima: macOS ricorda permessi e posto nel Dock
    bundle_identifier="it.danieleangioni.lettore-adattivo",
    version=VERSION,
    info_plist={
        "NSPrincipalClass": "NSApplication",  # schermo retina
        "NSHighResolutionCapable": True,
        "LSMinimumSystemVersion": "13.0",
    },
)

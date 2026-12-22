"""Cartelle dell'app: risorse (patch Pd, interfaccia), libreria, dati versionabili, cache.

Ordine di scelta per libreria e dati: variabile d'ambiente, poi il file delle impostazioni, poi il
default. Il default cambia se il codice gira dai sorgenti (cartelle del progetto) o dall'app
installata (cartelle dell'utente, come ogni app desktop).
"""

from __future__ import annotations

import json
import logging
import os
import sys
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path

import platformdirs

logger = logging.getLogger(__name__)

APP_NAME = "Bardloop"
# le cartelle dell'utente tengono il nome di prima: schede e impostazioni restano dove sono
DATA_NAME = "Lettore Adattivo"
PROJECT_DIR = Path(__file__).resolve().parents[2]
SETTINGS_FILE = Path(platformdirs.user_config_dir(DATA_NAME, appauthor=False)) / "impostazioni.json"
# chiavi e accesso a Freesound: nella configurazione dell'utente, mai tra i dati versionati
FREESOUND_FILE = SETTINGS_FILE.parent / "freesound.json"
# preferenze dell'interfaccia (altezza dell'onda, formato del tempo): sul server perché l'app
# installata cambia porta a ogni avvio, e con lei il localStorage del browser
PREFERENCES_FILE = SETTINGS_FILE.parent / "interfaccia.json"
CACHE_DIR = Path(platformdirs.user_cache_dir(DATA_NAME, appauthor=False))


def is_bundled() -> bool:
    """Vero dentro l'app impacchettata da PyInstaller."""
    return getattr(sys, "frozen", False)


def resources_dir() -> Path:
    """Dove stanno i file che l'app porta con sé: il pacchetto o la cartella del progetto."""
    if is_bundled():
        return Path(sys._MEIPASS)  # type: ignore[attr-defined]
    return PROJECT_DIR


def read_settings(settings_file: Path) -> dict[str, str]:
    try:
        settings = json.loads(settings_file.read_text())
    except FileNotFoundError:
        return {}
    except (OSError, ValueError) as error:
        logger.warning("impostazioni illeggibili (%s), uso i default: %s", settings_file, error)
        return {}
    return settings if isinstance(settings, dict) else {}


@dataclass(frozen=True)
class Paths:
    library: Path  # file audio dell'utente, si leggono e basta
    sheets: Path  # schede/, versionabili
    playlists: Path  # playlist/, versionabili
    change_log: Path  # registro/registro.jsonl, versionabile
    cache: Path  # WAV convertiti e forme d'onda, si ricreano

    @property
    def track_index(self) -> Path:
        """L'ultima scansione, accanto a schede e playlist: riconosce i brani spostati."""
        return self.sheets.parent / "indice-brani.json"

    @property
    def click(self) -> Path:
        """Le scelte del clic del metronomo, accanto alle playlist."""
        return self.sheets.parent / "clic.json"

    @property
    def defaults(self) -> Path:
        """I valori predefiniti scelti nelle Impostazioni, accanto alle playlist."""
        return self.sheets.parent / "predefiniti.json"

    @property
    def session(self) -> Path:
        """Dove la persona era rimasta (brano, coda, posizione, volume): un file a parte, accanto
        ai predefiniti, perché si riscrive ogni pochi secondi e non è una scelta delle
        Impostazioni."""
        return self.sheets.parent / "sessione.json"

    @property
    def soundboard_sounds(self) -> Path:
        """I file audio delle soundboard, accanto alle playlist e fuori dalla libreria musicale
        (esclusi da git)."""
        return self.sheets.parent / "soundboard"

    @property
    def soundboard_boards(self) -> Path:
        """Le soundboard salvate, una per file JSON, accanto ai loro suoni."""
        return self.soundboard_sounds / "tavole"

    @property
    def favorites(self) -> Path:
        """I brani preferiti, accanto alle playlist."""
        return self.sheets.parent / "preferiti.json"

    @classmethod
    def from_env(
        cls,
        environ: Mapping[str, str] = os.environ,
        settings_file: Path = SETTINGS_FILE,
        bundled: bool | None = None,
    ) -> Paths:
        """`LETTORE_LIBRERIA` sceglie la libreria; `LETTORE_DATI` sposta schede, playlist e
        registro (per le prove, senza toccare i file versionati). Nel file delle impostazioni
        le stesse scelte si chiamano `libreria` e `cartella_dati`."""
        if bundled is None:
            bundled = is_bundled()
        settings = read_settings(settings_file)
        if bundled:
            default_library = Path(platformdirs.user_music_dir())
            default_data = Path(platformdirs.user_data_dir(DATA_NAME, appauthor=False))
        else:
            default_library = PROJECT_DIR / "audio"
            default_data = PROJECT_DIR
        library = environ.get("LETTORE_LIBRERIA") or settings.get("libreria") or default_library
        data = Path(environ.get("LETTORE_DATI") or settings.get("cartella_dati") or default_data)
        return cls(
            library=Path(library),
            sheets=data / "schede",
            playlists=data / "playlist",
            change_log=data / "registro" / "registro.jsonl",
            cache=CACHE_DIR,
        )

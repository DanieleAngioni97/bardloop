"""Repository su file JSON versionati in git: `schede/`, `playlist/`, `registro/registro.jsonl`."""

from __future__ import annotations

import json
import logging
import re
import uuid
from datetime import datetime
from pathlib import Path
from typing import Any

from pydantic import ValidationError

from lettore.domain.defaults import LEGACY_DEFAULT_RATE, Defaults
from lettore.domain.director import Click
from lettore.domain.sheet import FORMAT_VERSION, Sheet
from lettore.domain.soundboard import FORMAT_VERSION as BOARD_FORMAT_VERSION
from lettore.domain.soundboard import Board
from lettore.engine.protocol import CLICK_SOUNDS
from lettore.storage.repositories import ChangeLogEntry, Playlist, Session

logger = logging.getLogger(__name__)

SESSION_FORMAT_VERSION = 1
# fullmatch: `$` di match accetterebbe anche un a capo finale
_SAFE_ID = re.compile(r"[\w-]+")


def check_id(item_id: str) -> str:
    if not _SAFE_ID.fullmatch(item_id):
        raise ValueError(f"id non valido: {item_id!r}")
    return item_id


def write_atomic(path: Path, text: str) -> None:
    """Scrive in un file temporaneo e lo rinomina: un'interruzione non lascia file a metà.

    Il nome temporaneo è unico: due richieste che scrivono lo stesso file non si pestano."""
    path.parent.mkdir(parents=True, exist_ok=True)
    partial = path.with_name(f"{path.name}.{uuid.uuid4().hex}.tmp")
    try:
        partial.write_text(text, encoding="utf-8")
        partial.replace(path)
    finally:
        partial.unlink(missing_ok=True)


def _dumps(data: Any) -> str:
    return json.dumps(data, ensure_ascii=False, indent=2) + "\n"


class JsonSheetRepository:
    def __init__(self, directory: Path) -> None:
        self.directory = directory

    def _path(self, sheet_id: str) -> Path:
        return self.directory / f"{check_id(sheet_id)}.json"

    def list_ids(self) -> list[str]:
        if not self.directory.is_dir():
            return []
        return sorted(p.stem for p in self.directory.glob("*.json"))

    def get(self, sheet_id: str) -> Sheet | None:
        path = self._path(sheet_id)
        if not path.is_file():
            return None
        try:
            return Sheet.model_validate_json(path.read_text(encoding="utf-8"))
        except ValidationError as exc:
            raise ValueError(f"scheda {path.name} non valida: {exc}") from exc

    def save(self, sheet_id: str, sheet: Sheet) -> None:
        path = self._path(sheet_id)
        self._keep_old_format(path)
        write_atomic(path, _dumps(sheet.to_json_dict()))

    def _keep_old_format(self, path: Path) -> None:
        """Prima di riscrivere una scheda di un formato vecchio ne tiene una copia, una volta
        sola, in `formato-<n>/`: il lavoro dell'utente non si perde con la conversione."""
        if not path.is_file():
            return
        text = path.read_text(encoding="utf-8")
        try:
            version = json.loads(text).get("versione_formato", 1)
        except ValueError:
            return
        if version >= FORMAT_VERSION:
            return
        copy = self.directory / f"formato-{version}" / path.name
        if not copy.exists():
            write_atomic(copy, text)
            logger.info("scheda %s in formato %s: copia in %s", path.name, version, copy)

    def delete(self, sheet_id: str) -> None:
        self._path(sheet_id).unlink(missing_ok=True)


class JsonPlaylistRepository:
    def __init__(self, directory: Path) -> None:
        self.directory = directory

    def _path(self, playlist_id: str) -> Path:
        return self.directory / f"{check_id(playlist_id)}.json"

    def list(self) -> list[Playlist]:
        if not self.directory.is_dir():
            return []
        paths = sorted(self.directory.glob("*.json"))
        return [Playlist.model_validate_json(p.read_text(encoding="utf-8")) for p in paths]

    def get(self, playlist_id: str) -> Playlist | None:
        path = self._path(playlist_id)
        if not path.is_file():
            return None
        return Playlist.model_validate_json(path.read_text(encoding="utf-8"))

    def save(self, playlist: Playlist) -> None:
        write_atomic(self._path(playlist.id), _dumps(playlist.model_dump(mode="json")))

    def delete(self, playlist_id: str) -> None:
        self._path(playlist_id).unlink(missing_ok=True)


class JsonSoundboardRepository:
    """Una soundboard per file: `<dati>/soundboard/tavole/<id>.json`."""

    def __init__(self, directory: Path) -> None:
        self.directory = directory

    def _path(self, board_id: str) -> Path:
        return self.directory / f"{check_id(board_id)}.json"

    def _read(self, path: Path) -> Board | None:
        try:
            return Board.model_validate_json(path.read_text(encoding="utf-8"))
        except (ValidationError, OSError) as exc:
            # una soundboard rotta non deve nascondere le altre
            logger.warning("soundboard %s illeggibile: %s", path.name, exc)
            return None

    def list(self) -> list[Board]:
        if not self.directory.is_dir():
            return []
        boards = [b for p in self.directory.glob("*.json") if (b := self._read(p)) is not None]
        return sorted(boards, key=lambda b: (b.name.casefold(), b.id))

    def get(self, board_id: str) -> Board | None:
        path = self._path(board_id)
        return self._read(path) if path.is_file() else None

    def save(self, board: Board) -> None:
        path = self._path(board.id)
        self._keep_old_format(path)
        write_atomic(path, _dumps(board.model_dump(mode="json")))

    def _keep_old_format(self, path: Path) -> None:
        """Prima di riscrivere in versione 2 un file di una versione vecchia, ne lascia una copia
        accanto (`<id>.v1.bak`), una volta sola: i tasti che l'utente aveva non si perdono."""
        if not path.is_file():
            return
        text = path.read_text(encoding="utf-8")
        try:
            data = json.loads(text)
        except ValueError:
            return
        version = data.get("versione") if isinstance(data, dict) else None
        if not isinstance(version, int) or version >= BOARD_FORMAT_VERSION:
            return
        copy = path.with_name(f"{path.stem}.v{version}.bak")
        if not copy.exists():
            write_atomic(copy, text)
            logger.info("soundboard %s in versione %s: copia in %s", path.name, version, copy)

    def delete(self, board_id: str) -> None:
        self._path(board_id).unlink(missing_ok=True)


class JsonFavoritesRepository:
    """Un file con gli id dei preferiti, dal più recente."""

    def __init__(self, path: Path) -> None:
        self.path = path

    def list(self) -> list[str]:
        if not self.path.is_file():
            return []
        return list(json.loads(self.path.read_text(encoding="utf-8"))["brani"])

    def save(self, track_ids: list[str]) -> None:
        write_atomic(self.path, _dumps({"brani": track_ids}))


class JsonClickRepository:
    """Le scelte del clic del metronomo; un file illeggibile vale i default."""

    def __init__(self, path: Path) -> None:
        self.path = path

    def get(self) -> Click:
        if not self.path.is_file():
            return Click()
        try:
            data = json.loads(self.path.read_text(encoding="utf-8"))
            click = Click(data["acceso"], float(data["volume"]), data["suono"])
        except (OSError, ValueError, KeyError, TypeError) as exc:
            logger.warning("clic illeggibile (%s), uso i default: %s", self.path, exc)
            return Click()
        if not isinstance(click.on, bool) or click.sound not in CLICK_SOUNDS:
            logger.warning("clic non valido (%s), uso i default", self.path)
            return Click()
        return click

    def save(self, click: Click) -> None:
        data = {"acceso": click.on, "volume": click.volume, "suono": click.sound}
        write_atomic(self.path, _dumps(data))


_MISSING = object()


def _salvaged(data: Any) -> Defaults:
    """Un valore non valido vale il suo default; gli altri del file restano."""
    while True:
        try:
            return Defaults.model_validate(data)
        except ValidationError as exc:
            # senza una posizione da togliere (il file non è un oggetto) tocca ai default
            if not isinstance(data, dict) or not all(e["loc"] for e in exc.errors()):
                raise
            if not any([_drop(data, error["loc"]) for error in exc.errors()]):
                raise


def _drop(data: dict[str, Any], loc: tuple[int | str, ...]) -> bool:
    try:
        for key in loc[:-1]:
            data = data[key]
        return data.pop(loc[-1], _MISSING) is not _MISSING
    except (KeyError, IndexError, TypeError, AttributeError):  # già tolto con il suo contenitore
        return False


def _migrated(data: Any) -> Any:
    """Un file scritto prima della Qualità (senza `qualita`) salvava sempre `frequenza_hz`, anche
    quando l'utente non l'aveva scelta: 48000 vale «non scelta» e segue il livello; ogni altra
    frequenza è una scelta e resta come scavalcamento. `buffer_ms` aveva già `None` per «non
    scelto»."""
    legacy = isinstance(data, dict) and "qualita" not in data
    if legacy and data.get("frequenza_hz") == LEGACY_DEFAULT_RATE:
        return {**data, "frequenza_hz": None}
    return data


class JsonDefaultsRepository:
    """I predefiniti delle Impostazioni; un file illeggibile o fuori misura vale i default."""

    def __init__(self, path: Path) -> None:
        self.path = path

    def get(self) -> Defaults:
        if not self.path.is_file():
            return Defaults()
        try:
            data = json.loads(self.path.read_text(encoding="utf-8"))
            return _salvaged(_migrated(data))
        except (OSError, ValueError, ValidationError) as exc:
            logger.warning("predefiniti illeggibili (%s), uso i default: %s", self.path, exc)
            return Defaults()

    def save(self, defaults: Defaults) -> None:
        write_atomic(self.path, _dumps(defaults.model_dump(mode="json")))


class JsonChangeLogRepository:
    """Una riga JSON per salvataggio, in coda al file."""

    def __init__(self, path: Path) -> None:
        self.path = path

    def append(self, entry: ChangeLogEntry) -> None:
        record = {
            "quando": entry.when.isoformat(),
            "scheda": entry.sheet_id,
            "prima": entry.before.to_json_dict() if entry.before else None,
            "dopo": entry.after.to_json_dict(),
        }
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with self.path.open("a", encoding="utf-8") as f:
            f.write(json.dumps(record, ensure_ascii=False) + "\n")

    def list(self) -> list[ChangeLogEntry]:
        """Dal più recente al più vecchio."""
        if not self.path.is_file():
            return []
        entries = []
        for line in self.path.read_text(encoding="utf-8").splitlines():
            if not line.strip():
                continue
            record = json.loads(line)
            before = record["prima"]
            entries.append(
                ChangeLogEntry(
                    when=datetime.fromisoformat(record["quando"]),
                    sheet_id=record["scheda"],
                    before=Sheet.model_validate(before) if before is not None else None,
                    after=Sheet.model_validate(record["dopo"]),
                )
            )
        return entries[::-1]


class JsonPreferences:
    """Le preferenze dell'interfaccia, chiave → testo, come il localStorage del browser."""

    def __init__(self, path: Path) -> None:
        self.path = path

    def all(self) -> dict[str, str]:
        try:
            data = json.loads(self.path.read_text(encoding="utf-8"))
        except FileNotFoundError:
            return {}
        except (OSError, ValueError) as exc:
            logger.warning("preferenze illeggibili (%s): %s", self.path, exc)
            return {}
        return {str(k): str(v) for k, v in data.items()} if isinstance(data, dict) else {}

    def set(self, key: str, value: str) -> None:
        write_atomic(self.path, _dumps({**self.all(), key: value}))


class JsonSessionRepository:
    """L'ultima sessione, in un file a parte (cambia ogni pochi secondi). Un file illeggibile, non
    valido o di un'altra versione si ignora con un avviso: la sessione riparte da zero."""

    def __init__(self, path: Path) -> None:
        self.path = path

    def get(self) -> Session | None:
        try:
            data = json.loads(self.path.read_text(encoding="utf-8"))
        except FileNotFoundError:
            return None
        except (OSError, ValueError) as exc:
            logger.warning("sessione illeggibile (%s), riparto da zero: %s", self.path, exc)
            return None
        version = data.get("versione") if isinstance(data, dict) else None
        if version != SESSION_FORMAT_VERSION or isinstance(version, bool):
            logger.warning(
                "sessione di un'altra versione (%s, serve la %s): la ignoro: %s",
                version,
                SESSION_FORMAT_VERSION,
                self.path,
            )
            return None
        try:
            return Session.model_validate(data)
        except ValidationError as exc:
            logger.warning("sessione non valida (%s), riparto da zero: %s", self.path, exc)
            return None

    def save(self, session: Session) -> None:
        data = {"versione": SESSION_FORMAT_VERSION, **session.model_dump(mode="json")}
        write_atomic(self.path, _dumps(data))

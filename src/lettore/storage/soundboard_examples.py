"""Le soundboard di esempio del prototipo, scritte al primo avvio se i suoni ci sono.

I file stanno in `<dati>/soundboard/` (esclusi da git; originali e crediti in
`audio/.soundboard-esempi`). Si scrivono una volta sola: la cartella `tavole/` che esiste già
vuol dire che l'utente ha le sue, anche se le ha cancellate tutte.
"""

from __future__ import annotations

import logging
from pathlib import Path

from lettore.domain.soundboard import Board, Kind, Scene, Sound, Variant
from lettore.storage.json_repositories import JsonSoundboardRepository

logger = logging.getLogger(__name__)

# durate vere dei file di esempio (ffprobe), in secondi
DURATIONS = {
    "Battaglia": 15.3,
    "Bosco": 123.4,
    "Brusio di locanda": 76.3,
    "Chiavistello": 0.26,
    "Coltello sguainato": 0.4,
    "Corvi": 5.2,
    "Esplosione 1": 1.57,
    "Esplosione 2": 2.72,
    "Lupo": 28.3,
    "Monete": 0.85,
    "Passo": 0.25,
    "Pioggia sulla finestra": 81.7,
    "Porta che sbatte": 0.68,
    "Porta che si apre": 0.92,
    "Raffica di spari": 5.85,
    "Scricchiolio": 0.66,
    "Sparo 1": 0.97,
    "Sparo 2": 1.07,
    "Temporale": 60.1,
    "Urlo": 1.62,
    "Vento che ulula": 128.3,
}

# (gruppo, nome, tipo, file, volume, intervallo)
_Row = tuple[str, str, Kind, list[str], float, tuple[float, float] | None]

TAVERNA: list[_Row] = [
    ("Ambienti", "Brusio di locanda", "loop", ["Brusio di locanda"], 0.8, None),
    ("Ambienti", "Pioggia sulla finestra", "loop", ["Pioggia sulla finestra"], 0.8, None),
    ("Ambienti", "Temporale", "loop", ["Temporale"], 0.8, None),
    ("Ambienti", "Vento che ulula", "loop", ["Vento che ulula"], 0.6, None),
    ("Colpi", "Porta che si apre", "colpo", ["Porta che si apre"], 0.8, None),
    ("Colpi", "Porta che sbatte", "colpo", ["Porta che sbatte"], 0.8, None),
    ("Colpi", "Passo", "colpo", ["Passo"], 0.8, None),
    ("Colpi", "Monete", "colpo", ["Monete"], 0.8, None),
    ("Colpi", "Scricchiolio", "colpo", ["Scricchiolio"], 0.8, None),
    ("Colpi", "Chiavistello", "colpo", ["Chiavistello"], 0.8, None),
    ("Colpi", "Coltello sguainato", "colpo", ["Coltello sguainato"], 0.8, None),
    ("Fuori", "Lupo", "sparso", ["Lupo"], 0.8, (15, 45)),
    ("Fuori", "Corvi", "sparso", ["Corvi"], 0.8, (8, 25)),
]

ASSEDIO: list[_Row] = [
    ("Ambienti", "Battaglia", "loop", ["Battaglia"], 0.8, None),
    ("Ambienti", "Vento che ulula", "loop", ["Vento che ulula"], 0.8, None),
    ("Ambienti", "Bosco", "loop", ["Bosco"], 0.8, None),
    ("Armi", "Sparo", "colpo", ["Sparo 1", "Sparo 2"], 0.8, None),
    ("Armi", "Raffica di spari", "colpo", ["Raffica di spari"], 0.8, None),
    ("Armi", "Esplosione", "colpo", ["Esplosione 1", "Esplosione 2"], 0.8, None),
    ("Armi", "Coltello sguainato", "colpo", ["Coltello sguainato"], 0.8, None),
    ("Creature", "Corvi", "sparso", ["Corvi"], 0.8, (6, 18)),
    ("Creature", "Lupo", "sparso", ["Lupo"], 0.8, (20, 60)),
    ("Creature", "Urlo", "colpo", ["Urlo"], 0.8, None),
]


def _slug(text: str) -> str:
    return "-".join(text.lower().split())


def _sounds(prefix: str, rows: list[_Row], present: set[str]) -> list[Sound]:
    sounds = []
    for group, name, kind, files, volume, interval in rows:
        variants = [
            Variant(file=f"{f}.wav", durata_s=DURATIONS[f]) for f in files if f"{f}.wav" in present
        ]
        if not variants:
            continue
        sounds.append(
            Sound(
                id=f"{prefix}-{_slug(name)}",
                nome=name,
                tipo=kind,
                gruppo=group,
                varianti=variants,
                volume=volume,
                dissolvenza_ms=0 if kind == "colpo" else 2000,
                intervallo_s=interval,
            )
        )
    return sounds


def _scene(scene_id: str, name: str, volumes: dict[str, float], sounds: list[Sound]) -> Scene:
    ids = {s.name: s.id for s in sounds}
    return Scene(id=scene_id, nome=name, suoni={ids[n]: v for n, v in volumes.items() if n in ids})


def example_boards(present: set[str]) -> list[Board]:
    """Le due soundboard di esempio, con i soli suoni i cui file ci sono."""
    taverna = _sounds("taverna", TAVERNA, present)
    assedio = _sounds("assedio", ASSEDIO, present)
    return [
        Board(
            id="taverna-del-drago",
            nome="Taverna del Drago",
            ambientazione="Fantasy",
            gruppi=["Ambienti", "Colpi", "Fuori"],
            suoni=taverna,
            scene=[
                _scene("calma", "Calma", {"Brusio di locanda": 0.6}, taverna),
                _scene(
                    "tempesta",
                    "Tempesta",
                    {"Pioggia sulla finestra": 0.8, "Temporale": 1, "Brusio di locanda": 0.4},
                    taverna,
                ),
                _scene(
                    "notte-fuori",
                    "Notte fuori",
                    {"Vento che ulula": 0.7, "Lupo": 0.8, "Corvi": 0.5},
                    taverna,
                ),
            ],
            ducking=True,
        ),
        Board(
            id="assedio-di-rocca-nera",
            nome="Assedio di Rocca Nera",
            ambientazione="Fantasy",
            gruppi=["Ambienti", "Armi", "Creature"],
            suoni=assedio,
            scene=[
                _scene(
                    "vigilia",
                    "Vigilia",
                    {"Bosco": 0.7, "Corvi": 0.6, "Vento che ulula": 0.4},
                    assedio,
                ),
                _scene("assalto", "Assalto", {"Battaglia": 1, "Vento che ulula": 0.5}, assedio),
            ],
            ducking=False,
        ),
    ]


def seed_examples(repo: JsonSoundboardRepository, sounds_dir: Path) -> None:
    """Scrive le soundboard di esempio la prima volta, se c'è almeno un loro suono."""
    if repo.directory.exists() or not sounds_dir.is_dir():
        return
    present = {p.name for p in sounds_dir.iterdir() if p.is_file()}
    boards = [b for b in example_boards(present) if b.sounds]
    if not boards:
        return
    for board in boards:
        repo.save(board)
    logger.info("soundboard di esempio scritte in %s", repo.directory)

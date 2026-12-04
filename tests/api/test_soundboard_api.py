from __future__ import annotations

import threading
import time
from pathlib import Path
from typing import Any

import pytest

from lettore.config import Paths
from lettore.engine import protocol as p
from tests.api.conftest import Harness, make_harness, write_wav


def test_soundboard_file_is_served_from_its_folder(api: Harness, paths: Paths) -> None:
    paths.soundboard_sounds.mkdir(parents=True)
    (paths.soundboard_sounds / "Sparo 1.wav").write_bytes(b"RIFF-finto")

    risposta = api.client.get("/api/soundboard/file/Sparo 1.wav")

    assert risposta.status_code == 200
    assert risposta.content == b"RIFF-finto"


def test_soundboard_file_missing_is_404(api: Harness, paths: Paths) -> None:
    paths.soundboard_sounds.mkdir(parents=True)

    assert api.client.get("/api/soundboard/file/Nessuno.wav").status_code == 404


def test_soundboard_file_outside_its_folder_is_refused(api: Harness, paths: Paths) -> None:
    paths.soundboard_sounds.mkdir(parents=True)
    (paths.sheets.parent / "segreto.wav").write_bytes(b"no")
    (paths.soundboard_sounds / ".nascosto.wav").write_bytes(b"no")

    for nome in ("..%2Fsegreto.wav", "%2E%2E%2Fsegreto.wav", ".nascosto.wav"):
        assert api.client.get(f"/api/soundboard/file/{nome}").status_code == 404, nome


# --- soundboard salvate ------------------------------------------------------------------


def _sound(sid: str, file: str, kind: str = "colpo", **extra: Any) -> dict[str, Any]:
    return {
        "id": sid,
        "nome": sid,
        "tipo": kind,
        "gruppo": "Suoni",
        "varianti": [{"file": file, "durata_s": 0.5}],
        "volume": 1,
        "dissolvenza_ms": 0,
        **extra,
    }


def _create(api: Harness, sounds: list[dict[str, Any]], **extra: Any) -> dict[str, Any]:
    board = api.client.post("/api/soundboard", json={"nome": "Taverna"}).json()
    board = {**board, "suoni": sounds, **extra}
    response = api.client.put(f"/api/soundboard/{board['id']}", json=board)
    assert response.status_code == 200, response.text
    return response.json()


def _sounds_dir(paths: Paths, *names: str) -> None:
    for name in names:
        write_wav(paths.soundboard_sounds / name, 0.5)


def _loaded(api: Harness, board_id: str, count: int = 1) -> list[p.SbLoad]:
    """Apre la soundboard e risponde ai `count` caricamenti come il motore vero."""
    assert api.client.post(f"/api/soundboard/{board_id}/apri").status_code == 200
    done: list[p.SbLoad] = []
    for _ in range(count):
        deadline = time.monotonic() + 5
        while not (loads := [c for c in api.engine.sent if isinstance(c, p.SbLoad)][len(done) :]):
            assert time.monotonic() < deadline, "caricamento atteso non arrivato"
            time.sleep(0.02)
        done.append(loads[0])
        api.emit(p.SbLoaded(loads[0].slot, 24000))
    return done


def test_soundboard_crud(api: Harness) -> None:
    created = api.client.post("/api/soundboard", json={"nome": "Taverna"}).json()
    assert created["nome"] == "Taverna" and created["suoni"] == []

    renamed = {**created, "nome": "Rocca"}
    assert api.client.put(f"/api/soundboard/{created['id']}", json=renamed).status_code == 200
    assert api.client.get(f"/api/soundboard/{created['id']}").json()["nome"] == "Rocca"
    assert api.client.get("/api/soundboard").json() == [
        {"id": created["id"], "nome": "Rocca", "suoni": 0, "ambientazione": None}
    ]

    assert api.client.delete(f"/api/soundboard/{created['id']}").status_code == 200
    assert api.client.get(f"/api/soundboard/{created['id']}").status_code == 404


def test_soundboard_put_with_another_id_is_refused(api: Harness) -> None:
    created = api.client.post("/api/soundboard", json={"nome": "Taverna"}).json()

    response = api.client.put(f"/api/soundboard/{created['id']}", json={**created, "id": "altra"})
    assert response.status_code == 422


def test_soundboard_press_loads_converts_and_plays(api: Harness, paths: Paths) -> None:
    _sounds_dir(paths, "Sparo 1.wav")
    board = _create(api, [_sound("sparo", "Sparo 1.wav")])

    [load] = _loaded(api, board["id"])
    assert load.path.is_absolute() and load.path.parent.name == "soundboard"
    assert Path(load.path).exists()
    response = api.client.post(f"/api/soundboard/{board['id']}/premi/sparo")
    assert response.status_code == 200

    assert p.SbPlay(0, load.slot, 1, 0, loop=False) in api.engine.sent
    view = api.state()["soundboard"]
    assert view["attiva"] == board["id"]
    assert [c["suono"] for c in view["colpi"]] == ["sparo"]
    assert view["file"] == {"Sparo 1.wav": "pronto"}


def test_soundboard_missing_file_is_reported(api: Harness, paths: Paths) -> None:
    paths.soundboard_sounds.mkdir(parents=True)
    board = _create(api, [_sound("sparo", "Non esiste.wav")])

    api.client.post(f"/api/soundboard/{board['id']}/apri")
    api.wait(lambda s: s["soundboard"]["file"].get("Non esiste.wav") == "errore")
    assert not [c for c in api.engine.sent if isinstance(c, p.SbLoad)]


def test_soundboard_stop_volume_and_close(api: Harness, paths: Paths) -> None:
    _sounds_dir(paths, "Pioggia.wav")
    board = _create(api, [_sound("pioggia", "Pioggia.wav", "loop")])
    _loaded(api, board["id"])
    api.client.post(f"/api/soundboard/{board['id']}/premi/pioggia")
    assert api.state()["soundboard"]["accesi"] == ["pioggia"]

    api.client.post("/api/soundboard/volume", json={"volume": 0.5})
    api.client.post("/api/soundboard/ferma", json={"subito": True})
    api.client.post("/api/soundboard/chiudi")

    assert p.SbVolume(0.25, 50) in api.engine.sent
    assert p.SbFadeAll(20) in api.engine.sent
    view = api.state()["soundboard"]
    assert view["accesi"] == [] and view["attiva"] is None and view["volume"] == 0.5


def test_soundboard_sound_volume_is_saved_and_sent(api: Harness, paths: Paths) -> None:
    _sounds_dir(paths, "Pioggia.wav")
    board = _create(api, [_sound("pioggia", "Pioggia.wav", "loop")])
    _loaded(api, board["id"])
    api.client.post(f"/api/soundboard/{board['id']}/premi/pioggia")

    response = api.client.put(
        f"/api/soundboard/{board['id']}/suono/pioggia/volume", json={"volume": 0.5}
    )
    assert response.status_code == 200
    assert p.SbVoiceVolume(0, 0.25, 50) in api.engine.sent
    saved = api.client.get(f"/api/soundboard/{board['id']}").json()
    assert saved["suoni"][0]["volume"] == 0.5


def test_soundboard_scene_applies(api: Harness, paths: Paths) -> None:
    _sounds_dir(paths, "Pioggia.wav")
    scene = {"id": "calma", "nome": "Calma", "suoni": {"pioggia": 1}}
    board = _create(api, [_sound("pioggia", "Pioggia.wav", "loop")], scene=[scene])
    _loaded(api, board["id"])

    response = api.client.post(f"/api/soundboard/{board['id']}/scena/calma")
    assert response.status_code == 200
    assert api.state()["soundboard"]["scena"] == "calma"
    assert [c for c in api.engine.sent if isinstance(c, p.SbPlay) and c.loop]


def test_soundboard_unknown_board_or_sound_is_404(api: Harness) -> None:
    assert api.client.post("/api/soundboard/nessuna/premi/x").status_code == 404
    created = api.client.post("/api/soundboard", json={"nome": "Taverna"}).json()
    assert api.client.post(f"/api/soundboard/{created['id']}/premi/x").status_code == 404
    assert api.client.post(f"/api/soundboard/{created['id']}/scena/x").status_code == 404


def test_soundboard_sparse_sound_plays_by_itself(api: Harness, paths: Paths) -> None:
    _sounds_dir(paths, "Lupo.wav")
    board = _create(api, [_sound("lupo", "Lupo.wav", "sparso", intervallo_s=[10, 20])])
    _loaded(api, board["id"])
    api.client.post(f"/api/soundboard/{board['id']}/premi/lupo")

    # il primo colpo arriva entro 0,8–2,3 s, mandato dalla sveglia del servizio
    api.wait(lambda s: [c["suono"] for c in s["soundboard"]["colpi"]] == ["lupo"], timeout=4)


def test_soundboard_file_import_saves_and_measures(
    api: Harness, paths: Paths, tmp_path: Path
) -> None:
    source = tmp_path / "porta.wav"
    write_wav(source, 0.5)

    response = api.client.post(
        "/api/soundboard/file", params={"nome": "Porta.wav"}, content=source.read_bytes()
    )
    assert response.status_code == 200, response.text
    assert response.json() == {"file": "Porta.wav", "durata_s": pytest.approx(0.5, abs=0.01)}
    again = api.client.post(
        "/api/soundboard/file", params={"nome": "Porta.wav"}, content=source.read_bytes()
    )
    assert again.json()["file"] == "Porta 2.wav"
    assert (paths.soundboard_sounds / "Porta 2.wav").exists()


@pytest.mark.parametrize("nome", ["../fuori.wav", ".nascosto.wav", "testo.txt"])
def test_soundboard_file_import_refuses_bad_names(api: Harness, nome: str) -> None:
    response = api.client.post("/api/soundboard/file", params={"nome": nome}, content=b"x")
    assert response.status_code == 422


def test_soundboard_file_import_refuses_a_backslash_in_the_name(
    api: Harness, paths: Paths, tmp_path: Path
) -> None:
    # su macOS e Linux «\\» non separa le cartelle, ma plain_name poi rifiuterebbe il file
    source = tmp_path / "porta.wav"
    write_wav(source, 0.5)

    response = api.client.post(
        "/api/soundboard/file", params={"nome": "sotto\\Porta.wav"}, content=source.read_bytes()
    )

    assert response.status_code == 422
    assert not paths.soundboard_sounds.exists() or not any(paths.soundboard_sounds.iterdir())


# nomi che Windows non può creare: device riservati (anche con estensione) e caratteri vietati
WINDOWS_ONLY_NAMES = [
    "CON.wav",
    "nul.wav",
    "Com1.wav",
    "LPT9.wav",
    "aux.tar.wav",
    "a?b.wav",
    "a*b.wav",
    'a"b.wav',
    "a<b.wav",
    "a>b.wav",
    "a|b.wav",
    "a:b.wav",
    "a\x01b.wav",
]


@pytest.mark.parametrize("nome", WINDOWS_ONLY_NAMES)
def test_soundboard_file_import_refuses_names_windows_cannot_write(
    api: Harness, paths: Paths, tmp_path: Path, nome: str
) -> None:
    source = tmp_path / "porta.wav"
    write_wav(source, 0.5)

    response = api.client.post(
        "/api/soundboard/file", params={"nome": nome}, content=source.read_bytes()
    )

    assert response.status_code == 422, response.text
    assert not paths.soundboard_sounds.exists() or not any(paths.soundboard_sounds.iterdir())


# --- immagini dei riquadri ---------------------------------------------------------------

PNG = b"\x89PNG\r\n\x1a\n" + b"\x00" * 64
JPEG = b"\xff\xd8\xff\xe0" + b"\x00" * 64
WEBP = b"RIFF\x40\x00\x00\x00WEBPVP8 " + b"\x00" * 64


def _image(api: Harness, nome: str, data: bytes) -> Any:
    return api.client.post("/api/soundboard/immagine", params={"nome": nome}, content=data)


@pytest.mark.parametrize(
    ("nome", "data"), [("Cannone.png", PNG), ("Bosco.jpg", JPEG), ("Nebbia.webp", WEBP)]
)
def test_soundboard_image_is_copied_next_to_the_sounds(
    api: Harness, paths: Paths, nome: str, data: bytes
) -> None:
    response = _image(api, nome, data)

    assert response.status_code == 200, response.text
    assert response.json() == {"file": nome}
    assert (paths.soundboard_sounds / nome).read_bytes() == data
    served = api.client.get(f"/api/soundboard/file/{nome}")
    assert served.status_code == 200
    assert served.headers["content-type"].startswith("image/")


def test_soundboard_webp_is_an_image_even_where_the_system_does_not_know_webp(
    api: Harness, monkeypatch: pytest.MonkeyPatch
) -> None:
    # Windows legge i tipi dal registro, dove .webp spesso manca: il server non deve dipenderne
    import starlette.responses

    monkeypatch.setattr(starlette.responses, "guess_type", lambda _path: (None, None))
    assert _image(api, "Nebbia.webp", WEBP).status_code == 200

    served = api.client.get("/api/soundboard/file/Nebbia.webp")
    assert served.headers["content-type"] == "image/webp"


def test_soundboard_image_never_overwrites(api: Harness, paths: Paths) -> None:
    assert _image(api, "Cannone.png", PNG).json() == {"file": "Cannone.png"}

    assert _image(api, "Cannone.png", PNG).json() == {"file": "Cannone 2.png"}
    assert (paths.soundboard_sounds / "Cannone 2.png").exists()


@pytest.mark.parametrize(
    ("nome", "data"),
    [
        ("logo.svg", b"<svg xmlns='http://www.w3.org/2000/svg'><script/></svg>"),
        ("anim.gif", b"GIF89a" + b"\x00" * 16),
        ("../fuori.png", PNG),
        (".nascosta.png", PNG),
        ("sotto\\Cannone.png", PNG),
        ("finta.png", b"<svg xmlns='http://www.w3.org/2000/svg'></svg>"),
        ("vuota.png", b""),
    ],
)
def test_soundboard_image_refuses_what_is_not_a_png_jpg_or_webp(
    api: Harness, paths: Paths, nome: str, data: bytes
) -> None:
    response = _image(api, nome, data)

    assert response.status_code == 422, response.text
    assert not paths.soundboard_sounds.exists() or not any(paths.soundboard_sounds.iterdir())


@pytest.mark.parametrize("nome", [n.replace(".wav", ".png") for n in WINDOWS_ONLY_NAMES])
def test_soundboard_image_refuses_names_windows_cannot_write(
    api: Harness, paths: Paths, nome: str
) -> None:
    response = _image(api, nome, PNG)

    assert response.status_code == 422, response.text
    assert not paths.soundboard_sounds.exists() or not any(paths.soundboard_sounds.iterdir())


def test_soundboard_image_takes_the_extension_of_its_content(api: Harness, paths: Paths) -> None:
    # una foto JPEG salvata come .png: si tiene, con l'estensione giusta
    response = _image(api, "Scambiata.png", JPEG)

    assert response.json() == {"file": "Scambiata.jpg"}
    assert (paths.soundboard_sounds / "Scambiata.jpg").read_bytes() == JPEG


def test_soundboard_image_over_2_mb_is_refused(api: Harness, paths: Paths) -> None:
    response = _image(api, "Enorme.png", PNG + b"\x00" * (2 * 1024 * 1024))

    assert response.status_code == 413
    assert not (paths.soundboard_sounds / "Enorme.png").exists()


def test_soundboard_saves_the_look_of_a_sound(api: Harness, paths: Paths) -> None:
    _sounds_dir(paths, "Sparo 1.wav")
    look = {"icona": "cannon", "colore": "rosso", "immagine": "Cannone.png"}

    board = _create(api, [_sound("sparo", "Sparo 1.wav", **look)])

    saved = api.client.get(f"/api/soundboard/{board['id']}").json()
    assert {k: saved["suoni"][0][k] for k in look} == look


def test_soundboard_refuses_a_color_outside_the_palette(api: Harness) -> None:
    board = api.client.post("/api/soundboard", json={"nome": "Taverna"}).json()
    board["suoni"] = [_sound("sparo", "Sparo 1.wav", colore="#ff0000")]

    assert api.client.put(f"/api/soundboard/{board['id']}", json=board).status_code == 422


def test_soundboard_examples_are_seeded_on_start(paths: Paths, tmp_path: Path) -> None:
    _sounds_dir(paths, "Sparo 1.wav")
    for api in make_harness(paths, tmp_path):
        ids = [b["id"] for b in api.client.get("/api/soundboard").json()]
        assert ids == ["assedio-di-rocca-nera"]


def test_soundboard_engine_restart_forgets_slots(api: Harness, paths: Paths) -> None:
    _sounds_dir(paths, "Sparo 1.wav")
    board = _create(api, [_sound("sparo", "Sparo 1.wav")])
    _loaded(api, board["id"])
    api.client.post("/api/soundboard/volume", json={"volume": 0.5})

    assert api.client.post("/api/motore/riavvia").status_code == 200
    view = api.state()["soundboard"]
    assert view["file"] == {} and view["attiva"] is None and view["volume"] == 0.5
    # il volume del bus torna al motore nuovo
    assert api.engine.sent.count(p.SbVolume(0.25, 50)) == 2


def test_soundboard_unexpected_load_error_marks_the_file_and_frees_the_queue(
    api: Harness, paths: Paths, monkeypatch: pytest.MonkeyPatch
) -> None:
    _sounds_dir(paths, "A.wav", "B.wav")
    service = api.client.app.state.service  # type: ignore[attr-defined]
    real = service.cache.sound_wav_for

    def fails_on_a(source: Path) -> Path:
        if source.name == "A.wav":
            raise OSError("disco pieno")
        return real(source)

    monkeypatch.setattr(service.cache, "sound_wav_for", fails_on_a)
    board = _create(api, [_sound("a", "A.wav"), _sound("b", "B.wav")])

    [load] = _loaded(api, board["id"])
    assert load.path.name != "A.wav"
    api.wait(lambda s: s["soundboard"]["file"] == {"A.wav": "errore", "B.wav": "pronto"})


def test_soundboard_engine_restart_cancels_loads_in_progress(
    api: Harness, paths: Paths, monkeypatch: pytest.MonkeyPatch
) -> None:
    _sounds_dir(paths, "Lento.wav")
    service = api.client.app.state.service  # type: ignore[attr-defined]
    started, release = threading.Event(), threading.Event()
    real = service.cache.sound_wav_for

    def slow(source: Path) -> Path:
        started.set()
        release.wait(5)
        return real(source)

    monkeypatch.setattr(service.cache, "sound_wav_for", slow)
    board = _create(api, [_sound("lento", "Lento.wav")])
    api.client.post(f"/api/soundboard/{board['id']}/apri")
    assert started.wait(5)

    assert api.client.post("/api/motore/riavvia").status_code == 200
    release.set()
    time.sleep(0.3)
    assert not [c for c in api.engine.sent if isinstance(c, p.SbLoad)]


def test_soundboard_setting_is_saved_and_listed(api: Harness) -> None:
    created = api.client.post("/api/soundboard", json={"nome": "Taverna"}).json()
    assert created["ambientazione"] is None

    fantasy = {**created, "ambientazione": "Fantasy"}
    assert api.client.put(f"/api/soundboard/{created['id']}", json=fantasy).status_code == 200
    assert api.client.get("/api/soundboard").json() == [
        {"id": created["id"], "nome": "Taverna", "suoni": 0, "ambientazione": "Fantasy"}
    ]


def test_soundboard_saved_before_settings_has_none(api: Harness, paths: Paths) -> None:
    created = api.client.post("/api/soundboard", json={"nome": "Taverna"}).json()
    old = {k: v for k, v in created.items() if k != "ambientazione"}
    assert api.client.put(f"/api/soundboard/{created['id']}", json=old).status_code == 200
    assert api.client.get(f"/api/soundboard/{created['id']}").json()["ambientazione"] is None


def test_soundboard_created_with_its_setting(api: Harness) -> None:
    created = api.client.post(
        "/api/soundboard", json={"nome": "Taverna", "ambientazione": "  Fantasy "}
    ).json()

    assert created["ambientazione"] == "Fantasy"
    assert api.client.get(f"/api/soundboard/{created['id']}").json()["ambientazione"] == "Fantasy"


def test_soundboard_created_with_a_blank_setting_has_none(api: Harness) -> None:
    created = api.client.post("/api/soundboard", json={"nome": "Taverna", "ambientazione": " "})
    assert created.json()["ambientazione"] is None

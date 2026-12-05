from __future__ import annotations

import json
from collections.abc import Iterator
from pathlib import Path
from urllib.parse import parse_qs, urlsplit
from urllib.request import Request

import pytest

from lettore.config import Paths
from lettore.freesound import Freesound, Progress, Response
from tests.api.conftest import Harness, make_harness, write_wav
from tests.test_freesound import FULL_SOUND, SOUND, FakeFreesound, ok


@pytest.fixture
def server() -> FakeFreesound:
    return FakeFreesound()


@pytest.fixture
def opened() -> list[str]:
    return []


@pytest.fixture
def fs(server: FakeFreesound, tmp_path: Path) -> Freesound:
    return Freesound(tmp_path / "config" / "freesound.json", transport=server)


@pytest.fixture
def api(paths: Paths, tmp_path: Path, fs: Freesound, opened: list[str]) -> Iterator[Harness]:
    yield from make_harness(paths, tmp_path, freesound=fs, opened=opened)


def configure_and_log_in(api: Harness, server: FakeFreesound, opened: list[str]) -> None:
    put = api.client.put(
        "/api/freesound/credenziali", json={"client_id": "client-1", "chiave": "key-1"}
    )
    assert put.status_code == 200, put.text
    assert api.client.post("/api/freesound/accesso").status_code == 200
    server.on(
        "/apiv2/oauth2/access_token/",
        ok({"access_token": "acc-1", "refresh_token": "ref-1", "expires_in": 86400}),
    )
    assert api.client.post("/api/freesound/codice", json={"codice": "c-1"}).status_code == 200


def test_freesound_status_starts_empty(api: Harness) -> None:
    assert api.client.get("/api/freesound").json() == {"configurato": False, "collegato": False}


def test_freesound_login_opens_the_browser_and_takes_the_code(
    api: Harness, server: FakeFreesound, opened: list[str]
) -> None:
    configure_and_log_in(api, server, opened)

    assert len(opened) == 1
    url = urlsplit(opened[0])
    assert url.path == "/apiv2/oauth2/authorize/"
    assert parse_qs(url.query)["client_id"] == ["client-1"]
    assert api.client.get("/api/freesound").json() == {"configurato": True, "collegato": True}


def test_freesound_search_returns_cc0_results(
    api: Harness, server: FakeFreesound, opened: list[str]
) -> None:
    configure_and_log_in(api, server, opened)
    sized = {**SOUND, "filesize": 2_400_000}
    server.on("/apiv2/search/", ok({"count": 21, "next": "…", "results": [sized]}))

    response = api.client.get("/api/freesound/cerca", params={"q": "rain", "pagina": 1})

    assert response.status_code == 200, response.text
    assert response.json() == {
        "totale": 21,
        "altri": True,
        "risultati": [
            {
                "id": 123,
                "nome": "Rain on window.wav",
                "durata_s": 41.5,
                "autore": "rainmaker",
                "tag": ["rain", "loop"],
                "anteprima": SOUND["previews"]["preview-hq-mp3"],  # type: ignore[index]
                "pagina": SOUND["url"],
                "forma_onda": None,
                "peso_b": 2_400_000,
                "licenza": "CC0",
                "tipo_file": "wav",
                "descrizione": None,
                "voto_medio": None,
                "num_voti": None,
                "download": None,
                "creato": None,
                "frequenza_hz": None,
                "canali": None,
                "forma_onda_l": None,
                "spettrogramma_l": None,
            }
        ],
    }


def test_freesound_search_returns_the_fields_of_the_sound_card(
    api: Harness, server: FakeFreesound, opened: list[str]
) -> None:
    configure_and_log_in(api, server, opened)
    server.on("/apiv2/search/", ok({"count": 1, "next": None, "results": [FULL_SOUND]}))

    response = api.client.get("/api/freesound/cerca", params={"q": "rain"})

    assert response.status_code == 200, response.text
    card = response.json()["risultati"][0]
    assert card["licenza"] == "CC0"
    assert card["tipo_file"] == "wav"
    assert card["descrizione"] == "Steady rain on a window, recorded at night."
    assert (card["voto_medio"], card["num_voti"], card["download"]) == (4.25, 12, 3456)
    assert card["creato"] == "2019-03-02T18:41:07.123456"
    assert (card["frequenza_hz"], card["canali"]) == (48000, 2)
    assert card["forma_onda"] == "https://cdn.freesound.org/displays/0/123_wave_M.png"
    assert card["forma_onda_l"] == "https://cdn.freesound.org/displays/0/123_wave_L.png"
    assert card["spettrogramma_l"] == "https://cdn.freesound.org/displays/0/123_spec_L.jpg"


def test_freesound_search_passes_the_filters(
    api: Harness, server: FakeFreesound, opened: list[str]
) -> None:
    configure_and_log_in(api, server, opened)
    server.on("/apiv2/search/", ok({"count": 0, "next": None, "results": []}))

    params = {"q": "rain", "tipo": "loop", "min_s": 5, "max_s": 60, "ordine": "downloads_desc"}
    response = api.client.get("/api/freesound/cerca", params=params)

    assert response.status_code == 200, response.text
    query = parse_qs(urlsplit(server.last("/apiv2/search/").full_url).query)
    assert query["filter"][0].endswith(
        "tag:(loop OR ambience OR ambient OR atmosphere OR soundscape) duration:[5 TO 60]"
    )
    assert query["sort"] == ["downloads_desc"]


def test_freesound_similar_returns_cc0_results(
    api: Harness, server: FakeFreesound, opened: list[str]
) -> None:
    configure_and_log_in(api, server, opened)
    server.on("/apiv2/sounds/123/similar/", ok({"count": 1, "next": None, "results": [SOUND]}))

    response = api.client.get("/api/freesound/suoni/123/simili")

    assert response.status_code == 200, response.text
    assert [r["id"] for r in response.json()["risultati"]] == [123]
    assert response.json()["altri"] is False


@pytest.mark.parametrize("params", [{"tipo": "boh"}, {"ordine": "random"}, {"max_s": -1}])
def test_freesound_search_refuses_unknown_filters(api: Harness, params: dict[str, object]) -> None:
    response = api.client.get("/api/freesound/cerca", params={"q": "rain", **params})
    assert response.status_code == 422


def test_freesound_errors_reach_the_user_as_messages(api: Harness) -> None:
    response = api.client.get("/api/freesound/cerca", params={"q": "rain"})
    assert response.status_code == 400
    assert "client id" in response.json()["detail"]


def test_freesound_add_downloads_into_the_sounds_folder_with_its_source(
    api: Harness, server: FakeFreesound, opened: list[str], paths: Paths, tmp_path: Path
) -> None:
    configure_and_log_in(api, server, opened)
    wav = tmp_path / "rain.wav"
    write_wav(wav, 0.5)
    server.on("/apiv2/sounds/123/", ok(SOUND))
    server.on("/apiv2/sounds/123/download/", Response(200, wav.read_bytes()))

    response = api.client.post("/api/freesound/suoni/123")

    assert response.status_code == 200, response.text
    assert response.json() == {
        "file": "Rain on window.wav",
        "durata_s": pytest.approx(0.5, abs=0.01),
        "fonte": {"autore": "rainmaker", "pagina": SOUND["url"], "licenza": "CC0"},
        "anteprima": False,
    }
    assert (paths.soundboard_sounds / "Rain on window.wav").read_bytes() == wav.read_bytes()


def test_freesound_add_shows_its_progress_while_it_downloads(
    api: Harness,
    server: FakeFreesound,
    fs: Freesound,
    opened: list[str],
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    configure_and_log_in(api, server, opened)
    wav = tmp_path / "rain.wav"
    write_wav(wav, 0.01)
    data = wav.read_bytes()
    server.on("/apiv2/sounds/123/", ok({**SOUND, "filesize": len(data)}))
    server.on("/apiv2/sounds/123/download/", Response(200, data))
    seen: list[dict[str, object]] = []

    def watching(request: Request, progress: Progress | None = None) -> Response:
        # while the server reads the original, the interface asks how far it got
        def look(done: int, total: int | None) -> None:
            assert progress is not None
            progress(done, total)
            seen.append(api.client.get("/api/freesound/suoni/123/scaricamento").json())

        return server(request, look if progress else None)

    monkeypatch.setattr(fs, "_transport", watching)

    assert api.client.post("/api/freesound/suoni/123").status_code == 200

    assert seen[0] == {"arrivati_b": 0, "attesi_b": len(data)}
    assert seen[-1] == {"arrivati_b": len(data), "attesi_b": len(data)}
    assert len(seen) > 2
    assert api.client.get("/api/freesound/suoni/123/scaricamento").status_code == 404


def test_freesound_add_of_an_unreadable_file_leaves_nothing(
    api: Harness, server: FakeFreesound, opened: list[str], paths: Paths
) -> None:
    configure_and_log_in(api, server, opened)
    server.on("/apiv2/sounds/123/", ok(SOUND))
    server.on("/apiv2/sounds/123/download/", Response(200, b"not audio"))

    response = api.client.post("/api/freesound/suoni/123")

    assert response.status_code == 422
    assert not list(paths.soundboard_sounds.glob("*.wav"))


def test_freesound_add_without_login_says_to_log_in(api: Harness, server: FakeFreesound) -> None:
    api.client.put("/api/freesound/credenziali", json={"client_id": "c", "chiave": "k"})
    server.on("/apiv2/sounds/123/", ok(SOUND))

    response = api.client.post("/api/freesound/suoni/123")

    assert response.status_code == 401
    assert "Accedi" in response.json()["detail"]


def test_board_keeps_the_source_of_a_variant(api: Harness) -> None:
    board = api.client.post("/api/soundboard", json={"nome": "Taverna"}).json()
    sound = {
        "id": "pioggia",
        "nome": "Pioggia",
        "tipo": "loop",
        "gruppo": "Suoni",
        "varianti": [
            {
                "file": "Rain.wav",
                "durata_s": 41.5,
                "fonte": {
                    "autore": "rainmaker",
                    "pagina": "https://freesound.org/s/123/",
                    "licenza": "CC0",
                },
            }
        ],
    }
    put = api.client.put(f"/api/soundboard/{board['id']}", json={**board, "suoni": [sound]})
    assert put.status_code == 200, put.text
    saved = api.client.get(f"/api/soundboard/{board['id']}").json()
    assert saved["suoni"][0]["varianti"][0]["fonte"]["autore"] == "rainmaker"
    assert json.dumps(saved)  # serializzabile così com'è

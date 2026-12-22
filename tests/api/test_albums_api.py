from __future__ import annotations

from mutagen.mp4 import MP4, MP4Cover

from lettore.config import Paths
from tests.api.conftest import WITH_SHEET, WITHOUT_SHEET, Harness
from tests.library.test_library import write_tagged_m4a

JPEG = b"\xff\xd8\xff\xe0copertina"


def test_album_list_and_detail(api: Harness) -> None:
    albums = api.client.get("/api/album").json()

    assert [(a["titolo"], a["artista"], a["copertina"]) for a in albums] == [
        ("Album", "", WITH_SHEET)
    ]
    detail = api.client.get(f"/api/album/{albums[0]['id']}").json()
    assert [t["id"] for t in detail["brani"]] == [WITH_SHEET, WITHOUT_SHEET]
    assert detail["brani"][0]["ha_scheda"] and detail["brani"][0]["album_id"] == albums[0]["id"]
    assert api.client.get("/api/album/non-esiste").status_code == 404


def test_cover_is_served_from_the_tags(api: Harness, paths: Paths) -> None:
    file = paths.library / "Altro" / "x.m4a"
    write_tagged_m4a(file, "X", "Artista", "Disco", 0.5)
    tags = MP4(file)
    tags["covr"] = [MP4Cover(JPEG, imageformat=MP4Cover.FORMAT_JPEG)]
    tags.save()
    api.client.post("/api/libreria/scansiona")

    response = api.client.get("/api/copertine/altro-x")

    assert response.status_code == 200
    assert response.content == JPEG and response.headers["content-type"] == "image/jpeg"
    assert api.client.get(f"/api/copertine/{WITH_SHEET}").status_code == 404

from __future__ import annotations

from pathlib import Path

from fastapi.testclient import TestClient

from lettore.api.app import create_app


def test_salute_without_frontend_returns_ok(tmp_path: Path) -> None:
    client = TestClient(create_app(frontend_dir=tmp_path / "manca"))

    response = client.get("/api/salute")

    assert response.status_code == 200
    assert response.json() == {"stato": "ok"}


def test_root_with_built_frontend_serves_index(tmp_path: Path) -> None:
    (tmp_path / "index.html").write_text("<h1>Lettore Adattivo</h1>")
    client = TestClient(create_app(frontend_dir=tmp_path))

    response = client.get("/")

    assert response.status_code == 200
    assert "Lettore Adattivo" in response.text


def test_api_route_with_built_frontend_takes_precedence(tmp_path: Path) -> None:
    (tmp_path / "index.html").write_text("<h1>Lettore Adattivo</h1>")
    client = TestClient(create_app(frontend_dir=tmp_path))

    assert client.get("/api/salute").json() == {"stato": "ok"}

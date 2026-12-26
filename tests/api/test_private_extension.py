"""Punto di estensione privato: `lettore.privato` aggiunge route all'app se c'è, e l'app
pubblica parte uguale se manca (la vetrina non ha la cartella)."""

from __future__ import annotations

import sys
import types
from pathlib import Path
from typing import Any

import pytest
from fastapi import FastAPI

from lettore.api.app import create_app
from lettore.config import Paths


def _app(paths: Paths, tmp_path: Path) -> FastAPI:
    return create_app(
        frontend_dir=tmp_path / "niente",
        paths=paths,
        preferences_file=tmp_path / "interfaccia.json",
        output_probe=None,
        update_check=None,
    )


def _routes(app: FastAPI) -> set[str]:
    return {getattr(r, "path", "") for r in app.routes}


def test_private_module_registers_its_routes(
    paths: Paths, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    seen: list[Any] = []

    def registra(app: FastAPI, service: Any) -> None:
        seen.append(service)

        @app.get("/api/privato/prova")
        def prova() -> dict[str, str]:
            return {"ok": "sì"}

    fake = types.ModuleType("lettore.privato")
    fake.registra = registra  # type: ignore[attr-defined]
    monkeypatch.setitem(sys.modules, "lettore.privato", fake)

    app = _app(paths, tmp_path)

    assert "/api/privato/prova" in _routes(app)
    assert seen == [app.state.service]


def test_app_starts_without_the_private_module(
    paths: Paths, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # None in sys.modules: l'import fallisce come nella vetrina, dove la cartella non c'è
    monkeypatch.setitem(sys.modules, "lettore.privato", None)

    app = _app(paths, tmp_path)

    assert not any(p.startswith("/api/privato") for p in _routes(app))

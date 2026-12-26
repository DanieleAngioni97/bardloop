"""Il pacchetto per gli amici (`make release`) non porta gli strumenti privati di sviluppo:
il controllo guarda il JavaScript dell'interfaccia e l'elenco dei moduli di PyInstaller."""

from __future__ import annotations

from pathlib import Path

from scripts.controlla_senza_privato import private_traces


def _package(tmp_path: Path, js: str, toc: str) -> tuple[Path, Path]:
    app = tmp_path / "Bardloop.app"
    assets = app / "Contents" / "Resources" / "frontend" / "dist" / "assets"
    assets.mkdir(parents=True)
    (assets / "index-abc.js").write_text(js, encoding="utf-8")
    toc_file = tmp_path / "PYZ-00.toc"
    toc_file.write_text(toc, encoding="utf-8")
    return app, toc_file


def test_a_clean_package_has_no_traces(tmp_path: Path) -> None:
    app, toc = _package(tmp_path, "fetch('/api/schede/x')", "('lettore.api.app', 'PYMODULE')")

    assert private_traces(app, toc) == []


def test_private_routes_in_the_interface_are_found(tmp_path: Path) -> None:
    app, toc = _package(tmp_path, "fetch('/api/privato/commenti/x')", "")

    expected = Path("Contents") / "Resources" / "frontend" / "dist" / "assets" / "index-abc.js"
    assert private_traces(app, toc) == [str(expected)]


def test_private_modules_in_the_bundle_are_found(tmp_path: Path) -> None:
    app, toc = _package(tmp_path, "", "('lettore.privato.commenti', 'PYMODULE')")

    assert private_traces(app, toc) == ["lettore.privato.commenti"]


def test_a_missing_module_list_is_a_failure_not_a_pass(tmp_path: Path) -> None:
    app, toc = _package(tmp_path, "", "")
    toc.unlink()

    assert private_traces(app, toc) == [f"elenco dei moduli mancante: {toc}"]

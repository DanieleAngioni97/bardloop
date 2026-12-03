"""Aggiornamento automatico: scelta del pacchetto, installabilità, download, verifica, comandi.

Mai la rete vera né installer veri: server locale su 127.0.0.1, Popen e finestra finti.
"""

from __future__ import annotations

from pathlib import Path

import pytest

from lettore import self_update
from lettore.self_update import Environment
from lettore.updates import Asset

MAC_EXE = Path("/Applications/Bardloop.app/Contents/MacOS/Bardloop")
WIN_EXE = Path("C:/Users/x/AppData/Local/Programs/Bardloop/Bardloop.exe")

MAC = Environment("Darwin", "arm64", True, MAC_EXE, 4242)
WINDOWS = Environment("Windows", "AMD64", True, WIN_EXE, 4242)


def release_assets(*names: str) -> tuple[Asset, ...]:
    return tuple(Asset(n, f"https://example.test/{n}", 100) for n in names)


PACKAGES = (self_update.MAC_PACKAGE, self_update.WINDOWS_PACKAGE)
FULL = release_assets(*PACKAGES, *(f"{a}.sha256" for a in PACKAGES))


# --- scelta del pacchetto ----------------------------------------------------------------


@pytest.mark.parametrize(
    ("system", "machine", "expected"),
    [
        ("Darwin", "arm64", self_update.MAC_PACKAGE),
        ("Windows", "AMD64", self_update.WINDOWS_PACKAGE),
        ("Windows", "ARM64", self_update.WINDOWS_PACKAGE),
        ("Darwin", "x86_64", None),  # Mac Intel: fuori per ora
        ("Linux", "x86_64", None),
    ],
)
def test_package_name_depends_on_system_and_processor(
    system: str, machine: str, expected: str | None
) -> None:
    assert self_update.package_name(system, machine) == expected


def test_find_package_returns_the_package_and_its_checksum() -> None:
    found = self_update.find_package(FULL, self_update.WINDOWS_PACKAGE)

    assert found is not None
    assert found.asset.name == self_update.WINDOWS_PACKAGE
    assert found.checksum.name == self_update.WINDOWS_PACKAGE + ".sha256"


def test_find_package_without_the_checksum_is_none() -> None:
    assert (
        self_update.find_package(
            release_assets(self_update.WINDOWS_PACKAGE), self_update.WINDOWS_PACKAGE
        )
        is None
    )


def test_find_package_without_the_package_is_none() -> None:
    only_sum = release_assets(self_update.WINDOWS_PACKAGE + ".sha256")

    assert self_update.find_package(only_sum, self_update.WINDOWS_PACKAGE) is None


# --- installabilità ----------------------------------------------------------------------


def writable(_: Path) -> bool:
    return True


def test_installability_installed_windows_app_is_ok() -> None:
    assert self_update.installability(WINDOWS, FULL, writable) == ""


def test_installability_installed_mac_app_is_ok() -> None:
    assert self_update.installability(MAC, FULL, writable) == ""


def test_installability_not_packaged_app_says_only_the_installed_app() -> None:
    dev = Environment("Darwin", "arm64", False, Path("/usr/bin/python3"), 1)

    assert self_update.installability(dev, FULL, writable) == (
        "Aggiornamento automatico solo dall'app installata."
    )


def test_installability_unsupported_system_has_a_reason() -> None:
    linux = Environment("Linux", "x86_64", True, Path("/opt/Bardloop"), 1)

    assert "questo sistema" in self_update.installability(linux, FULL, writable)


def test_installability_release_without_our_package_has_a_reason() -> None:
    reason = self_update.installability(MAC, release_assets(self_update.WINDOWS_PACKAGE), writable)

    assert "pacchetto" in reason


def test_installability_mac_app_translocated_by_gatekeeper_has_a_reason() -> None:
    moved = Environment(
        "Darwin",
        "arm64",
        True,
        Path("/private/var/folders/x/AppTranslocation/ABC/d/Bardloop.app/Contents/MacOS/Bardloop"),
        1,
    )

    assert "Applicazioni" in self_update.installability(moved, FULL, writable)


def test_installability_mac_folder_not_writable_has_a_reason() -> None:
    seen: list[Path] = []

    def not_writable(folder: Path) -> bool:
        seen.append(folder)
        return False

    reason = self_update.installability(MAC, FULL, not_writable)

    assert "scrivibile" in reason
    assert seen == [Path("/Applications")]  # la cartella che contiene il bundle


def test_installability_mac_executable_outside_a_bundle_has_a_reason() -> None:
    odd = Environment("Darwin", "arm64", True, Path("/opt/bardloop/Bardloop"), 1)

    assert self_update.installability(odd, FULL, writable) != ""

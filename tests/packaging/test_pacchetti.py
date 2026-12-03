from __future__ import annotations

import hashlib
from pathlib import Path

import pytest
from pacchetti import (
    ASSETS,
    EXTRA_FILES,
    all_files,
    checksum_name,
    mac_asset_for_machine,
    release_files,
    write_checksum,
)

from lettore.config import PROJECT_DIR


def test_assets_have_the_four_fixed_names() -> None:
    assert sorted(ASSETS.values()) == [
        "Bardloop-linux-x86_64.AppImage",
        "Bardloop-mac-arm64.dmg",
        "Bardloop-mac-intel.dmg",
        "Bardloop-windows-setup.exe",
    ]


def test_every_asset_has_a_checksum_file_named_after_it() -> None:
    assert checksum_name("Bardloop-mac-arm64.dmg") == "Bardloop-mac-arm64.dmg.sha256"
    assert len(all_files()) == 8
    assert "Bardloop-windows-setup.exe.sha256" in all_files()


@pytest.mark.parametrize(
    ("machine", "asset"),
    [("arm64", "Bardloop-mac-arm64.dmg"), ("x86_64", "Bardloop-mac-intel.dmg")],
)
def test_mac_asset_follows_the_machine(machine: str, asset: str) -> None:
    assert mac_asset_for_machine(machine) == asset


def test_mac_asset_rejects_an_unknown_machine() -> None:
    with pytest.raises(ValueError, match="riscv"):
        mac_asset_for_machine("riscv")


def test_release_also_carries_the_linux_installer_and_its_icon() -> None:
    assert sorted(EXTRA_FILES) == ["bardloop.png", "install-linux.sh"]
    assert release_files() == [*all_files(), *EXTRA_FILES]
    assert (PROJECT_DIR / "packaging" / "install-linux.sh").is_file()


def test_write_checksum_uses_the_sha256sum_format_with_the_bare_name(tmp_path: Path) -> None:
    package = tmp_path / "Bardloop-mac-arm64.dmg"
    package.write_bytes(b"bardloop")

    written = write_checksum(package)

    assert written == tmp_path / "Bardloop-mac-arm64.dmg.sha256"
    digest = hashlib.sha256(b"bardloop").hexdigest()
    # in byte: su Windows read_text nasconderebbe un «\r\n», che sha256sum --check rifiuta
    assert written.read_bytes() == f"{digest}  Bardloop-mac-arm64.dmg\n".encode()


def test_makefile_release_builds_the_architecture_named_dmg() -> None:
    makefile = (PROJECT_DIR / "Makefile").read_text()

    assert "Bardloop-mac-$(MAC_ARCH).dmg" in makefile
    assert "Bardloop-mac.dmg" not in makefile


def test_self_update_package_names_are_the_asset_names_of_the_release() -> None:
    """`lettore.self_update` non può importare `packaging/` (nell'app non c'è): ricopia i nomi."""
    from lettore import self_update

    assert ASSETS["mac-arm64"] == self_update.MAC_PACKAGE
    assert ASSETS["windows"] == self_update.WINDOWS_PACKAGE

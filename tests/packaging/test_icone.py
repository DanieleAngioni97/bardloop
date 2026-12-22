from __future__ import annotations

import struct

import pytest

from lettore.config import PROJECT_DIR
from scripts.crea_icone_portabili import build_ico

PNG_SIGNATURE = b"\x89PNG\r\n\x1a\n"
PACKAGING = PROJECT_DIR / "packaging"


def fake_png(side: int) -> bytes:
    # solo la firma e l'intestazione IHDR con le misure: basta a build_ico
    ihdr = struct.pack(">IIBBBBB", side, side, 8, 6, 0, 0, 0)
    return PNG_SIGNATURE + struct.pack(">I", 13) + b"IHDR" + ihdr + b"\0\0\0\0"


def test_build_ico_writes_one_directory_entry_per_png() -> None:
    images = {16: fake_png(16), 32: fake_png(32), 256: fake_png(256)}

    ico = build_ico(images)

    reserved, kind, count = struct.unpack("<HHH", ico[:6])
    assert (reserved, kind, count) == (0, 1, 3)
    entries = [struct.unpack("<BBBBHHII", ico[6 + 16 * i : 22 + 16 * i]) for i in range(3)]
    assert [e[0] for e in entries] == [16, 32, 0]  # 256 si scrive 0
    for (_, _, _, _, planes, bits, size, offset), side in zip(entries, (16, 32, 256), strict=True):
        assert (planes, bits) == (1, 32)
        assert ico[offset : offset + size] == images[side or 256]


def test_build_ico_rejects_sizes_over_256() -> None:
    with pytest.raises(ValueError, match="256"):
        build_ico({512: fake_png(512)})


def test_build_ico_rejects_data_that_is_not_png() -> None:
    with pytest.raises(ValueError, match="PNG"):
        build_ico({16: b"BM......"})


def test_committed_icons_exist_and_are_well_formed() -> None:
    ico = (PACKAGING / "Bardloop.ico").read_bytes()
    png = (PACKAGING / "Bardloop.png").read_bytes()

    assert ico[:4] == b"\x00\x00\x01\x00"
    assert struct.unpack("<H", ico[4:6])[0] >= 4
    assert png.startswith(PNG_SIGNATURE)
    assert struct.unpack(">II", png[16:24]) == (256, 256)

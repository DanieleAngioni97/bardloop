from __future__ import annotations

import pytest

from lettore.filenames import avoid_windows_device, is_windows_device, is_windows_safe


@pytest.mark.parametrize("name", ["CON", "nul.WAV", "Com1.x.wav", "lpt9 .wav", "aux"])
def test_is_windows_device_matches_reserved_names_with_any_extension(name: str) -> None:
    assert is_windows_device(name)


@pytest.mark.parametrize("name", ["console.wav", "com10.wav", "com0.wav", "my.con.wav", "a.wav"])
def test_is_windows_device_ignores_names_that_only_look_similar(name: str) -> None:
    assert not is_windows_device(name)


@pytest.mark.parametrize(
    "name", ["CON?.wav", "a:b.wav", "a|b.wav", "a\x01b.wav", "name .", "name ", "NUL.wav"]
)
def test_is_windows_safe_rejects_what_windows_cannot_create(name: str) -> None:
    assert not is_windows_safe(name)


def test_is_windows_safe_accepts_a_normal_name() -> None:
    assert is_windows_safe("Rain on window.wav")


@pytest.mark.parametrize(
    ("name", "expected"),
    [("CON.wav", "CON_.wav"), ("nul", "nul_"), ("com1 .wav", "com1_.wav"), ("a.wav", "a.wav")],
)
def test_avoid_windows_device_marks_only_reserved_names(name: str, expected: str) -> None:
    assert avoid_windows_device(name) == expected

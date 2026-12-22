from __future__ import annotations

import re
import zipfile
from pathlib import Path

import prepara_pd
import pytest
from prepara_pd import (
    ARTIFACTS,
    LINUX_ALLOWED_LIBRARIES,
    PD_VERSION,
    check_linux_libraries,
    configure_arguments,
    prepare_windows,
)

from lettore.engine.process import BUNDLED_PD_VERSION


def test_pd_version_is_the_one_installed_on_the_mac() -> None:
    assert PD_VERSION == "0.56-5"


def test_the_version_shown_by_the_diagnostics_is_the_one_the_package_bundles() -> None:
    assert BUNDLED_PD_VERSION == PD_VERSION


@pytest.mark.parametrize("key", ["windows", "macos", "source"])
def test_every_artifact_is_pinned_by_url_and_sha256(key: str) -> None:
    artifact = ARTIFACTS[key]

    assert artifact.url.startswith("https://msp.ucsd.edu/Software/")
    assert PD_VERSION in artifact.url
    assert re.fullmatch(r"[0-9a-f]{64}", artifact.sha256)


def test_prepare_windows_returns_the_root_with_bin_and_license(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    archive = tmp_path / "pd.zip"
    with zipfile.ZipFile(archive, "w") as zipped:
        zipped.writestr(f"pd-{PD_VERSION}/bin/pd.exe", "exe")
        zipped.writestr(f"pd-{PD_VERSION}/bin/pd.com", "console")
        zipped.writestr(f"pd-{PD_VERSION}/bin/pd.dll", "dll")
        zipped.writestr(f"pd-{PD_VERSION}/LICENSE.txt", "licenza")
    monkeypatch.setattr(prepara_pd, "download", lambda url, dest, sha256=None: archive)

    root = prepare_windows(tmp_path / "lavoro")

    assert (root / "bin" / "pd.exe").read_text() == "exe"
    assert (root / "bin" / "pd.com").read_text() == "console"
    assert (root / "bin" / "pd.dll").read_text() == "dll"
    assert (root / "LICENSE.txt").read_text() == "licenza"


def test_prepare_windows_fails_when_the_zip_has_no_pd_exe(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    archive = tmp_path / "pd.zip"
    with zipfile.ZipFile(archive, "w") as zipped:
        zipped.writestr("altro/leggimi.txt", "x")
    monkeypatch.setattr(prepara_pd, "download", lambda url, dest, sha256=None: archive)

    with pytest.raises(FileNotFoundError, match=r"pd\.exe"):
        prepare_windows(tmp_path / "lavoro")


def test_prepare_windows_fails_when_the_zip_has_no_pd_com(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    archive = tmp_path / "pd.zip"
    with zipfile.ZipFile(archive, "w") as zipped:
        zipped.writestr(f"pd-{PD_VERSION}/bin/pd.exe", "exe")
    monkeypatch.setattr(prepara_pd, "download", lambda url, dest, sha256=None: archive)

    with pytest.raises(FileNotFoundError, match=r"pd\.com"):
        prepare_windows(tmp_path / "lavoro")


def test_configure_arguments_turn_off_jack_and_gui_dependent_extras(tmp_path: Path) -> None:
    arguments = configure_arguments(tmp_path / "installato")

    assert f"--prefix={tmp_path / 'installato'}" in arguments
    assert "--disable-jack" in arguments  # libjack non c'è sul computer di chi scarica
    assert "--disable-locales" in arguments


LDD_GOOD = """\
\tlinux-vdso.so.1 (0x00007ffd)
\tlibm.so.6 => /lib/x86_64-linux-gnu/libm.so.6 (0x00007f)
\tlibasound.so.2 => /lib/x86_64-linux-gnu/libasound.so.2 (0x00007f)
\tlibdl.so.2 => /lib/x86_64-linux-gnu/libdl.so.2 (0x00007f)
\tlibpthread.so.0 => /lib/x86_64-linux-gnu/libpthread.so.0 (0x00007f)
\tlibc.so.6 => /lib/x86_64-linux-gnu/libc.so.6 (0x00007f)
\t/lib64/ld-linux-x86-64.so.2 (0x00007f)
"""


def test_check_linux_libraries_accepts_alsa_and_the_c_library() -> None:
    assert check_linux_libraries(LDD_GOOD) == []


def test_check_linux_libraries_flags_jack_and_missing_libraries() -> None:
    ldd = LDD_GOOD + "\tlibjack.so.0 => /lib/libjack.so.0 (0x00007f)\n\tlibfoo.so => not found\n"

    problems = check_linux_libraries(ldd)

    assert any("libjack" in p for p in problems)
    assert any("libfoo" in p for p in problems)


def test_linux_allowed_libraries_do_not_contain_jack() -> None:
    assert not any("jack" in name for name in LINUX_ALLOWED_LIBRARIES)


def test_main_prints_only_the_root_on_stdout(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    root = tmp_path / "radice"
    monkeypatch.setattr(prepara_pd, "prepare", lambda system, work: root)

    assert prepara_pd.main(["windows", str(tmp_path / "lavoro")]) == 0

    assert capsys.readouterr().out == f"{root}\n"

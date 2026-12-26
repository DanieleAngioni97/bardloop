from __future__ import annotations

import ast
import tomllib
from pathlib import Path

import pytest
from spec_support import (
    PD_DIR_VARIABLE,
    PRIVATE_OFF_VARIABLE,
    excluded_modules,
    hidden_imports,
    pd_payload,
    pd_root,
    private_imports,
    version_tuple,
    windows_version_info,
)

from lettore.config import PROJECT_DIR
from lettore.version import VERSION

SPEC = PROJECT_DIR / "packaging" / "lettore.spec"


def make_pd(root: Path, exe: str = "pd") -> Path:
    (root / "bin").mkdir(parents=True)
    (root / "bin" / exe).write_text("binario")
    (root / "LICENSE.txt").write_text("licenza")
    return root


def test_pd_variable_is_called_bardloop_pd_dir() -> None:
    assert PD_DIR_VARIABLE == "BARDLOOP_PD_DIR"


def test_pd_root_takes_the_folder_named_by_the_variable(tmp_path: Path) -> None:
    root = make_pd(tmp_path / "pd-0.56-5", "pd.exe")

    assert pd_root("win32", {PD_DIR_VARIABLE: str(root)}, tmp_path / "Applications") == root


def test_pd_root_on_mac_finds_the_newest_app_in_applications(tmp_path: Path) -> None:
    apps = tmp_path / "Applications"
    make_pd(apps / "Pd-0.55-2.app" / "Contents" / "Resources")
    newest = make_pd(apps / "Pd-0.56-5.app" / "Contents" / "Resources")

    assert pd_root("darwin", {}, apps) == newest


def test_pd_root_on_mac_accepts_a_folder_that_holds_the_app(tmp_path: Path) -> None:
    resources = make_pd(tmp_path / "scaricato" / "Pd-0.56-5.app" / "Contents" / "Resources")

    root = pd_root("darwin", {PD_DIR_VARIABLE: str(tmp_path / "scaricato")}, tmp_path / "vuota")

    assert root == resources


def test_pd_root_variable_wins_over_applications_on_mac(tmp_path: Path) -> None:
    make_pd(tmp_path / "Applications" / "Pd-0.56-5.app" / "Contents" / "Resources")
    chosen = make_pd(tmp_path / "ci-pd")

    assert pd_root("darwin", {PD_DIR_VARIABLE: str(chosen)}, tmp_path / "Applications") == chosen


def test_pd_root_without_pd_explains_the_variable(tmp_path: Path) -> None:
    with pytest.raises(SystemExit, match=PD_DIR_VARIABLE):
        pd_root("linux", {}, tmp_path)


def test_pd_root_with_a_wrong_folder_names_the_missing_file(tmp_path: Path) -> None:
    (tmp_path / "vuota").mkdir()

    with pytest.raises(SystemExit, match=r"bin[/\\]pd\.exe"):
        pd_root("win32", {PD_DIR_VARIABLE: str(tmp_path / "vuota")}, tmp_path)


def test_pd_payload_on_mac_ships_the_binary_as_a_binary_and_the_license(tmp_path: Path) -> None:
    root = make_pd(tmp_path)

    binaries, datas = pd_payload("darwin", root)

    assert binaries == [(str(root / "bin" / "pd"), "pd/bin")]
    assert datas == [(str(root / "LICENSE.txt"), "pd")]


def test_pd_payload_on_windows_ships_the_whole_bin_folder_with_its_dlls(tmp_path: Path) -> None:
    root = make_pd(tmp_path, "pd.exe")
    (root / "bin" / "pd.dll").write_text("dll")
    (root / "bin" / "pd.com").write_text("console")

    binaries, datas = pd_payload("win32", root)

    assert binaries == []
    assert (str(root / "bin"), "pd/bin") in datas
    assert (str(root / "LICENSE.txt"), "pd") in datas


def test_pd_payload_on_windows_refuses_a_pd_without_the_console_program(tmp_path: Path) -> None:
    """Il motore parte con pd.com (console), che con pd.exe (GUI) non darebbe stderr: senza,
    il pacchetto non si costruisce."""
    root = make_pd(tmp_path, "pd.exe")
    (root / "bin" / "pd.dll").write_text("dll")

    with pytest.raises(SystemExit, match=r"pd\.com"):
        pd_payload("win32", root)


def test_pd_payload_on_linux_ships_the_compiled_binary_untouched(tmp_path: Path) -> None:
    root = make_pd(tmp_path)

    binaries, datas = pd_payload("linux", root)

    # come dati e non come binari: PyInstaller non deve riscriverne le dipendenze
    assert binaries == []
    assert (str(root / "bin" / "pd"), "pd/bin") in datas
    assert (str(root / "LICENSE.txt"), "pd") in datas


@pytest.mark.parametrize(
    ("version", "expected"),
    [
        ("0.1.0", (0, 1, 0, 0)),
        ("1.2.3", (1, 2, 3, 0)),
        ("2.0", (2, 0, 0, 0)),
        ("1.4.0rc2", (1, 4, 0, 0)),
    ],
)
def test_version_tuple_pads_to_four_numbers(version: str, expected: tuple[int, ...]) -> None:
    assert version_tuple(version) == expected


def test_windows_version_info_is_a_pyinstaller_version_file() -> None:
    text = windows_version_info("0.1.0")
    fixed: list[dict] = []
    strings: dict[str, str] = {}

    def fixed_file_info(**kwargs: object) -> str:
        fixed.append(kwargs)
        return "fixed"

    def string_struct(key: str, value: str) -> str:
        strings[key] = value
        return key

    def ignore(*args: object, **kwargs: object) -> str:
        return "ignored"

    namespace = {
        "VSVersionInfo": ignore,
        "FixedFileInfo": fixed_file_info,
        "StringFileInfo": ignore,
        "StringTable": ignore,
        "StringStruct": string_struct,
        "VarFileInfo": ignore,
        "VarStruct": ignore,
    }
    eval(compile(ast.parse(text, mode="eval"), "version", "eval"), namespace)  # noqa: S307

    assert fixed[0]["filevers"] == (0, 1, 0, 0)
    assert strings["ProductName"] == "Bardloop"
    assert strings["OriginalFilename"] == "Bardloop.exe"
    assert strings["FileVersion"] == strings["ProductVersion"] == "0.1.0"
    assert strings["FileDescription"] and strings["CompanyName"]
    assert "All rights reserved" in strings["LegalCopyright"]
    assert "Apache" not in strings["LegalCopyright"]


def test_spec_reads_pd_through_the_support_module_and_never_uses_upx() -> None:
    spec = SPEC.read_text()

    assert "spec_support" in spec
    assert "upx=True" not in spec
    assert "upx=False" in spec


def test_spec_builds_a_windowed_exe_with_icon_and_version_info_on_windows() -> None:
    spec = SPEC.read_text()

    assert "console=False" in spec
    assert "Bardloop.ico" in spec
    assert '"version"' in spec and "windows_version_info" in spec


def test_spec_keeps_the_mac_bundle_and_writes_no_version_of_its_own() -> None:
    spec = SPEC.read_text()

    assert "BUNDLE(" in spec and "Bardloop.icns" in spec
    assert f'"{VERSION}"' not in spec


def test_hidden_imports_name_the_decoders_loaded_lazily() -> None:
    # decode.py li importa dentro le funzioni: si nominano, senza fidarsi dell'analisi
    assert "soundfile" in hidden_imports("darwin")
    assert "av" in hidden_imports("linux")
    # su Mac decodifica afconvert, su Windows Media Foundation: PyAV (FFmpeg GPL) non c'è
    assert "av" not in hidden_imports("darwin")
    assert "av" not in hidden_imports("win32")
    assert "soundfile" in hidden_imports("win32")


def test_hidden_imports_name_the_media_controls_of_each_system() -> None:
    # i backend si importano dentro `backend_factory_for`, dopo aver guardato la piattaforma
    assert "lettore.media_controls.macos" in hidden_imports("darwin")
    assert "MediaPlayer" in hidden_imports("darwin")
    assert "lettore.media_controls.windows" in hidden_imports("win32")
    for module in (
        "winrt.windows.media",
        "winrt.windows.media.playback",
        "winrt.windows.storage.streams",
    ):
        assert module in hidden_imports("win32")


def test_hidden_imports_leave_the_other_systems_media_libraries_out() -> None:
    assert not [m for m in hidden_imports("darwin") if m.startswith("winrt")]
    assert "MediaPlayer" not in hidden_imports("win32")
    assert not [m for m in hidden_imports("linux") if "media" in m.lower()]


def test_pyav_is_a_dependency_on_linux_only() -> None:
    # le wheel di PyAV contengono FFmpeg con x264 e x265 (GPL): fuori dall'exe Windows chiuso
    dependencies = tomllib.loads((PROJECT_DIR / "pyproject.toml").read_text())["project"][
        "dependencies"
    ]
    (pyav,) = [d for d in dependencies if d.split(";")[0].strip().startswith("av")]

    assert pyav.split(";")[1].strip() == "sys_platform == 'linux'"


def test_pywebview_stays_out_of_the_linux_package() -> None:
    # su Linux l'interfaccia si apre nel browser: GTK e WebKit di sistema non servono
    assert excluded_modules("linux") == ["webview"]
    assert excluded_modules("darwin") == []
    assert excluded_modules("win32") == []


def test_spec_passes_hidden_imports_and_excludes_to_the_analysis() -> None:
    spec = SPEC.read_text()

    assert "*spec_support.hidden_imports(sys.platform)" in spec
    assert '*spec_support.private_imports(ROOT / "src", os.environ)' in spec
    assert "excludes=spec_support.excluded_modules(sys.platform)" in spec


def _private_package(src: Path, *modules: str) -> Path:
    package = src / "lettore" / "privato"
    package.mkdir(parents=True)
    (package / "__init__.py").write_text("")
    for name in modules:
        (package / f"{name}.py").write_text("")
    return src


def test_private_imports_name_the_package_and_each_module(tmp_path: Path) -> None:
    src = _private_package(tmp_path / "src", "versioni", "commenti")

    assert private_imports(src, {}) == [
        "lettore.privato",
        "lettore.privato.commenti",
        "lettore.privato.versioni",
    ]


def test_private_imports_are_empty_for_a_release(tmp_path: Path) -> None:
    src = _private_package(tmp_path / "src", "versioni")

    assert private_imports(src, {PRIVATE_OFF_VARIABLE: "1"}) == []


def test_private_imports_are_empty_without_the_folder(tmp_path: Path) -> None:
    # la vetrina pubblica: la cartella non c'è
    assert private_imports(tmp_path / "src", {}) == []

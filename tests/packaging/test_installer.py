"""Controlli di testo sullo script Inno Setup: il compilatore c'è solo su Windows (in CI)."""

from __future__ import annotations

import re

import pytest
from pacchetti import ASSETS

from lettore.config import PROJECT_DIR

ISS = (PROJECT_DIR / "packaging" / "bardloop.iss").read_text(encoding="utf-8")


def setup_value(key: str) -> str:
    match = re.search(rf"^{key}=(.*)$", ISS, flags=re.MULTILINE)
    assert match, f"{key} manca dalla sezione [Setup]"
    return match.group(1).strip()


def test_installer_is_per_user_with_no_admin_prompt() -> None:
    assert setup_value("PrivilegesRequired") == "lowest"


def test_installer_has_a_fixed_app_id_so_updates_install_over_the_old_version() -> None:
    assert re.fullmatch(
        r"\{\{[0-9A-F]{8}-[0-9A-F]{4}-[0-9A-F]{4}-[0-9A-F]{4}-[0-9A-F]{12}\}", setup_value("AppId")
    )


def test_installer_output_name_is_the_fixed_asset_name() -> None:
    assert setup_value("OutputBaseFilename") + ".exe" == ASSETS["windows"]


def test_installer_closes_the_running_app_for_updates() -> None:
    assert setup_value("CloseApplications") == "yes"


def test_installer_takes_version_and_paths_from_the_command_line_not_from_the_file() -> None:
    assert setup_value("AppVersion") == "{#AppVersion}"
    for name in ("AppVersion", "SourceDir", "OutputDir", "WebView2Setup"):
        assert re.search(rf"#ifndef {name}\n#error", ISS), f"{name} deve essere obbligatorio"
    assert not re.search(r"AppVersion=\d", ISS)  # la versione sta solo in pyproject.toml


def test_installer_adds_a_start_menu_entry_and_an_uninstaller_icon() -> None:
    assert "{autoprograms}\\{#AppName}" in ISS
    assert setup_value("UninstallDisplayIcon") == "{app}\\{#AppExe}"
    assert '#define AppExe "Bardloop.exe"' in ISS  # lo stesso nome dello spec


def test_installer_checks_webview2_in_the_registry_documented_by_microsoft() -> None:
    assert "{F3017226-FE2A-4295-8BDF-00C3A9A7E4C5}" in ISS
    assert "Microsoft\\EdgeUpdate\\Clients" in ISS
    assert "HKLM32" in ISS and "HKCU" in ISS
    assert re.search(r"Check:\s*NeedsWebView2", ISS)


def test_installer_runs_the_webview2_bootstrapper_silently() -> None:
    assert re.search(r"Parameters:\s*\"/silent /install\"", ISS)


def test_installer_uses_italian_only_if_inno_ships_the_language_file() -> None:
    assert '#if FileExists(CompilerPath + "Languages\\Italian.isl")' in ISS
    assert 'Name: "italian"; MessagesFile: "compiler:Languages\\Italian.isl"' in ISS


def test_installer_keeps_the_user_data_on_uninstall() -> None:
    assert "[UninstallDelete]" not in ISS  # schede e impostazioni stanno fuori dall'app


def test_installer_sections_are_closed_and_every_begin_has_an_end() -> None:
    assert len(re.findall(r"\bbegin\b", ISS, flags=re.IGNORECASE)) == len(
        re.findall(r"\bend;", ISS, flags=re.IGNORECASE)
    )


@pytest.mark.parametrize("section", ["Setup", "Languages", "Files", "Icons", "Run", "Code"])
def test_installer_has_the_section(section: str) -> None:
    assert f"[{section}]" in ISS


def run_entries() -> list[str]:
    section = ISS.split("[Run]", 1)[1].split("[Code]", 1)[0]
    return [line for line in section.splitlines() if line.startswith("Filename:")]


def test_installer_relaunches_the_app_after_a_silent_update() -> None:
    relaunch = [e for e in run_entries() if "ShouldRelaunch" in e]

    assert len(relaunch) == 1
    assert "{app}\\{#AppExe}" in relaunch[0]
    assert "nowait" in relaunch[0]
    # [Run] ha skipifsilent sulla voce postinstall: il rilancio non deve averlo, o non partirebbe
    assert "skipifsilent" not in relaunch[0]
    assert "postinstall" not in relaunch[0]


def test_installer_keeps_the_postinstall_entry_for_manual_installs() -> None:
    manual = [e for e in run_entries() if "postinstall" in e]

    assert len(manual) == 1
    assert "skipifsilent" in manual[0]
    assert "ShouldRelaunch" not in manual[0]


def test_installer_relaunch_needs_a_silent_setup_and_the_relaunch_switch_ignoring_case() -> None:
    body = ISS.split("function ShouldRelaunch", 1)[1].split("\nend;", 1)[0]

    assert "WizardSilent" in body
    assert "'/RELAUNCH'" in body
    assert "CompareText" in body  # senza distinguere maiuscole e minuscole


def test_installer_relaunch_switch_is_the_one_the_updater_passes() -> None:
    from lettore import self_update

    assert f"'{self_update.RELAUNCH_ARG}'" in ISS

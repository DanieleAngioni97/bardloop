from __future__ import annotations

import re

import yaml
from pacchetti import ASSETS, EXTRA_FILES

from lettore.config import PROJECT_DIR
from scripts.pubblica import select_paths

WORKFLOW = PROJECT_DIR / ".github" / "workflows" / "build.yml"


def test_workflow_names_every_package_and_extra_file_and_writes_the_checksums() -> None:
    text = WORKFLOW.read_text()

    missing = [name for name in [*ASSETS.values(), *EXTRA_FILES] if name not in text]

    assert missing == []
    # le impronte si scrivono dal nome del pacchetto della matrice: così non possono divergere
    assert "dist/${{ matrix.asset }}.sha256" in text
    assert "pacchetti.py checksum" in text or "make release" in text


def test_release_job_checks_the_downloaded_files_against_the_expected_list() -> None:
    text = WORKFLOW.read_text()

    assert "release_files" in text
    assert "sha256sum --check" in text


def test_public_rules_carry_the_workflow_to_the_public_repo() -> None:
    rules = (PROJECT_DIR / "packaging" / "pubblico.txt").read_text().splitlines()
    rules = [r for r in rules if r.strip() and not r.startswith("#")]

    chosen = select_paths([".github/workflows/build.yml", "CLAUDE.md"], rules)

    assert chosen == [".github/workflows/build.yml"]


def test_workflow_file_is_valid_yaml_with_the_expected_triggers() -> None:
    workflow = yaml.safe_load(WORKFLOW.read_text())
    triggers = workflow[True]  # YAML legge «on» come booleano

    assert "workflow_dispatch" in triggers
    assert triggers["push"]["tags"] == ["v*"]


def test_workflow_matrix_covers_the_four_systems() -> None:
    workflow = yaml.safe_load(WORKFLOW.read_text())
    matrix = workflow["jobs"]["build"]["strategy"]["matrix"]["include"]

    assert {entry["runner"] for entry in matrix} == {
        "macos-15",
        "macos-15-intel",
        "windows-latest",
        "ubuntu-22.04",
    }
    assert sorted(entry["asset"] for entry in matrix) == sorted(ASSETS.values())


def test_workflow_gives_every_job_a_timeout() -> None:
    workflow = yaml.safe_load(WORKFLOW.read_text())

    assert all("timeout-minutes" in job for job in workflow["jobs"].values())


def test_workflow_pins_every_action_to_a_commit() -> None:
    uses = re.findall(r"^\s*(?:- )?uses:\s*(\S+)", WORKFLOW.read_text(), flags=re.MULTILINE)

    assert uses
    assert [u for u in uses if not re.fullmatch(r"[\w./-]+@[0-9a-f]{40}", u)] == []


def test_workflow_publishes_a_draft_release_only_from_tags_with_write_permission() -> None:
    workflow = yaml.safe_load(WORKFLOW.read_text())
    release = workflow["jobs"]["release"]

    assert release["permissions"] == {"contents": "write"}
    assert "startsWith(github.ref, 'refs/tags/v')" in release["if"]
    assert "--draft" in WORKFLOW.read_text()
    # le build non scrivono mai sul repo
    assert workflow["permissions"] == {"contents": "read"}

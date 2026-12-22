from __future__ import annotations

import re

import yaml
from pacchetti import ASSETS

from lettore.config import PROJECT_DIR
from scripts.pubblica import select_paths

WORKFLOW = PROJECT_DIR / ".github" / "workflows" / "build.yml"


def test_workflow_names_the_windows_package_and_writes_the_checksums() -> None:
    text = WORKFLOW.read_text()

    assert ASSETS["windows"] in text
    # le impronte si scrivono dal nome del pacchetto della matrice: così non possono divergere
    assert "dist/${{ matrix.asset }}.sha256" in text
    assert "pacchetti.py checksum" in text or "make release" in text


def test_public_rules_carry_the_workflow_to_the_public_repo() -> None:
    rules = (PROJECT_DIR / "packaging" / "pubblico.txt").read_text().splitlines()
    rules = [r for r in rules if r.strip() and not r.startswith("#")]

    chosen = select_paths([".github/workflows/build.yml", "CLAUDE.md"], rules)

    assert chosen == [".github/workflows/build.yml"]


def test_workflow_starts_only_by_hand() -> None:
    # lo lancia make rilascia con gh workflow run: niente build da push o da tag
    workflow = yaml.safe_load(WORKFLOW.read_text())
    triggers = workflow[True]  # YAML legge «on» come booleano

    assert set(triggers) == {"workflow_dispatch"}


def test_workflow_matrix_builds_only_windows_for_now() -> None:
    # Mac e Linux sospesi per decisione dell'utente (2026-12-03): si riprendono più avanti
    workflow = yaml.safe_load(WORKFLOW.read_text())
    matrix = workflow["jobs"]["build"]["strategy"]["matrix"]["include"]

    assert [entry["runner"] for entry in matrix] == ["windows-latest"]
    assert [entry["asset"] for entry in matrix] == [ASSETS["windows"]]


def test_workflow_gives_every_job_a_timeout() -> None:
    workflow = yaml.safe_load(WORKFLOW.read_text())

    assert all("timeout-minutes" in job for job in workflow["jobs"].values())


def test_workflow_pins_every_action_to_a_commit() -> None:
    uses = re.findall(r"^\s*(?:- )?uses:\s*(\S+)", WORKFLOW.read_text(), flags=re.MULTILINE)

    assert uses
    assert [u for u in uses if not re.fullmatch(r"[\w./-]+@[0-9a-f]{40}", u)] == []


def test_workflow_only_builds_and_never_writes_to_the_repo() -> None:
    # la release la crea make rilascia dal Mac, con exe e dmg già provati
    workflow = yaml.safe_load(WORKFLOW.read_text())

    assert list(workflow["jobs"]) == ["build"]
    assert workflow["permissions"] == {"contents": "read"}
    assert "refs/tags" not in WORKFLOW.read_text()

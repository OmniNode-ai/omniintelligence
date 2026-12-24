# SPDX-FileCopyrightText: 2025 OmniNode.ai Inc.
# SPDX-License-Identifier: MIT
"""OMN-20074: omniintelligence's repo-evidence caller enforces repo-owned evidence.

S6 cut-over: ``shadow`` and ``compare-with-occ`` are both "false", so
``repo-evidence / dod-verify`` carries a real verdict and admission never waits for
OCC's. Every OCC caller is gone (see ``test_no_occ_callers_omn20074.py``).

Failure modes this catches: the caller turned ``shadow`` or ``compare-with-occ``
back on (admission would wait on a verdict nobody reports); the pin moved to a
branch name or an older reusable; the ``pull_request`` trigger or its filters
changed; a job name was added (the context prefix would change); an OCC caller
came back; the repo contract lost a falsifier.
"""

from __future__ import annotations

import re
from pathlib import Path
from typing import Any

import pytest
import yaml

from tests.ci.receipt_gate_pin import RECEIPT_GATE_PIN_TAG, RECEIPT_GATE_REUSABLE

pytestmark = pytest.mark.unit

REPO_ROOT = Path(__file__).resolve().parents[2]
WORKFLOWS = REPO_ROOT / ".github" / "workflows"
CALLER = WORKFLOWS / "call-repo-evidence-gate.yml"
CONTRACT = REPO_ROOT / "contracts" / "OMN-20074.yaml"

# The reusable pin is an omnibase_core dev-merge tag held in
# tests/ci/receipt_gate_pin.py (OMN-20134). The verifier is installed from an
# omnimarket dev-merge tag passed as verifier-tag (OMN-21856, OMN-21676); the caller
# passes no verifier-version.
VERIFIER_TAG_PATTERN = r"dev-\d{14}-[0-9a-f]{12}"


def _load(path: Path) -> dict[Any, Any]:
    assert path.is_file(), f"missing {path}"
    loaded = yaml.safe_load(path.read_text(encoding="utf-8"))
    assert isinstance(loaded, dict)
    return loaded


def _job() -> dict[str, Any]:
    job: dict[str, Any] = _load(CALLER)["jobs"]["repo-evidence"]
    return job


def test_caller_runs_on_pull_request_for_dev_and_main_base_branches() -> None:
    doc = _load(CALLER)
    # YAML 1.1 reads a bare `on` as the boolean True.
    triggers = doc["on"] if "on" in doc else doc[True]
    assert triggers == {
        "pull_request": {
            "types": [
                "opened",
                "synchronize",
                "reopened",
                "edited",
                "ready_for_review",
                "converted_to_draft",
            ],
            "branches": ["dev", "main"],
        }
    }
    assert doc["permissions"] == {"contents": "read", "pull-requests": "read"}
    assert set(doc["jobs"]) == {"repo-evidence"}
    assert "pull_request_target" not in CALLER.read_text(encoding="utf-8")


def test_caller_job_is_a_bare_call_with_no_secrets() -> None:
    job = _job()
    for key in ("steps", "secrets", "if", "name", "permissions"):
        assert key not in job, f"caller job must not declare {key}"
    assert "secrets: inherit" not in CALLER.read_text(encoding="utf-8")


def test_caller_pins_the_current_receipt_gate_by_dev_merge_tag() -> None:
    uses = _job()["uses"]
    assert re.fullmatch(
        r"OmniNode-ai/omnibase_core/\.github/workflows/receipt-gate\.yml@dev-\d{14}-[0-9a-f]{12}",
        uses,
    )
    assert uses == f"{RECEIPT_GATE_REUSABLE}@{RECEIPT_GATE_PIN_TAG}"


def test_current_receipt_gate_verifier_tag_is_an_omnimarket_dev_merge_tag() -> None:
    inputs = _job()["with"]
    assert re.fullmatch(VERIFIER_TAG_PATTERN, inputs["verifier-tag"])
    assert "verifier-version" not in inputs


def test_caller_shadow_mode_is_off_and_the_evidence_source_is_the_caller() -> None:
    inputs = _job()["with"]
    assert inputs["evidence-source"] == "caller"
    # Quoted strings: the reusable's boolean-like inputs are string inputs.
    assert inputs["shadow"] == "false"
    assert re.fullmatch(VERIFIER_TAG_PATTERN, inputs["verifier-tag"])
    assert "verifier-version" not in inputs


def test_caller_ends_the_occ_comparison() -> None:
    assert _job()["with"]["compare-with-occ"] == "false"


def test_caller_passes_no_occ_context() -> None:
    # With the comparison off there is no OCC verdict to look up, and no job in
    # this repository reports one.
    assert "occ-context" not in _job()["with"]


def test_occ_callers_are_removed() -> None:
    for name in (
        "call-occ-autobind.yml",
        "call-occ-companion-effect.yml",
        "call-receipt-gate.yml",
    ):
        assert not (WORKFLOWS / name).exists(), f"{name} is retired at S6"


def test_repo_contract_names_a_falsifier_per_criterion() -> None:
    contract = _load(CONTRACT)
    assert contract["ticket_id"] == "OMN-20074"
    criteria = [ac for req in contract["requirements"] for ac in req["acceptance"]]
    assert criteria, "contract must declare acceptance criteria"
    checks = [
        check["check_value"]
        for item in contract["dod_evidence"]
        for check in item["checks"]
    ]
    for criterion in criteria:
        assert "falsifier:" in criterion["statement"]
        falsifier = criterion["statement"].split("falsifier:", 1)[1].strip()
        assert falsifier in checks, f"{criterion['id']} falsifier has no dod check"
        test_file = falsifier.split()[3]
        assert (REPO_ROOT / test_file).is_file(), f"{test_file} does not exist"

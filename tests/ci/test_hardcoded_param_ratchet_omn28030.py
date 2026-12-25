# SPDX-FileCopyrightText: 2025 OmniNode.ai Inc.
# SPDX-License-Identifier: MIT
"""The hard-coded parameter ratchet is adopted and required (OMN-28089, epic OMN-28030).

Families O and B of ``check-hardcoded-model-config-compute`` run in the pre-commit hook, in the
reusable workflow and in a job of the Quality Gate, all at one omnibase_core commit. The baseline
only shrinks, and the values this change moved are read from their contract defaults.
"""

from __future__ import annotations

import re
from pathlib import Path
from typing import Any

import pytest
import yaml

pytestmark = pytest.mark.unit

_ROOT = Path(__file__).resolve().parents[2]
_CORE_TAG = "dev-20261225020728-44d3884970d4"
_CORE_SHORT = _CORE_TAG.rsplit("-", 1)[1]
_JOB = "hardcoded-param-ratchet"
# Entries at adoption (families O and B included); the baseline may only fall from here.
_ENTRIES_AT_ADOPTION = 774


def _read(relative: str) -> str:
    return (_ROOT / relative).read_text(encoding="utf-8")


def _ci_jobs() -> dict[str, Any]:
    return yaml.safe_load(_read(".github/workflows/ci.yml"))["jobs"]


def test_pin_parity_hook_workflow_and_job_name_one_core_commit() -> None:
    hooks = yaml.safe_load(_read(".pre-commit-config.yaml"))["repos"]
    revs = [
        repo["rev"]
        for repo in hooks
        if any(h["id"] == "check-hardcoded-model-config-compute" for h in repo["hooks"])
    ]
    assert revs == [_CORE_TAG]
    workflow = yaml.safe_load(_read(".github/workflows/hardcoded-model-config.yml"))
    core_ref = workflow["jobs"]["hardcoded-model-config"]["with"]["core_ref"]
    assert re.fullmatch(r"[0-9a-f]{40}", core_ref)
    assert core_ref.startswith(_CORE_SHORT)
    env = _ci_jobs()[_JOB]["env"]
    assert env["CORE_PIN"].endswith(f"omnibase_core@{core_ref}")


def test_planted_literal_refused_by_a_step_that_requires_the_refusal() -> None:
    steps = _ci_jobs()[_JOB]["steps"]
    control = next(s for s in steps if "Negative control" in s.get("name", ""))
    script = control["run"]
    assert "PROBE_TIMEOUT_S = %s" in script
    assert re.search(r'if guard "\$planted"; then\s+echo "::error::.*exit 1', script)
    ratchet = next(s for s in steps if "ratchet" in s.get("name", "").lower())
    assert "--baseline config/hardcoded_model_config_baseline.yaml" in ratchet["run"]
    assert "--base " in ratchet["run"] or "--base" in ratchet["run"]


def test_required_context_the_quality_gate_waits_on_the_job() -> None:
    jobs = _ci_jobs()
    assert _JOB in jobs["quality-gate"]["needs"]
    gate_script = "\n".join(s.get("run", "") for s in jobs["quality-gate"]["steps"])
    assert "needs.hardcoded-param-ratchet.result" in gate_script
    assert '"$paramratchet" != "success"' in gate_script
    manifest = yaml.safe_load(_read(".github/required-checks.yaml"))
    assert any(c.get("workflow_job_key") == _JOB for c in manifest["checks"])
    assert any(g["check_name"] == "Quality Gate" for g in manifest["gates"])


def test_required_context_lists_hardcoded_model_config() -> None:
    workflow = yaml.safe_load(_read(".github/workflows/hardcoded-model-config.yml"))
    assert workflow["name"] == "Hardcoded Model Config"

    job_key = "hardcoded-model-config"
    assert job_key in workflow["jobs"]
    assert "hardcoded-model-config-reusable.yml" in workflow["jobs"][job_key]["uses"]

    expected_check_name = f"{job_key} / {job_key}"
    manifest = yaml.safe_load(_read(".github/required-checks.yaml"))
    matching = [
        gate
        for gate in manifest["gates"]
        if gate.get("check_name") == expected_check_name
    ]
    assert len(matching) == 1
    assert matching[0]["workflow_file"] == "hardcoded-model-config.yml"
    assert matching[0]["workflow_job_key"] == job_key


def test_moved_values_read_contract() -> None:
    from omniintelligence.models.runtime_timeouts import runtime_timeouts
    from omniintelligence.nodes.node_pattern_assembler_orchestrator.models.model_pattern_assembly_orchestrate_request import (
        ModelPatternAssemblyOrchestrateRequest,
    )
    from omniintelligence.nodes.node_storage_router_effect.handlers.handler_route_storage import (
        MAX_RETRIES,
    )

    timeouts = runtime_timeouts()
    assert (
        ModelPatternAssemblyOrchestrateRequest.model_fields["timeout_seconds"].default
        == timeouts.pattern_assembly_workflow_s
    )
    assert timeouts.dlq_max_retries == MAX_RETRIES
    for module in ("__main__.py", "context_serving/live.py"):
        source = _read(f"src/omniintelligence/code_projection/{module}")
        assert "max_retries=2" not in source
        assert "runtime_timeouts().embedding_max_retries" in source
    baseline = yaml.safe_load(_read("config/hardcoded_model_config_baseline.yaml"))
    assert len(baseline["entries"]) < _ENTRIES_AT_ADOPTION

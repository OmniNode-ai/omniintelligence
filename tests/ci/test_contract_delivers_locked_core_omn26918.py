# SPDX-FileCopyrightText: 2025 OmniNode.ai Inc.
# SPDX-License-Identifier: MIT
"""OMN-26918: ``delivers`` validates at the locked omnibase_core.

``contracts/OMN-20702.yaml`` names the criteria it proves in a top-level
``delivers:``. omnibase_core accepts that field from 0.47.90; at the 0.47.70 lock
contract-validation refused it, the field was dropped, the landing controller
read the contract as binding no criterion and deferred the pull request on
CRITERIA_DRIFT. These tests run the contract-validation step's own ``run``
block on this repository's contract, and pin the lock at or above the release
that ships the field.
"""

from __future__ import annotations

import os
import shutil
import stat
import subprocess
import sys
import tempfile
from pathlib import Path

import pytest
import yaml

pytestmark = pytest.mark.unit

REPO_ROOT = Path(__file__).resolve().parents[2]
WORKFLOW = REPO_ROOT / ".github" / "workflows" / "contract-validation.yml"
UV_LOCK = REPO_ROOT / "uv.lock"

_BASH = shutil.which("bash") or "/bin/bash"

WORKFLOW_NAME = "Contract Validation"
JOB_KEY = "contract-validation"
STEP_NAME = "Run contract validation"
CORE_WITH_DELIVERS = (0, 47, 90)

# `uv` for the step: `sync` succeeds, `run [flags] python3 ...` runs the test
# interpreter in place of the project environment.
_UV_SHIM = """\
#!/bin/sh
case "$1" in
  sync) exit 0 ;;
  run)
    shift
    while [ "$#" -gt 0 ] && [ "$1" != "python3" ]; do shift; done
    shift
    exec "$VALIDATION_TEST_PYTHON" "$@"
    ;;
esac
echo "uv shim: unsupported: $*" >&2
exit 2
"""


def _workflow() -> dict[str, object]:
    data = yaml.safe_load(WORKFLOW.read_text(encoding="utf-8"))
    assert isinstance(data, dict)
    return data


def _job() -> dict[str, object]:
    jobs = _workflow()["jobs"]
    assert isinstance(jobs, dict)
    job = jobs[JOB_KEY]
    assert isinstance(job, dict)
    return job


def _step(name: str) -> dict[str, object]:
    steps = _job()["steps"]
    assert isinstance(steps, list)
    (step,) = [step for step in steps if step.get("name") == name]
    assert isinstance(step, dict)
    return step


def _run_block() -> str:
    run = _step(STEP_NAME)["run"]
    assert isinstance(run, str)
    return run


def _step_run(
    cwd: Path, branch: str
) -> tuple[subprocess.CompletedProcess[str], dict[str, str]]:
    """Run the step's literal ``run`` block for ``branch`` in ``cwd``."""
    scratch = Path(tempfile.mkdtemp(prefix="contract-validation-step-"))
    bin_dir = scratch / "bin"
    bin_dir.mkdir()
    shim = bin_dir / "uv"
    shim.write_text(_UV_SHIM, encoding="utf-8")
    shim.chmod(shim.stat().st_mode | stat.S_IXUSR)
    outputs = scratch / "github_output"
    outputs.write_text("", encoding="utf-8")
    env = {k: v for k, v in os.environ.items() if k != "PYTHONPATH"}
    env.update(
        BRANCH=branch,
        GITHUB_OUTPUT=str(outputs),
        PATH=f"{bin_dir}{os.pathsep}{env['PATH']}",
        VALIDATION_TEST_PYTHON=sys.executable,
    )
    result = subprocess.run(
        [_BASH, "-c", _run_block()],
        cwd=cwd,
        env=env,
        capture_output=True,
        text=True,
        check=False,
    )
    written = dict(
        line.split("=", 1)
        for line in outputs.read_text(encoding="utf-8").splitlines()
        if "=" in line
    )
    return result, written


def _locked_core() -> tuple[int, ...]:
    block = UV_LOCK.read_text(encoding="utf-8").split(
        'name = "omnibase-core"\nversion = "', 1
    )[1]
    return tuple(int(part) for part in block.split('"', 1)[0].split("."))


def test_contract_binds_its_criterion_through_delivers() -> None:
    contract = yaml.safe_load(
        (REPO_ROOT / "contracts" / "OMN-20702.yaml").read_text(encoding="utf-8")
    )
    assert contract["delivers"] == ["AC4"]


def test_contract_validation_accepts_delivers_at_the_locked_core() -> None:
    result, outputs = _step_run(REPO_ROOT, "omn-20702-node-home-omniintelligence")
    assert result.returncode == 0, result.stdout + result.stderr
    assert outputs["ticket-id"] == "OMN-20702"
    assert outputs["validation-status"] == "passed"


def test_locked_core_ships_delivers() -> None:
    assert _locked_core() >= CORE_WITH_DELIVERS, _locked_core()

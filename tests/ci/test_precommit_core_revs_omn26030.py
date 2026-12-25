# SPDX-FileCopyrightText: 2025 OmniNode.ai Inc.
# SPDX-License-Identifier: MIT
"""OMN-26030: omnibase_core dev-merge hook revs read the newest tag, in step with the CI pin."""

from __future__ import annotations

from pathlib import Path

import pytest
import yaml

pytestmark = pytest.mark.unit

ROOT = Path(__file__).resolve().parents[2]
CORE_REPO = "https://github.com/OmniNode-ai/omnibase_core"
NEW_TAG = "dev-20261225020728-44d3884970d4"
# The commit prefix the tag names.
NEW_SHA = NEW_TAG.rsplit("-", 1)[1]
# The hard-coded-config guard stays on its base revision: the newer one reports 374
# findings in code this change does not touch.
HELD_HOOK = "check-hardcoded-model-config-compute"
HELD_TAG = "dev-20261221092308-c0b38edbe005"
OLD_TAG_PREFIXES = (
    "dev-20261029",
    "dev-20261103",
    "dev-20261111",
    "dev-20261119",
)


def _core_revs(*, held: bool = False) -> list[str]:
    config = yaml.safe_load((ROOT / ".pre-commit-config.yaml").read_text("utf-8"))
    return [
        str(r["rev"])
        for r in config["repos"]
        if r.get("repo") == CORE_REPO
        and any(h["id"] == HELD_HOOK for h in r["hooks"]) is held
    ]


def test_no_core_hook_rev_reads_an_old_dev_tag() -> None:
    stale = [rev for rev in _core_revs() if rev.startswith(OLD_TAG_PREFIXES)]
    assert stale == []


def test_every_core_hook_rev_reads_the_same_newest_tag() -> None:
    revs = _core_revs()
    assert revs
    assert set(revs) == {NEW_TAG}


def test_the_hardcoded_config_guard_keeps_one_revision_in_hook_and_ci() -> None:
    assert _core_revs(held=True) == [HELD_TAG]
    workflows = ROOT / ".github" / "workflows"
    reusable = (workflows / "hardcoded-model-config.yml").read_text("utf-8")
    ci = (workflows / "ci.yml").read_text("utf-8")
    short = HELD_TAG.rsplit("-", 1)[1]
    assert f"core_ref: {short}" in reusable
    assert f"omnibase_core@{short}" in ci


def test_ci_canonical_file_shape_pin_matches_the_hook_rev() -> None:
    workflow = (ROOT / ".github" / "workflows" / "ci.yml").read_text("utf-8")
    assert f"omnibase_core@{NEW_TAG}" in workflow


@pytest.mark.parametrize(
    "workflow_name",
    [
        "canonical-inference-gate.yml",
        "ci.yml",
        "imperative-contract-guard.yml",
        "url-authority-gate.yml",
        "validate-validator-requirements.yml",
    ],
)
def test_workflow_core_ref_is_the_commit_of_the_hook_rev(workflow_name: str) -> None:
    workflow = (ROOT / ".github" / "workflows" / workflow_name).read_text("utf-8")
    assert NEW_SHA in workflow

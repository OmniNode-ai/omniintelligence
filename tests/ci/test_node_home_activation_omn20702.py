# SPDX-FileCopyrightText: 2025 OmniNode.ai Inc.
# SPDX-License-Identifier: MIT
"""The node-home ratchet is activated in this repository (OMN-20702).

A new ONEX node directory or ``onex.nodes`` entry point outside omnimarket is
refused against the shrink-only ``.onex_ratchets/node_home_baseline.txt``. The
check is the omnibase_core ``--rules node-home`` group of the canonical-file-shape
node, run by the ``check-node-home`` hook and by the CI job.
"""

from __future__ import annotations

import re
from pathlib import Path

import pytest
import yaml

pytestmark = pytest.mark.unit

ROOT = Path(__file__).resolve().parents[2]
BASELINE = ROOT / ".onex_ratchets" / "node_home_baseline.txt"
CORE_REPO = "https://github.com/OmniNode-ai/omnibase_core"
RUNTIME = (
    "omnibase_core.nodes.node_canonical_file_shape_check_compute."
    "runtime_canonical_file_shape_check"
)


def _entries() -> list[str]:
    assert BASELINE.is_file(), "node_home_baseline.txt is missing"
    return [
        line
        for line in BASELINE.read_text().splitlines()
        if line and not line.startswith("#")
    ]


def _hook_revs() -> list[str]:
    config = yaml.safe_load((ROOT / ".pre-commit-config.yaml").read_text())
    return [
        repo["rev"]
        for repo in config["repos"]
        if repo["repo"] == CORE_REPO
        and any(hook["id"] == "check-node-home" for hook in repo.get("hooks", []))
    ]


def test_baseline_lists_only_existing_sorted_node_directories() -> None:
    entries = _entries()
    assert entries
    assert entries == sorted(set(entries))
    assert [e for e in entries if not (ROOT / e).is_dir()] == []


def test_baseline_covers_every_node_directory_in_the_tree() -> None:
    on_disk = sorted(
        str(p.parent.relative_to(ROOT))
        for p in ROOT.glob("src/*/nodes/*/contract.yaml")
    )
    assert set(on_disk) <= set(_entries())


def test_pre_commit_runs_check_node_home_from_omnibase_core() -> None:
    assert len(_hook_revs()) == 1


def test_ci_pin_equals_the_hook_rev() -> None:
    workflow = (ROOT / ".github/workflows/ci.yml").read_text()
    pins = re.findall(
        r"CANONICAL_FILE_SHAPE_CORE: .*omnibase_core@([0-9a-zA-Z.\-]+)", workflow
    )
    assert pins
    assert _hook_revs() == [pins[0]]


def test_ci_runs_node_home_against_the_merge_base_with_a_positive_control() -> None:
    workflow = (ROOT / ".github/workflows/ci.yml").read_text()
    assert f"{RUNTIME} --rules node-home --base" in workflow
    assert "POSITIVE CONTROL FAILED: planted" in workflow
    assert 'base="$(git merge-base "$base" HEAD)"' in workflow
    assert "no resolvable base revision" in workflow


def test_no_exception_mechanism_in_this_activation() -> None:
    workflow = (ROOT / ".github/workflows/ci.yml").read_text()
    config = (ROOT / ".pre-commit-config.yaml").read_text()
    for text in (workflow, config):
        assert "--prune-baseline" not in text
        assert "node-home --write-baseline" not in text

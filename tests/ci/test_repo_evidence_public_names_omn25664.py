# SPDX-FileCopyrightText: 2025 OmniNode.ai Inc.
# SPDX-License-Identifier: MIT
"""OMN-25664 AC4: the trigger migration's files name only public repositories.

The private-name list is not readable from this public repository or its hosted
runners, so this compares against the public names these files use, spelled here.
It flags any other ``omni*``, ``onex*`` or knowledge-base name, and any other
``OmniNode-ai/<repository>`` reference.

Limit: a private repository with none of those prefixes, written without the
organization, is not seen. The private-name grep in the criterion covers that and
runs where the list is readable.

Failure mode this catches: a later edit to one of these files names another
repository.
"""

from __future__ import annotations

import re
from pathlib import Path

import pytest

pytestmark = pytest.mark.unit

REPO_ROOT = Path(__file__).resolve().parents[2]

# Every file the OMN-25664 changes add or edit.
CHANGED_FILES = (
    ".github/workflows/call-repo-evidence-gate.yml",
    "contracts/OMN-25664.yaml",
    "tests/ci/test_repo_evidence_caller_omn20074.py",
    "tests/ci/test_repo_evidence_public_names_omn25664.py",
)

PUBLIC_REPOSITORIES = frozenset({"omnibase_core", "omniintelligence", "omnimarket"})
ORGANIZATION = frozenset({"omninode", "omninode-ai"})

_PREFIXED_NAME = re.compile(
    r"\b(?:omni|onex|knowledge[_-]base)[A-Za-z0-9_-]+", re.IGNORECASE
)
_ORGANIZATION_REFERENCE = re.compile(r"OmniNode-ai/([A-Za-z0-9_.-]+)", re.IGNORECASE)


def _unlisted_names(text: str) -> set[str]:
    prefixed = {name.lower() for name in _PREFIXED_NAME.findall(text)}
    referenced = {
        name.lower().rstrip(".") for name in _ORGANIZATION_REFERENCE.findall(text)
    }
    return (prefixed | referenced) - PUBLIC_REPOSITORIES - ORGANIZATION


@pytest.mark.parametrize("relative_path", CHANGED_FILES)
def test_changed_file_names_only_public_repositories(relative_path: str) -> None:
    text = (REPO_ROOT / relative_path).read_text(encoding="utf-8")
    assert _unlisted_names(text) == set()


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("see " + "onex" + "_synthetic_repo", "onex" + "_synthetic_repo"),
        ("uses: OmniNode-ai/" + "synthetic-repo/x.yml", "synthetic-repo"),
    ],
)
def test_unlisted_repository_name_is_reported(text: str, expected: str) -> None:
    assert _unlisted_names(text) == {expected}

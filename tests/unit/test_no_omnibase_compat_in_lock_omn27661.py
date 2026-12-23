# SPDX-FileCopyrightText: 2025 OmniNode.ai Inc.
# SPDX-License-Identifier: MIT
"""uv.lock must not carry omnibase-compat, which is retired into omnibase_core."""

from __future__ import annotations

import tomllib
from pathlib import Path

import pytest

pytestmark = pytest.mark.unit

_ROOT = Path(__file__).resolve().parents[2]


def _packages() -> list[dict]:
    return tomllib.loads((_ROOT / "uv.lock").read_text())["package"]


def test_lock_has_no_omnibase_compat_package() -> None:
    named = [p["name"] for p in _packages() if p["name"] == "omnibase-compat"]
    assert not named, f"omnibase-compat is locked as a package: {named}"


def test_no_locked_package_requires_omnibase_compat() -> None:
    requirers = [
        p["name"]
        for p in _packages()
        if any(d.get("name") == "omnibase-compat" for d in p.get("dependencies", []))
    ]
    assert not requirers, f"omnibase-compat is required by: {requirers}"

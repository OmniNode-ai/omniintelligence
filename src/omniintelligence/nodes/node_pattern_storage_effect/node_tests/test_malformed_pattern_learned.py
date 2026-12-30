# SPDX-FileCopyrightText: 2025 OmniNode.ai Inc.
# SPDX-License-Identifier: MIT

# Copyright (c) 2025 OmniNode Team
"""A malformed pattern-learned event writes no row and publishes no event.

The cases live once, in the runtime entry-point tests, and drive raw bytes
through ``create_dispatch_callback`` and the real dispatch engine. Importing the
class here makes pytest collect them under this node as well, so running the
node's own tests with ``-k malformed`` selects them instead of selecting nothing.

Related:
    - OMN-21047: a malformed pattern-learned event publishes no pattern-stored
      event and writes no row
"""

from __future__ import annotations

import pytest

from tests.unit.runtime.test_pattern_storage_entrypoint import (
    TestMalformedPatternLearnedWritesNothing,
)

pytestmark = pytest.mark.unit

__all__ = ["TestMalformedPatternLearnedWritesNothing"]

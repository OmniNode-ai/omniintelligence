# SPDX-FileCopyrightText: 2025 OmniNode.ai Inc.
# SPDX-License-Identifier: MIT

"""The session and result limits of the three pattern extractors (OMN-28749)."""

from datetime import UTC, datetime

import pytest

from omniintelligence.nodes.node_pattern_extraction_compute.handlers.handler_architecture_patterns import (
    extract_architecture_patterns,
)
from omniintelligence.nodes.node_pattern_extraction_compute.handlers.handler_error_patterns import (
    extract_error_patterns,
)
from omniintelligence.nodes.node_pattern_extraction_compute.handlers.handler_tool_patterns import (
    extract_tool_patterns,
)
from omniintelligence.nodes.node_pattern_extraction_compute.models.model_session_snapshot import (
    ModelSessionSnapshot,
)

pytestmark = pytest.mark.unit


def _session(
    name: str,
    errors: tuple[str, ...] = (),
    files: tuple[str, ...] = (),
    tools: tuple[str, ...] = (),
) -> ModelSessionSnapshot:
    return ModelSessionSnapshot(
        session_id=name,
        working_directory="/work",
        started_at=datetime(2026, 1, 1, tzinfo=UTC),
        errors_encountered=errors,
        files_accessed=files,
        tools_used=tools,
        outcome="failure",
    )


def _count(results: list, pattern_type: str) -> int:
    return sum(result["pattern_type"] == pattern_type for result in results)


def test_error_min_distinct_sessions() -> None:
    once = [_session("one", errors=("disk full", "disk full", "disk full"))]
    again = [*once, _session("two", errors=("disk full",))]
    assert _count(extract_error_patterns(once), "error_sequence") == 0
    assert _count(extract_error_patterns(again), "error_sequence") == 1


def test_architecture_min_distinct_sessions() -> None:
    files = ("pkg/web/a.py", "pkg/web/b.py", "pkg/web/c.py")
    once = [_session("one", files=files)]
    again = [*once, _session("two", files=files)]
    assert _count(extract_architecture_patterns(once), "layer_pattern") == 0
    assert _count(extract_architecture_patterns(again), "layer_pattern") == 2


def test_tool_min_distinct_sessions() -> None:
    tools = ("Grep", "Write") * 6
    once = [_session("one", files=("a.py",), tools=tools)]
    again = [*once, _session("two", files=("a.py",), tools=tools)]
    assert extract_tool_patterns(once, min_confidence=0.1) == []
    found = extract_tool_patterns(again, min_confidence=0.1)
    assert _count(found, "tool_sequence") > 0
    assert _count(found, "tool_preference") == 2
    assert _count(found, "success_rate") == 2


def test_error_max_results_per_type() -> None:
    errors = tuple(f"error {n}" for n in range(8))
    files = tuple(f"file{n}.py" for n in range(8))
    both = [_session(name, errors=errors, files=files) for name in ("one", "two")]
    found = extract_error_patterns(both, max_results_per_type=2)
    assert _count(found, "error_sequence") == 2
    assert _count(found, "error_prone_file") == 2


def test_architecture_max_results_per_type() -> None:
    files = tuple(f"part{n}/{half}/x.py" for n in range(6) for half in ("l", "r"))
    both = [_session(name, files=files) for name in ("one", "two")]
    found = extract_architecture_patterns(both, max_results_per_type=2)
    assert _count(found, "module_boundary") == 2
    assert _count(found, "layer_pattern") == 2


def test_tool_max_results_per_type() -> None:
    tools = tuple(f"tool{n}" for n in range(6))
    both = [_session(name, files=("a.py",), tools=tools) for name in ("one", "two")]
    found = extract_tool_patterns(both, min_confidence=0.1, max_results_per_type=2)
    assert _count(found, "tool_sequence") == 2
    assert _count(found, "tool_preference") == 2
    assert _count(found, "success_rate") == 2


def test_error_sequence_names_no_sessions() -> None:
    """The session field of an error text stays empty, as before."""
    both = [_session(name, errors=("disk full",)) for name in ("one", "two")]
    found = extract_error_patterns(both, min_confidence=0.1)
    texts = [r for r in found if r["pattern_type"] == "error_sequence"]
    assert [r["evidence_session_ids"] for r in texts] == [()]


def test_module_boundary_min_distinct_sessions() -> None:
    files = ("pkg/web/a.py", "pkg/db/b.py")
    once = [_session("one", files=files)]
    both = [*once, _session("two", files=files)]
    once_results = extract_architecture_patterns(once, min_occurrences=1)
    both_results = extract_architecture_patterns(both, min_occurrences=1)
    assert _count(once_results, "module_boundary") == 0
    assert _count(both_results, "module_boundary") == 1


def test_tool_preference_min_distinct_sessions() -> None:
    both = [
        _session("one", files=("a.py",), tools=("Grep",)),
        _session("two", files=("a.py",), tools=("Grep",)),
    ]
    found = extract_tool_patterns(both, min_confidence=0.1)
    restricted = extract_tool_patterns(
        both, min_confidence=0.1, min_distinct_sessions=3
    )
    assert _count(found, "tool_preference") == 1
    assert _count(restricted, "tool_preference") == 0


def test_max_results_per_type_keeps_the_most_confident() -> None:
    failing_often = [
        _session(f"often-fail-{n}", errors=("boom",), files=("often.py",))
        for n in range(3)
    ]
    successful_often = [
        _session(f"often-success-{n}", files=("often.py",)).model_copy(
            update={"outcome": "success"}
        )
        for n in range(5)
    ]
    failing_rare = [
        _session(f"rare-fail-{n}", errors=("boom",), files=("rare.py",))
        for n in range(2)
    ]
    error_sessions = [*failing_often, *successful_often, *failing_rare]
    error_results = extract_error_patterns(
        error_sessions, max_results_per_type=1, min_confidence=0.1
    )
    error_prone = [
        result
        for result in error_results
        if result["pattern_type"] == "error_prone_file"
    ]
    assert len(error_prone) == 1
    assert error_prone[0]["affected_files"] == ("rare.py",)

    tool_sessions = [
        _session("one", tools=("Early",)),
        _session("two", tools=("Early",)),
        _session("three", tools=("Late",)),
        _session("four", tools=("Late",)),
        _session("five", tools=("Late",)),
    ]
    tool_results = extract_tool_patterns(
        tool_sessions, max_results_per_type=1, min_confidence=0.05
    )
    success_rates = [
        result for result in tool_results if result["pattern_type"] == "success_rate"
    ]
    assert len(success_rates) == 1
    assert success_rates[0]["tools"] == ("Late",)

    architecture_sessions = [
        _session(f"top-{n}", files=("top/sub/x.py",)) for n in range(1, 6)
    ] + [_session(f"other-{n}", files=("other/y.py",)) for n in range(6, 8)]
    architecture_results = extract_architecture_patterns(
        architecture_sessions, max_results_per_type=2, min_confidence=0.1
    )
    layer_prefixes = {
        result["directory_prefix"]
        for result in architecture_results
        if result["pattern_type"] == "layer_pattern"
    }
    assert layer_prefixes == {"top", "top/sub"}

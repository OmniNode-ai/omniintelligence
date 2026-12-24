# SPDX-FileCopyrightText: 2025 OmniNode.ai Inc.
# SPDX-License-Identifier: MIT
"""A draft pull request runs no test and no required check reads green on it (OMN-26815).

Ruling 2026-12-23T22:47:09Z: "You need to make sure that is the policy on all
repositories." This one file is the rule and its ratchet: a new workflow or job
that would run on a draft fails here.

* A job that produces a required context may not be skipped: GitHub counts a
  skipped required check as passed, and the required-check skip guard refuses a
  job-level condition on it. It runs on a draft and its first step fails at once::

      - name: Refuse a draft
        id: draft-refusal
        if: github.event.pull_request.draft
        run: |
          echo "::error::Draft: mark it ready for review to run the tests."
          exit 1

* A workflow that starts on ``pull_request`` or ``pull_request_target`` lists the
  types ``ready_for_review`` (marking ready runs it once on that head) and
  ``converted_to_draft`` (its concurrency group then cancels what is waiting).
* Each of its jobs is skipped on a draft, by
  ``if: ${{ !github.event.pull_request.draft }}`` (joined to any condition it
  already has) or because it needs a job that is. A skipped job takes no runner.
  A ``push``, ``merge_group`` or scheduled run has no pull request, so the
  condition is true there.
* ``STILL_RUNS_ON_A_DRAFT`` names the required contexts that are calls to another
  repository's reusable workflow and so cannot refuse yet.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path

import pytest
import yaml

pytestmark = pytest.mark.unit

REPO_ROOT = Path(__file__).resolve().parents[2]
DRAFT_CONDITION = "!github.event.pull_request.draft"
# The whole `if:` of a job whose only reason to skip is a draft.
DRAFT_IF = f"${{{{ {DRAFT_CONDITION} }}}}"
REFUSAL_STEP_ID = "draft-refusal"
REFUSAL_STEP_IF = "github.event.pull_request.draft"
PULL_REQUEST_EVENTS = ("pull_request", "pull_request_target")
DEFAULT_TYPES = ("opened", "synchronize", "reopened")
NEEDED_TYPES = ("ready_for_review", "converted_to_draft")
# The required contexts of dev (read 2026-12-24) and of .github/required-checks.yaml.
REQUIRED_CHECK_NAMES = frozenset(
    {
        "CI Summary",
        "Canonical Inference Gate",
        "Check architecture handshake",
        "CodeQL / CodeQL Analysis (python)",
        "Dep Provenance Gate",
        "Enforce validator-requirements.yaml (OMN-13291)",
        "Stale TODO Gate",
        "URL Authority Gate",
        "Workflow Script Reference Gate",
        "call-reject-skip-token / scan / reject-skip-gate-token",
        "contract-validation",
        "imperative-contract-guard / Imperative Contract Guard",
        "kb-doc-gate / kb-doc-gate",
        "main-target-guard",
        "pr-title / check-title",
        "pypi-pin-resolvability",
        "receipt-honesty",
    }
)

# Required contexts that are calls to another repository's reusable workflow: they
# have no step of their own, and the required-check skip guard refuses a condition
# on the call, so they still run on a draft. The list only shrinks.
STILL_RUNS_ON_A_DRAFT: frozenset[str] = frozenset(
    {
        "CodeQL",
        "call-reject-skip-token",
        "imperative-contract-guard",
        "kb-doc-gate",
        "public-repo-hygiene",
        "repo-evidence",
    }
)

_DRAFT_NAME = re.compile(
    r"^\$\{\{ github\.event\.pull_request\.draft && '[^']*' \|\| '([^']*)' \}\}$"
)
# The status functions that let a job run although a job it needs was skipped.
_RUNS_PAST_A_SKIP = re.compile(r"\b(always|cancelled|failure)\(\)")


def draft_name(name: str) -> str:
    return (
        f"${{{{ github.event.pull_request.draft && '{name} (draft, not run)' "
        f"|| '{name}' }}}}"
    )


def ready_name(name: str) -> str:
    """The check name a job reports when the pull request is not a draft."""
    match = _DRAFT_NAME.match(name)
    return match.group(1) if match else name


def _pairs(node: yaml.Node | None) -> dict[str, tuple[yaml.Node, yaml.Node]]:
    if not isinstance(node, yaml.MappingNode):
        return {}
    return {key.value: (key, value) for key, value in node.value}


def _text_of(pairs: dict[str, tuple[yaml.Node, yaml.Node]], key: str) -> str:
    found = pairs.get(key)
    if found and isinstance(found[1], yaml.ScalarNode):
        return str(found[1].value)
    return ""


def _expression(condition: str) -> str:
    condition = " ".join(condition.split())
    if condition.startswith("${{") and condition.endswith("}}"):
        condition = condition[3:-2].strip()
    return condition


def _conjuncts(expression: str) -> list[str]:
    """The top-level ``&&`` terms; empty when a top-level ``||`` joins them."""
    parts, depth, quoted, start = [], 0, False, 0
    for index, char in enumerate(expression):
        if char == "'":
            quoted = not quoted
        if quoted:
            continue
        depth += {"(": 1, ")": -1}.get(char, 0)
        if depth == 0 and expression[index : index + 2] == "||":
            return []
        if depth == 0 and expression[index : index + 2] == "&&":
            parts.append(expression[start:index].strip())
            start = index + 2
    parts.append(expression[start:].strip())
    return parts


@dataclass
class Job:
    job_id: str
    key: yaml.Node
    body: yaml.MappingNode
    fields: dict[str, tuple[yaml.Node, yaml.Node]]
    condition: str
    needs: tuple[str, ...]
    refuses: bool

    @property
    def name(self) -> str:
        return ready_name(_text_of(self.fields, "name")) or self.job_id


def _jobs(document: yaml.Node | None) -> dict[str, Job]:
    jobs: dict[str, Job] = {}
    for job_id, (key, body) in _pairs(
        _pairs(document).get("jobs", (None, None))[1]
    ).items():
        fields = _pairs(body)
        needs_node = fields.get("needs", (None, None))[1]
        if isinstance(needs_node, yaml.SequenceNode):
            needs = tuple(item.value for item in needs_node.value)
        else:
            needs = (needs_node.value,) if needs_node is not None else ()
        steps_node = fields.get("steps", (None, None))[1]
        steps = steps_node.value if isinstance(steps_node, yaml.SequenceNode) else []
        refuses = bool(steps) and (
            _text_of(_pairs(steps[0]), "id") == REFUSAL_STEP_ID
            and _expression(_text_of(_pairs(steps[0]), "if")) == REFUSAL_STEP_IF
        )
        condition = _expression(_text_of(fields, "if"))
        jobs[job_id] = Job(job_id, key, body, fields, condition, needs, refuses)
    return jobs


def _skipped_on_a_draft(job_id: str, jobs: dict[str, Job]) -> bool:
    job = jobs.get(job_id)
    if job is None or job.refuses:
        return False
    if DRAFT_CONDITION in _conjuncts(job.condition):
        return True
    return not _RUNS_PAST_A_SKIP.search(job.condition) and any(
        (needed in jobs and jobs[needed].refuses) or _skipped_on_a_draft(needed, jobs)
        for needed in job.needs
    )


def _pull_request_triggers(
    document: yaml.Node | None,
) -> list[tuple[str, yaml.Node, yaml.Node | None, list[str]]]:
    """``(event, key, value, types)`` for each pull request trigger to hold."""
    on = _pairs(document).get("on", (None, None))[1]
    if on is None:
        return []
    if not isinstance(on, yaml.MappingNode):
        names = on.value if isinstance(on, yaml.SequenceNode) else [on]
        return [
            (item.value, item, None, list(DEFAULT_TYPES))
            for item in names
            if item.value in PULL_REQUEST_EVENTS
        ]
    triggers = []
    for event, (key, value) in _pairs(on).items():
        if event not in PULL_REQUEST_EVENTS:
            continue
        declared = _pairs(value).get("types", (None, None))[1]
        if isinstance(declared, yaml.SequenceNode):
            types = [item.value for item in declared.value]
        elif declared is not None:
            types = [declared.value]
        else:
            types = list(DEFAULT_TYPES)
        # A closed pull request run is the merge's own, never a draft's.
        if types != ["closed"]:
            triggers.append((event, key, value, types))
    return triggers


def _workflows(root: Path) -> list[Path]:
    return sorted((root / ".github" / "workflows").glob("*.y*ml"))


def _compose(path: Path) -> yaml.Node | None:
    return yaml.compose(path.read_text(encoding="utf-8"), Loader=yaml.SafeLoader)


def _later_conditions(job: Job) -> list[str]:
    steps = job.fields.get("steps", (None, None))[1]
    later = steps.value[1:] if isinstance(steps, yaml.SequenceNode) else []
    return [_text_of(_pairs(step), "if") for step in later]


def check(root: Path, required: frozenset[str] = REQUIRED_CHECK_NAMES) -> list[str]:
    findings: list[str] = []
    refusing = 0
    for path in _workflows(root):
        document = _compose(path)
        jobs = _jobs(document)
        refusing += sum(job.refuses for job in jobs.values())
        triggers = _pull_request_triggers(document)
        if not triggers:
            continue
        for event, _, _, types in triggers:
            findings += [
                f"{path.name}: {event} types lack {needed}"
                for needed in NEEDED_TYPES
                if needed not in types
            ]
        for job_id, job in jobs.items():
            where = f"{path.name}: job {job_id}"
            if "uses" in job.fields and job.name in STILL_RUNS_ON_A_DRAFT:
                continue
            if job.name in required and "uses" not in job.fields and not job.refuses:
                findings.append(
                    f"{where}: required job '{job.name}' must run on a draft and refuse "
                    "it at its first step; a skipped required check counts as passed"
                )
                continue
            if job.refuses:
                findings += [
                    f"{where}: step {index} runs after the refusal on a draft"
                    for index, text in enumerate(_later_conditions(job), start=2)
                    if _RUNS_PAST_A_SKIP.search(text) and DRAFT_CONDITION not in text
                ]
                if job.needs and "always()" not in job.condition:
                    findings.append(f"{where} refuses drafts but can itself be skipped")
                continue
            if not _skipped_on_a_draft(job_id, jobs):
                findings.append(f"{where} runs on a draft")
    if not refusing:
        findings.append(f"no job holds the {REFUSAL_STEP_ID} step")
    return findings


# --- the ratchet -------------------------------------------------------------

GATE = """\
name: CI
on:
  pull_request:
    types: [opened, synchronize, reopened, ready_for_review, converted_to_draft]
jobs:
  summary:
    name: CI Summary
    runs-on: fleet
    steps:
      - id: draft-refusal
        if: github.event.pull_request.draft
        run: exit 1
"""


def _repo(tmp_path: Path, **workflows: str) -> Path:
    directory = tmp_path / ".github" / "workflows"
    directory.mkdir(parents=True)
    for name, body in {"ci": GATE, **workflows}.items():
        (directory / f"{name}.yml").write_text(body, encoding="utf-8")
    return tmp_path


def _findings(root: Path) -> str:
    return "\n".join(check(root))


def test_this_repository_follows_the_rule() -> None:
    assert check(REPO_ROOT) == []


def test_a_new_pull_request_workflow_without_the_rule_is_refused(
    tmp_path: Path,
) -> None:
    root = _repo(
        tmp_path,
        new="on:\n  pull_request: {}\njobs:\n  lint:\n    runs-on: fleet\n",
    )
    findings = _findings(root)
    assert "new.yml: pull_request types lack ready_for_review" in findings
    assert "new.yml: pull_request types lack converted_to_draft" in findings
    assert "new.yml: job lint runs on a draft" in findings


def test_a_job_skipped_with_its_dependency_needs_no_line_of_its_own(
    tmp_path: Path,
) -> None:
    body = (
        "on:\n  pull_request:\n"
        "    types: [opened, ready_for_review, converted_to_draft]\n"
        "jobs:\n"
        f"  first:\n    if: ${{{{ {DRAFT_CONDITION} }}}}\n    runs-on: fleet\n"
        "  second:\n    needs: first\n    if: needs.first.outputs.x == 'y'\n"
        "    runs-on: fleet\n"
        "  third:\n    needs: first\n    if: always()\n    runs-on: fleet\n"
    )
    findings = check(_repo(tmp_path, new=body))
    assert findings == ["new.yml: job third runs on a draft"]


@pytest.mark.parametrize(
    "condition",
    [
        f"{DRAFT_CONDITION} || github.event_name == 'push'",
        f"always() && ({DRAFT_CONDITION} || true)",
    ],
)
def test_a_draft_condition_that_does_not_hold_the_job_is_refused(
    tmp_path: Path, condition: str
) -> None:
    body = (
        "on:\n  pull_request:\n"
        "    types: [opened, ready_for_review, converted_to_draft]\n"
        f"jobs:\n  lint:\n    if: >-\n      ${{{{ {condition} }}}}\n"
        "    runs-on: fleet\n"
    )
    assert check(_repo(tmp_path, new=body)) == ["new.yml: job lint runs on a draft"]


def test_a_required_job_runs_on_a_draft_and_refuses_it(tmp_path: Path) -> None:
    body = (
        "on:\n  pull_request:\n"
        "    types: [opened, ready_for_review, converted_to_draft]\n"
        f"jobs:\n  crlf-gate:\n    name: CRLF Gate\n"
        f"    if: ${{{{ {DRAFT_CONDITION} }}}}\n    runs-on: fleet\n"
    )
    findings = check(_repo(tmp_path, new=body), frozenset({"CRLF Gate"}))
    assert len(findings) == 1
    assert "must run on a draft and refuse it" in findings[0]


def test_the_ready_name_of_a_draft_named_job_is_the_registered_context() -> None:
    expression = (
        "${{ github.event.pull_request.draft && 'CRLF Gate (draft, not run)' "
        "|| 'CRLF Gate' }}"
    )
    assert ready_name(expression) == "CRLF Gate"
    assert ready_name("Plain") == "Plain"


def test_a_repository_without_a_refusing_job_is_refused(tmp_path: Path) -> None:
    directory = tmp_path / ".github" / "workflows"
    directory.mkdir(parents=True)
    assert check(tmp_path) == ["no job holds the draft-refusal step"]

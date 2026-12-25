# SPDX-FileCopyrightText: 2025 OmniNode.ai Inc.
# SPDX-License-Identifier: MIT

"""Check that CI intelligence steps resolve to runnable modules."""

import ast
import importlib.util
from pathlib import Path

import pytest
import yaml


def _load_yaml_mapping(path: Path) -> dict[str, object]:
    loaded: object = yaml.safe_load(path.read_text(encoding="utf-8"))
    assert isinstance(loaded, dict), f"Expected a YAML mapping in {path}"
    return loaded


def _extract_omnibase_module_targets(command: str) -> list[str]:
    tokens: list[str] = command.split()
    targets: list[str] = []
    index: int = 0
    while index < len(tokens):
        token: str = tokens[index]
        if token == "-m" and index + 1 < len(tokens):
            candidate: str = tokens[index + 1]
            if candidate.startswith("omnibase_core."):
                targets.append(candidate)
            index += 2
            continue
        if token.startswith("-m") and len(token) > 2:
            candidate = token[2:]
            if candidate.startswith("omnibase_core."):
                targets.append(candidate)
        index += 1
    return targets


def _find_ci_step_run(ci_data: dict[str, object], step_name: str) -> str | None:
    jobs: object = ci_data.get("jobs")
    if not isinstance(jobs, dict):
        return None
    for job in jobs.values():
        if not isinstance(job, dict):
            continue
        steps: object = job.get("steps")
        if not isinstance(steps, list):
            continue
        for step in steps:
            if not isinstance(step, dict):
                continue
            if step.get("name") == step_name:
                run: object = step.get("run")
                if isinstance(run, str):
                    return run
                return None
    return None


def _find_hook_entry(pre_commit_data: dict[str, object], hook_id: str) -> str | None:
    repos: object = pre_commit_data.get("repos")
    if not isinstance(repos, list):
        return None
    for repo in repos:
        if not isinstance(repo, dict):
            continue
        hooks: object = repo.get("hooks")
        if not isinstance(hooks, list):
            continue
        for hook in hooks:
            if not isinstance(hook, dict):
                continue
            if hook.get("id") == hook_id:
                entry: object = hook.get("entry")
                if isinstance(entry, str):
                    return entry
                return None
    return None


def _is_main_guard(node: ast.If) -> bool:
    test: ast.expr = node.test
    if not isinstance(test, ast.Compare):
        return False
    if len(test.ops) != 1 or not isinstance(test.ops[0], ast.Eq):
        return False
    if len(test.comparators) != 1:
        return False
    left: ast.expr = test.left
    comparator: ast.expr = test.comparators[0]
    return (
        isinstance(left, ast.Name)
        and left.id == "__name__"
        and isinstance(comparator, ast.Constant)
        and comparator.value == "__main__"
    )


def _has_main_guard(tree: ast.Module) -> bool:
    return any(isinstance(node, ast.If) and _is_main_guard(node) for node in tree.body)


def _assert_module_has_main_guard(module: str) -> None:
    try:
        spec = importlib.util.find_spec(module)
    except ModuleNotFoundError:
        pytest.fail(f"Module {module} is not importable: parent package is missing")
    assert spec is not None, (
        f"Module {module} is not importable via importlib.util.find_spec"
    )
    origin: str | None = spec.origin
    assert origin is not None, f"Module {module} has no origin file"
    module_path: Path = Path(origin)
    assert module_path.is_file(), (
        f"Module {module} does not resolve to a file: {module_path}"
    )
    tree: ast.Module = ast.parse(
        module_path.read_text(encoding="utf-8"), filename=str(module_path)
    )
    assert _has_main_guard(tree), (
        f"Module {module} ({module_path}) has no module-level "
        "if __name__ == '__main__' block"
    )


@pytest.mark.unit
def test_intelligence_steps_run() -> None:
    repo_root: Path = Path(__file__).resolve().parents[2]
    ci_path: Path = repo_root / ".github" / "workflows" / "ci.yml"
    pre_commit_path: Path = repo_root / ".pre-commit-config.yaml"

    assert ci_path.is_file(), f"CI workflow not found: {ci_path}"
    assert pre_commit_path.is_file(), f"Pre-commit config not found: {pre_commit_path}"

    ci_data: dict[str, object] = _load_yaml_mapping(ci_path)
    pre_commit_data: dict[str, object] = _load_yaml_mapping(pre_commit_path)

    step_run: str | None = _find_ci_step_run(ci_data, "Run I/O audit (node purity)")
    assert step_run is not None, (
        "CI step 'Run I/O audit (node purity)' not found in .github/workflows/ci.yml"
    )

    hook_entry: str | None = _find_hook_entry(pre_commit_data, "normalization-symmetry")
    assert hook_entry is not None, (
        "Pre-commit hook 'normalization-symmetry' not found in .pre-commit-config.yaml"
    )

    step_targets: list[str] = _extract_omnibase_module_targets(step_run)
    hook_targets: list[str] = _extract_omnibase_module_targets(hook_entry)

    assert len(step_targets) == 1, (
        "Expected exactly one omnibase_core -m target in CI step "
        f"'Run I/O audit (node purity)', found {step_targets}"
    )
    assert len(hook_targets) == 1, (
        "Expected exactly one omnibase_core -m target in pre-commit hook "
        f"'normalization-symmetry', found {hook_targets}"
    )

    targets: list[str] = [*step_targets, *hook_targets]
    for module in targets:
        _assert_module_has_main_guard(module)

# SPDX-FileCopyrightText: 2025 OmniNode.ai Inc.
# SPDX-License-Identifier: MIT

"""Unit tests for the Calibration CLI entry point.

Reference: OMN-6172 (epic OMN-6164)
"""

from __future__ import annotations

from pathlib import Path

import pytest

from omniintelligence.review_pairing.cli_calibration import build_parser


@pytest.mark.unit
class TestCLIParser:
    def test_basic_args(self) -> None:
        parser = build_parser()
        args = parser.parse_args(
            [
                "--file",
                "plan.md",
                "--ground-truth",
                "codex",
                "--challenger",
                "deepseek-r1",
            ]
        )
        assert args.file == Path("plan.md")
        assert args.ground_truth == "codex"
        assert args.challengers == ["deepseek-r1"]

    def test_multiple_challengers(self) -> None:
        parser = build_parser()
        args = parser.parse_args(
            [
                "--file",
                "plan.md",
                "--challenger",
                "deepseek-r1",
                "--challenger",
                "qwen3-coder",
            ]
        )
        assert args.challengers == ["deepseek-r1", "qwen3-coder"]

    def test_default_ground_truth(self) -> None:
        parser = build_parser()
        args = parser.parse_args(
            [
                "--file",
                "plan.md",
                "--challenger",
                "deepseek-r1",
            ]
        )
        assert args.ground_truth == "codex"

    def test_persist_flag(self) -> None:
        parser = build_parser()
        args = parser.parse_args(
            [
                "--file",
                "plan.md",
                "--challenger",
                "deepseek-r1",
                "--persist",
            ]
        )
        assert args.persist is True

    def test_no_embedding_flag(self) -> None:
        parser = build_parser()
        args = parser.parse_args(
            [
                "--file",
                "plan.md",
                "--challenger",
                "deepseek-r1",
                "--no-embedding",
            ]
        )
        assert args.no_embedding is True

    def test_output_path(self) -> None:
        parser = build_parser()
        args = parser.parse_args(
            [
                "--file",
                "plan.md",
                "--challenger",
                "deepseek-r1",
                "--output",
                "results.json",
            ]
        )
        assert args.output == Path("results.json")

    def test_r1r6_findings_flag(self) -> None:
        parser = build_parser()
        args = parser.parse_args(
            [
                "--file",
                "plan.md",
                "--challenger",
                "deepseek-r1",
                "--r1r6-findings",
                "review_result.json",
            ]
        )
        assert args.r1r6_findings == Path("review_result.json")

    def test_similarity_threshold(self) -> None:
        parser = build_parser()
        args = parser.parse_args(
            [
                "--file",
                "plan.md",
                "--challenger",
                "deepseek-r1",
                "--similarity-threshold",
                "0.8",
            ]
        )
        assert args.similarity_threshold == 0.8

    def test_dry_run_fewshot(self) -> None:
        parser = build_parser()
        args = parser.parse_args(
            [
                "--file",
                "plan.md",
                "--challenger",
                "deepseek-r1",
                "--dry-run-fewshot",
            ]
        )
        assert args.dry_run_fewshot is True

    def test_missing_required_args(self) -> None:
        parser = build_parser()
        with pytest.raises(SystemExit):
            parser.parse_args([])

    def test_missing_challenger(self) -> None:
        parser = build_parser()
        with pytest.raises(SystemExit):
            parser.parse_args(["--file", "plan.md"])

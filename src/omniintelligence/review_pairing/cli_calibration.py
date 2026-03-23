# SPDX-FileCopyrightText: 2025 OmniNode.ai Inc.
# SPDX-License-Identifier: MIT

"""CLI entry point for the Review Calibration Loop.

Run with:
    uv run python -m omniintelligence.review_pairing.cli_calibration \\
        --file plan.md --ground-truth codex --challenger deepseek-r1

Reference: OMN-6172 (epic OMN-6164)
"""

from __future__ import annotations

import argparse
import asyncio
import hashlib
import json
import logging
import os
import sys
from pathlib import Path

from omniintelligence.review_pairing.alignment_engine import FindingAlignmentEngine
from omniintelligence.review_pairing.calibration_orchestrator import (
    CalibrationOrchestrator,
)
from omniintelligence.review_pairing.calibration_scorer import CalibrationScorer
from omniintelligence.review_pairing.models_calibration import (
    CalibrationConfig,
    CalibrationOrchestrationResult,
    CalibrationRunCompletedEvent,
)
from omniintelligence.review_pairing.topics import ReviewPairingTopic

logger = logging.getLogger(__name__)


def build_parser() -> argparse.ArgumentParser:
    """Build the CLI argument parser."""
    parser = argparse.ArgumentParser(
        description="Review Calibration Loop - compare reviewer models against ground truth",
    )
    parser.add_argument(
        "--file",
        required=True,
        type=Path,
        help="Path to the plan/document to review",
    )
    parser.add_argument(
        "--ground-truth",
        default="codex",
        help="Model key for ground truth (default: codex)",
    )
    parser.add_argument(
        "--challenger",
        action="append",
        required=True,
        dest="challengers",
        help="Model key for challenger (repeatable)",
    )
    parser.add_argument(
        "--r1r6-findings",
        type=Path,
        default=None,
        help="Optional JSON file with R1-R6 findings to include as challenger",
    )
    parser.add_argument(
        "--output",
        type=Path,
        default=None,
        help="Write JSON output to file (default: stdout)",
    )
    parser.add_argument(
        "--persist",
        action="store_true",
        default=False,
        help="Save results to PostgreSQL",
    )
    parser.add_argument(
        "--no-embedding",
        action="store_true",
        default=False,
        help="Force string-based alignment (skip embedding endpoint)",
    )
    parser.add_argument(
        "--similarity-threshold",
        type=float,
        default=0.7,
        help="Minimum similarity score for alignment (default: 0.7)",
    )
    parser.add_argument(
        "--dry-run-fewshot",
        action="store_true",
        default=False,
        help="Extract and display few-shot examples without modifying prompt",
    )
    return parser


def _print_summary(result: CalibrationOrchestrationResult) -> None:
    """Print human-readable summary to stderr."""
    if not result.success:
        print(f"CALIBRATION FAILED: {result.error}", file=sys.stderr)
        return

    print(
        f"\nGround truth: {len(result.ground_truth_findings)} findings\n",
        file=sys.stderr,
    )

    header = f"{'Model':<20} {'Precision':>10} {'Recall':>8} {'F1':>8} {'Noise':>8}"
    print(header, file=sys.stderr)
    print("-" * len(header), file=sys.stderr)

    for cr in result.challenger_results:
        if cr.metrics is not None:
            m = cr.metrics
            print(
                f"{cr.challenger_model:<20} {m.precision:>10.3f} {m.recall:>8.3f} "
                f"{m.f1_score:>8.3f} {m.noise_ratio:>8.3f}",
                file=sys.stderr,
            )
        else:
            print(
                f"{cr.challenger_model:<20} {'FAILED':>10} {'-':>8} {'-':>8} {'-':>8}",
                file=sys.stderr,
            )

    print(file=sys.stderr)


async def _persist_results(
    result: CalibrationOrchestrationResult,
    content_hash: str,
) -> None:
    """Persist calibration results to PostgreSQL."""
    db_url = os.environ.get("OMNIBASE_INFRA_DB_URL")
    if not db_url:
        logger.error("OMNIBASE_INFRA_DB_URL not set, cannot persist")
        return

    try:
        import asyncpg

        conn = await asyncpg.connect(db_url)
    except Exception:
        logger.exception("Failed to connect to database")
        return

    try:
        from omniintelligence.review_pairing.calibration_persistence import (
            CalibrationPersistence,
        )

        persistence = CalibrationPersistence(db_conn=conn)

        for cr in result.challenger_results:
            if cr.metrics is None:
                continue

            async with conn.transaction():
                await persistence.save_run(cr, content_hash)
                new_score = await persistence.update_model_score(
                    cr.challenger_model,
                    cr.ground_truth_model,
                    cr.metrics.f1_score,
                )

                event = CalibrationRunCompletedEvent(
                    run_id=cr.run_id,
                    ground_truth_model=cr.ground_truth_model,
                    challenger_model=cr.challenger_model,
                    true_positives=cr.metrics.true_positives,
                    false_positives=cr.metrics.false_positives,
                    false_negatives=cr.metrics.false_negatives,
                    precision=cr.metrics.precision,
                    recall=cr.metrics.recall,
                    f1_score=cr.metrics.f1_score,
                    noise_ratio=cr.metrics.noise_ratio,
                    ground_truth_count=cr.metrics.true_positives
                    + cr.metrics.false_negatives,
                    challenger_count=cr.metrics.true_positives
                    + cr.metrics.false_positives,
                    prompt_version=cr.prompt_version,
                    agreement_f1_ema=new_score,
                    calibration_run_count=0,
                    created_at=cr.created_at,
                )

                await persistence.enqueue_event(
                    topic=ReviewPairingTopic.CALIBRATION_RUN_COMPLETED,
                    key=cr.challenger_model,
                    payload=event.model_dump(mode="json"),
                )

        logger.info("Persisted calibration results successfully")
    except Exception:
        logger.exception("Failed to persist calibration results")
    finally:
        await conn.close()


async def _main(args: argparse.Namespace) -> int:
    """Main async entry point."""
    if not args.file.exists():
        print(f"Error: file not found: {args.file}", file=sys.stderr)
        return 1

    content = args.file.read_text()
    content_hash = hashlib.sha256(content.encode()).hexdigest()[:16]

    embedding_client = None
    if not args.no_embedding:
        try:
            from omniintelligence.clients.embedding_client_local_openai import (
                EmbeddingClientLocalOpenAI,
            )

            embedding_url = os.environ.get(
                "LLM_EMBEDDING_URL", "http://192.168.86.200:8100"
            )
            embedding_client = EmbeddingClientLocalOpenAI(base_url=embedding_url)
        except Exception:
            logger.warning("Embedding client unavailable, using Jaccard fallback")

    config = CalibrationConfig(
        ground_truth_model=args.ground_truth,
        challenger_models=args.challengers,
        similarity_threshold=args.similarity_threshold,
    )

    engine = FindingAlignmentEngine(
        similarity_threshold=config.similarity_threshold,
        embedding_client=embedding_client,
    )
    scorer = CalibrationScorer()

    adapter_dispatch = _build_adapter_dispatch(config)

    orchestrator = CalibrationOrchestrator(
        config=config,
        alignment_engine=engine,
        scorer=scorer,
        adapter_dispatch=adapter_dispatch,
    )

    result = await orchestrator.run(content)

    _print_summary(result)

    output_data = result.model_dump(mode="json")
    output_json = json.dumps(output_data, indent=2, default=str)

    if args.output:
        args.output.write_text(output_json)
    else:
        print(output_json)

    if args.persist:
        if not os.environ.get("OMNIBASE_INFRA_DB_URL"):
            print(
                "Error: --persist requires OMNIBASE_INFRA_DB_URL in env",
                file=sys.stderr,
            )
            return 1
        await _persist_results(result, content_hash)

    if not result.success:
        return 1
    if all(cr.metrics is None for cr in result.challenger_results):
        return 2
    return 0


def _build_adapter_dispatch(
    config: CalibrationConfig,
) -> dict[str, object]:
    """Build adapter dispatch map from config."""
    dispatch: dict[str, object] = {}

    all_models = [config.ground_truth_model, *config.challenger_models]
    for model_key in all_models:
        if model_key == "codex":
            try:
                from omniintelligence.review_pairing.adapters import (
                    async_parse_codex_reviewer,
                )

                dispatch[model_key] = async_parse_codex_reviewer
            except ImportError:
                logger.warning("Codex adapter not available")
        else:
            try:
                from omniintelligence.review_pairing.adapters import (
                    async_parse_ai_reviewer,
                )

                dispatch[model_key] = async_parse_ai_reviewer
            except ImportError:
                logger.warning("AI reviewer adapter not available")

    return dispatch


def main() -> None:
    """Synchronous entry point."""
    args = build_parser().parse_args()
    exit_code = asyncio.run(_main(args))
    sys.exit(exit_code)


if __name__ == "__main__":
    main()

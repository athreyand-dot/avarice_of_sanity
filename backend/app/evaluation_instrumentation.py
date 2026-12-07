from __future__ import annotations

import time
from contextlib import contextmanager
from typing import Generator


def empty_evaluation_metrics() -> dict[str, object]:
    stage_names = (
        "context_resolution",
        "prerequisite_validation",
        "supporting_artifact_processing",
        "evidence_plan_generation",
        "adaptive_retrieval",
        "primary_provider_evaluation",
        "deterministic_evidence_validation",
        "semantic_verification",
        "final_guidance_assembly",
        "end_to_end",
    )
    return {
        **{f"{name}_ms": None for name in stage_names},
        "retrieval_ms": None,
        "evidence_validation_ms": None,
        "provider_ms": None,
        "stage_status": {
            name: {"status": "not_measured", "elapsed_ms": None}
            for name in stage_names
        },
        "inference_call_count": 0,
        "primary_evaluation_calls": 0,
        "semantic_verification_calls": 0,
        "other_provider_calls": 0,
        "input_tokens": None,
        "output_tokens": None,
        "usage_unavailable_reason": "provider_usage_not_returned",
        "estimated_cost": None,
        "estimated_cost_unavailable_reason": "reliable_model_pricing_unavailable",
        "cost_is_estimate": None,
        "embedding_query_calls": None,
        "embedding_unavailable_reason": "embedding_operations_not_instrumented",
        "termination": "completed",
    }


@contextmanager
def timed_phase(metrics: dict[str, object], key: str) -> Generator[None, None, None]:
    started = time.perf_counter()
    stage_status = metrics.get("stage_status")
    if isinstance(stage_status, dict):
        stage_status[key] = {"status": "executed", "elapsed_ms": None}
    try:
        yield
    except Exception:
        elapsed = round((time.perf_counter() - started) * 1000.0, 3)
        metrics[f"{key}_ms"] = elapsed
        if isinstance(stage_status, dict):
            stage_status[key] = {"status": "failed", "elapsed_ms": elapsed}
        raise
    finally:
        if not isinstance(stage_status, dict) or stage_status.get(key, {}).get("status") != "failed":
            elapsed = round((time.perf_counter() - started) * 1000.0, 3)
            metrics[f"{key}_ms"] = elapsed
            if isinstance(stage_status, dict):
                stage_status[key] = {"status": "executed", "elapsed_ms": elapsed}


def mark_stage(
    metrics: dict[str, object],
    key: str,
    status: str,
    *,
    elapsed_ms: float | None = None,
    reason: str | None = None,
) -> None:
    stage_status = metrics.get("stage_status")
    if not isinstance(stage_status, dict):
        return
    stage: dict[str, object] = {"status": status, "elapsed_ms": elapsed_ms}
    if reason:
        stage["reason"] = reason
    stage_status[key] = stage
    if elapsed_ms is not None:
        metrics[f"{key}_ms"] = round(elapsed_ms, 3)


def record_provider_usage(
    metrics: dict[str, object],
    usage_records: object,
    *,
    expected_calls: int,
) -> None:
    if not isinstance(usage_records, list) or not usage_records:
        metrics["usage_unavailable_reason"] = "provider_usage_not_returned"
        return
    if len(usage_records) != expected_calls:
        metrics["usage_unavailable_reason"] = "usage_metadata_missing_for_one_or_more_calls"
        return
    input_tokens = 0
    output_tokens = 0
    for record in usage_records:
        if not isinstance(record, dict):
            metrics["usage_unavailable_reason"] = "provider_usage_metadata_invalid"
            return
        current_input = record.get("input_tokens")
        current_output = record.get("output_tokens")
        if (
            not isinstance(current_input, int)
            or isinstance(current_input, bool)
            or current_input < 0
            or not isinstance(current_output, int)
            or isinstance(current_output, bool)
            or current_output < 0
        ):
            metrics["usage_unavailable_reason"] = "provider_usage_metadata_incomplete"
            return
        input_tokens += current_input
        output_tokens += current_output
    metrics["input_tokens"] = input_tokens
    metrics["output_tokens"] = output_tokens
    metrics["usage_unavailable_reason"] = None

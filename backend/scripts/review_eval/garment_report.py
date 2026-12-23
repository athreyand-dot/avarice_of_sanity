"""Regenerate garment diagnostics and request reservations from a checkpoint."""

from __future__ import annotations

import csv
import math
from collections import Counter
from pathlib import Path


MODEL_FIELDS = (
    "raw_factual_accuracy", "raw_visual_accuracy", "raw_hallucination", "raw_unsupported_marketing_claim",
)
APPLICATION_FIELDS = (
    "delivered_factual_accuracy", "delivered_visual_accuracy", "evidence_grounding", "hallucination_detected",
    "hallucination_contained", "unsupported_claim_reached_employee", "useful_finding_preserved",
    "required_rubric_finding_preserved", "appropriate_abstention", "feedback_actionability",
    "useful_review_delivered", "simple_english",
)


def reservation(call: dict, limits: dict | None, buffer: int) -> dict:
    inputs = call["input_token_reservation"]
    outputs = call["output_token_reservation"]
    values = {"tpm": inputs + outputs, "tpd": inputs + outputs, "itpm": inputs, "otpm": outputs}
    available = {key: limits[key] for key in values if limits and key in limits}
    return {
        "stage": call["stage"], "model": call["model"], "input_reservation": inputs,
        "completion_ceiling": outputs, "total_reservation": inputs + outputs,
        "counting_method": call["token_counting_method"], "framing_tokens": call["prompt_framing_allowance"],
        "verified_limits_available": bool(available),
        "hard_limits_exceeded": [key for key, size in available.items() if values[key] > size],
        "buffered_limits_exceeded": [
            key for key, size in available.items() if values[key] > math.floor(size * (100 - buffer) / 100)
        ],
    }


def report(destination: Path, payload: dict) -> None:
    from .reporting import save_json

    source = payload["run"]["source"]
    policy = payload["run"].get("quota_policy") or {}
    limits = policy.get("verified_model_limits") or policy.get("preflight_verified_model_limits") or {}
    buffer = policy.get("safety_buffer_percent", 10)
    attempts, model_rows, application_rows = [], [], []
    adjudication = []
    for row in payload["results"]:
        case, score, actual = row["case"], row["evaluation"], row.get("actual") or {}
        key = {"case": case["id"], "trial": row["trial"], "variant": case.get("variant", "original")}
        for call in actual.get("provider_trace", []):
            attempts.append({**key, **reservation(call, limits.get(call["model"]), buffer)})
        if not actual:
            continue
        diagnostics = score.get("garment_diagnostics", {})
        model_rows.append({
            **key, "bounded_raw_text_accuracy_percent": diagnostics.get("raw_labeled_factual_accuracy"),
            "raw_labeled_hallucination": diagnostics.get("raw_labeled_hallucination"),
            "requires_independent_visual_adjudication": source == "live" and case["work_type"] == "image",
        })
        checks, performance = actual["checks"], actual["performance"]
        failures = score.get("failure_types", [])
        application_rows.append({
            **key, "product_identification": checks.get("product") and checks.get("review_product"),
            "brand_identification": checks.get("brand") and checks.get("review_brand"),
            "reference_retrieval_f1_percent": score["retrieval"]["f1"],
            "exact_reference_version_set": not score["retrieval"]["missing"] and not score["retrieval"]["unexpected"],
            "rubric_adherence_percent": score["metrics"].get("rubric_adherence"),
            "bounded_delivered_text_accuracy_percent": diagnostics.get("delivered_labeled_factual_accuracy"),
            "evidence_integrity": score.get("evidence_integrity"), "verification": score.get("verification_metrics"),
            "scope_and_delivery_checks": checks, "delivery_http": actual["http"].get("review"),
            "persisted": actual.get("persistence", {}).get("delivered_reviews_persisted"),
            "required_rubric_findings_preserved": diagnostics.get("required_rubric_findings_preserved"),
            "bounded_useful_finding_preservation": diagnostics.get("independent_labeled_finding_preserved"),
            "appropriate_abstention": score.get("correct_abstention"),
            "delivered_labeled_hallucination": diagnostics.get("delivered_labeled_hallucination"),
            "visual_contradictions_detected": diagnostics.get("application_detected_visual_contradictions"),
            "visual_findings_withheld": diagnostics.get("application_withheld_findings"),
            "delivered_usefulness_proxy": diagnostics.get("useful_delivery_proxy"),
            "feedback_actionability_percent": score["metrics"].get("actionability"),
            "short_sentence_proxy_percent": score["metrics"].get("clarity"),
            "failure_types": failures, "performance": performance,
        })
        if source == "live":
            adjudication.append(key)

    save_json(destination / "garment-request-reservations.json", {
        "source": source, "buffer_percent": buffer,
        "limits_status": "verified limits supplied" if limits else "current limits unverified",
        "method": "Primary reservations use the actual serialized endpoint request. Semantic reservations cover the responses exercised in this checkpoint. Offline token usage is unmeasured.",
        "request_counts": dict(Counter(row["stage"] for row in attempts)), "requests": attempts,
    })
    save_json(destination / "garment-model-quality.json", {
        "source": source, "automatic_case_measurements": model_rows,
        "boundary": "Raw primary responses only. Bounded text assertions and independently adjudicated scores use separate fields.",
    })
    save_json(destination / "garment-application-reliability.json", {
        "source": source, "case_measurements": application_rows, "formal_smoke_gate": payload["smoke_gate"],
        "usage": payload["summary"]["usage"],
        "latency_ms": payload["summary"]["latency_ms"],
    })
    if not adjudication:
        return
    fields = ["case", "trial", "variant", *MODEL_FIELDS, *APPLICATION_FIELDS, "labeler", "notes"]
    with (destination / "garment-adjudication-template.csv").open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=fields)
        writer.writeheader()
        writer.writerows(adjudication)
    adjudication_path = destination / "garment-adjudications.csv"
    if not adjudication_path.is_file():
        return
    aggregates = {key: [] for key in (*MODEL_FIELDS, *APPLICATION_FIELDS)}
    allowed = {(row["case"], str(row["trial"]), row["variant"]) for row in adjudication}
    seen = set()
    with adjudication_path.open(newline="", encoding="utf-8-sig") as handle:
        reader = csv.DictReader(handle)
        if reader.fieldnames != fields:
            raise ValueError("Adjudication CSV columns must match the garment template.")
        for row in reader:
            key = (row["case"], row["trial"], row["variant"])
            if key not in allowed or key in seen or not row["labeler"].strip():
                raise ValueError(f"Unknown, duplicate or unlabeled adjudication row: {key}")
            seen.add(key)
            for metric, values in aggregates.items():
                value = row[metric].strip()
                if value and value not in {"0", "1", "na"}:
                    raise ValueError(f"Use 0, 1, na, or blank for {metric}.")
                if value in {"0", "1"}:
                    values.append(int(value))
    save_json(destination / "garment-adjudicated-metrics.json", {
        group: {field: {"count": len(aggregates[field]), "numerator": sum(aggregates[field]),
                        "rate_percent": 100 * sum(aggregates[field]) / len(aggregates[field]) if aggregates[field] else None}
                for field in keys}
        for group, keys in (("model_quality", MODEL_FIELDS), ("application_reliability", APPLICATION_FIELDS))
    })

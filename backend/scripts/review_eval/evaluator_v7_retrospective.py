"""Compare preserved v6 with v7 on saved executions, without replaying requests."""

from __future__ import annotations

import argparse
from collections import Counter
import hashlib
import json
from pathlib import Path

from . import factual_scorer_retrospective as archive, garment_score, scoring_v6, scoring_v7
from .integrated_correctness import write_artifact


def compare(case, data, manifest, thresholds, *, live, garment_suite):
    if garment_suite:
        return [garment_score.score_case(case, data, manifest, thresholds, live=live, evaluator=version)
                for version in (scoring_v6, scoring_v7)]
    return [version.score_case(case, data, manifest, thresholds, live=live)
            for version in (scoring_v6, scoring_v7)]


def polarity_changes(case, actual):
    reviews = actual.get("review") or []
    delivered = (reviews[0].get("result") or {}) if len(reviews) == 1 else {}
    primary = next((raw for _, raw in scoring_v6.trace_responses(actual, "primary")), {})
    empty = {field: [] for field in ("strengths", "mistakes", "improvements", "criteria")}
    changes = []
    for surface, result, raw in (("raw", empty, primary), ("delivered", {**empty, **delivered}, {})):
        older = scoring_v6.forbidden(case, result, raw)
        newer = scoring_v7.forbidden(case, result, raw)
        for old, new in zip(older, newer, strict=True):
            if old != new:
                changes.append({"surface": surface, "label": old["label"],
                                "critical_rule": old.get("critical"), "v6": old.get("polarity"),
                                "v7": new.get("polarity"),
                                "endorsement_changed": old["matched"] != new["matched"],
                                "adjudication_changed": old["requires_adjudication"] != new["requires_adjudication"]})
    return changes


def run(output):
    paths = archive._archives()
    before = {file: archive._digest(file) for file in paths}
    configs = archive._manifests()
    unique = {}
    counts = Counter()
    comparisons = []
    skipped = []
    for path in paths:
        saved = json.loads(path.read_bytes())
        if not isinstance(saved, dict) or "run" not in saved or "results" not in saved:
            continue
        meta = saved["run"]
        rows = [row for row in saved["results"] if row.get("actual") and row.get("evaluation")]
        if not rows:
            continue
        relative = path.relative_to(archive.BACKEND).as_posix()
        if meta.get("dataset_version") not in configs:
            skipped.append({"file": relative, "rows": len(rows), "dataset": meta.get("dataset_version")})
            continue
        manifest, config = configs[meta["dataset_version"]]
        live = meta.get("source") == "live"
        for row in rows:
            case, actual = row["case"], row["actual"]
            fingerprint = hashlib.sha256(json.dumps([case, actual], sort_keys=True,
                                                     ensure_ascii=False).encode()).hexdigest()
            counts["live" if live else "offline"] += 1
            older, newer = compare(case, actual, manifest, config["classification"], live=live,
                                   garment_suite=meta.get("suite"))
            tracked = (*archive.OUTCOME, "critical", "human_validation", "failure_types", "garment_diagnostics")
            different = [key for key in tracked if older.get(key) != newer.get(key)]
            polarity = polarity_changes(case, actual) if live else []
            if older.get("verification_metrics") != newer.get("verification_metrics"):
                raise AssertionError(f"Verification metrics unexpectedly changed in {case['id']}.")
            if ("classification" in different or "score" in different) and not polarity:
                raise AssertionError(f"An outcome change has no polarity evidence in {case['id']}.")
            record = {"file": relative, "run_id": meta.get("id"), "case": case["id"],
                      "variant": case.get("variant", "original"), "trial": row.get("trial"),
                      "source": "live" if live else "offline", "execution_sha256": fingerprint,
                      "stored_classification": row["evaluation"].get("classification"),
                      "v6": {key: older.get(key) for key in ("classification", "score", *different)},
                      "v7": {key: newer.get(key) for key in ("classification", "score", *different)},
                      "changed_fields": different, "polarity_changes": polarity}
            first = unique.setdefault(fingerprint, record)
            if first is not record:
                record["duplicate_of"] = first["file"]
            comparisons.append(record)
    after = {file: archive._digest(file) for file in paths}
    if before != after:
        raise AssertionError("A saved execution file changed during retrospective scoring.")
    payload = {
        "groq_calls": 0, "offline_only": True, "from": scoring_v6.VERSION, "to": scoring_v7.VERSION,
        "historical_files_checked": len(paths), "archive_rows": len(comparisons), "unique_executions": len(unique),
        "rows_by_source": dict(counts), "skipped_datasets": skipped,
        "score_changes": sum("score" in item["changed_fields"] for item in comparisons),
        "classification_changes": sum("classification" in item["changed_fields"] for item in comparisons),
        "other_changes": sum(bool(item["changed_fields"] or item["polarity_changes"]) for item in comparisons),
        "archive_hashes_unchanged": True,
        "archives_sha256": {path.relative_to(archive.BACKEND).as_posix(): digest for path, digest in before.items()},
        "rows": comparisons,
    }
    write_artifact(output, payload)
    return payload


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    result = run(args.output)
    print(json.dumps({name: result[name] for name in ("historical_files_checked", "archive_rows", "unique_executions",
                                                      "rows_by_source", "score_changes", "classification_changes",
                                                      "other_changes", "skipped_datasets")}, indent=2))


if __name__ == "__main__":
    main()

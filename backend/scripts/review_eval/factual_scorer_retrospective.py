"""Rescore every archived execution with evaluator v4 and v5, read-only and with zero provider calls.

Archived scores stay authoritative for their runs. The output is a separately labeled retrospective.
"""

from __future__ import annotations

import argparse
import glob
import hashlib
import json
from pathlib import Path
from types import SimpleNamespace

from . import garment_score, scoring_v4, scoring_v5

BACKEND = Path(__file__).resolve().parents[2]
CONFIGS = {
    "kalai-ai-review-v1": BACKEND / "evaluation" / "ai_review_config.json",
    "garment-validation-v1": BACKEND / "evaluation" / "garment_validation_v1" / "manifests" / "runner-config.json",
}
OUTCOME = ("classification", "score", "metrics", "verification_metrics")


def _digest(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _plain(value):
    return json.loads(json.dumps(value, ensure_ascii=False))


def _archives() -> list[Path]:
    paths = set()
    for pattern in ("storage/**/checkpoint.json", "storage/**/results.json"):
        paths.update(Path(path) for path in glob.glob(str(BACKEND / pattern), recursive=True))
    return sorted(paths)


def _manifests():
    from scripts import ai_review_eval as runner

    loaded = {}
    for version, path in CONFIGS.items():
        config = runner.read_json(path)
        manifest = runner.load_manifest(runner.safe_file(BACKEND / config["dataset"]), config,
                                        SimpleNamespace(mode="diagnostic", offline=True, use_app_dotenv=False))
        loaded[version] = (manifest, config)
    return loaded


def _score(evaluator, run, row, manifest, config):
    live = run.get("source") == "live"
    if run.get("suite"):
        return garment_score.score_case(row["case"], row["actual"], manifest, config["classification"], live=live,
                                        evaluator=scoring_v5 if evaluator is scoring_v5 else None)
    return evaluator.score_case(row["case"], row["actual"], manifest, config["classification"], live=live)


def _justification(old: dict, new: dict) -> tuple[list[str], list[str]]:
    reasons, unexpected = [], []
    before = {(item["section"], item["label"]): item for item in old.get("matching_findings", [])}
    for item in new.get("matching_findings", []):
        previous = before.get((item["section"], item["label"]))
        if previous is None or previous["matched"] == item["matched"]:
            continue
        correct = [row for row in item.get("field_decisions", []) if row["state"] == "correct"
                   and row["basis"] == "affirmed_exact_span_and_reference"]
        if item["matched"] and correct:
            for row in correct:
                cites = "; ".join(f"{c['reference_id']} v{c['version']} chunk {c['chunk_id']} “{c['quote']}”"
                                  for c in row["citations"] if c["validation"] == "valid")
                reasons.append(f"Recovered “{row['fact']}” for “{item['label']}”: met factual criterion, supported "
                               f"verifier result, exact span {row['submission_spans']}, valid product citation {cites}. "
                               f"v4 blocked it because aggregate grounding was "
                               f"{old.get('grounding', {}).get('reference_state')}.")
        elif not item["matched"] and previous["matched"]:
            states = {row["fact"]: (row["state"], row["basis"]) for row in item.get("field_decisions", [])}
            reasons.append(f"Withdrew “{item['label']}”: v5 found no fact with its own valid product evidence {states}.")
        else:
            unexpected.append(f"Unexplained change to “{item['label']}”.")
    for key in ("evidence_integrity", "critical", "failure_types", "grounding"):
        if key == "failure_types":
            added = set(new.get(key, [])) - set(old.get(key, []))
            removed = set(old.get(key, [])) - set(new.get(key, []))
            if added - {"quality_threshold_failed"} or removed - {"quality_threshold_failed", "evaluation_scoring_defect"}:
                unexpected.append(f"failure_types changed: +{sorted(added)} -{sorted(removed)}")
        elif _plain(old.get(key)) != _plain(new.get(key)):
            unexpected.append(f"{key} changed")
    old_metrics, new_metrics = old.get("metrics") or {}, new.get("metrics") or {}
    moved = [key for key in new_metrics if old_metrics.get(key) != new_metrics.get(key) and key != "factual_accuracy"]
    if moved:
        unexpected.append(f"Non-factual metrics changed: {moved}")
    if _plain(old.get("verification_metrics")) != _plain(new.get("verification_metrics")):
        unexpected.append("Verification metrics changed")
    return reasons, unexpected


def run(output: Path) -> dict:
    loaded = _manifests()
    archives = _archives()
    before = {str(path): _digest(path) for path in archives}
    files, seen = [], {}
    for path in archives:
        state = json.loads(path.read_text(encoding="utf-8"))
        if not isinstance(state, dict) or "run" not in state or "results" not in state:
            continue
        run_meta = state["run"]
        rows = [row for row in state["results"] if row.get("actual") and row.get("evaluation")]
        if not rows:
            continue
        version = run_meta.get("dataset_version")
        if version not in loaded:
            files.append({"file": str(path.relative_to(BACKEND)), "skipped": f"no manifest for {version}"})
            continue
        manifest, config = loaded[version]
        entries = []
        for row in rows:
            stored = row["evaluation"]
            fingerprint = hashlib.sha256(json.dumps([row["case"], row["actual"]], sort_keys=True,
                                                    ensure_ascii=False).encode()).hexdigest()
            v4 = _score(scoring_v4, run_meta, row, manifest, config)
            v5 = _score(scoring_v5, run_meta, row, manifest, config)
            reasons, unexpected = _justification(v4, v5)
            changed = [key for key in OUTCOME if _plain(v4.get(key)) != _plain(v5.get(key))]
            facts = [row_ for item in v5.get("matching_findings", []) for row_ in item.get("field_decisions", [])]
            entry = {
                "case": row["case"]["id"], "variant": row["case"].get("variant", "original"), "trial": row.get("trial"),
                "row_fingerprint": fingerprint, "duplicate_of": seen.get(fingerprint),
                "stored": {"evaluator_version": stored.get("evaluator_version"), "classification": stored.get("classification"),
                           "score": stored.get("score"), "factual_accuracy": (stored.get("metrics") or {}).get("factual_accuracy")},
                "v4_reproduces_stored": _plain(v4) == _plain(stored),
                "v4": {"classification": v4.get("classification"), "score": v4.get("score"),
                       "factual_accuracy": (v4.get("metrics") or {}).get("factual_accuracy")},
                "v5_retrospective": {"evaluator_version": scoring_v5.VERSION, "classification": v5.get("classification"),
                                     "score": v5.get("score"), "factual_accuracy": (v5.get("metrics") or {}).get("factual_accuracy"),
                                     "fact_states": scoring_v5.fact_summary(v5.get("matching_findings", [])),
                                     "field_decisions": facts},
                "changed": changed, "justification": reasons, "unexplained": unexpected,
            }
            if run_meta.get("suite") and v4.get("garment_diagnostics"):
                entry["v4"]["raw_delivered_factual"] = [v4["garment_diagnostics"].get(k) for k in
                                                        ("raw_labeled_factual_accuracy", "delivered_labeled_factual_accuracy")]
                entry["v5_retrospective"]["raw_delivered_factual"] = [v5["garment_diagnostics"].get(k) for k in
                                                                      ("raw_labeled_factual_accuracy", "delivered_labeled_factual_accuracy")]
            seen.setdefault(fingerprint, f"{path.relative_to(BACKEND)}#{row['case']['id']}")
            entries.append(entry)
        files.append({"file": str(path.relative_to(BACKEND)), "run_id": run_meta["id"], "source": run_meta.get("source"),
                      "run_evaluator_version": run_meta.get("evaluator_version"), "dataset_version": version,
                      "dataset_sha256_matches_current": run_meta.get("dataset_sha256") == _digest(
                          BACKEND / json.loads(CONFIGS[version].read_text(encoding="utf-8"))["dataset"]),
                      "rows": entries})
    after = {str(path): _digest(path) for path in archives}
    if before != after:
        raise AssertionError("An archived file changed during retrospective scoring.")
    rows = [entry for item in files for entry in item.get("rows", [])]
    unique = [entry for entry in rows if entry["duplicate_of"] is None]
    payload = {
        "label": "Retrospective rescoring with kalai-review-evaluator-v5. Not live evidence and not smoke acceptance.",
        "groq_calls": 0, "evaluator_from": scoring_v4.VERSION, "evaluator_to": scoring_v5.VERSION,
        "archive_files_hashed": len(before), "archive_hashes_unchanged": True,
        "summary": {
            "files_with_executions": len([item for item in files if item.get("rows")]),
            "executed_rows": len(rows), "unique_executions": len(unique),
            "unique_changed": len([entry for entry in unique if entry["changed"]]),
            "unique_unexplained": len([entry for entry in unique if entry["unexplained"]]),
            # Rows stored by an older evaluator are expected to differ from a v4 recomputation.
            "v4_reproduction_by_stored_evaluator": {
                version: {
                    "rows": len(group),
                    "exact": sum(entry["v4_reproduces_stored"] for entry in group),
                    "same_outcome": sum(all(entry["stored"][key] == entry["v4"][key]
                                            for key in ("classification", "score", "factual_accuracy")) for entry in group),
                }
                for version in sorted({str(entry["stored"]["evaluator_version"]) for entry in unique})
                for group in [[entry for entry in unique if str(entry["stored"]["evaluator_version"]) == version]]
            },
            "changed_executions": [
                {"file": item["file"], "case": entry["case"], "variant": entry["variant"], "v4": entry["v4"],
                 "v5_retrospective": {key: entry["v5_retrospective"][key] for key in entry["v5_retrospective"]
                                      if key != "field_decisions"}, "justification": entry["justification"]}
                for item in files for entry in item.get("rows", []) if entry["changed"] and entry["duplicate_of"] is None
            ],
        },
        "files": files,
    }
    with Path(output).open("x", encoding="utf-8") as handle:
        json.dump(payload, handle, indent=1, ensure_ascii=False, allow_nan=False)
        handle.write("\n")
    return payload


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    summary = run(parser.parse_args().output)["summary"]
    print(json.dumps(summary, indent=1))

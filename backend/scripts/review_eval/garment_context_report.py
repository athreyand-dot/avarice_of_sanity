"""Attribute paired formal-review reservations and verify synthetic context coverage offline."""

from __future__ import annotations

import argparse
import json
import re
from bisect import bisect_right
from collections import Counter, defaultdict
from math import ceil
from pathlib import Path

from app.model_context import serialize_model_context
from scripts import ai_review_eval as runner

from .garment import load, require
from .quota import estimate_payload, load_tokenizer

HISTORICAL_TPM = 8000
PRODUCT_REFERENCE = "approved_product_reference_excerpts"
BRAND_REFERENCE = "brand_guideline_excerpts"
OTHER_REFERENCE = "other_retrieved_excerpts"
PROVENANCE = "reference_versions_and_provenance"
FRAMING = "request_framing"
SCHEMA = "structured_output_instructions_and_schema"


def user_content(payload):
    value = payload["messages"][-1]["content"]
    return value if isinstance(value, str) else value[0]["text"]


def bucket(path, value, categories):
    key = path[-1]
    if path[0] == "references":
        if key in {"text", "markdown_excerpt"}:
            return {"product_truth": PRODUCT_REFERENCE, "brand_guidelines": BRAND_REFERENCE}.get(
                categories.get(path[1]), OTHER_REFERENCE,
            )
        return PROVENANCE
    if path[:2] == ("professional_role_context", "evaluation_context") and len(path) >= 3:
        group = path[2]
        if group in {"evidence_needs", "evidence_need_coverage"}:
            if len(path) > 4 and path[4] in {"retrieved_references", "reference_constraints", "retrieved_chunk_ids"}:
                return PROVENANCE
            return "retrieval_need_plan" if group == "evidence_needs" else "retrieval_coverage"
        if group in {"retrieved_evidence", "reference_associations"}:
            return PROVENANCE
        if group in {"brand_context", "typed_inputs"} and len(path) > 3:
            if path[3].startswith("product_"):
                return "product_metadata"
            if path[3] == "brand":
                return "brand_metadata"
        if group in {"primary_artifact", "supporting_artifacts"}:
            return "submission_content" if key == "content" else "artifact_provenance"
        if group == "rubric":
            return "rubric_definitions"
        if group in {"upstream_context", "responsibilities"}:
            return "organizational_context" if value else FRAMING
        if group == "sufficiency":
            return "sufficiency_and_abstention"
        if group in {"contract_version", "context_budget", "evidence_validation_results",
                     "semantic_verification_snapshot", "model", "tenant_id", "submission_owner_id"} or group.startswith("evidence_need_quer"):
            return "application_diagnostics"
        return "task_and_subrole"
    return {
        "submission_text": "submission_content", "criteria": "rubric_definitions",
        "history_patterns": "historical_user_context" if value else FRAMING,
        "professional_role_context": "task_and_subrole",
        "findings": "submission_content" if key == "submission_evidence" or "submission_evidence" in path else (
            PROVENANCE if key in {"reference_ids", "allowed_chunks"} or "reference_ids" in path or "allowed_chunks" in path
            else "verification_findings"
        ),
    }.get(path[0], FRAMING)


def user_segments(value, categories, path=()):
    if isinstance(value, dict):
        yield FRAMING, "{"
        for index, (key, item) in enumerate(value.items()):
            if index:
                yield FRAMING, ","
            child = (*path, key)
            yield bucket(child, item, categories), json.dumps(key) + ":"
            yield from user_segments(item, categories, child)
        yield FRAMING, "}"
    elif isinstance(value, list):
        yield FRAMING, "["
        for index, item in enumerate(value):
            if index:
                yield FRAMING, ","
            yield from user_segments(item, categories, (*path, index))
        yield FRAMING, "]"
    else:
        yield bucket(path, value, categories), json.dumps(value, ensure_ascii=True, separators=(",", ":"))


def system_segments(system):
    # Preserve the exact text. Allocate contract sentences, including schema examples, separately.
    for index, sentence in enumerate(re.split(r"(?<=[.!?]) (?=[A-Z])", system)):
        if index == 0 and sentence.startswith("You are Kalai"):
            category = "system_instructions"
        elif re.search(r"JSON object|return results with|citation has|(?:each|each criterion) item|add claims|claim ids|"
                       r"measurable properties|use semantic/|design impressions|evidence_ids|strengths, mistakes|"
                       r"keys:|region must|responsibility_assessments with exactly|allowed states|assessment must include",
                       sentence, re.I):
            category = SCHEMA
        else:
            category = "semantic_verification_instructions" if system.startswith("Verify each supplied finding") else "primary_review_instructions"
        yield category, (" " if index else "") + sentence


def count_segments(segments, tokenizer):
    labels, ends, strings = [], [], []
    end = 0
    for label, value in segments:
        end += len(value)
        if value:
            labels.append(label)
            ends.append(end)
            strings.append(value)
    value = "".join(strings)
    offsets = tokenizer.encode(value, add_special_tokens=False).offsets
    # Each token stays whole and is attributed to the segment where its first character starts.
    return value, Counter(labels[bisect_right(ends, start)] for start, _ in offsets)


def measure(payload, quota, trace, actual):
    system = payload["messages"][0]["content"]
    user = user_content(payload)
    decoded = json.loads(user)
    ref_categories = {row["id"]: row["category"] for row in actual["retrieved_references"]}
    categories = {index: ref_categories.get(item["id"]) for index, item in enumerate(decoded["references"])}
    tok = load_tokenizer(quota["tokenizer_files"][payload["model"]])
    rebuilt_system, counts = count_segments(system_segments(system), tok)
    rebuilt_user, user_counts = count_segments(user_segments(decoded, categories), tok)
    require(rebuilt_system == system and rebuilt_user == user, "Token segmentation changed the captured message.")
    counts.update(user_counts)
    schema = payload["response_format"]
    if schema["type"] == "json_schema":
        wire = serialize_model_context(schema["json_schema"])
        counts[SCHEMA] += len(tok.encode(wire, add_special_tokens=False).ids)
    measured = sum(counts.values())
    inputs, ceiling, method, framing = estimate_payload(payload, quota)
    image = quota["vision_input_reservation"] if isinstance(payload["messages"][-1]["content"], list) else 0
    require(measured + framing + image == inputs == trace["input_token_reservation"], "Token attribution did not reconcile.")
    require(ceiling == trace["output_token_reservation"], "Completion ceiling differs from the captured request.")
    total = inputs + ceiling
    return {
        "model": payload["model"], "method": method, "tokenized_components": dict(counts),
        "tokenized_text_and_schema": measured, "estimated_image_input": image, "chat_framing_allowance": framing,
        "completion_ceiling": ceiling, "input_reservation": inputs, "total_reservation": total,
        "headroom_at_historical_tpm": HISTORICAL_TPM - total,
        "historical_tpm_band": "oversized" if total > HISTORICAL_TPM else (
            "near_limit" if total > HISTORICAL_TPM * .9 else "within_buffer"
        ),
    }


def full_source_coverage(source, ref):
    """Locate exact indexed passages in the independent Markdown without joining across gaps."""
    covered = set()
    for chunk in ref["chunks"]:
        prefix = ref["title"] + "\n\n"
        if not chunk["text"].startswith(prefix):
            return False
        passage = chunk["text"][len(prefix):]
        start = source.find(passage)
        if start == -1 or source.find(passage, start + 1) != -1:
            return False
        covered.update(range(start, start + len(passage)))
    return all(char.isspace() or index in covered for index, char in enumerate(source))


def preservation(case, old, new, manifest):
    prior, current = [json.loads(user_content(item["requests"][0]["payload"])) for item in (old, new)]
    context, projection = [item["professional_role_context"]["evaluation_context"] for item in (prior, current)]
    label = case["labels"]
    old_refs = old["actual"]["retrieved_references"]
    references = current["references"]
    ref_pairs = {(ref["id"], ref["version"]) for ref in references}
    expected_pairs = {(ref["id"], ref["version"]) for ref in label["expected_reference_versions"]}
    scoped_sources = {(ref["id"], ref["version"]): ref["text"] for ref in case["references"] if ref["scope"] == "current"}
    refs_ok = ref_pairs == expected_pairs and all(full_source_coverage(scoped_sources[(ref["id"], ref["version"])], ref)
                                                for ref in references)
    exact_chunks = references == [
        {key: ref[key] for key in ("id", "version", "category", "title", "chunks")} for ref in old_refs
    ] and [ref["markdown_excerpt"] for ref in prior["references"]] == [
        "".join("\n\n" + chunk["text"] for chunk in ref["chunks"]) for ref in references
    ]
    label_locators = []
    for item in label.get("reference_evidence", []):
        pair = item["id"], item["version"]
        section = item.get("section", "")
        if pair not in expected_pairs:
            label_locators.append({"reference_id": pair[0], "version": pair[1], "original_section": section,
                                   "controlled_omission": True})
            continue
        effective_section = (
            "Available specifications" if case.get("variant") == "limited" and section == "Approved product specifications"
            else section
        )
        matched = any(
            effective_section in chunk["text"] and item.get("exact_excerpt", "") in chunk["text"]
            for ref in references if (ref["id"], ref["version"]) == pair for chunk in ref["chunks"]
        )
        label_locators.append({"reference_id": pair[0], "version": pair[1], "original_section": section,
                               "effective_section": effective_section, "exact_excerpt_available": matched})
    product = next(product for product in manifest["catalog"] if product["id"] == case["product_id"])
    product_text = "\n".join(chunk["text"] for ref in references if ref["category"] == "product_truth" for chunk in ref["chunks"])
    expected_fields = set(product["specifications"]) if case.get("variant") != "absent" else set()
    if case.get("variant") == "limited":
        expected_fields.remove("Fabric")
    available_fields = {
        field for field, value in product["specifications"].items() if f"- {field} — {value}" in product_text.splitlines()
    }
    old_value = product["superseded_difference"]["old_value"]
    field = product["superseded_difference"]["field"]
    criteria = {item["key"]: item for item in current["criteria"]}
    exact_criteria = {item["key"]: item for item in manifest["rubrics"][case["work_type"]][case["subrole"]]["criteria"]}
    coverage = {item["need_id"]: item for item in projection["evidence_need_coverage"]}
    states = {}
    for row in context["evidence_need_coverage"]:
        projected = coverage[row["need_id"]]
        expected_chunks = [chunk for ref in row["retrieved_references"] for chunk in ref["chunk_ids"]]
        require(projected.get("retrieved_chunk_ids", []) == expected_chunks, "Coverage chunk mapping changed.")
        require(projected["coverage_status"] == row["coverage_status"] and
                projected.get("missing_evidence") == row.get("missing_evidence") and
                projected.get("reference_constraints", []) == row["reference_constraints"],
                "Coverage outcome, evidence gap or pin changed.")
        for key in row["rubric_criterion_ids"]:
            require(key in projected["rubric_criterion_ids"], "Coverage lost its criterion link.")
            states[key] = row["coverage_status"]
    exact_submission = all(item.get("submission_text") == case["submission"] for item in (prior, current))
    if case["image"]:
        exact_submission = all(item["requests"][0]["payload"]["messages"][-1]["content"][1]["image_url"]["sha256"]
                               == case["sha256"] for item in (old, new))
    checks = {
        "submission_preserved": exact_submission,
        "product_identity": projection["brand_context"]["product_name"] == case["product"]
        and projection["typed_inputs"]["product_id"] == case["product_id"],
        "brand_identity": projection["typed_inputs"]["brand"] == case["brand"],
        "task_and_role_identity": projection["task_definition_id"] == case["task_id"]
        and projection["performing_role_id"] == case["subrole"],
        "exact_scoped_versions_and_full_source_coverage": refs_ok,
        "exact_baseline_chunk_content_and_provenance": exact_chunks,
        "required_product_facts_and_controlled_absences": available_fields == expected_fields,
        "superseded_value_excluded_from_approved_evidence": f"- {field} — {old_value}" not in product_text.splitlines(),
        "matched_label_source_locators": all(item.get("exact_excerpt_available", item.get("controlled_omission"))
                                             for item in label_locators),
        "unchanged_full_rubric": current["criteria"] == prior["criteria"] and all(
            all(exact_criteria[key][field] == value for field, value in criterion.items())
            for key, criterion in criteria.items()
        ) and criteria.keys() == exact_criteria.keys() == states.keys(),
        "sufficiency_issues_preserved": projection["sufficiency"] == context["sufficiency"],
        "historical_context_unchanged": current["history_patterns"] == prior["history_patterns"],
        "upstream_context_unchanged": projection.get("upstream_context", []) == context["upstream_context"],
        "labels_excluded_from_payload": not any(key in user_content(new["requests"][0]["payload"]) for key in (
            '"expected_rubric_outcomes"', '"scoring_rules"', '"required_corrective_recommendations"', '"expected_abstentions"',
        )),
    }
    return {"checks": checks, "reference_pairs": sorted(ref_pairs), "label_source_locators": label_locators,
            "required_specification_fields": sorted(expected_fields), "criterion_retrieval_states": states,
            "required_corrective_actions": len(label.get("required_corrective_recommendations", [])),
            "expected_abstentions": len(label.get("expected_abstentions", [])),
            "baseline_sufficiency_state": context["sufficiency"]["state"], "labeled_sufficiency_state": label["expected_sufficiency"]}


def paired(before, after, manifest=None):
    output = []
    require(before["models"] == after["models"] and len(before["results"]) == len(after["results"]), "Capture plans differ.")
    cases = {(row["id"], row.get("variant", "original")): row for row in [*manifest["cases"], *manifest["variants"]]} if manifest else {}
    for old, new in zip(before["results"], after["results"], strict=True):
        key = {field: new[field] for field in ("case", "trial", "variant")}
        require(all(old[field] == value for field, value in key.items()), "Execution keys differ.")
        pair = {**key, "requests": [], "delivery": new["actual"]["http"], "checks": new["actual"]["checks"],
                "persistence": new["actual"]["persistence"], "classification": new["score"]["classification"],
                "groq_calls": new["actual"]["performance"]["api_calls"]}
        old_trace, new_trace = [entry["actual"]["provider_trace"] for entry in (old, new)]
        for first, second, b_call, a_call in zip(old["requests"], new["requests"], old_trace, new_trace, strict=True):
            stage = b_call["stage"]
            require(stage == a_call["stage"] and first["fixture"] == second["fixture"], "Mock outcome or call count changed.")
            b = measure(first["payload"], before["quota"], b_call, old["actual"])
            a = measure(second["payload"], after["quota"], a_call, new["actual"])
            if stage == "semantic":
                require(first["payload"] == second["payload"], "The conditional verifier request changed.")
            delta = b["total_reservation"] - a["total_reservation"]
            pair["requests"].append({"stage": stage, "before": b, "after": a, "absolute_reduction": delta,
                                     "percentage_reduction": round(100 * delta / b["total_reservation"], 2)})
        if manifest:
            pair["preservation"] = preservation(cases[(key["case"], key["variant"])], old, new, manifest)
        output.append(pair)
    return output


def summarize(rows, options):
    by_model = defaultdict(list)
    primary = [call for row in rows for call in row["requests"] if call["stage"] == "primary"]
    groups = Counter()
    for call in primary:
        groups.update(call["before"]["tokenized_components"])
        groups.subtract(call["after"]["tokenized_components"])
    for row in rows:
        for call in row["requests"]:
            by_model[call["after"]["model"]].append(call)
    by_model_summary = {}
    for model, calls in by_model.items():
        after = [call["after"] for call in calls]
        fit = [row for row in after if row["historical_tpm_band"] != "oversized"]
        fit_reservation = sum(row["total_reservation"] for row in fit)
        windows, window_load = 0, 0
        buffered = HISTORICAL_TPM * (100 - options["safety_buffer_percent"]) // 100
        for row in fit:
            size = row["total_reservation"]
            if not window_load or window_load + size > buffered:
                windows += 1
                window_load = 0
            window_load += size
        expected_output = sum(options["estimated_primary_output_tokens" if call["stage"] == "primary"
                                      else "estimated_semantic_output_tokens"] for call in calls)
        by_model_summary[model] = {
            "calls": len(calls), "primary": sum(call["stage"] == "primary" for call in calls),
            "reservation_before": sum(call["before"]["total_reservation"] for call in calls),
            "reservation_after": sum(item["total_reservation"] for item in after),
            "estimated_input_plus_configured_typical_output": sum(row["input_reservation"] for row in after) + expected_output,
            "minimum_combined_tpm_for_largest_request": max(row["total_reservation"] for row in after),
            "minimum_itpm_for_largest_input": max(row["input_reservation"] for row in after),
            "minimum_otpm_for_largest_ceiling": max(row["completion_ceiling"] for row in after),
            "historical_bands": dict(Counter(row["historical_tpm_band"] for row in after)),
            "historical_windows_lower_bound_for_fitting_calls": ceil(fit_reservation / HISTORICAL_TPM),
            "historical_sequential_planning_windows_for_fitting_calls": windows,
        }
    return {"primary_calls": len(primary), "semantic_scenarios_exercised": sum(len(row["requests"]) for row in rows) - len(primary),
            "primary_component_reduction_ranked": groups.most_common(), "models": by_model_summary}


def conditional_vision(probe, before):
    """Size the alternate image response path without mixing it into canonical replay counts."""
    from app.ai_provider import SEMANTIC_VERIFICATION_PROMPT, semantic_response_format

    before_by_key = {(row["case"], row["trial"], row["variant"]): row for row in before["results"]}
    rows = []
    for row in probe["results"]:
        actual = row["actual"]
        key = {field: row[field] for field in ("case", "trial", "variant")}
        baseline = before_by_key[tuple(key.values())]["actual"]
        require(actual["retrieved_references"] == baseline["retrieved_references"], "Probe reference scope changed.")
        for request, trace in zip(row["requests"], actual["provider_trace"], strict=True):
            if trace["stage"] == "semantic":
                reservation = measure(request["payload"], probe["quota"], trace, actual)
                rows.append({**key, "before_for_same_primary_response": reservation, "after": reservation,
                             "absolute_reduction": 0, "percentage_reduction": 0,
                             "basis": "Alternate mock primary response. Same semantic code and retrieved evidence in both versions."})
                break
        else:
            review = actual["review"][0]
            grounded = next(item for item in review["result"]["criteria"] if item["criterion_key"] == "canvas_dimensions")
            coverage = next(item for item in actual["retrieval"]["evidence_need_coverage"]
                            if "canvas_dimensions" in item["rubric_criterion_ids"])
            scopes = {ref["reference_id"]: ref["chunk_ids"] for ref in coverage["retrieved_references"]}
            references = [{"id": ref["id"], "version": ref["version"], "title": ref["title"][:200],
                           "chunks": [chunk for chunk in ref["chunks"] if chunk["chunk_id"] in scopes[ref["id"]]]}
                          for ref in actual["retrieved_references"] if ref["id"] in scopes]
            model = probe["models"]["image"]
            verifier = {
                "model": model, "max_completion_tokens": 1800, "response_format": semantic_response_format(model),
                "messages": [{"role": "system", "content": SEMANTIC_VERIFICATION_PROMPT},
                             {"role": "user", "content": serialize_model_context({
                                 "findings": [{"finding_id": "criterion:canvas_dimensions", "finding": grounded["feedback"],
                                               "submission_evidence": grounded["evidence"], "reference_ids": sorted(scopes),
                                               "source_evidence_valid": True, "allowed_chunks": scopes}],
                                 "references": references,
                             })}],
            }
            inputs, outputs, _, _ = estimate_payload(verifier, probe["quota"])
            estimated_trace = {"input_token_reservation": inputs, "output_token_reservation": outputs}
            reservation = measure(verifier, probe["quota"], estimated_trace, actual)
            rows.append({**key, "semantic_request_exercised": False, "delivery": actual["http"],
                         "before_for_modeled_candidate": reservation, "after_for_modeled_candidate": reservation,
                         "absolute_reduction": 0, "percentage_reduction": 0,
                         "basis": "The grounded dimension finding did not trigger the verifier. Modeled one candidate using its measured span and actual allowed chunks. Live candidate count and size remain unknown."})
    return rows


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("before", type=Path)
    parser.add_argument("after", type=Path)
    parser.add_argument("previous_before", type=Path)
    parser.add_argument("previous_after", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--visual-probe", type=Path)
    args = parser.parse_args()
    before, after, previous_b, previous_a = map(runner.read_json, (args.before, args.after, args.previous_before, args.previous_after))
    manifest = load(runner.BACKEND / "evaluation/garment_validation_v1/dataset-manifest.json")
    rows = paired(before, after, manifest)
    previous = paired(previous_b, previous_a)
    runner.save_json(runner.safe_file(args.output), {
        "historical_tpm_planning_value": HISTORICAL_TPM, "current_quota_verified": False,
        "original_cases": len({row["case"] for row in rows if row["variant"] == "original"}),
        "planned_executions": len(rows), "summary": summarize(rows, after["quota"]),
        "executions": rows, "previous_dataset_comparison": previous,
        "alternate_visual_semantic_scenarios": conditional_vision(runner.read_json(args.visual_probe), before)
        if args.visual_probe else [],
    })


if __name__ == "__main__":
    main()

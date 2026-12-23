"""Employee-facing projection of general reviews, including archived events."""

from app import text_grounding, visual_grounding
from app.evidence_validation import build_guidance_items
from app.criterion_coverage import blocked_criteria, deliver_criterion_coverage


def _public_sufficiency(snapshot: dict | None) -> dict | None:
    if not snapshot:
        return snapshot
    issues = []
    for item in snapshot.get("issues", []):
        issue = dict(item)
        if issue.get("state") == "ambiguous":
            issue.update(reason="Available evidence could not resolve this finding.",
                         next_action="Confirm the finding against the submission and applicable evidence.")
        issues.append(issue)
    return {**snapshot, "issues": issues}


def public_review(stored: dict, context: dict | None = None) -> tuple[dict, list[dict], dict]:
    """Project approved fields without changing the stored result or its audit."""
    context = dict(context or {})
    result, visible, historical_visual = visual_grounding.public_review(stored)
    if stored.get("kind") == "copywriting":
        return result, visible, context
    coverage = context.get("evidence_need_coverage", [])
    semantic = context.get("semantic_verification_snapshot") or {}
    validation = context.get("evidence_validation_results") or {}
    if historical_visual:
        context.update(semantic_verification_snapshot=None, evidence_validation_results={
            "visual_grounding": {"notice": visual_grounding.WITHHELD_NOTICE},
        })
    elif "visual_grounding" in validation:
        context["evidence_validation_results"] = {
            **validation, "visual_grounding": {"notice": validation["visual_grounding"].get("notice")},
        }
    if "visual_evidence" in stored or visual_grounding.AUDIT_KEY in stored:
        return deliver_criterion_coverage(result, coverage), visible, context

    audit = result.pop(text_grounding.AUDIT_KEY, None)
    if isinstance(audit, dict) and audit.get("method_version") == text_grounding.METHOD_VERSION:
        return {**deliver_criterion_coverage(result, coverage), "text_grounding_containment": True}, visible, context

    rubric = (context.get("rubric") or {}).get("criteria", [])
    descriptors = {item["key"]: f"{item.get('name', '')} {item.get('guidance', '')}"
                   for item in rubric if isinstance(item, dict) and "key" in item}
    projected, verification, _ = text_grounding.ground_text_review(
        result, result, semantic.get("results", {}), historical=True, criterion_descriptors=descriptors,
        blocked_criteria=set(blocked_criteria(coverage)),
        product_name=str((context.get("brand_context") or {}).get("product_name") or ""),
        citation_requirement=text_grounding.employee_citation_requirement([
            *context.get("expected_deliverables", []), *context.get("completion_expectations", []),
            context.get("task_description") or "",
        ]),
    )
    projected = deliver_criterion_coverage(projected, coverage)
    projected["text_grounding_containment"] = True
    projected["guidance"] = build_guidance_items(
        draft=projected, missing_evidence=projected.get("missing_evidence", []), verification_results=verification,
        evidence_need_coverage=coverage,
    )
    if "sufficiency" in projected:
        projected["sufficiency"] = _public_sufficiency(projected["sufficiency"])
    if "sufficiency" in context:
        context["sufficiency"] = _public_sufficiency(context["sufficiency"])
    if semantic:
        context["semantic_verification_snapshot"] = {
            **semantic, "input": None, "results": verification,
        }
    if validation:
        context["evidence_validation_results"] = {
            **validation, "findings": [{key: item[key] for key in (
                "finding", "applicable_requirement", "evidence_validation_state", "locator_validation_state",
                "semantic_support_state",
            )} for item in projected["guidance"]],
        }
    return projected, visible, context


def public_sufficiency(stored: dict, snapshot: dict | None) -> dict | None:
    if text_grounding.AUDIT_KEY in stored or "visual_evidence" in stored or stored.get("kind") == "copywriting":
        return snapshot
    return _public_sufficiency(snapshot)

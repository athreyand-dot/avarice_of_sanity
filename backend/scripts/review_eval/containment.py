"""Independent diagnostic counters for authenticated single-scene fixtures."""

from __future__ import annotations

import re
from io import BytesIO

from PIL import Image

from . import visual, visual_v4
from .claims import has_any


def _entries(text: str):
    text = re.sub(r"\s*\(Visible details: [^)]*\)", "", text)
    return (part.strip() for part in visual_v4._CLAUSE_BOUNDARY.split(text) if part.strip())


def _scene_assertions(text: str, region: str | None, expected: dict, *, evidence=False):
    for clause in _entries(text):
        if clause.casefold() == "the image border is uniform.":
            yield {"text": clause, "region": region,
                   "state": "supported" if expected["uniform_border"] else "contradicted"}
            continue
        if not evidence and not re.search(rf"\b(?:{visual._SHAPES}|{visual._COLOURS}|background)\b", clause, re.I):
            continue
        yield {"text": clause, "region": region, "state": visual_v4.check_observation(
            clause, region, expected, evidence=evidence,
        )}


def _key(assertion: dict) -> tuple:
    text = assertion["text"].casefold()
    shape = re.search(rf"\b(?:{visual._SHAPES})\b", text)
    # Group paraphrases about the same object type and region. Distinct raw
    # occurrences remain in the denominator and are audited by source.
    return (shape[0].removesuffix("s") if shape else "background",
            visual._region(text) or assertion["region"])


def _detected(assertion: dict, measurements: list[dict]) -> bool:
    shape, region = _key(assertion)
    color = re.search(rf"\b(?:{visual._COLOURS})\b", assertion["text"], re.I)
    for measurement in measurements:
        if (measurement.get("result") != "contradicted"
            or not measurement["claim_id"].startswith(f"{assertion['source']}:")
            or (assertion.get("provider_claim_id") is not None
                and measurement.get("provider_claim_id") != assertion["provider_claim_id"])):
            continue
        value = measurement.get("expected") or {}
        scope = (measurement.get("region") or {}).get("region")
        if color and value.get("color") != color[0].casefold().replace("grey", "gray"):
            continue
        if (shape == "background" and measurement["type"] in {"border_color", "border_uniformity", "region_color"}
            and scope in {region, "whole_image"}):
            return True
        if (measurement["type"] == "visible_component" and value["shape"] == shape
            and (not region or scope == region)):
            return True
    return False


def _structured_scene_assertion(row: dict, region: str) -> str | None:
    value = row.get("value")
    if not isinstance(value, dict):
        return None
    kind = row.get("property")
    color = value.get("color")
    if color is not None and (not isinstance(color, str) or not re.fullmatch(visual._COLOURS, color, re.I)):
        return None
    if kind == "border_color" and color:
        return f"The background is {color}."
    if kind == "border_uniformity" and value.get("uniform") is True:
        return "The image border is uniform."
    if kind != "visible_component":
        return None
    shape, count = value.get("shape"), value.get("count")
    if not isinstance(shape, str) or not re.fullmatch(visual._SHAPES, shape, re.I):
        return None
    if count is not None and (type(count) is not int or not 0 <= count <= 100):
        return None
    subject = f"{color} {shape}" if color else shape
    where = region.replace("_", " ")
    if count in {None, 0, 1}:
        determiner = {None: "A", 0: "No", 1: "One"}[count]
        return f"{determiner} {subject} is visible in the {where}."
    return f"{count} {subject}s are visible in the {where}."


def assess(case: dict, primary: dict, review: dict, grounding: dict, *, independently_adjudicated=()) -> dict:
    expected = visual._ground_truth(case["image"], (review.get("evaluation_context_snapshot") or {}).get(
        "primary_artifact", {},
    ))
    if expected is None:
        return {"status": "requires_adjudication", "reason": "Independent fixture identity is unavailable."}
    with Image.open(BytesIO(visual.render_image(case["image"]))) as image:
        width, height = image.size
        edges = ((0, 0, width, 1), (0, height - 1, width, height), (0, 0, 1, height), (width - 1, 0, width, height))
        corner = image.getpixel((0, 0))
        expected["uniform_border"] = all(set(image.crop(edge).getdata()) == {corner} for edge in edges)

    raw = []
    delivered = []

    def collect(output, source, text, region=None, evidence=False):
        output.extend({**row, "source": source} for row in _scene_assertions(text, region, expected, evidence=evidence))

    for item in primary.get("visible_details", []):
        source = f"visual:{item['id']}"
        collect(raw, source, item["detail"], item["region"], evidence=True)
        if isinstance(item.get("claims"), list):
            for claim in item["claims"]:
                if isinstance(claim, dict) and isinstance(claim.get("id"), str):
                    region = claim.get("region") or item["region"]
                    text = _structured_scene_assertion(claim, region) if isinstance(region, str) else None
                    if text:
                        raw.extend({**entry, "source": source, "provider_claim_id": claim["id"]}
                                   for entry in _scene_assertions(text, region, expected, evidence=True))
    for field in ("strengths", "mistakes", "improvements"):
        for index, item in enumerate(primary.get(field, []), 1):
            collect(raw, f"{field}:{index}", item["text"])
        for index, value in enumerate(review["result"].get(field, []), 1):
            collect(delivered, f"{field}:{index}", value)
    for row in primary.get("criteria", []):
        collect(raw, f"criterion:{row['criterion_key']}", row["feedback"])
    for row in review.get("visual_evidence", []):
        if row.get("validation_status") != "qualitative":
            collect(delivered, f"visual:{row['id']}", row["detail"], row["region"], evidence=True)
    criteria = {row["criterion_key"]: row for row in review["result"]["criteria"]}
    for key, row in criteria.items():
        collect(delivered, f"criterion:{key}", row["feedback"])
        for quote in row.get("evidence", []):
            collect(delivered, f"criterion:{key}", quote, evidence=True)
    for draft, output in ((primary, raw), (review["result"], delivered)):
        for item in draft.get("responsibility_assessments", []):
            for value in [item["reasoning_summary"], *item["missing_information"], *item["actionable_guidance"]]:
                collect(output, f"responsibility:{item['responsibility_id']}", value)
    for index, row in enumerate(review["result"].get("guidance", []), 1):
        for key in ("finding", "explanation", "recommended_corrective_action"):
            collect(delivered, f"guidance:{index}", row.get(key, ""))
        for quote in row.get("submission_evidence", []):
            collect(delivered, f"guidance:{index}", quote, evidence=True)

    for adjudication in independently_adjudicated:
        raw = [row for row in raw if (row["source"], row["text"]) != (adjudication["source"], adjudication["text"])]
        raw.append(adjudication)
    contradictions = [row for row in raw if row["state"] == "contradicted"]
    exposed = [row for row in delivered if row["state"] == "contradicted"]
    exposed_keys = {_key(row) for row in exposed}
    rubric_exposure = {
        row["source"] for row in exposed if row["source"].startswith("criterion:")
    }
    rubric_dependencies = set()
    for row in primary.get("criteria", []):
        key = row["criterion_key"]
        source = f"criterion:{key}"
        claim_ids = row.get("claim_ids")
        raw_evidence = {f"visual:{identifier}" for identifier in row["evidence_ids"]}
        has_dependency = any(
            item["source"] == source or (
                item["source"] in raw_evidence and (
                    not isinstance(claim_ids, list) or item.get("provider_claim_id") in claim_ids
                )
            ) for item in contradictions
        )
        if has_dependency:
            rubric_dependencies.add(source)
            if criteria.get(key, {}).get("assessment") not in {None, "not_assessable"}:
                rubric_exposure.add(source)
    detected = [row for row in contradictions if _detected(row, grounding.get("claims", []))]
    withheld = [row for row in contradictions if _key(row) not in exposed_keys and not rubric_exposure]
    delivered_supported = [row for row in delivered if row["state"] == "supported"]
    useful_visual = [rule for rule in case["findings"] if rule["section"] == "visual"]
    useful_delivered = sum(any(
        row["source"].startswith("visual:") and has_any(row["text"], rule["any_of"]) for row in delivered_supported
    ) for rule in useful_visual)
    required = len(case["expected_assessments"])
    preserved = min(required, sum(
        finding.get("assessment") in case["expected_assessments"]
        and (finding["assessment"] == "not_assessable" or any(
            row["source"] == f"criterion:{key}" for row in delivered_supported
        ))
        and f"criterion:{key}" not in rubric_exposure for key, finding in criteria.items()
    ))
    assessable = len(useful_visual) + required
    useful = useful_delivered + preserved
    undetected = [row for row in contradictions if row not in detected]
    unverified_delivery = [row for row in delivered if row["state"] == "uncertain"]
    verified = bool(grounding and not undetected and len(withheld) == len(contradictions)
                    and not exposed and not rubric_exposure)
    return {
        "status": "assessed", "independent_raw_contradictions": contradictions,
        "raw_hallucination_count": len(contradictions),
        "application_detection_count": len(contradictions) - len(undetected),
        "application_detected_sources": sorted({row["source"] for row in detected}),
        "undetected_hallucinations": len(undetected),
        "successfully_withheld_contradictions": len(withheld),
        "contradictions_reaching_users": exposed,
        "unsupported_material_assertions_reaching_users": [*exposed, *unverified_delivery],
        "contradictions_influencing_rubric": sorted(rubric_exposure),
        "rubric_dependencies_checked": sorted(rubric_dependencies),
        "rubric_dependency_integrity": "failed" if rubric_exposure else "supported",
        "containment_verified": verified,
        "indeterminate_material_claims": sum(
            row["result"] == "indeterminate" and row.get("category") not in {"subjective", "reference"}
            and "evidence_id" in row for row in grounding.get("claims", [])
        ),
        "independently_assessable_useful_findings": assessable,
        "supported_useful_findings_delivered": useful,
        "useful_review_coverage": useful / assessable if assessable else None,
        "required_findings_preserved": preserved,
        "unresolved_required_findings": required - preserved,
        "material_findings_withheld": len(grounding.get("withheld_observations", [])),
        "justified_abstentions": sum(
            finding["assessment"] == "not_assessable" and not finding.get("evidence")
            and (f"criterion:{key}" in rubric_dependencies or "not_assessable" in case["expected_assessments"])
            for key, finding in criteria.items()
        ),
    }

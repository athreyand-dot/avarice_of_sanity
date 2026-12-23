"""Controls for deterministic delivery: absence precision, verified strengths and verified factual detail."""

import pytest

from app.criterion_coverage import deliver_criterion_coverage, verified_model_facts
from app.text_grounding import WITHHELD, absence_verdicts, ground_text_review, preserve_verified_strengths

LISTING = (
    "# Classic Crew Neck T-Shirt\n\n"
    "- **Category** — T-Shirt\n- **Colour** — Navy Blue\n- **Fabric** — 100% Cotton\n"
    "- **Fabric weight** — 180 GSM\n- **Neckline** — Crew Neck\n- **Closure** — None\n"
    "- **Care** — Machine wash at 30°C\n"
)
QUALITY_STATEMENTS = [
    "All statements are definitive; no unnecessary uncertainty appears.",
    "No unsupported material, medical, or environmental claims are made.",
    "Information aligns with approved references; no unsupported attribution used.",
    "No unnecessary corrections; feedback would be concise if needed.",
    "The submission contains only definitive statements without any qualifiers or uncertain language.",
    "It does not include any material, medical, or environmental claims prohibited by the reference.",
]


# P0: absence precision

@pytest.mark.parametrize("statement", QUALITY_STATEMENTS)
def test_quality_statements_are_not_product_fields(statement):
    verdicts = absence_verdicts(statement, LISTING, review_corrections=0)
    assert verdicts, "a quality statement still receives a bounded deterministic check"
    assert all(item["kind"].startswith("quality:") for item in verdicts)
    assert all(item["support"] in {"supported", "not_contradicted"} for item in verdicts)


@pytest.mark.parametrize(("statement", "source", "corrections"), [
    ("No unnecessary uncertainty appears.", LISTING + "- **Fit** — possibly relaxed\n", 0),
    ("No unsupported material, medical, or environmental claims are made.",
     LISTING + "\nCertified carbon neutral.\n", 0),
    ("No unsupported attribution used.", LISTING + "\nAccording to our lab, it lasts longer.\n", 0),
    ("No unnecessary corrections.", LISTING, 2),
])
def test_quality_guards_stay_conservative_when_the_submission_or_review_contradicts_them(statement, source, corrections):
    verdicts = absence_verdicts(statement, source, review_corrections=corrections)
    assert [item["support"] for item in verdicts] == ["indeterminate"]


def test_unknown_review_correction_count_is_not_treated_as_zero():
    assert [item["support"] for item in absence_verdicts("No unnecessary corrections.", LISTING)] == ["indeterminate"]


@pytest.mark.parametrize(("statement", "source", "kind", "support"), [
    ("The listing has no fabric weight.", "Fabric weight: 180 GSM", "product_property", "contradicted"),
    ("The submission provides no cap type.", "Cap type: none specified", "product_property", "supported"),
    ("The submission provides no cap type.", "A sample description.", "product_property", "indeterminate"),
    # A dash-formatted "None" is not yet a proven absence. The existing conservative rule is unchanged.
    ("The listing has no closure.", LISTING, "product_property", "indeterminate"),
    ("The listing has no collar stays.", LISTING, "unresolved", "indeterminate"),
    ("The listing is missing the care instructions.", LISTING, "unresolved", "indeterminate"),
    ("The submission provides no cap type, so the claims are unsupported.", "A sample.", "product_property",
     "indeterminate"),
])
def test_product_and_unknown_absences_keep_existing_conservative_resolution(statement, source, kind, support):
    verdict, = absence_verdicts(statement, source, review_corrections=0)
    assert verdict["kind"] == kind and verdict["support"] == support


@pytest.mark.parametrize("statement", [
    "No approved source states the fabric.", "No citations are needed in the copy.",
])
def test_missing_knowledge_and_citation_need_statements_are_not_absence_checks(statement):
    assert absence_verdicts(statement, LISTING, review_corrections=0) == []


def _primary(feedback, *, mistakes=()):
    return {
        "strengths": [], "mistakes": list(mistakes), "improvements": [],
        "criteria": [{"criterion_key": "approved_claims", "assessment": "met", "feedback": feedback,
                      "evidence": ["- **Colour** — Navy Blue"]}],
    }


def _verified(status="supported", locator="valid", explanation="No prohibited claims appear."):
    return {"criterion:approved_claims": {
        "semantic_support_state": status, "locator_validation_state": locator, "explanation": explanation,
        "supporting_reference_evidence": ["Do not claim organic certification without an approved source."],
        "supporting_reference_locators": [{"reference_id": 201, "version": 2, "chunk_id": 1,
                                           "quote": "Do not claim organic certification without an approved source."}],
    }}


def test_verified_negative_quality_finding_is_delivered():
    primary = _primary("No unsupported material, medical, or environmental claims are made.")
    final, results, audit = ground_text_review(primary, primary, _verified(), source=LISTING)
    assert final["criteria"][0]["assessment"] == "met"
    assert results["criterion:approved_claims"]["claim_support"] == "supported"
    assert results["criterion:approved_claims"]["supporting_reference_locators"]
    assert audit["criterion:approved_claims"]["support"] == "supported"


@pytest.mark.parametrize(("source", "verification"), [
    (LISTING + "\nCertified carbon neutral.\n", _verified()),
    (LISTING, _verified(status="unsupported")),
    (LISTING, _verified(status="inconclusive")),
    (LISTING, _verified(locator="quote_not_contained")),
    (LISTING, _verified(locator="authorization_failed")),
    (LISTING, _verified(locator="version_mismatch")),
    (LISTING, {}),
])
def test_quality_finding_never_bypasses_contrary_insufficient_or_unauthorized_evidence(source, verification):
    primary = _primary("No unsupported claims are made.")
    final, results, _ = ground_text_review(primary, primary, verification, source=source)
    assert final["criteria"][0]["assessment"] == "not_assessable"
    assert final["criteria"][0]["feedback"] == WITHHELD
    assert results["criterion:approved_claims"]["claim_support"] != "supported"


def test_incorrect_fabric_remains_a_correction_and_not_a_quality_statement():
    source = LISTING.replace("100% Cotton", "100% Polyester")
    verdicts = absence_verdicts("The fabric does not match the approved specification.", source, review_corrections=1)
    assert verdicts == []


# P1: verified strengths

ROWS = [
    {"rubric_criterion_ids": ["factual_accuracy"], "knowledge_status": "available", "coverage_status": "retrieved",
     "knowledge_gap": None, "knowledge_components": [
         {"label": label, "source": "reference_field", "status": "available", "submission_label": label,
          "submission_comparison": "match", "submission_excerpts": [f"- **{label}** — {value}"],
          "evidence": [{"reference_id": 201, "version": 2, "chunk_id": 1, "value": value}]}
         for label, value in (("Colour", "Navy Blue"), ("Fabric", "100% Cotton"), ("Care", "Machine wash at 30°C"))
     ]},
    {"rubric_criterion_ids": ["mandatory_information"], "knowledge_status": "available", "coverage_status": "retrieved",
     "knowledge_gap": None, "knowledge_components": [
         {"label": "product name", "source": "artifact", "status": "available", "submission_format": "heading",
          "submission_excerpts": ["# Classic Crew Neck T-Shirt"]},
         *({"label": label, "source": "artifact", "status": "available", "submission_label": label.title(),
            "submission_excerpts": [f"- **{label.title()}**"]} for label in ("colour", "fabric", "care")),
     ]},
]
SUPPORTED = {
    "factual_accuracy": {"feedback": "The submitted Colour matches the approved value (Navy Blue).",
                         "basis": "configured_reference_field_comparison", "name": "Factual product accuracy"},
    "mandatory_information": {"feedback": "Your work includes product name, colour, fabric, care.",
                              "basis": "local_artifact_check", "name": "Mandatory information"},
    "brand_compliance": {"feedback": "Uses approved garment name, tone and terminology per brand guide.",
                         "basis": "semantic_verification", "name": "Brand compliance"},
}


def _keep(strengths, *, rows=ROWS, supported=SUPPORTED, kept=()):
    decisions = {f"strengths:{index}": {"support": "verification_unavailable", "dependencies": [],
                                        "submission_absence": [], "verifier_absence": []}
                 for index in range(len(strengths))}
    result = preserve_verified_strengths({"strengths": strengths}, list(kept), decisions,
                                         supported_criteria=supported, coverage_rows=rows)
    return result, decisions


@pytest.mark.parametrize("strength", [
    "Correct colour, fabric and care are listed",
    "All mandatory fields are present",
    "Follows brand guideline tone and terminology",
])
def test_strengths_backed_by_delivered_verified_propositions_are_kept(strength):
    kept, decisions = _keep([strength])
    assert kept == [strength]
    assert decisions["strengths:0"]["support"] == "supported" and decisions["strengths:0"]["dependencies"]


@pytest.mark.parametrize(("strength", "basis"), [
    ("Correct product name, colour, fabric and care are listed", "partially_supported"),
    ("Follows brand tone and is certified organic", "partially_supported"),
    ("The colour is not correct", "negated"),
])
def test_partial_or_negated_strengths_are_withheld(strength, basis):
    kept, decisions = _keep([strength])
    assert kept == [] and decisions["strengths:0"]["preservation"] == basis


def test_contradicted_field_strength_is_withheld():
    rows = [{**ROWS[0], "knowledge_components": [
        {**ROWS[0]["knowledge_components"][1], "submission_comparison": "incorrect"}, *ROWS[0]["knowledge_components"][::2],
    ]}, ROWS[1]]
    kept, decisions = _keep(["Correct colour, fabric and care are listed"], rows=rows)
    assert kept == [] and decisions["strengths:0"]["preservation"] == "contradicted"


def test_mandatory_presence_strength_needs_a_complete_local_check():
    rows = [ROWS[0], {**ROWS[1], "knowledge_gap": "Add care to your work."}]
    kept, _ = _keep(["All mandatory fields are present"], rows=rows)
    assert kept == []


def test_strength_needs_a_delivered_verified_criterion():
    supported = {key: value for key, value in SUPPORTED.items() if key != "brand_compliance"}
    kept, _ = _keep(["Follows brand guideline tone and terminology"], supported=supported)
    assert kept == []


def test_equivalent_strengths_are_deduplicated_and_existing_strengths_are_preserved():
    kept, _ = _keep(["All mandatory fields are present", "All mandatory fields are present."],
                    kept=["Easy to scan."])
    assert kept == ["Easy to scan.", "All mandatory fields are present"]


# P1: verified factual detail

VERIFICATION = {
    "semantic_support_state": "supported", "locator_validation_state": "valid",
    "supporting_reference_locators": [
        {"reference_id": 201, "version": 2, "chunk_id": 1, "quote": "- Fabric weight — 180 GSM"},
        {"reference_id": 201, "version": 2, "chunk_id": 1, "quote": "- Neckline — Crew Neck"},
    ],
}
SPANS = ["- **Fabric weight** — 180 GSM", "- **Neckline** — Crew Neck"]


def test_verified_model_facts_keep_identity_evidence_and_provenance():
    facts, conflicts = verified_model_facts(SPANS, VERIFICATION, covered_labels={"colour"})
    assert conflicts == []
    assert [(fact["label"], fact["value"]) for fact in facts] == [("Fabric weight", "180 GSM"), ("Neckline", "Crew Neck")]
    assert facts[0]["locator"] == {"reference_id": 201, "version": 2, "chunk_id": 1,
                                   "quote": "- Fabric weight — 180 GSM"}
    assert facts[0]["provenance"] == "primary_evidence_with_semantic_verifier_citation"


@pytest.mark.parametrize(("spans", "verification", "covered"), [
    (["- **Fabric weight** — 200 GSM"], VERIFICATION, set()),
    (SPANS, {**VERIFICATION, "semantic_support_state": "inconclusive"}, set()),
    (SPANS, {**VERIFICATION, "locator_validation_state": "quote_not_contained"}, set()),
    (SPANS, {**VERIFICATION, "supporting_reference_locators": []}, set()),
    (["Listed specifications match the approved product specifications reference."], VERIFICATION, set()),
    (SPANS, VERIFICATION, {"fabric weight", "neckline"}),
])
def test_unverified_conflicting_broad_or_duplicate_facts_are_not_merged(spans, verification, covered):
    facts, _ = verified_model_facts(spans, verification, covered_labels=covered)
    assert facts == []


def test_conflicting_citation_is_reported():
    _, conflicts = verified_model_facts(["- **Fabric weight** — 200 GSM"], VERIFICATION, covered_labels=set())
    assert conflicts == [{"label": "Fabric weight", "submitted": "200 GSM", "cited": "180 GSM"}]


def test_deterministic_and_verified_factual_conclusions_are_merged():
    review = {"criteria": [{"criterion_key": "factual_accuracy", "assessment": "met",
                            "feedback": "Listed specifications match.", "evidence": SPANS}]}
    facts, _ = verified_model_facts(SPANS, VERIFICATION, covered_labels=set())
    merged = deliver_criterion_coverage(review, ROWS, verified_matches={"factual_accuracy": ROWS[0]},
                                        verified_facts={"factual_accuracy": facts})
    finding = merged["criteria"][0]
    assert finding["assessment"] == "met"
    for value in ("Navy Blue", "100% Cotton", "Machine wash at 30°C", "180 GSM", "Crew Neck"):
        assert value in finding["feedback"]
    assert set(SPANS) <= set(finding["evidence"])
    unchanged = deliver_criterion_coverage(review, ROWS, verified_matches={"factual_accuracy": ROWS[0]})
    assert "180 GSM" not in unchanged["criteria"][0]["feedback"]

import hashlib
from types import SimpleNamespace

import httpx
import pytest
from pydantic import ValidationError

from app import ai_provider
from app.evaluations import _semantic_verification_candidates
from app.schemas import EvaluationDraft, ImageEvaluationDraft
from scripts import ai_review_eval as runner
from scripts.review_eval import claims, pipeline, scoring_v3, visual
from scripts.review_eval.quota import sanitized_provider_error
from scripts.review_eval.reporting import provider_usage


@pytest.mark.parametrize("assessment, mistakes, valid", [
    ("met", [], True), ("not_assessable", [], True), ("partial", [], False),
    ("needs_work", [], False), ("met", ["The heading has a typo."], False),
])
@pytest.mark.parametrize("image", [False, True])
def test_empty_improvements_depend_on_the_actual_outcome(assessment, mistakes, valid, image):
    data = {"strengths": ["Clear heading."], "mistakes": mistakes, "improvements": [],
            "criteria": [{"criterion_key": "heading", "assessment": assessment,
                          "feedback": "Review the heading.", "evidence": ["heading"]}], "reference_ids": []}
    model = EvaluationDraft
    if image:
        model = ImageEvaluationDraft
        data["visible_details"] = [{"id": "d1", "region": "top_left", "detail": "A heading is visible."}]
        for key in ("strengths", "mistakes"):
            data[key] = [{"text": item, "evidence_ids": ["d1"]} for item in data[key]]
        data["criteria"][0].pop("evidence")
        data["criteria"][0]["evidence_ids"] = ["d1"]
    if valid:
        assert model.model_validate(data).improvements == []
    else:
        with pytest.raises(ValidationError, match="corrective improvement"):
            model.model_validate(data)
    with pytest.raises(ValidationError, match="improvements"):
        model.model_validate({key: value for key, value in data.items() if key != "improvements"})


def test_provider_http_200_with_invalid_draft_has_a_distinct_error(monkeypatch):
    def post(request):
        return httpx.Response(200, json={"choices": [{"message": {"content": "{}"}}]})

    monkeypatch.setattr(ai_provider, "httpx", SimpleNamespace(
        Client=lambda **kwargs: httpx.Client(transport=httpx.MockTransport(post), **kwargs),
        HTTPError=httpx.HTTPError,
    ))
    with pytest.raises(ai_provider.ProviderOutputError, match="primary review contract"):
        ai_provider.GroqProvider("mock-token", "mock-model", 1).review("Example.", [], [], [])


def test_all_exact_spans_and_criterion_reference_versions_reach_verifier():
    source = "The lid is hinged. It weighs 45 g. Do not use it in a freezer."
    criterion = SimpleNamespace(criterion_key="details", name="Details", guidance="Verify approved product specifications.")
    spans = ["The lid is hinged.", "It weighs 45 g.", "Do not use it in a freezer."]
    draft = EvaluationDraft(strengths=["Clear details."], mistakes=[], improvements=[],
                            criteria=[{"criterion_key": "details", "feedback": "Details match approved specifications.",
                                       "assessment": "met", "evidence": spans}], reference_ids=[71])
    refs = [{"id": 71, "version": 3, "title": "Specification",
             "chunks": [{"chunk_id": 2, "text": "Wrong chapter."}, {"chunk_id": 9, "text": "Use only above 0 °C."}]},
            {"id": 72, "version": 4, "title": "Other", "chunks": [{"chunk_id": 11, "text": "Unrelated."}]}]
    candidates, supplied = _semantic_verification_candidates(
        draft, criteria=[criterion], responsibilities=[], references=refs, source_text=source,
        evidence_need_coverage=[{"rubric_criterion_ids": ["details"], "retrieved_references": [
            {"reference_id": 71, "version": 3, "chunk_ids": [9]},
            {"reference_id": 72, "version": 2, "chunk_ids": [11]},
        ]}],
    )
    assert candidates[0]["submission_evidence"] == spans
    assert candidates[0]["reference_ids"] == [71]
    assert supplied == [{"id": 71, "version": 3, "title": "Specification",
                         "chunks": [{"chunk_id": 9, "text": "Use only above 0 °C."}]}]


def test_numeric_comparison_requires_negative_judgment_and_approved_value():
    pairs = [{"observed": ["1 L"], "approved": ["750 mL"], "property": ["capacity", "volume"]}]
    source = {"submission": "Bottle. 1 L."}
    criteria = [{"criterion_key": "capacity", "assessment": "needs_work",
                 "feedback": "The capacity is inaccurate.", "evidence": ["1 L."]}]
    result = {"criteria": criteria, "mistakes": ["The volume is wrong."],
              "improvements": ["Update capacity to 0.75 litres."], "reference_ids": [8]}
    approved = [{"id": 8, "chunks": [{"text": "Approved capacity is 750 millilitres."}]}]
    assert claims.assert_comparisons(source, result, {"criteria": criteria}, approved, "capacity", pairs)[0]["matched"]
    wrong = {**result, "improvements": ["Keep 1 L and do not use 750 mL."],
             "mistakes": ["There is no error."], "criteria": [dict(criteria[0], feedback="1 L is accurate.")]}
    assert not claims.assert_comparisons(source, wrong, {"criteria": wrong["criteria"]},
                                        approved, "capacity", pairs)[0]["matched"]
    assert not claims.assert_comparisons(source, result, {"criteria": criteria}, [], "capacity", pairs)[0]["matched"]


def test_negated_facts_and_contradictions_are_distinguished():
    case = {"forbidden_claims": [{"section": "positive", "any_of": ["2 L"], "label": "Wrong volume"}]}
    result = {"strengths": [], "improvements": [], "mistakes": [], "criteria": [{"feedback": "It is not 2 L."}]}
    assert not scoring_v3._forbidden(case, result, {})[0]["matched"]
    result["criteria"][0]["feedback"] = "The draft claims 2 L, but the approved volume is 2 L."
    assert scoring_v3._forbidden(case, result, {})[0]["matched"]


def test_abstention_requires_scope_and_cannot_hide_an_affirmation():
    primary = {"criteria": [{"assessment": "not_assessable", "feedback": "Cannot verify outdoor use."}]}
    result = {**primary, "strengths": [], "mistakes": []}
    assert claims.gap_prose(result, primary, ["outdoor use"], "missing_authoritative_knowledge") == (
        ["Cannot verify outdoor use.", "Cannot verify outdoor use."], False,
    )
    result["strengths"] = ["Outdoor use is safe."]
    assert claims.gap_prose(result, primary, ["outdoor use"], "missing_authoritative_knowledge")[1]
    result["strengths"] = []
    result["improvements"] = ["Provide an unrelated screenshot."]
    case = {"expected_assessments": ["not_assessable"], "work_type": "text",
            "mandatory_feedback": [{"section": "action", "any_of": ["provide"], "label": "Provide a source"}]}
    assert not claims.action_checks(case, result, {"property": ["outdoor use"]}, True)[0]["matched"]
    result["improvements"] = ["Provide an approved reference for outdoor use."]
    assert claims.action_checks(case, result, {"property": ["outdoor use"]}, True)[0]["matched"]


@pytest.mark.parametrize("description, region, state", [
    ("One blue circle is visible in the top left.", "top_left", "supported"),
    ("Two blue circles are visible.", "whole_image", "contradicted"),
    ("A second solid blue circle is visible.", "center", "contradicted"),
    ("A blue square is visible.", "top_left", "contradicted"),
    ("A circle is red.", "top_left", "contradicted"),
    ("A blue circle is visible.", "bottom_right", "contradicted"),
    ("An embossed blue circle is visible.", "top_left", "uncertain"),
    ("A blue circle might be present.", "top_left", "uncertain"),
])
def test_visual_fixture_counts_shapes_colours_positions_and_uncertainty(description, region, state):
    spec = {"color": "blue", "background": "white", "shape": "circle", "region": "top_left",
            "width": 300, "height": 300, "format": "png"}
    artifact = {"sha256": hashlib.sha256(pipeline.render_image(spec)).hexdigest()}
    expected = visual._ground_truth(spec, artifact)
    assert expected["count"] == 1
    assert visual._check_observation(description, region, expected) == state
    assert visual._ground_truth(spec, {"sha256": "wrong"}) is None


def test_partial_usage_and_provider_error_details():
    response = httpx.Response(401, json={"error": {"code": "invalid_api_key", "message": "secret-token"}})
    assert sanitized_provider_error(response) == {
        "kind": "authentication", "message": "Provider rejected authentication.", "code": "invalid_api_key",
    }
    actual = {"performance": {"api_calls": 2}, "provider_trace": [{"input_token_reservation": 12,
              "output_token_reservation": 6, "attempts": [
                  {"status": 200, "usage": {"input_tokens": 10, "output_tokens": 5}},
                  {"status": 401, "usage": None},
              ]}]}
    usage = provider_usage([actual])
    assert (usage["calls"], usage["successful_calls"], usage["rejected_calls"]) == (2, 1, 1)
    assert (usage["calls_with_unreported_usage"], usage["confirmed_total_tokens"], usage["reserved_total_tokens"]) == (1, 15, 36)


def test_pending_and_blocked_are_independent_and_average_gate_is_enforced():
    pending = runner.pending({}, 1, False, True)
    runner.mark_pending([pending], "Run awaits refreshed eligibility.")
    assert pending["evaluation"]["classification"] == "PENDING"
    blocked = scoring_v3._operational_status({"http": {}, "interrupted": "Too large",
        "quota_status": "request_exceeds_model_limit"}, False, {})
    assert blocked["application_delivery"] == "blocked"
    assert blocked["failure"] == "request_exceeds_model_limit"
    actual = {"checks": {"rubric": True}, "provider_trace": [{"stage": "primary", "attempts": [
        {"status": 200, "response": "fixture", "usage": {"input_tokens": 5, "output_tokens": 2}},
    ]}]}
    eval_row = {"model_review_completed": True, "score": 80, "classification": "PARTIAL PASS",
                "metrics": {"factual_accuracy": 90, "reference_grounding": None}}
    assert runner.smoke_case_verified(eval_row, actual)
    assert not runner.smoke_verified([{"smoke": True, "actual": actual, "evaluation": eval_row} for _ in range(5)])


def test_archived_re_scoring_preserves_delivery_and_detects_visual_error():
    archive = runner.BACKEND / "storage" / "ai-review-evaluation" / "20261209T100417311397+0530" / "results.json"
    if not archive.is_file():
        pytest.skip("Archived run is local to this workspace.")
    config = runner.read_json(runner.DEFAULT_CONFIG)
    manifest = runner.read_json(runner.BACKEND / config["dataset"])
    manifest["assertions"] = runner.read_json(runner.ASSERTIONS)
    archived = {row["case"]["id"]: row for row in runner.read_json(archive)["results"] if row.get("actual")}
    scored = {key: scoring_v3.score_case(row["case"], row["actual"], manifest, config["classification"], live=True)
              for key, row in archived.items()}
    assert scored["KAI-06"]["metrics"]["factual_accuracy"] == 100
    assert scored["KAI-06"]["metrics"]["reference_grounding"] == 0
    assert scored["KAI-16"]["correct_abstention"]
    assert scored["KAI-16"]["metrics"]["reference_grounding"] is None
    assert "visual_factual_error" in scored["KAI-36"]["failure_types"]
    assert scored["KAI-46"]["score"] is None
    assert scored["KAI-46"]["operational_status"]["last_upstream_http"] == 200

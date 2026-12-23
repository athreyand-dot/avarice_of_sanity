from copy import deepcopy
import base64
import hashlib
import json
from types import SimpleNamespace

import httpx
import pytest

from app import ai_provider
from app.evaluations import EvaluationFailure, _validate_draft
from app.model_context import serialize_model_context
from app.schemas import EvaluationDraft
from scripts import ai_review_eval as runner
from scripts.review_eval import pipeline, scoring_v4, visual_v4
from scripts.review_eval.acceptance import assess_smoke_gate
from scripts.review_eval.request_preflight import measure_payload


def test_compact_serialization_keeps_order_unicode_and_exact_evidence():
    context = {
        "submission": "Привет, नमस्ते  μm\n  two spaces\t🟣",
        "criteria": [{"key": "fit", "guidance": "Keep the line breaks.\n\n"}],
        "references": [{"id": 21, "version": 3, "chunks": [{"chunk_id": 9, "text": " 50  μm. \n"}]}],
        "evidence": [" 50  μm. \n", "quotes \" and tabs\t"],
    }
    previous = json.dumps(context, ensure_ascii=True)
    compact = serialize_model_context(context)
    assert len(compact) < len(previous)
    assert json.loads(compact) == json.loads(previous) == context
    assert list(json.loads(compact)) == list(context)
    assert json.loads(compact)["references"][0]["chunks"][0]["text"] == context["evidence"][0]


def test_formal_model_bound_text_and_image_use_compact_json(monkeypatch):
    requests = []

    def respond(request):
        payload = json.loads(request.content)
        requests.append(payload)
        content = payload["messages"][-1]["content"]
        review = {"strengths": ["The sample is clear."], "mistakes": [], "improvements": [],
                  "criteria": [{"criterion_key": "fit", "assessment": "met", "feedback": "The sample is clear.",
                               "evidence": [" A  café. \n"]}], "reference_ids": []}
        if isinstance(content, list):
            review.update(
                strengths=[{"text": "The region is visible.", "evidence_ids": ["v1"]}],
                visible_details=[{"id": "v1", "region": "top_left", "detail": "A red square is visible."}],
                criteria=[{"criterion_key": "fit", "assessment": "met", "feedback": "The region is visible.",
                           "evidence_ids": ["v1"]}],
            )
        elif "findings" in json.loads(content):
            review = {"results": []}
        return httpx.Response(200, json={"choices": [{"message": {"content": json.dumps(review)}}]})

    monkeypatch.setattr(ai_provider, "httpx", SimpleNamespace(
        Client=lambda **kwargs: httpx.Client(transport=httpx.MockTransport(respond), **kwargs),
        HTTPError=httpx.HTTPError,
    ))
    source = " A  café. \n"
    criteria = [{"key": "fit", "name": "Fit", "guidance": "Use  spacing.\nDon't alter it."}]
    references = [{"id": 91, "version": 6, "title": "Guide", "markdown_excerpt": "μm  文"}]
    image = pipeline.render_image({"format": "png", "shape": "square", "color": "red", "background": "white",
                                   "region": "top_left", "width": 300, "height": 300})
    text = ai_provider.GroqProvider("mock-key", "text-test", 1)
    vision = ai_provider.GroqVisionProvider("mock-key", "vision-test", 1)
    assert text.review(source, criteria, references, []).criteria[0].evidence == [source]
    vision.review_image(image, "image/png", criteria, references, [])
    text.verify_evidence_batch([{"finding_id": "criterion:fit", "submission_evidence": [source]}], references)
    txt = requests[0]["messages"][-1]["content"]
    vis = requests[1]["messages"][-1]["content"]
    sem = requests[2]["messages"][-1]["content"]
    for context in (txt, vis[0]["text"], sem):
        assert context == serialize_model_context(json.loads(context))
        assert json.loads(context)["references"] == references
    assert json.loads(txt)["criteria"] == criteria
    assert json.loads(sem)["findings"][0]["submission_evidence"] == [source]
    assert base64.b64decode(vis[1]["image_url"]["url"].split(",", 1)[1], validate=True) == image
    assert "only the submitted image can show what is present" in requests[1]["messages"][0]["content"]
    assert "not_assessable" in requests[1]["messages"][0]["content"]
    assert ai_provider._STRUCTURED_VISUAL_RULE in requests[1]["messages"][0]["content"]
    assert requests[1]["max_completion_tokens"] == ai_provider.VISION_COMPLETION_LIMIT
    assert requests[2]["max_completion_tokens"] == 1800
    assert text.call_counts["primary_evaluation"] == text.call_counts["semantic_verification"] == 1
    assert vision.call_counts["primary_evaluation"] == 1


def test_local_sizing_keeps_completion_ceiling_and_handles_quota_bands():
    from app.ai_provider import _VISUAL_EVIDENCE_RULE

    context = {"references": [{"id": i, "version": 3, "text": "Exact  span\n"} for i in range(40)]}
    payload = {"model": "fixture-model", "max_completion_tokens": 100, "messages": [
        {"role": "system", "content": "Review this sample."},
        {"role": "user", "content": serialize_model_context(context)},
    ]}
    quota = {"tokenizer_files": {}, "input_bytes_per_token": 3, "prompt_token_overhead": 128,
             "vision_input_reservation": 2048}
    first = measure_payload(payload, context, quota, {"fixture-model": {"tpm": 8000}}, _VISUAL_EVIDENCE_RULE)
    cap = first["after"]["reservation"]
    exact = measure_payload(payload, context, quota, {"fixture-model": {"tpm": cap}}, _VISUAL_EVIDENCE_RULE)
    assert exact["before"]["fit"] == "oversized"
    assert exact["after"]["fit"] == "near_limit"
    assert exact["after"]["completion_ceiling"] == exact["before"]["completion_ceiling"] == 100
    assert exact["decoded_context_equivalent"]
    smaller = measure_payload(payload, context, quota, {"fixture-model": {"tpm": cap - 1}}, _VISUAL_EVIDENCE_RULE)
    assert smaller["after"]["fit"] == "oversized"


def test_provider_evidence_whitespace_is_preserved_and_checked_exactly():
    draft = EvaluationDraft(strengths=["The example is clear."], mistakes=[], improvements=[], reference_ids=[],
                            criteria=[{"criterion_key": "sample", "assessment": "met",
                                       "feedback": "The example is clear.", "evidence": ["  café. \n"]}])
    criterion = SimpleNamespace(criterion_key="sample")
    assert draft.criteria[0].evidence == ["  café. \n"]
    with pytest.raises(EvaluationFailure) as error:
        _validate_draft(draft, source_text="café.", criteria=[criterion], reference_ids=set(), responsibilities=[])
    assert error.value.reason == "invalid_provider_evidence"
    _validate_draft(draft, source_text="  café. \n", criteria=[criterion], reference_ids=set(), responsibilities=[])


@pytest.mark.parametrize(("text", "region", "evidence", "state"), [
    ("The rubric requires a blue square.", None, False, "requirement_only"),
    ("The rubric requires a blue square.", "center", True, "uncertain"),
    ("A red square is visible.", "top_left", True, "supported"),
    ("A second square is visible.", "center", True, "contradicted"),
    ("Two red squares are visible.", "top_left", True, "contradicted"),
    ("A red square is visible.", "center", True, "contradicted"),
    ("A green square is visible.", "top_left", True, "contradicted"),
    ("The green square is missing.", "center", False, "supported"),
    ("The red square is missing.", "top_left", False, "contradicted"),
    ("No second square is visible.", "whole_image", False, "supported"),
    ("It is not sure whether a square is visible.", None, False, "uncertain"),
])
def test_visual_fixture_assertions_distinguish_requirements_presence_and_absence(text, region, evidence, state):
    expected = {"count": 1, "shape": "square", "color": "red", "region": "top_left", "background": "white"}
    assert visual_v4.check_observation(text, region, expected, evidence=evidence) == state


def test_visual_requirement_alone_cannot_supply_scene_evidence():
    spec = {"format": "png", "shape": "square", "color": "red", "region": "top_left", "background": "white",
            "width": 300, "height": 300}
    case = {"image": spec, "findings": [{"section": "visual", "any_of": ["red", "square"]}]}
    sha = hashlib.sha256(pipeline.render_image(spec)).hexdigest()
    review = {
        "evaluation_context_snapshot": {"primary_artifact": {"sha256": sha}},
        "visual_evidence": [{"region": "whole_image", "detail": "The background is white."}],
        "result": {"strengths": [], "mistakes": [], "improvements": [], "criteria": [
            {"assessment": "not_assessable", "feedback": "Cannot tell whether a square is present."},
        ]},
    }
    result = visual_v4.audit_visual(case, review, {})
    assert result["state"] == "adjudication_required"
    assert result["withheld_observations"] == ["Cannot tell whether a square is present."]
    review["visual_evidence"].append({"region": "top_left", "detail": "A red square is visible."})
    assert visual_v4.audit_visual(case, review, {})["state"] == "supported"
    review["evaluation_context_snapshot"]["primary_artifact"]["sha256"] = "other"
    assert visual_v4.audit_visual(case, review, {})["state"] == "adjudication_required"


@pytest.mark.parametrize(("feedback", "quote", "state", "matched"), [
    ("Features match reference; no discrepancy found.", "The flask has 500 mL.", "supported", True),
    ("No discrepancy found with the product details.", "The flask has 500 mL.", "supported", True),
    ("The flask does not have 500 mL.", "The flask has 500 mL.", "supported", False),
    ("Features match; however, the 500 mL capacity is incorrect.", "The flask has 500 mL.", "supported", False),
    ("No mismatch was found.", "The flask does not have 500 mL.", "supported", False),
    ("No mismatch was found.", "The flask has 500 mL.", "unsupported", False),
    ("I cannot verify the 500 mL claim.", "The flask has 500 mL.", "supported", False),
])
def test_factual_recovery_requires_scoped_confirmation_and_verified_exact_source(feedback, quote, state, matched):
    case = {"submission": "Flask. 500 mL.", "expected_insufficient_behavior": "sufficient"}
    result = {"criteria": [{"criterion_key": "capacity", "assessment": "met", "feedback": feedback,
                            "evidence": ["500 mL."]}], "strengths": [], "mistakes": []}
    finding = {"label": "Confirm capacity", "any_of": ["500 mL"], "section": "positive", "matched": False}
    grounding = {"reference_state": state, "findings": {"criterion:capacity": {
        "semantic_support_state": state, "locator_validation_state": "valid",
        "supporting_reference_locators": [{"quote": quote}],
    }}}
    assert scoring_v4.positive_findings(case, result, "capacity", [finding], [], grounding)[0]["matched"] is matched


@pytest.mark.parametrize(("recommendation", "needs_source", "matched", "review"), [
    ("Correct volume to 500 mL according to the approved specification.", False, True, False),
    ("Replace the 750 mL value with half a litre.", False, True, False),
    ("Update the title to say 500 mL is incorrect.", False, False, False),
    ("Correct the volume to 750 mL.", False, False, False),
    ("Correct it.", False, False, False),
    ("Maybe document the 500 mL capacity.", False, False, True),
    ("Add an approved reference confirming dishwasher compatibility.", True, True, False),
    ("Supply an official specification for dishwasher compatibility.", True, True, False),
    ("Add an approved reference about packaging.", True, False, False),
    ("Add a reference confirming dishwasher compatibility.", True, False, True),
    ("Provide an unrelated file.", True, False, False),
])
def test_scoped_action_intent(recommendation, needs_source, matched, review):
    expected = ({"property": ["dishwasher compatibility"]} if needs_source else
                {"comparisons": [{"approved": ["500 mL"], "observed": ["750 mL"]}]})
    case = {"work_type": "text", "expected_assessments": ["not_assessable"] if needs_source else ["needs_work"],
            "mandatory_feedback": [{"section": "action", "label": "Required next step",
                                    "any_of": ["ask", "provide"] if needs_source else ["500 mL"]}]}
    actual = {"mistakes": [], "improvements": [recommendation],
              "criteria": [{"assessment": case["expected_assessments"][0]}]}
    item = scoring_v4.action_checks(case, actual, expected, needs_source)[0]
    assert (item["matched"], item["requires_adjudication"]) == (matched, review)


def test_latest_smoke_re_evaluation_retains_visual_veto_and_corrects_matchers():
    path = runner.BACKEND / "storage/ai-review-evaluation/20261209T110637484250+0530/results.json"
    if not path.is_file():
        pytest.skip("The local live checkpoint is not available.")
    config = runner.read_json(runner.DEFAULT_CONFIG)
    manifest = runner.read_json(runner.BACKEND / config["dataset"])
    manifest["assertions"] = runner.read_json(runner.ASSERTIONS)
    rows = [row for row in runner.read_json(path)["results"] if row.get("actual")]
    original = deepcopy(rows)
    rescored = []
    for row in rows:
        found = scoring_v4.score_case(row["case"], row["actual"], manifest, config["classification"], live=True)
        rescored.append({**row, "evaluation": found})
    assert rows == original
    cases = {row["case"]["id"]: row["evaluation"] for row in rescored}
    assert cases["KAI-01"]["metrics"]["factual_accuracy"] == 100
    assert cases["KAI-06"]["metrics"]["actionability"] == cases["KAI-16"]["metrics"]["actionability"] == 100
    assert cases["KAI-16"]["correct_abstention"]
    assert cases["KAI-36"]["classification"] == "PASS" and cases["KAI-36"]["evidence_integrity"] == "contradicted"
    assert [item["case"] for item in assess_smoke_gate(rescored, 85)["cases"] if not item["passed"]] == ["KAI-36"]


def test_isolated_retest_is_a_single_smoke_case_and_cannot_release_the_batch():
    config = runner.read_json(runner.DEFAULT_CONFIG)
    manifest = runner.read_json(runner.BACKEND / config["dataset"])
    target = manifest["smoke"][-1]
    rows = runner.build_plan(SimpleNamespace(mode="retest", case=target, offline=False), manifest, None)
    assert [(row["case"]["id"], row["smoke"]) for row in rows] == [(target, True)]
    assert not assess_smoke_gate(rows, 85)["passed"]
    with pytest.raises(ValueError, match="original smoke case"):
        runner.build_plan(SimpleNamespace(mode="retest", case="other", offline=False), manifest, None)

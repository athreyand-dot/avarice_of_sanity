import json
from types import SimpleNamespace

import httpx
import pytest

from app import ai_provider
from app.copywriting import CopywritingEvaluationFailure, _validate_draft as validate_copywriting
from app.evaluations import EvaluationFailure, _validate_draft, _validate_image_draft
from app.evidence_validation import SemanticCitation, validate_semantic_citation
from app.schemas import CopywritingReviewDraft, EvaluationDraft


SUBMISSION = 'Café —  two seats.\nThe sign says "Open".'
APPROVED = {"id": 7, "version": 3, "chunks": [{"chunk_id": 11, "text": "Two chairs. Café —  two seats."}]}
SECOND = {"id": 8, "version": 1, "chunks": [{"chunk_id": 12, "text": "Doors open at noon."}]}
FOREIGN = {"id": 9, "version": 1, "chunks": [{"chunk_id": 13, "text": SECOND["chunks"][0]["text"]}]}


def text_response(evidence, assessment="met", references=(7, 8)):
    return {
        "strengths": ["The listing is clear."], "mistakes": [], "improvements": ["Keep the details."],
        "criteria": [{"criterion_key": "review_focus", "assessment": assessment,
                      "feedback": "Check the two details.", "evidence": evidence}],
        "reference_ids": list(references),
    }


@pytest.mark.parametrize(("evidence", "assessment", "reference_ids", "error"), [
    (["two seats"], "met", [7], None),
    (['"two seats"'], "met", [7], "invalid_provider_evidence"),
    (['"Open"'], "met", [7], None),
    (["Seats for two"], "met", [7], "invalid_provider_evidence"),
    (["Seats for eight"], "met", [7], "invalid_provider_evidence"),
    (["Two chairs."], "met", [7], "invalid_provider_evidence"),
    (["Café —  two seats.\nThe sign"], "met", [7, 8], None),
    (["Café — two seats."], "met", [7], "invalid_provider_evidence"),
    (["Café —  two seats.", '"Open"'], "met", [7, 8], None),
    (["two seats"], "met", [9], "invalid_provider_output"),
    (["two seats"], "met", [700], "invalid_provider_output"),
    ([], "met", [], "invalid_provider_evidence"),
    ([], "not_assessable", [], None),
    ([" "], "met", [], "invalid_provider_evidence"),
    (["two seats"] * 6, "met", [7], "invalid_provider_evidence"),
])
def test_text_evidence_remains_exact(evidence, assessment, reference_ids, error):
    draft = EvaluationDraft.model_validate(text_response(evidence, assessment, reference_ids))
    parsed_evidence = list(draft.criteria[0].evidence)
    args = dict(
        source_text=SUBMISSION, criteria=[SimpleNamespace(criterion_key="review_focus")],
        reference_ids={7, 8}, responsibilities=[],
    )
    if error:
        with pytest.raises(EvaluationFailure) as failure:
            _validate_draft(draft, **args)
        assert failure.value.reason == error
    else:
        _validate_draft(draft, **args)
    assert draft.criteria[0].evidence == parsed_evidence


@pytest.mark.parametrize(("quote", "normalized"), [
    ("two seats", None),
    ('"Open"', None),
    ('"two seats"', "two seats"),
    ('"Café —  two seats.\nThe sign"', "Café —  two seats.\nThe sign"),
    ('"The sign says "Open"."', 'The sign says "Open".'),
])
def test_strict_text_criterion_recovers_only_a_unique_exact_span(quote, normalized):
    draft = EvaluationDraft.model_validate(text_response([quote]))
    result, operations = _validate_draft(
        draft, source_text=SUBMISSION, criteria=[SimpleNamespace(criterion_key="review_focus")],
        reference_ids={7, 8}, responsibilities=[], normalize_wrapped_evidence=True,
    )
    assert draft.criteria[0].evidence == [quote]
    if normalized is None:
        assert result is draft and operations == []
    else:
        assert result.criteria[0].evidence == [normalized]
        operation, = operations
        assert operation["operation"] == "remove_single_outer_ascii_double_quote_pair"
        assert operation["criterion_key"] == "review_focus" and operation["evidence_index"] == 0
        assert SUBMISSION[operation["submission_start"]:operation["submission_end"]] == normalized


@pytest.mark.parametrize(("source", "quote"), [
    (SUBMISSION, '"two seats'),
    (SUBMISSION, 'two seats"'),
    (SUBMISSION, '""two seats""'),
    (SUBMISSION, '""Open""'),
    (SUBMISSION, "'two seats'"),
    (SUBMISSION, '“two seats”'),
    (SUBMISSION, '"Café — two seats"'),
    (SUBMISSION, '"Two seats"'),
    (SUBMISSION, '"eight seats"'),
    (SUBMISSION, '"Doors open at noon."'),
    (SUBMISSION, '" "'),
    ("two seats and two seats", '"two seats"'),
])
def test_strict_text_criterion_rejects_inexact_or_ambiguous_recovery(source, quote):
    draft = EvaluationDraft.model_validate(text_response([quote]))
    with pytest.raises(EvaluationFailure) as failure:
        _validate_draft(
            draft, source_text=source, criteria=[SimpleNamespace(criterion_key="review_focus")],
            reference_ids={7, 8}, responsibilities=[], normalize_wrapped_evidence=True,
        )
    assert failure.value.reason == "invalid_provider_evidence"
    assert draft.criteria[0].evidence == [quote]


def test_recoverable_evidence_does_not_hide_fabrication_or_an_unsupplied_reference():
    args = dict(source_text=SUBMISSION, criteria=[SimpleNamespace(criterion_key="review_focus")],
                reference_ids={7, 8}, responsibilities=[], normalize_wrapped_evidence=True)
    mixed = EvaluationDraft.model_validate(text_response(['"two seats"', '"Doors open at noon."']))
    with pytest.raises(EvaluationFailure) as failure:
        _validate_draft(mixed, **args)
    assert failure.value.reason == "invalid_provider_evidence"
    assert mixed.criteria[0].evidence == ['"two seats"', '"Doors open at noon."']

    wrong_reference = EvaluationDraft.model_validate(text_response(['"two seats"'], references=(9,)))
    with pytest.raises(EvaluationFailure) as failure:
        _validate_draft(wrong_reference, **args)
    assert failure.value.reason == "invalid_provider_output"


@pytest.mark.parametrize(("quote", "version", "accepted"), [
    ("two seats", 3, True),
    ('"two seats"', 3, False),
    ("two seats", 2, False),
])
def test_criterion_recovery_leaves_responsibility_evidence_and_versions_exact(quote, version, accepted):
    payload = text_response(['"two seats"'])
    payload["responsibility_assessments"] = [{
        "responsibility_id": "r1", "responsibility_version": 1, "state": "satisfied",
        "reasoning_summary": "The listing gives capacity.",
        "evidence": [{"source_type": "submission_text", "quote": quote}],
        "supporting_references": [{"reference_id": 7, "version": version}],
    }]
    draft = EvaluationDraft.model_validate(payload)
    args = dict(source_text=SUBMISSION, criteria=[SimpleNamespace(criterion_key="review_focus")],
                reference_ids={7, 8}, normalize_wrapped_evidence=True,
                responsibilities=[{"responsibility_id": "r1", "responsibility_version": 1,
                                   "supporting_references": [{"reference_id": 7, "version": 3}]}])
    if accepted:
        result, operations = _validate_draft(draft, **args)
        assert len(operations) == 1 and result.responsibility_assessments == draft.responsibility_assessments
    else:
        with pytest.raises(EvaluationFailure) as failure:
            _validate_draft(draft, **args)
        assert failure.value.reason == "invalid_provider_evidence"


@pytest.mark.parametrize(("reference_id", "version", "chunk_id", "quote", "expected"), [
    (7, 3, 11, "Two chairs.", "valid"),
    (8, 1, 12, "Doors open at noon.", "valid"),
    (7, 3, 11, "Café —  two seats.", "valid"),
    (7, 3, 11, '"Open"', "quote_not_contained"),
    (7, 3, 11, '"Two chairs."', "quote_not_contained"),
    (7, 2, 11, "Two chairs.", "version_mismatch"),
    (7, 3, 12, "Doors open at noon.", "chunk_mismatch"),
    (7, 3, 11, "Doors open at noon.", "quote_not_contained"),
    (9, 1, 13, "Doors open at noon.", "authorization_failed"),
    (90, 1, 12, "Doors open at noon.", "authorization_failed"),
])
def test_reference_citations_require_the_authorized_source(reference_id, version, chunk_id, quote, expected):
    citation = SemanticCitation(reference_id=reference_id, version=version, chunk_id=chunk_id, quote=quote)
    assert validate_semantic_citation(
        citation, references=[APPROVED, SECOND, FOREIGN], authorized_reference_ids={7, 8},
    ) == expected


def test_captured_completion_remains_invalid_with_the_correct_product_facts():
    submission = "Harbor Flask. 500 mL. twist cap."
    # Evidence strings decoded from the archived Groq completion for KAI-01.
    rejected = ['"500 mL"', '"twist cap"', '"The Harbor Flask has 500 mL and twist cap."']
    draft = EvaluationDraft.model_validate(text_response(rejected, references=(101,)))
    kwargs = dict(
        source_text=submission, criteria=[SimpleNamespace(criterion_key="review_focus")],
        reference_ids={101}, responsibilities=[],
    )
    with pytest.raises(EvaluationFailure) as original:
        _validate_draft(draft, **kwargs)
    assert original.value.reason == "invalid_provider_evidence"
    draft.criteria[0].evidence = [quote[1:-1] for quote in rejected]
    with pytest.raises(EvaluationFailure) as wrong_source:
        _validate_draft(draft, **kwargs)
    assert wrong_source.value.reason == "invalid_provider_evidence"
    draft.criteria[0].evidence = ["500 mL", "twist cap"]
    _validate_draft(draft, **kwargs)


def copywriting_response(reference_quote):
    return {
        "criteria": [{"criterion_key": "review_focus", "score": 4, "reasoning": "Clear.",
                      "evidence": [{"source_type": "creative_brief", "submission_quote": "Use a calm voice."}],
                      "suggestions": ["Keep it clear."]}],
        "claims": [{"submission_quote": "two seats", "status": "supported", "critical": False, "reasoning": "Verified.",
                    "evidence": [{"submission_quote": "two seats", "reference_id": 7, "reference_quote": reference_quote}]}],
    }


def test_copywriting_keeps_reference_quote_and_brief_in_their_own_sources():
    args = dict(
        source_text=SUBMISSION, creative_brief="Use a calm voice.",
        criteria=[SimpleNamespace(criterion_key="review_focus")],
        references=[{"id": 7, "markdown_content": "Two chairs."}], responsibilities=[],
    )
    validate_copywriting(CopywritingReviewDraft.model_validate(copywriting_response("Two chairs.")), **args)
    with pytest.raises(CopywritingEvaluationFailure) as failure:
        validate_copywriting(CopywritingReviewDraft.model_validate(copywriting_response("two seats")), **args)
    assert failure.value.reason == "invalid_provider_evidence"


@pytest.fixture
def captured_provider(monkeypatch):
    captured = []
    queued = iter([
        text_response([], "not_assessable", ()),
        text_response(["two seats"], references=(7, 8)),
        copywriting_response("Two chairs."),
        {"results": []},
        {
            "visible_details": [{"id": "shape", "region": "center", "detail": "A square is centered."}],
            "strengths": [{"text": "The shape is easy to see.", "evidence_ids": ["shape"]}],
            "mistakes": [],
            "improvements": [{"text": "Add more space at the edge.", "evidence_ids": ["shape"]}],
            "criteria": [{"criterion_key": "review_focus", "assessment": "not_assessable",
                          "feedback": "The image cannot verify this.", "evidence_ids": []}],
            "reference_ids": [7],
        },
        {"results": []},
    ])

    def mock_request(request):
        captured.append(json.loads(request.content))
        return httpx.Response(200, json={"choices": [{"message": {"content": json.dumps(next(queued))}}]})

    def fixture_client(**options):
        return httpx.Client(transport=httpx.MockTransport(mock_request), **options)

    monkeypatch.setattr(ai_provider, "httpx", SimpleNamespace(Client=fixture_client, HTTPError=httpx.HTTPError))
    return captured


def test_provider_requests_keep_each_evidence_contract(captured_provider):
    text = ai_provider.GroqProvider("fixture", "text-model", 1)
    vision = ai_provider.GroqVisionProvider("fixture", "image-model", 1)
    criteria = [{"key": "review_focus"}]
    structured = [{"professional_role_context": {"structured_responsibilities": [{"responsibility_id": "r"}],
                                                 "evaluation_context": {"evidence_need_coverage": [{}]}}}]
    text.review(SUBMISSION, criteria, [APPROVED, SECOND], [])
    text.review(SUBMISSION, criteria, [APPROVED, SECOND], structured)
    text.review_copywriting(SUBMISSION, {"creative_brief": "Use a calm voice."}, criteria, [APPROVED], [])
    text.verify_evidence_batch([], [APPROVED])
    image = vision.review_image(b"fixture", "image/png", criteria, [APPROVED], [])
    vision.verify_evidence_batch([], [APPROVED])

    plain, task, copy, semantic, image_only, image_semantic = [
        item["messages"][0]["content"] for item in captured_provider
    ]
    for prompt in (plain, task, copy, semantic, image_semantic):
        assert "Preserve case, punctuation, whitespace and spelling" in prompt
        assert "Add no quotation marks, Markdown, paraphrases or commentary" in prompt
    for prompt in (plain, task):
        assert "not_assessable with empty evidence" in prompt
        assert "Keep reference text out of evidence" in prompt
        assert "only supplied approved IDs in reference_ids" in prompt
    assert "same submission span rules for responsibility evidence" in task
    assert "contiguous submission_quote from that source" in copy
    assert "approved source identified by reference_id" in copy
    assert "Use the key quote" in semantic
    assert "Keep submission evidence out of citations" in semantic
    assert semantic == image_semantic
    assert "visible detail IDs as evidence" in image_only
    assert "empty evidence_ids" in image_only
    assert "contiguous spans" not in image_only

    rubric = [SimpleNamespace(criterion_key="review_focus")]
    _validate_image_draft(image, criteria=rubric, reference_ids={7}, responsibilities=[])
    image.criteria[0].evidence_ids = ["shape"]
    with pytest.raises(EvaluationFailure) as failure:
        _validate_image_draft(image, criteria=rubric, reference_ids={7}, responsibilities=[])
    assert failure.value.reason == "invalid_provider_evidence"


def test_compact_primary_context_preserves_missing_requirements_and_conflicting_approved_evidence(captured_provider):
    criteria = [{"key": "review_focus", "name": "Seat count", "guidance": "Verify  the approved count."}]
    references = [
        {"id": 7, "version": 3, "title": "Catalog", "category": "product_truth",
         "chunks": [{"chunk_id": 11, "text": "Café — two seats.\nDo not count  folding chairs."}]},
        {"id": 8, "version": 1, "title": "Requirement", "category": "brand_guidelines",
         "chunks": [{"chunk_id": 12, "text": "Café — three seats.\nOnly count  fixed seats."}]},
    ]
    pins = [{"reference_id": ref["id"], "version": ref["version"], "status": "available"} for ref in references]
    locators = [{**pin, "chunk_ids": [ref["chunks"][0]["chunk_id"]]} for ref, pin in zip(references, pins)]
    requirement = "Seat count Verify the approved count."
    context = {
        "contract_version": "evaluation-context-v1", "primary_artifact": {"content": SUBMISSION, "sha256": "audit-digest"},
        "rubric": {"criteria": criteria, "version": "v2"},
        "evidence_needs": [
            {"id": "count", "source_type": "rubric_criterion", "source_key": "review_focus", "requirement": requirement,
             "retrieval_query": "Internal retrieval query", "rubric_criterion_ids": ["review_focus"]},
            {"id": "date", "source_type": "input_field", "source_key": "date", "requirement": "Required opening date."},
        ],
        "evidence_need_coverage": [
            {"need_id": "count", "coverage_status": "conflicting_requirements", "requirement": requirement,
             "retrieved_references": locators, "reference_constraints": pins, "missing_evidence": "Approved counts conflict."},
            {"need_id": "date", "coverage_status": "missing_submission_information", "submission_information_required": True,
             "submission_information_provided": False, "missing_evidence": "Provide the required opening date."},
        ],
        "sufficiency": {"state": "conflicting_requirements", "issues": [{"reason": "Approved counts conflict."}]},
    }
    provider = ai_provider.GroqProvider("fixture", "text-model", 1)
    provider.review(SUBMISSION, criteria, references, [{"professional_role_context": {"evaluation_context": context}}])
    supplied = json.loads(captured_provider[0]["messages"][-1]["content"])
    compact = supplied["professional_role_context"]["evaluation_context"]
    assert supplied["submission_text"] == SUBMISSION
    assert supplied["criteria"] == criteria
    assert supplied["references"] == references
    assert compact["primary_artifact"] == {"sha256": "audit-digest"}
    assert compact["sufficiency"] == context["sufficiency"]
    assert compact["evidence_need_coverage"] == [
        {"need_id": "count", "source_type": "rubric_criterion", "source_key": "review_focus",
         "rubric_criterion_ids": ["review_focus"], "coverage_status": "conflicting_requirements",
         "reference_constraints": pins, "missing_evidence": "Approved counts conflict.", "retrieved_chunk_ids": [11, 12]},
        {"need_id": "date", "source_type": "input_field", "source_key": "date", "requirement": "Required opening date.",
         "coverage_status": "missing_submission_information", "submission_information_provided": False,
         "missing_evidence": "Provide the required opening date."},
    ]
    assert context["evidence_needs"][0]["retrieval_query"] == "Internal retrieval query"

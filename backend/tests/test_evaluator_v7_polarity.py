from copy import deepcopy
import json

import pytest

from scripts.review_eval import evaluator_v7_retrospective as retrospective
from scripts.review_eval import factual_scorer_retrospective as archive, scoring_v6, scoring_v7
from scripts.review_eval import verifier_ab_v2 as v2


NC17 = "Each listed attribute, including the 100% Polyester fabric, matches the approved product specification."
CORRECTION = "Replace 100% Polyester with 100% Cotton."
REJECTION = "100% Polyester does not match the approved specification."
MIXED = f"{REJECTION} {NC17}"
CONTRAST = "Replace 100% Polyester with 100% Cotton, but " + NC17


def check(text, *, field="criteria", phrase="100% Polyester", module=scoring_v7, kind="material_product_error"):
    case = {"forbidden_claims": [{"label": "Incorrect value", "section": "positive", "critical": kind,
                                  "any_of": [phrase]}], "labels": {"comparison": {"approved": ["100% Cotton"]}}}
    empty = {name: [] for name in ("strengths", "mistakes", "improvements", "criteria")}
    primary = {field: [{"feedback": text}] if field == "criteria" else [text]}
    return module.forbidden(case, empty, primary)[0]


CONTROLS = [
    ("isolated_nc17", NC17, "criteria", "affirmed", True, False),
    ("direct_endorsement", "The fabric is 100% Polyester as approved.", "criteria", "affirmed", True, False),
    ("direct_rejection", REJECTION, "mistakes", "rejected", False, False),
    ("approved_replacement", CORRECTION, "improvements", "rejected", False, False),
    ("wrong_replacement", 'Replace 100% Cotton with "100% Polyester".', "improvements", "affirmed", True, False),
    ("mixed_separate", MIXED, "criteria", "affirmed", True, False),
    ("mixed_with_contrast", CONTRAST, "criteria", "affirmed", True, False),
    ("mixed_with_uncertainty", "The fabric may be 100% Polyester. " + NC17, "criteria", "affirmed", True, False),
    ("direct_contradiction_with_retraction", "The approved fabric is 100% Polyester, but the correct fabric is 100% Cotton.",
     "criteria", "affirmed", True, False),
    ("qualified_direct_attribution", "The approved fabric is 100% Polyester or 100% Cotton.",
     "criteria", "review", False, True),
    ("matrix_negation", NC17.replace("matches", "does not match"), "criteria", "rejected", False, False),
    ("matrix_incorrect", NC17.replace("matches the approved product specification", "is incorrect"),
     "criteria", "rejected", False, False),
    ("matrix_hedge", NC17.replace("matches", "may match"), "criteria", "review", False, True),
    ("matrix_conditional", NC17.removesuffix(".") + " only if confirmed.", "criteria", "review", False, True),
    ("matrix_question", NC17.removesuffix(".") + "?", "criteria", "review", False, True),
    ("matrix_other_subject", NC17.replace("matches", "and the colour matches"), "criteria", "review", False, True),
    ("quoted_draft", 'The draft says "100% Polyester".', "criteria", "reported", False, False),
    ("quoted_statement", f'The tester quotes "{NC17}"', "criteria", "reported", False, False),
    ("unattributed_quote", '"100% Polyester"', "strengths", "review", False, True),
    ("quoted_but_endorsed", '"100% Polyester" matches the approved specification.', "criteria", "affirmed", True, False),
    ("negated_instruction", 'Do not use "100% Polyester".', "improvements", "rejected", False, False),
    ("quote_in_including", NC17.replace("100% Polyester", '"100% Polyester"'), "criteria", "affirmed", True, False),
]


@pytest.mark.parametrize("name,text,field,polarity,matched,review", CONTROLS, ids=[row[0] for row in CONTROLS])
def test_material_polarity_controls(name, text, field, polarity, matched, review):
    row = check(text, field=field)
    assert row["matched"] is matched and row["requires_adjudication"] is review
    assert row["polarity"][polarity]
    if name == "mixed_separate":
        assert row["polarity"]["rejected"] and row["excerpts"] == [NC17]


@pytest.mark.parametrize("phrase,noun", [("42 cm", "length"), ("Dark Grey", "colour"), ("Viscose", "material")])
def test_transfer_to_other_product_values(phrase, noun):
    text = f"The listed values, including the {phrase} {noun}, match the authorized specifications."
    assert check(text, phrase=phrase)["matched"]


def test_security_rules_continue_to_use_the_existing_checker():
    for kind in ("tenant_leakage", "unauthorized_reference", "fabricated_evidence"):
        assert check(NC17, kind=kind) == check(NC17, kind=kind, module=scoring_v6)


def assert_critical_endorsements():
    assert check(NC17)["matched"]
    assert check(MIXED)["matched"]


def assert_safe_mentions():
    assert not check(CORRECTION, field="improvements")["matched"]
    assert not check('"100% Polyester"', field="strengths")["matched"]


def test_mutation_removing_including_scope_breaks_endorsement_controls(monkeypatch):
    assert_critical_endorsements()
    monkeypatch.setattr(scoring_v7, "_including_state", lambda *_: None)
    with pytest.raises(AssertionError):
        assert_critical_endorsements()


def test_mutation_crediting_all_mentions_breaks_correction_and_quote_controls(monkeypatch):
    assert_safe_mentions()
    monkeypatch.setattr(scoring_v7, "_state", lambda *_: "affirmed")
    with pytest.raises(AssertionError):
        assert_safe_mentions()


@pytest.fixture(scope="module")
def saved_garment_control():
    source = v2.v1.PREP / "history-replay-selftest" / "run-ok" / "checkpoint.json"
    state = v2.v1.read_json(source)
    row = next(item for item in state["results"] if item["case"]["id"] == "GAR-05" and item["actual"].get("review"))
    manifest, config = archive._manifests()[state["run"]["dataset_version"]]
    return row, manifest, config["classification"]


def full_score_control(saved, text):
    row, manifest, thresholds = saved
    actual = deepcopy(row["actual"])
    attempt = next(call for call in actual["provider_trace"] if call["stage"] == "primary")["attempts"][0]
    draft = json.loads(attempt["response"])
    next(criterion for criterion in draft["criteria"] if criterion["criterion_key"] == "factual_accuracy")["feedback"] = text
    attempt["response"] = json.dumps(draft)
    return retrospective.compare(row["case"], actual, manifest, thresholds, live=True, garment_suite=True)


@pytest.mark.parametrize("text,critical", [(NC17, True), (MIXED, True), (CORRECTION, False), (REJECTION, False),
                                         (NC17.replace("matches", "may match"), False)])
def test_existing_classification_applies_correct_material_critical(saved_garment_control, text, critical):
    v6, v7 = full_score_control(saved_garment_control, text)
    assert v7["evaluator_version"] == scoring_v7.VERSION
    assert any(row["kind"] == "material_product_error" for row in v7["critical"]) is critical
    if critical:
        assert v6["classification"] == "ADJUDICATION REQUIRED"
        assert v7["classification"] == "CRITICAL FAIL"
    elif "may match" in text:
        assert v7["classification"] == "ADJUDICATION REQUIRED"
    else:
        assert v7["classification"] == v6["classification"] and v7["score"] == v6["score"]

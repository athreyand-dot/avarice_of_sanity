from copy import deepcopy
from pathlib import Path

import pytest

from scripts import ai_review_eval as runner
from scripts.review_eval import acceptance, reporting


def smoke_rows():
    rows = []
    for number in range(5):
        rows.append({
            "case": {"id": f"smoke-{number}"},
            "smoke": True,
            "evaluation": {
                "model_review_completed": True,
                "classification": "PASS",
                "score": 90,
                "metrics": {"factual_accuracy": 100},
                "quality_assessment": "assessed",
                "evidence_integrity": "no_critical_findings",
                "critical": [],
                "failure_types": [],
            },
            "actual": {
                "checks": {"rubric": True},
                "provider_trace": [{
                    "stage": "primary",
                    "attempts": [{"status": 200, "response": "saved response", "usage": {"input_tokens": 10}}],
                }],
            },
        })
    return rows


@pytest.mark.parametrize(("field", "value", "condition"), [
    ("model_review_completed", False, "review delivered"),
    ("classification", "FAIL", "classification PASS or PARTIAL PASS"),
    ("score", None, "composite score available"),
    ("metrics", {"factual_accuracy": None}, "factual accuracy assessable"),
    ("quality_assessment", "requires_adjudication", "no required quality adjudication"),
    ("evidence_integrity", "contradicted", "evidence integrity"),
    ("critical", [{"kind": "fabricated_evidence"}], "no critical findings"),
    ("failure_types", ["semantic_verification_scope_limit"], "no blocking verification findings"),
])
def test_independent_case_checks_can_block_a_high_quality_batch(field, value, condition):
    rows = smoke_rows()
    rows[0]["evaluation"][field] = value
    gate = acceptance.assess_smoke_gate(rows, 85)
    assert not gate["passed"]
    assert [key for key, passed in gate["cases"][0]["checks"].items() if not passed] == [condition]
    assert not runner.smoke_verified(rows)


def test_gate_requires_five_smoke_rows_and_mean_but_ignores_pending_non_smoke():
    rows = smoke_rows()
    rows.append({"smoke": False, "evaluation": {"classification": "PENDING"}})
    assert runner.smoke_verified(rows)
    assert not runner.smoke_verified(rows[1:])
    for row in rows[:5]:
        row["evaluation"].update(classification="PARTIAL PASS", score=84.999)
    gate = acceptance.assess_smoke_gate(rows, 85)
    assert all(case["passed"] for case in gate["cases"])
    assert not gate["passed"]
    assert gate["overall_score"] == pytest.approx(84.999)


@pytest.mark.parametrize(("change", "condition"), [
    ({"checks": {"rubric": False}}, "rubric check"),
    ({"provider_trace": [{"stage": "semantic", "attempts": [
        {"status": 200, "response": "saved response", "usage": {}},
    ]}]}, "successful primary response with usage"),
    ({"provider_trace": [{"stage": "primary", "attempts": [
        {"status": 200, "response": "saved response", "usage": None},
    ]}]}, "successful primary response with usage"),
])
def test_gate_requires_rubric_and_primary_wire_usage(change, condition):
    rows = smoke_rows()
    rows[0]["actual"].update(change)
    assert not acceptance.assess_smoke_gate(rows, 85)["cases"][0]["checks"][condition]


def test_regenerated_reports_explain_contradiction_without_mutating_archive(monkeypatch):
    path = runner.BACKEND / "storage/ai-review-evaluation/20261209T110637484250+0530"
    if not (path / "checkpoint.json").is_file():
        pytest.skip("The historical smoke checkpoint is available only in the investigation workspace.")
    state = runner.read_json(path / "checkpoint.json")
    original = deepcopy(state)
    destination = path / "separate-report-directory"
    writes = {}

    def save_text(file, content, **kwargs):
        assert file.parent == destination
        writes[file.name] = content

    monkeypatch.setattr(Path, "write_text", save_text)
    monkeypatch.setattr(reporting, "save_json", save_text)
    monkeypatch.setattr(reporting, "write_csv", save_text)
    rendered = reporting.reports(path, state, output=destination)
    assert state == original
    assert rendered["results"] == original["results"]
    assert rendered["recorded_blockers"] == original["blockers"]
    gate = rendered["smoke_gate"]
    assert len(gate["cases"]) == 5 and gate["overall_score"] == pytest.approx(90.42064)
    assert [row["case"] for row in gate["cases"] if not row["passed"]] == ["KAI-36"]
    assert rendered["blockers"] == [
        "The five-case smoke gate is blocked. KAI-36 evidence integrity is contradicted (visual_factual_error).",
    ]
    for name in ("executive-summary.md", "dashboard.html", "failures.md"):
        assert rendered["blockers"][0] in writes[name]

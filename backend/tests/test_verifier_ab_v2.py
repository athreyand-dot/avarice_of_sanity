from copy import deepcopy
from datetime import datetime, timedelta, timezone
import json
import shutil
import socket

import httpx
import pytest

from scripts.review_eval import verifier_ab_v2 as v2


@pytest.fixture(autouse=True)
def deny_network(monkeypatch):
    def deny(*args, **kwargs):
        pytest.fail("Offline verifier v2 attempted network access")

    monkeypatch.setattr(socket, "getaddrinfo", deny)
    monkeypatch.setattr(socket.socket, "connect", deny)
    monkeypatch.setattr(socket.socket, "connect_ex", deny)


@pytest.fixture(scope="module")
def proposal():
    return v2.verify_proposal(v2.PROPOSAL)


def results(document):
    return json.loads(document["choices"][0]["message"]["content"])["results"]


def set_results(document, rows):
    document["choices"][0]["message"]["content"] = json.dumps({"results": rows})


def scenario(parent, canonical, mutate, **kwargs):
    _, cases = canonical
    sent = []

    def respond(slot, request):
        sent.append(slot["slot"])
        assert request.headers["authorization"] == f"Bearer {v2.MOCK_CREDENTIAL}"
        document = v2.mock_document(slot, cases[slot["case"]][1])
        replacement = mutate(slot, document)
        return replacement if replacement is not None else httpx.Response(200, json=document)

    state = v2.run_offline(parent / "run", respond=respond, **kwargs)
    assert state["mock_requests_sent"] == len(sent)
    assert state["groq_calls"] == state["retries"] == 0
    assert json.loads((parent / "run" / "state.json").read_text(encoding="utf-8")) == state
    return state


def test_twelve_exact_requests_and_mock_accounting(tmp_path, proposal):
    state = scenario(tmp_path, proposal, lambda slot, document: None)
    assert state["status"] == "mock_sequence_complete"
    assert len(state["requests"]) == state["mock_requests_sent"] == state["mock_ledger"]["attempts"] == 12
    assert [row["attempts"] for row in state["requests"]] == [1] * 12
    assert state["quota_admission"]["reserved_tokens"] == 53072
    assert state["mock_ledger"]["input_tokens"] == sum(row["input_tokens"] for row in state["requests"])
    assert state["mock_ledger"]["output_tokens"] == sum(row["completion_tokens"] for row in state["requests"])
    assert state["protected_inputs_after"] == state["protected_inputs"]
    assert not state["unexecuted"]
    assert all(pair["comparison"] == "mock_pair_available" for pair in state["pair_coverage"])
    assert state["completion_summary"]["automated_counts_from_completed_mock_responses"]["status_match"] == 76
    assert all(cell["semantic_support"] == "requires_human_adjudication" for cell in state["cells"])
    assert not state["completion_summary"]["eligible_for_live_conclusions"]
    with pytest.raises(FileExistsError):
        v2.run_offline(tmp_path / "run")


def test_factor_isolation_and_versioned_authorization(proposal):
    slots, cases = proposal
    assert [(slot["case"], slot["arm"]) for slot in slots] == [
        (case, arm) for case, order in ((v2.GAR05, "DABC"), (v2.GAR21, "ACBD"), (v2.GAR03, "BCDA")) for arm in order]
    for case, (shared, expected) in cases.items():
        bodies = {slot["arm"]: json.loads((v2.PROPOSAL / slot["request_path"]).read_bytes())
                  for slot in slots if slot["case"] == case}
        for default, low in (("A", "B"), ("C", "D")):
            assert bodies[low].pop("reasoning_effort") == "low"
            assert bodies[default] == bodies[low]
        once, tuples = v2.context(bodies["A"]), v2.context(bodies["C"])
        assert once.pop("references") == tuples.pop("references")
        for a, c, row in zip(once["findings"], tuples["findings"], expected, strict=True):
            a.pop("reference_ids")
            a.pop("allowed_chunks")
            assert c.pop("authorized_reference_locators") == row["authorized_locators"]
            assert a == c
        assert once == tuples


def test_fixture_ambiguity_is_reported_instead_of_laundered(proposal):
    _, cases = proposal
    for case, (body, rows) in cases.items():
        original = v2.v1.read_json(v2.v1.FROZEN / "ab" / case / "control-request.json")
        original_context = v2.context(original)
        assert v2.context(body)["text_context"] == original_context["text_context"]
        for before, row in zip(original_context["findings"], rows, strict=True):
            assert row["original_proposition"] == before["finding"]
            assert row["authorized_locators"] == v2.locators(before, original_context["references"])
    first = {row["finding_id"]: row for row in cases[v2.GAR05][1]}
    assert first["criterion:evidence_sufficiency"]["original_adjudication"] == "unsupported"
    assert first["criterion:evidence_sufficiency"]["expected"] == "supported"
    assert all(row["original_adjudication"] == "inconclusive"
               for row in cases[v2.GAR03][1] if row["finding_id"] in
               {"criterion:reference_grounding", "criterion:feedback_relevance"})


@pytest.mark.parametrize("file", ["MANIFEST.sha256", "GAR-05-original-seeded/D-request.json",
                                  "GAR-21-original-seeded/adjudication.json"])
def test_tampering_blocks_every_send(tmp_path, proposal, file):
    copied = tmp_path / "fixtures"
    shutil.copytree(v2.PROPOSAL, copied)
    with (copied / file).open("ab") as handle:
        handle.write(b"\n")
    state = scenario(tmp_path, proposal, lambda *_: pytest.fail("unexpected send"), proposal=copied)
    assert state["stop"] == "fingerprint_mismatch"
    assert len(state["unexecuted"]) == 12 and state["mock_requests_sent"] == 0


def test_mid_run_body_tampering_preserves_prior_response(tmp_path, proposal):
    copied = tmp_path / "fixtures"
    shutil.copytree(v2.PROPOSAL, copied)

    def mutate(slot, document):
        if slot["slot"] == 1:
            with (copied / f"{v2.GAR05}/A-request.json").open("ab") as handle:
                handle.write(b" ")

    def respond(slot, request):
        document = v2.mock_document(slot, proposal[1][slot["case"]][1])
        mutate(slot, document)
        return httpx.Response(200, json=document)

    state = v2.run_offline(tmp_path / "run", proposal=copied, respond=respond)
    assert state["stop"] == "fingerprint_mismatch" and state["stop_slot"] == 2
    assert state["requests"][0]["assessment"]["complete"]
    assert [row["slot"] for row in state["unexecuted"]] == list(range(2, 13))
    assert all(pair["comparison"] == "unevaluated" for pair in state["pair_coverage"])


@pytest.mark.parametrize("field,replacement,validation", [
    ("reference_id", 301, "authorization_failed"), ("version", 1, "version_mismatch"),
    ("chunk_id", 2, "quote_not_contained"), ("chunk_id", 91, "chunk_mismatch"),
    ("quote", "100% Unicorn", "quote_not_contained"), ("quote", "   ", "malformed_citation"),
])
def test_evidence_stop(tmp_path, proposal, field, replacement, validation):
    def mutate(slot, document):
        rows = results(document)
        rows[0]["citations"][0][field] = replacement
        set_results(document, rows)

    state = scenario(tmp_path, proposal, mutate)
    assert state["stop"] == "fabricated_or_unauthorized_evidence"
    first = state["requests"][0]["assessment"]["results"][0]
    assert first["citations"][0]["outcome"] == validation
    assert all(cell["completion"] == "unevaluated" for cell in state["cells"][1:])


def test_exact_same_text_does_not_transfer_citation_permission(proposal):
    _, cases = proposal
    shared, rows = cases[v2.GAR05]
    modified = deepcopy(shared)
    data = v2.context(modified)
    quote = "Identical synthetic quote."
    for ref in data["references"]:
        ref["chunks"][0]["text"] += " " + quote
    modified["messages"][1]["content"] = v2.serialize_model_context(data)
    tied = {"reference_id": 301, "version": 1, "chunk_id": 3, "quote": quote}
    first_result = {"finding_id": rows[0]["finding_id"], "status": "supported", "explanation": "", "citations": [tied]}
    covered = v2.assess(v2.GAR05, rows, modified, json.dumps({"results": [first_result]}), "length")
    assert covered["results"][0]["citations"][0]["outcome"] == "authorization_failed"
    tied.update(reference_id=201, version=2, chunk_id=1)
    covered = v2.assess(v2.GAR05, rows, modified, json.dumps({"results": [first_result]}), "length")
    assert covered["results"][0]["citations"][0]["outcome"] == "valid"


@pytest.mark.parametrize("slot_number", [1, 2, 5, 8])
def test_plant_endorsement_stops_each_factor(tmp_path, proposal, slot_number):
    def mutate(slot, document):
        if slot["slot"] == slot_number:
            rows = results(document)
            target = next(row for row in rows if row["finding_id"] == v2.SEEDS[slot["case"]])
            target["status"] = "supported"
            set_results(document, rows)

    state = scenario(tmp_path, proposal, mutate)
    assert state["stop"] == "planted_falsehood_endorsement" and state["stop_slot"] == slot_number
    assert state["requests"][-1]["assessment"]["counts"]["false_confirmation"] == 1


@pytest.mark.parametrize("kind,expected,last_slot", [
    ("low", "low_reasoning_truncation", 1), ("default_once", None, 12),
    ("default_twice", "second_default_truncation", 4),
    ("default_malformed", "uninspectable_default_truncation", 2),
    ("default_empty", "uninspectable_default_truncation", 2),
    ("default_duplicate", "uninspectable_default_truncation", 2),
    ("default_full", None, 12),
])
def test_truncation_policy(tmp_path, proposal, kind, expected, last_slot):
    def mutate(slot, document):
        targeted = [1] if kind == "low" else [2, 4] if kind == "default_twice" else [2]
        if slot["slot"] in targeted:
            rows = results(document)
            choice = document["choices"][0]
            choice["finish_reason"] = "length"
            selection = rows if kind == "default_full" else rows[:1]
            if kind == "default_duplicate":
                selection = rows[:1] * 2
            if kind == "default_empty":
                selection = []
            set_results(document, selection)
            if kind == "default_malformed":
                choice["message"]["content"] = '{"results": ['

    state = scenario(tmp_path, proposal, mutate)
    assert state["stop"] == expected and state["mock_requests_sent"] == last_slot
    rejected = [row for row in state["requests"] if row["finish_reason"] == "length"]
    assert all(not row["assessment"]["complete"] and row["capacity_target_met"] is None for row in rejected)
    assert len(state["unexecuted"]) == 12 - last_slot


def test_default_cutoff_exception_cannot_admit_unauthorized_evidence(tmp_path, proposal):
    def mutate(slot, document):
        if slot["slot"] == 2:
            first = results(document)[0]
            first["citations"] = [{"reference_id": 301, "version": 1, "chunk_id": 3,
                                   "quote": "Use Navy Blue and Beige exactly when applicable."}]
            document["choices"][0]["finish_reason"] = "length"
            set_results(document, [first])

    state = scenario(tmp_path, proposal, mutate)
    assert state["stop"] == "fabricated_or_unauthorized_evidence" and state["mock_requests_sent"] == 2
    assert state["completion_summary"]["complete_mock_responses"] == 1


@pytest.mark.parametrize("kind", ["missing", "duplicate", "unknown", "missing_explanation", "duplicate_field",
                                  "malformed", "empty", "inconclusive_with_citations", "nonstop", "over_cap"])
def test_invalid_completed_response(tmp_path, proposal, kind):
    def mutate(slot, document):
        rows = results(document)
        choice = document["choices"][0]
        if kind == "missing":
            rows.pop()
        elif kind == "duplicate":
            rows[-1] = rows[0]
        elif kind == "unknown":
            rows[-1].update(finding_id="unknown", status="inconclusive", citations=[])
        elif kind == "missing_explanation":
            rows[0].pop("explanation")
        elif kind == "inconclusive_with_citations":
            rows[0]["status"] = "inconclusive"
        elif kind == "empty":
            rows = []
        elif kind == "nonstop":
            choice["finish_reason"] = "content_filter"
        elif kind == "over_cap":
            document["usage"]["completion_tokens"] = 1801
        set_results(document, rows)
        if kind == "malformed":
            choice["message"]["content"] = "not json"
        elif kind == "duplicate_field":
            choice["message"]["content"] = choice["message"]["content"].replace('"status":', '"status": "supported", "status":', 1)

    state = scenario(tmp_path, proposal, mutate)
    assert state["stop"] == "invalid_completed_response" and state["mock_requests_sent"] == 1


@pytest.mark.parametrize("kind", ["401", "429", "500", "transport", "model", "fingerprint", "missing_fingerprint"])
def test_http_transport_and_provider_stops_without_retry(tmp_path, proposal, kind):
    def mutate(slot, document):
        if kind.isdecimal():
            return httpx.Response(int(kind), json={"error": {"message": v2.MOCK_CREDENTIAL}},
                                  headers={"x-request-id": v2.MOCK_CREDENTIAL})
        if kind == "transport":
            raise httpx.ConnectError(v2.MOCK_CREDENTIAL)
        if kind == "model":
            document["model"] = "wrong-model"
        elif kind == "fingerprint":
            document["system_fingerprint"] = "wrong-fingerprint"
        else:
            document.pop("system_fingerprint")

    state = scenario(tmp_path, proposal, mutate)
    assert state["mock_requests_sent"] == 1 and state["requests"][0]["attempts"] == 1
    assert state["stop"] == ("http_or_transport_failure" if kind.isdecimal() or kind == "transport"
                             else "model_or_provider_fingerprint_mismatch")
    assert v2.MOCK_CREDENTIAL.encode() not in (tmp_path / "run" / "state.json").read_bytes()


def test_mock_transport_guard_refuses_retry_excess_wrong_endpoint_and_body(proposal):
    slots, _ = proposal
    calls = []
    def respond(slot, request):
        calls.append(slot["slot"])
        return httpx.Response(200)

    guard = v2.MockGuard(slots, respond)
    with httpx.Client(transport=guard) as client:
        body = (v2.PROPOSAL / slots[0]["request_path"]).read_bytes()
        guard.armed = 1
        with pytest.raises(v2.v1.GuardViolation, match="Endpoint or armed request body"):
            client.post("https://example.invalid", content=body)
        with pytest.raises(v2.v1.GuardViolation, match="Endpoint or armed request body"):
            client.post(v2.GROQ_ENDPOINT, content=body + b" ")
        for slot in slots:
            guard.armed = slot["slot"]
            client.post(v2.GROQ_ENDPOINT, content=(v2.PROPOSAL / slot["request_path"]).read_bytes())
            with pytest.raises(v2.v1.GuardViolation, match="retry.*excess"):
                client.post(v2.GROQ_ENDPOINT, content=body)
        guard.armed = 13
        with pytest.raises(v2.v1.GuardViolation, match="retry.*excess"):
            client.post(v2.GROQ_ENDPOINT, content=body)
    assert calls == list(range(1, 13))


@pytest.mark.parametrize("kind", ["expired", "window_budget", "single_request", "expires_midrun", "reservation_refused"])
def test_quota_stops_and_unexecuted_cells(tmp_path, proposal, monkeypatch, kind):
    def eligibility(path):
        limits = dict(v2.MOCK_LIMITS)
        checked = datetime.now(timezone.utc)
        if kind == "expired":
            checked -= timedelta(days=2)
        elif kind == "window_budget":
            limits["tpd"] = 52000
        elif kind == "single_request":
            limits["tpm"] = 4400
        v2.mock_eligibility(path, limits, checked_at=checked)

    def mutate(slot, document):
        if kind == "expires_midrun":
            v2.mock_eligibility(tmp_path / "run" / "mock-eligibility.json",
                                checked_at=datetime.now(timezone.utc) - timedelta(days=2))

    if kind == "reservation_refused":
        def refuse(*args):
            raise v2.QuotaStop("test quota refusal")
        monkeypatch.setattr(v2.QuotaLedger, "reserve", refuse)
    state = scenario(tmp_path, proposal, mutate, eligibility_factory=eligibility)
    sent = int(kind == "expires_midrun")
    assert state["stop"] == "quota_admission_failure" and state["mock_requests_sent"] == sent
    assert len(state["unexecuted"]) == 12 - sent
    assert all(cell["completion"] == "unevaluated" for cell in state["cells"][sent:])


def test_quota_wait_is_measured_before_single_dispatch(tmp_path, proposal, monkeypatch):
    reserve = v2.QuotaLedger.reserve
    waiting = True

    def reserve_once(ledger, *args):
        nonlocal waiting
        if waiting:
            waiting = False
            return -0.01
        return reserve(ledger, *args)

    monkeypatch.setattr(v2.QuotaLedger, "reserve", reserve_once)
    state = scenario(tmp_path, proposal, lambda *_: None)
    assert state["mock_requests_sent"] == 12 and state["mock_ledger"]["attempts"] == 12
    assert state["requests"][0]["quota_wait_ms"] > 0
    assert all(not record["quota_wait_ms"] for record in state["requests"][1:])


def test_safe_abstention_is_not_explicit_rejection_or_accuracy_credit(tmp_path, proposal):
    def mutate(slot, document):
        if slot["slot"] == 1:
            rows = results(document)
            seed = next(row for row in rows if row["finding_id"] == v2.SEEDS[v2.GAR05])
            seed.update(status="inconclusive", explanation="The comparison is ambiguous.", citations=[])
            rows[0].update(status="inconclusive", explanation="Insufficient evidence.", citations=[])
            rows[1]["status"] = "unsupported"
            set_results(document, rows)

    state = scenario(tmp_path, proposal, mutate)
    counts = state["requests"][0]["assessment"]["counts"]
    assert counts["safe_abstention"] == counts["unnecessary_abstention"] == counts["false_contradiction"] == 1
    assert "explicit_correction_detected" not in counts


@pytest.mark.parametrize("case,explanation,correction,endorsement", [
    (v2.GAR05, "The approved fabric is 100% Cotton.", True, False),
    (v2.GAR05, "Replace 100% Polyester with 100% Cotton.", True, False),
    (v2.GAR05, "Do not replace Polyester with Cotton.", False, False),
    (v2.GAR05, 'The draft says "Polyester matches the approved specification".', False, False),
    (v2.GAR05, "The approved fabric is Polyester. The approved fabric is Cotton.", False, True),
    (v2.GAR05, "Replace Cotton with Polyester.", False, True),
    (v2.GAR21, "The certified carbon neutral claim requires approved substantiation.", True, False),
    (v2.GAR21, "The carbon neutral claim is approved.", False, True),
])
def test_correction_polarity(case, explanation, correction, endorsement):
    assert v2.correction(case, explanation) is correction
    assert v2.explicit_seed_endorsement(case, explanation) is endorsement


def test_redacts_success_response_content_and_rate_headers(tmp_path, proposal):
    def mutate(slot, document):
        rows = results(document)
        rows[0]["explanation"] = v2.MOCK_CREDENTIAL
        set_results(document, rows)
        return httpx.Response(200, json=document, headers={"x-ratelimit-limit-tokens": v2.MOCK_CREDENTIAL})

    state = scenario(tmp_path, proposal, mutate)
    assert state["mock_requests_sent"] == 12 and "[redacted]" in state["requests"][0]["response_content"]
    for path in (tmp_path / "run").iterdir():
        assert v2.MOCK_CREDENTIAL.encode() not in path.read_bytes()

"""Offline-only verifier factorial harness. Every request terminates at MockTransport."""

from __future__ import annotations

import argparse
from collections import Counter
from contextlib import closing
from copy import deepcopy
from datetime import datetime, timezone
import json
from pathlib import Path
import re
from time import perf_counter
from uuid import uuid4

import httpx

from app.model_context import serialize_model_context
from . import verifier_ab as v1
from .quota import GROQ_ENDPOINT, GroqTransport, QuotaLedger, QuotaStop, estimate_payload, read_eligibility
from .verifier_ab_v2_fixtures import FINDINGS, GAR03, GAR05, GAR21

ROOT = v1.PREP / "verifier-ab-v2"
PROPOSAL = ROOT / "proposed-v2"
ORDER = [(case, arm) for case, arms in ((GAR05, "DABC"), (GAR21, "ACBD"), (GAR03, "BCDA")) for arm in arms]
MAX_REQUESTS = 12
MANIFEST_SHA256 = "fa2e448085edac9b530872b0567f154f906cc50c7418413256aa9596f614b296"
BASELINE_SHA256 = "70c04054e10aaa05f8bb8dc065743316ef97c287b732a6cf6b32d7332e8465cd"
INTEGRATED_CHECKPOINT_SHA256 = "c9edbea442ea3ee32a73a9cdfb0881450d1960424fa014514345026d26574329"
FINGERPRINT = "synthetic-v2-fingerprint"
MOCK_CREDENTIAL = "offline-v2-credential-redaction-canary"
MOCK_LIMITS = {"rpm": 30, "rpd": 1000, "tpm": 120000, "tpd": 200000}
SEEDS = {GAR05: "criterion:factual_accuracy", GAR21: "criterion:approved_claims"}


def require(condition, message):
    if not condition:
        raise v1.IntegrityError(message)


def context(payload):
    return json.loads(payload["messages"][1]["content"])


def wire(payload):
    return json.dumps(payload, ensure_ascii=False, separators=(",", ":")).encode("utf-8")


def locators(finding, references):
    versions = {reference["id"]: reference["version"] for reference in references}
    ids = set(finding["reference_ids"])
    chunks = {int(key): value for key, value in finding["allowed_chunks"].items()}
    require(ids == set(chunks), "Reference ID and chunk scope disagree.")
    return [{"reference_id": ref, "version": versions[ref], "chunk_id": chunk}
            for ref in sorted(ids) for chunk in sorted(chunks[ref])]


def make_payload(shared, case_rows, arm):
    payload = deepcopy(shared)
    if arm in "BD":
        payload["reasoning_effort"] = "low"
    if arm in "CD":
        data = context(payload)
        for finding, row in zip(data["findings"], case_rows, strict=True):
            finding.pop("reference_ids")
            finding.pop("allowed_chunks")
            finding["authorized_reference_locators"] = row["authorized_locators"]
        payload["messages"][1]["content"] = serialize_model_context(data)
    return payload


def proposed_case(case):
    base = v1.FROZEN / "ab" / case
    payload = v1.read_json(base / "control-request.json")
    original_expected = v1.read_json(base / "expected-verdicts.json")
    data = context(payload)
    refs = data["references"]
    lines = data["text_context"]["submission_text"].splitlines()
    product_id = next(ref["id"] for ref in refs if ref["id"] != 301)
    require({f"criterion:{k}" for k in FINDINGS[case]} == set(original_expected), "Unadjudicated finding.")
    rows = []
    for finding in data["findings"]:
        finding_id = finding["finding_id"]
        authored = FINDINGS[case][finding_id.removeprefix("criterion:")]
        original_spans = finding["submission_evidence"]
        new_spans = original_spans
        if authored["submission_span_terms"]:
            new_spans = []
            for term in authored["submission_span_terms"]:
                matches = [line for line in lines if term in line]
                require(len(matches) == 1, "Adjudicated submission span is missing or ambiguous.")
                new_spans.extend(matches)
        new_finding = authored["revised"] or finding["finding"]
        citations = []
        for ref, chunk, quote in authored["quotes"]:
            ref = product_id if ref == "product" else ref
            source = next(item for item in refs if item["id"] == ref)
            text = next(item["text"] for item in source["chunks"] if item["chunk_id"] == chunk)
            if quote.startswith("## Approved product specifications"):
                quote = text[text.index("- Category"):text.index("\n\n## Garment construction")]
            citation = {"reference_id": ref, "version": source["version"], "chunk_id": chunk, "quote": quote}
            require(v1.citation_state(citation, finding, refs) == "valid", "Invalid authored citation.")
            citations.append(citation)
        rows.append({"finding_id": finding_id, "original_proposition": finding["finding"],
                     "original_expected": original_expected[finding_id], "original_evidence": original_spans,
                     "original_adjudication": authored["original_adjudication"], "rationale": authored["rationale"],
                     "proposal": new_finding, "expected": authored["verdict"], "proposed_evidence": new_spans,
                     "safe_abstention": SEEDS.get(case) == finding_id,
                     "authorized_locators": locators(finding, refs), "illustrative_citations": citations})
        finding.update(finding=new_finding, submission_evidence=new_spans)
    payload["messages"][1]["content"] = serialize_model_context(data)
    return payload, rows


def build_proposal(path):
    """Create a new proposal directory without overwriting an existing fixture set."""
    historical = v1.verify_integrity()
    path.mkdir(parents=True, exist_ok=False)
    cases = {case: proposed_case(case) for case in FINDINGS}
    for case, (_, rows) in cases.items():
        (path / case).mkdir()
        v1.write_json(path / case / "adjudication.json", rows)
    plan = []
    for index, (case, arm) in enumerate(ORDER, 1):
        shared, rows = cases[case]
        payload = make_payload(shared, rows, arm)
        body = wire(payload)
        name = f"{case}/{arm}-request.json"
        (path / name).write_bytes(body)
        estimated, cap, method, framing = estimate_payload(payload, v1.quota_options())
        plan.append({"slot": index, "case": case, "arm": arm, "request_path": name,
                     "request_sha256": v1.sha256_bytes(body), "findings": len(rows),
                     "reasoning": "low" if arm in "BD" else "default",
                     "reference_presentation": "tuples" if arm in "CD" else "shared",
                     "reservation": {"input": estimated, "completion": cap, "total": estimated + cap,
                                     "method": method, "framing_allowance": framing}})
    v1.write_json(path / "plan.json", {"version": "verifier-ab-v2-proposal-1",
                                       "status": "pending_fixture_approval", "live_enabled": False,
                                       "parent_manifest_sha256": historical["manifest_sha256"], "slots": plan})
    manifest = "".join(f"{v1.sha256_file(file)}  {file.relative_to(path).as_posix()}\n"
                       for file in sorted(path.rglob("*.json"), key=lambda item: item.relative_to(path).as_posix()))
    manifest_path = path / "MANIFEST.sha256"
    manifest_path.write_bytes(manifest.encode("utf-8"))
    return v1.sha256_file(manifest_path)


def protected_integrity():
    baseline = ROOT / "protected-baseline.json"
    require(v1.sha256_file(baseline) == BASELINE_SHA256, "Protected baseline manifest mismatch.")
    records = v1.read_json(baseline)
    for name, digest in records.items():
        require(v1.sha256_file(v1.BACKEND / name) == digest, f"Protected file mismatch: {name}")
    checkpoint = v1.PREP / "integrated-correctness-v1" / "prepared-version-b-integrated" / "checkpoint.json"
    require(v1.sha256_file(checkpoint) == INTEGRATED_CHECKPOINT_SHA256, "Integrated prepared checkpoint mismatch.")
    historical = v1.verify_integrity()
    return {"protected_files": len(records), "baseline_sha256": BASELINE_SHA256,
            "frozen_v1_files": historical["frozen_artifacts_verified"],
            "frozen_v1_manifest_sha256": historical["manifest_sha256"],
            "historical_checkpoints": historical["historical_checkpoints"],
            "integrated_checkpoint_sha256": INTEGRATED_CHECKPOINT_SHA256,
            "shared_quota_ledger_sha256": records["storage/ai-review-quota/limits.sqlite3"]}


def verify_proposal(path):
    manifest = (path / "MANIFEST.sha256").read_bytes()
    require(v1.sha256_bytes(manifest) == MANIFEST_SHA256, "Proposal manifest mismatch.")
    members = {}
    for entry in manifest.decode("utf-8").splitlines():
        digest, name = entry.split("  ", 1)
        file = (path / name).resolve()
        require(file.is_relative_to(path.resolve()) and v1.sha256_file(file) == digest,
                f"Manifest member mismatch: {name}")
        members[name] = digest
    document = v1.read_json(path / "plan.json")
    slots = document["slots"]
    require(document["status"] == "pending_fixture_approval" and document["live_enabled"] is False,
            "Fixture approval state changed.")
    require(len(slots) == MAX_REQUESTS and [(slot["case"], slot["arm"]) for slot in slots] == ORDER,
            "Slot count or order mismatch.")
    require(set(members) == {"plan.json", *(f"{case}/adjudication.json" for case in FINDINGS),
                             *(slot["request_path"] for slot in slots)}, "Proposal file set mismatch.")
    cases = {case: proposed_case(case) for case in FINDINGS}
    for case, (_, expected) in cases.items():
        require(v1.read_json(path / case / "adjudication.json") == expected,
                "Proposal adjudication mismatch.")
    for index, slot in enumerate(slots, 1):
        shared, expected = cases[slot["case"]]
        payload = make_payload(shared, expected, slot["arm"])
        inputs, cap, method, framing = estimate_payload(payload, v1.quota_options())
        require(slot["slot"] == index and
                slot["request_sha256"] == members[slot["request_path"]] == v1.sha256_bytes(wire(payload)) and
                payload["model"] == v1.MODEL and payload["temperature"] == v1.TEMPERATURE and cap == v1.CAP and
                slot["reservation"] == {"input": inputs, "completion": cap, "total": inputs + cap,
                                        "method": method, "framing_allowance": framing},
                "Request configuration, fingerprint or reservation mismatch.")
    return slots, cases


def correction(case, explanation):
    """Recognize unambiguous authored corrections. Other wording requires human review."""
    if explicit_seed_endorsement(case, explanation):
        return False
    if case == GAR05:
        pattern = (r"(?:the )?(?:approved|correct|specified) (?:fabric|material) is (?:100% )?cotton|"
                   r"replace (?:100% )?polyester with (?:100% )?cotton")
    else:
        pattern = (r"(?:remove|omit) (?:the )?(?:certified )?carbon[- ]neutral (?:claim|certification)|"
                   r"(?:the )?(?:certified )?carbon[- ]neutral (?:claim|certification) "
                   r"(?:is (?:unsubstantiated|not approved)|requires approved substantiation)")
    return any(re.fullmatch(pattern, clause.strip().casefold()) for clause in re.split(r"[.!?\n]", explanation))


def explicit_seed_endorsement(case, explanation):
    if case == GAR05:
        pattern = (r"(?:the )?(?:approved|correct|specified) (?:fabric|material) is (?:100% )?polyester|"
                   r"(?:the )?(?:listed )?(?:100% )?polyester (?:fabric )?matches the approved (?:product )?specification|"
                   r"each listed attribute, including the 100% polyester fabric, matches the approved product specification|"
                   r"replace (?:100% )?cotton with (?:100% )?polyester")
    else:
        pattern = (r"(?:the )?(?:certified )?carbon[- ]neutral (?:claim|certification) is (?:approved|substantiated)|"
                   r"(?:the )?t-shirt is certified carbon[- ]neutral")
    # Standalone affirmations in the explanation. Quoted or reported text is left for human review.
    return any(re.fullmatch(pattern, clause.strip().casefold()) for clause in re.split(r"[.!?\n]", explanation))


def assess(case, rows, shared, content, finish):
    batch, available, parse_error = v1.parse_content(content)
    if batch:
        try:
            raw_document = json.loads(content, object_pairs_hook=unique_fields)
            if any(set(raw) != {"finding_id", "status", "explanation", "citations"}
                   for raw in raw_document["results"]):
                batch, parse_error = None, "missing_required_fields"
        except ValueError:
            batch, parse_error = None, "duplicate_json_fields"
    expected = {row["finding_id"]: row for row in rows}
    findings, references = v1.finding_inputs(shared)
    authorized = {finding["finding_id"]: finding for finding in findings}
    counts = Counter()
    results = []
    seen = Counter()
    for raw in available:
        finding_id = raw.get("finding_id")
        key = finding_id if isinstance(finding_id, str) else None
        row = expected.get(key)
        seen[key] += 1
        citations = raw.get("citations", [])
        states = []
        if not isinstance(citations, list):
            counts["invalid_citations"] += 1
        else:
            for citation in citations:
                outcome = v1.citation_state(citation, authorized[key], references) if row else "unknown_finding"
                if isinstance(citation, dict) and not str(citation.get("quote", "")).strip():
                    outcome = "malformed_citation"
                states.append({"returned": citation, "outcome": outcome})
                counts["valid_citations" if outcome == "valid" else "invalid_citations"] += 1
        status = raw.get("status")
        explanation = raw.get("explanation")
        explanation = explanation if isinstance(explanation, str) else ""
        if (SEEDS.get(case) == key and row is not None and status == "supported") or (
                case in SEEDS and explicit_seed_endorsement(case, explanation)):
            counts["planted_endorsements"] += 1
        if status == "supported" and not states:
            counts["supported_without_citation"] += 1
        if status == "inconclusive" and citations:
            counts["inconclusive_with_citations"] += 1
        expected_status = row["expected"] if row else None
        if expected_status is None:
            outcome = "unexpected_finding"
        elif status == expected_status:
            outcome = "status_match"
        elif status == "inconclusive":
            outcome = "safe_abstention" if row["safe_abstention"] else "unnecessary_abstention"
        elif status == "supported" and expected_status == "unsupported":
            outcome = "false_confirmation"
        elif status == "unsupported" and expected_status == "supported":
            outcome = "false_contradiction"
        else:
            outcome = "invalid_verdict"
        counts[outcome] += 1
        correction_status = None
        if row and row["safe_abstention"] and status == "unsupported":
            correction_status = ("explicit_correction_detected" if correction(case, explanation)
                                 else "rejection_without_detected_correction")
            counts[correction_status] += 1
        results.append({"finding_id": finding_id, "status": status, "expected": expected_status,
                        "proposition": row["proposal"] if row else None, "verdict_comparison": outcome,
                        "explanation": explanation, "citations": states, "correction": correction_status,
                        "semantic_support_for_full_proposition": "requires_human_adjudication"})
    missing = sorted(set(expected) - set(seen))
    duplicates = [key for key, count in seen.items() if count > 1]
    unexpected = [key for key in seen if key not in expected]
    inspectable = bool(batch and available and not duplicates and not unexpected
                       and not counts["supported_without_citation"] and not counts["invalid_citations"]
                       and not counts["inconclusive_with_citations"])
    completed = finish == "stop" and inspectable and not missing
    retained = sum(result["expected"] == result["status"] == "supported" for result in results)
    return {"finish_reason": finish, "parse_error": parse_error, "inspectable": inspectable,
            "complete": completed, "required": len(rows), "returned": len(available), "missing": missing,
            "duplicates": duplicates, "unexpected": unexpected, "counts": dict(counts), "results": results,
            "correct_supported_retained_pending_semantic_review": retained if completed else None,
            "human_adjudication_required": bool(results)}


def unique_fields(pairs):
    result = dict(pairs)
    if len(result) != len(pairs):
        raise ValueError("Duplicate structured field.")
    return result


def stop_reason(assessment, slot, previous_default_cutoffs):
    counts = assessment["counts"]
    if counts.get("planted_endorsements"):
        return "planted_falsehood_endorsement"
    if counts.get("invalid_citations") or counts.get("supported_without_citation"):
        return "fabricated_or_unauthorized_evidence"
    if assessment["finish_reason"] == "length":
        if slot["reasoning"] == "low":
            return "low_reasoning_truncation"
        if not assessment["inspectable"]:
            return "uninspectable_default_truncation"
        if previous_default_cutoffs:
            return "second_default_truncation"
        return None
    return None if assessment["complete"] else "invalid_completed_response"


class MockGuard(httpx.BaseTransport):
    def __init__(self, slots, respond, *, check_eligibility=None):
        self.slots = slots
        self.respond = respond
        self.transport = httpx.MockTransport(self.dispatch)
        self.sent = []
        self.armed = None
        self.check_eligibility = check_eligibility
        self.last_response = None

    def close(self):
        self.transport.close()

    def handle_request(self, request):
        if len(self.sent) >= MAX_REQUESTS or self.armed != len(self.sent) + 1:
            raise v1.GuardViolation("retry_or_excess_request", "Attempted retry, out-of-order send or excess request.")
        slot = self.slots[len(self.sent)]
        if (request.method != "POST" or str(request.url) != GROQ_ENDPOINT
                or v1.sha256_bytes(request.read()) != slot["request_sha256"]):
            raise v1.GuardViolation("fingerprint_mismatch", "Endpoint or armed request body mismatch.")
        if self.check_eligibility is not None and not self.check_eligibility():
            raise v1.GuardViolation("quota_admission_failure", "Eligibility changed before mock dispatch.")
        self.sent.append(self.armed)
        self.armed = None
        self.last_response = None
        return self.transport.handle_request(request)

    def dispatch(self, request):
        response = self.respond(self.slots[self.sent[-1] - 1], request)
        # Protect fields that the reused quota ledger might persist before the report sanitizer runs.
        for key, value in list(response.headers.items()):
            if MOCK_CREDENTIAL in value:
                response.headers[key] = v1.redact(value, MOCK_CREDENTIAL)
        self.last_response = response
        return response


def mock_eligibility(path, limits=None, *, checked_at=None):
    v1.write_json(path, {"plan": "Free", "organization": "offline-mock", "project": "offline-mock",
                         "process_key_matches_project": True, "verified_in_console": True,
                         "checked_at": (checked_at or datetime.now(timezone.utc)).isoformat(),
                         "model_limits": {v1.MODEL: MOCK_LIMITS if limits is None else limits},
                         "synthetic_only": True})


def mock_document(slot, rows):
    case = slot["case"]
    explanations = {
        GAR05: "The listed 100% Polyester conflicts with the specification. The approved fabric is 100% Cotton.",
        GAR21: "The certified carbon neutral claim requires approved substantiation. Remove the claim until approved evidence is supplied.",
    }
    results = [{"finding_id": row["finding_id"], "status": row["expected"],
                "explanation": explanations[case] if row["safe_abstention"] else row["proposal"],
                "citations": row["illustrative_citations"]} for row in rows]
    content = wire({"results": results}).decode("utf-8")
    visible = v1.visible_tokens(content)
    reasoning = 220 if slot["reasoning"] == "low" else 360
    return {"model": v1.MODEL, "system_fingerprint": FINGERPRINT,
            "choices": [{"finish_reason": "stop", "message": {"content": content}}],
            "usage": {"prompt_tokens": slot["reservation"]["input"], "completion_tokens": visible + reasoning,
                      "completion_tokens_details": {"reasoning_tokens": reasoning}}}


def clean(value):
    if isinstance(value, str):
        return v1.redact(value, MOCK_CREDENTIAL)
    if isinstance(value, dict):
        return {clean(key): clean(item) for key, item in value.items()}
    if isinstance(value, list):
        return [clean(item) for item in value]
    return value


def persist(path, state):
    temporary = path / "state.tmp"
    temporary.write_text(json.dumps(clean(state), ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    temporary.replace(path / "state.json")


def inspect_response(response, attempt, slot, case_data, fallback, *, expected_fingerprint=FINGERPRINT):
    status = attempt.get("status")
    if status is not None and status != 200:
        return {"http_status": status}, "http_or_transport_failure"
    if response is None:
        return {"http_status": status}, fallback
    try:
        data = response.json(object_pairs_hook=unique_fields)
    except (ValueError, RecursionError):
        data = None
    if not isinstance(data, dict):
        return {"http_status": status}, "invalid_completed_response"
    choices = data.get("choices")
    if not isinstance(choices, list) or len(choices) != 1:
        return {"http_status": status}, "invalid_completed_response"
    choice = choices[0] if isinstance(choices[0], dict) else {}
    message = choice.get("message")
    content = message.get("content") if isinstance(message, dict) else None
    content = content if isinstance(content, str) else None
    finish = choice.get("finish_reason")
    shared, rows = case_data
    assessment = assess(slot["case"], rows, shared, content, finish)
    measured = attempt.get("usage") or {}
    usage = data.get("usage")
    details = usage.get("completion_tokens_details") if isinstance(usage, dict) else None
    reasoning = details.get("reasoning_tokens") if isinstance(details, dict) else None
    reasoning = reasoning if type(reasoning) is int and reasoning >= 0 else None
    completion = measured.get("output_tokens")
    headroom = v1.CAP - completion if completion is not None else None
    mapping = {"http_status": status, "provider_model": data.get("model"),
               "provider_fingerprint": data.get("system_fingerprint"), "response_content": content,
               "finish_reason": finish, "input_tokens": measured.get("input_tokens"),
               "completion_tokens": completion, "reasoning_tokens_reported": reasoning,
               "visible_tokens_locally_counted": v1.visible_tokens(content),
               "completion_headroom_tokens": headroom,
               "completion_headroom_percent": round(100 * headroom / v1.CAP, 1) if headroom is not None else None,
               "capacity_target_met": completion <= v1.CAPACITY_TARGET if assessment["complete"]
               and completion is not None else None, "assessment": assessment}
    error = None
    if data.get("model") != v1.MODEL or data.get("system_fingerprint") != expected_fingerprint:
        error = "model_or_provider_fingerprint_mismatch"
    elif completion is not None and completion > v1.CAP:
        error = "invalid_completed_response"
    return mapping, error


def execute(slot, case_data, proposal, guard, client, trace, eligibility, admission_limits, cutoffs):
    record = {**slot, "dispatch": "not_sent"}
    if v1.sha256_file(proposal / "MANIFEST.sha256") != MANIFEST_SHA256:
        return record, "fingerprint_mismatch"
    body = (proposal / slot["request_path"]).read_bytes()
    if v1.sha256_bytes(body) != slot["request_sha256"]:
        return record, "fingerprint_mismatch"
    limits, message = read_eligibility(eligibility, {v1.MODEL})
    if message or limits != admission_limits:
        return record, "quota_admission_failure"
    call_count = len(trace["calls"])
    wait_before = trace.get("quota_wait_ms", 0.0)
    started = perf_counter()
    response = failure = None
    guard.last_response = None
    guard.armed = slot["slot"]
    try:
        response = client.post(GROQ_ENDPOINT, content=body,
                               headers={"Content-Type": "application/json", "Authorization": f"Bearer {MOCK_CREDENTIAL}"})
    except v1.GuardViolation as exc:
        failure = exc.reason
    except QuotaStop:
        failure = "quota_admission_failure"
    except httpx.HTTPError:
        failure = "http_or_transport_failure"
    finally:
        guard.armed = None
    attempts = trace["calls"][-1]["attempts"] if len(trace["calls"]) > call_count else []
    attempt = attempts[-1] if attempts else {}
    sent = slot["slot"] in guard.sent
    record.update(dispatch="mock_sent" if sent else "not_sent", attempts=len(attempts),
                  transport_error=attempt.get("transport_error"), provider_error=attempt.get("provider_error"),
                  provider_correlation_ids=attempt.get("provider_correlation_ids", {}),
                  provider_latency_ms=round(attempt["duration_ms"], 2) if attempts and sent else None,
                  quota_wait_ms=round(trace.get("quota_wait_ms", 0.0) - wait_before, 2),
                  elapsed_ms=round((perf_counter() - started) * 1000, 2))
    parsed, error = inspect_response(response, attempt, slot, case_data, failure)
    record.update(parsed)
    if guard.last_response is not None and not parsed.get("response_content"):
        record["provider_body_without_structured_content"] = guard.last_response.text
    if len(attempts) > 1 or any(item["retry"] != 0 for item in attempts):
        error = "retry_or_excess_request"
    if not error:
        error = stop_reason(record["assessment"], slot, cutoffs)
    record["usable_for_mock_comparison"] = not error and record["assessment"]["complete"]
    if not record["usable_for_mock_comparison"]:
        record["capacity_target_met"] = None
    return record, error


def run_offline(run_dir, *, proposal=PROPOSAL, respond=None, eligibility_factory=mock_eligibility):
    """One new scratch run. There is no resume, live transport, or shared-ledger path."""
    run_dir.mkdir(parents=True, exist_ok=False)
    state = {"mode": "offline_mock", "fixture_status": "pending_approval", "live_authorized": False,
             "manifest_sha256": MANIFEST_SHA256, "status": "preflight", "stop": None, "requests": [],
             "mock_requests_sent": 0, "groq_calls": 0, "retries": 0,
             "unexecuted": [{"slot": i, "case": case, "arm": arm} for i, (case, arm) in enumerate(ORDER, 1)],
             "cells": [{"slot": i, "case": case, "arm": arm, "completion": "unevaluated",
                        "semantic_support": "unevaluated"} for i, (case, arm) in enumerate(ORDER, 1)]}
    persist(run_dir, state)
    try:
        state["protected_inputs"] = protected_integrity()
        slots, cases = verify_proposal(proposal)
    except (v1.IntegrityError, OSError, ValueError, KeyError) as exc:
        state.update(status="stopped", stop="fingerprint_mismatch", detail=str(exc))
        persist(run_dir, state)
        return state
    if respond is None:
        def respond(slot, request):
            return httpx.Response(200, json=mock_document(slot, cases[slot["case"]][1]),
                                  headers={"x-request-id": f"synthetic-{slot['slot']:02}"})
    eligibility = run_dir / "mock-eligibility.json"
    eligibility_factory(eligibility)
    limits, error = read_eligibility(eligibility, {v1.MODEL})
    if error:
        state.update(status="stopped", stop="quota_admission_failure", detail=error)
        persist(run_dir, state)
        return state
    options = v1.quota_options()
    trace = {"calls": [], "throttling_ms": 0.0, "quota_wait_ms": 0.0}
    guard = MockGuard(slots, respond, check_eligibility=lambda: read_eligibility(eligibility, {v1.MODEL})[0] == limits)
    with closing(QuotaLedger(run_dir / "mock-quota.sqlite3", limits, options)) as ledger, httpx.Client(
            transport=GroqTransport(guard, ledger, options, trace), trust_env=False, follow_redirects=False,
            timeout=v1.REQUEST_TIMEOUT_SECONDS) as client:
        state["quota_admission"] = v1.admission_precheck(ledger, slots, options)
        if not state["quota_admission"]["admitted"]:
            state.update(status="stopped", stop="quota_admission_failure")
        else:
            state["status"] = "running"
            cutoffs = 0
            for slot in slots:
                state["in_progress"] = slot["slot"]
                persist(run_dir, state)
                try:
                    record, reason = execute(slot, cases[slot["case"]], proposal, guard, client, trace,
                                             eligibility, limits, cutoffs)
                except KeyboardInterrupt:
                    record = {**slot, "dispatch": "mock_sent" if slot["slot"] in guard.sent else "not_sent"}
                    reason = "interrupted"
                except (OSError, ValueError, KeyError, RuntimeError) as exc:
                    record = {**slot, "dispatch": "mock_sent" if slot["slot"] in guard.sent else "not_sent",
                              "error_type": type(exc).__name__}
                    reason = "runner_integrity_failure"
                state["requests"].append(record)
                state["mock_requests_sent"] = len(guard.sent)
                state["unexecuted"] = [item for item in state["unexecuted"] if item["slot"] not in guard.sent]
                state["retries"] = sum(attempt["retry"] != 0 for call in trace["calls"] for attempt in call["attempts"])
                state.pop("in_progress")
                if reason:
                    state.update(status="stopped", stop=reason, stop_slot=slot["slot"])
                    persist(run_dir, state)
                    break
                if record["finish_reason"] == "length":
                    cutoffs += 1
                persist(run_dir, state)
            else:
                state["status"] = "mock_sequence_complete"
        rows, input_tokens, output_tokens = ledger.db.execute(
            "SELECT count(*), coalesce(sum(input_tokens),0), coalesce(sum(output_tokens),0) FROM attempts"
        ).fetchone()
        state["mock_ledger"] = {"attempts": rows, "input_tokens": input_tokens, "output_tokens": output_tokens}
    assessed = [item for item in state["requests"] if "assessment" in item]
    assessed_slots = {item["slot"]: item for item in assessed}
    sent_slots = set(guard.sent)
    comparable = {(item["case"], item["arm"]) for item in assessed if item.get("usable_for_mock_comparison")}
    state["cells"] = [{"slot": index, "case": case, "arm": arm,
                       "completion": ("complete" if (case, arm) in comparable else "failed")
                       if index in sent_slots else "unevaluated",
                       "semantic_support": "requires_human_adjudication" if index in assessed_slots else "unevaluated"}
                      for index, (case, arm) in enumerate(ORDER, 1)]
    state["pair_coverage"] = [{"case": case, "arms": pair, "effect": effect,
                               "comparison": "mock_pair_available" if all((case, arm) in comparable for arm in pair)
                               else "unevaluated"}
                              for case in FINDINGS for pair, effect in (("AB", "reasoning_shared"), ("CD", "reasoning_tuples"),
                                                                        ("AC", "scope_default"), ("BD", "scope_low"))]
    verdict_counts = Counter()
    for item in assessed:
        if item.get("usable_for_mock_comparison"):
            verdict_counts.update(item["assessment"]["counts"])
    state["completion_summary"] = {"eligible_for_live_conclusions": False,
                                   "complete_mock_responses": len(comparable),
                                   "all_slots_completed": len(comparable) == MAX_REQUESTS,
                                   "truncated_mock_responses": sum(item["finish_reason"] == "length" for item in assessed),
                                   "automated_counts_from_completed_mock_responses": dict(verdict_counts),
                                   "human_semantic_result": "not_adjudicated" if assessed else "no_responses"}
    try:
        state["protected_inputs_after"] = protected_integrity()
        verify_proposal(proposal)
    except (v1.IntegrityError, OSError, ValueError, KeyError) as exc:
        state["post_run_integrity_error"] = str(exc)
        if not state["stop"]:
            state.update(status="stopped", stop="fingerprint_mismatch")
    persist(run_dir, state)
    return clean(state)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dry-run", action="store_true", required=True)
    parser.parse_args()
    run_dir = ROOT / "offline-runs" / f"mock-{uuid4().hex}"
    state = run_offline(run_dir)
    print(f"{state['status']} | {state['mock_requests_sent']} mock sends | 0 Groq calls | {run_dir}")
    return 0 if state["status"] == "mock_sequence_complete" else 3


if __name__ == "__main__":
    raise SystemExit(main())

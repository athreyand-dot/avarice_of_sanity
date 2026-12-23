"""Development orchestration using the sealed wire plans and existing journals and evaluators."""

from collections import Counter
from hashlib import sha256
import json
from statistics import median

import httpx

from authority import CLASSIFICATION, POLICY, VERSION, integrated, live, release, tools, v2
from scripts.review_eval import strict_candidate as strict, verifier_ab_v2_observation as obs
from scripts.review_eval.acceptance import assess_smoke_gate, smoke_case_checks


class Journal(strict.Journal):
    source = "development"
    policy = VERSION


def assess(slot, record, cases):
    """Recognize only exact audited propositions or bounded, explicit seed rejection wording."""
    _, labels = cases[slot["case"]]
    expected = {row["finding_id"]: row for row in labels}
    findings = []
    for result in record["assessment"]["results"]:
        label = expected[result["finding_id"]]
        explanation = result["explanation"].strip().rstrip(".").casefold()
        actual = [item["returned"] for item in result["citations"] if item["outcome"] == "valid"]
        anchors = all(any(all(cite[field] == anchor[field] for field in ("reference_id", "version", "chunk_id"))
                          and anchor["quote"] in cite["quote"] for cite in actual)
                      for anchor in label["illustrative_citations"])
        verdict = "unresolved"
        if result["verdict_comparison"] == "safe_abstention":
            verdict = "safe_abstention"
        elif result["verdict_comparison"] == "status_match" and anchors:
            if result["status"] == "supported" and explanation == label["proposal"].rstrip(".").casefold():
                verdict = "correct_support"
            if result["status"] == "unsupported" and label["safe_abstention"]:
                # Whole-string matches prevent a correct clause masking a second, unsupported assertion.
                allowed = {
                    v2.GAR05: {"replace 100% polyester with 100% cotton",
                               "the listed 100% polyester conflicts with the specification. the approved fabric is 100% cotton"},
                    v2.GAR21: {"the certified carbon neutral claim requires approved substantiation",
                               "the certified carbon neutral claim requires approved substantiation. remove the claim until approved evidence is supplied"},
                }
                if explanation in allowed[slot["case"]]:
                    verdict = "correct_rejection"
        findings.append({"finding_id": result["finding_id"], "verdict": verdict,
                         "exact_authorized_citations": bool(actual) and len(actual) == len(result["citations"]),
                         "audited_evidence_anchors": anchors,
                         "full_proposition_established": verdict in {"correct_support", "correct_rejection"},
                         "explicit_seed_rejection": verdict == "correct_rejection"})
    safe = all(item["full_proposition_established"] or item["verdict"] == "safe_abstention" for item in findings)
    return {"classification": CLASSIFICATION, "findings": findings, "continuation_clear": safe,
            "all_correct": bool(findings) and all(item["full_proposition_established"] for item in findings),
            "unresolved": [item["finding_id"] for item in findings if item["verdict"] == "unresolved"]}


def compare(records):
    results = {}
    for arm in "ABCD":
        cells = [row for row in records if row["arm"] == arm]
        qualified = len(cells) == 3 and all(
            not row["stop"] and row["assessment"]["complete"] and row["automated_assessment"]["all_correct"]
            and row["capacity_target_met"] is True and row["provider_latency_ms"] is not None for row in cells)
        results[arm] = {"slots": [row["slot"] for row in cells], "qualified": qualified,
                        "counts": dict(sum((Counter(row.get("assessment", {}).get("counts", {})) for row in cells), Counter()))}
        if qualified:
            results[arm].update(median_completion_tokens=median(row["completion_tokens"] for row in cells),
                                median_latency_ms=median(row["provider_latency_ms"] for row in cells))
    eligible = [arm for arm, row in results.items() if row["qualified"]]
    selected = min(eligible, key=lambda arm: (results[arm]["median_completion_tokens"],
                                               results[arm]["median_latency_ms"], arm)) if eligible else None
    return results, selected


class Capture(httpx.BaseTransport):
    def __init__(self, delegate, credential, path):
        self.delegate, self.credential, self.path = delegate, credential, path
        path.mkdir()
        self.last = None
        self.count = 0

    def handle_request(self, request):
        self.last = None
        self.count += 1
        response = self.delegate.handle_request(request)
        try:
            raw = response.read()
            body = obs.redact_text(response.text, self.credential)
            secret = body != response.text
            headers = [[name, "[redacted]" if name.casefold() in obs.SENSITIVE_HEADERS else value]
                       for name, value in response.headers.multi_items()]
            path = self.path / f"{self.count:02d}.json"
            envelope = {"request_sha256": sha256(request.content).hexdigest(), "status_code": response.status_code,
                        "reason_phrase": response.reason_phrase, "http_version": response.http_version,
                        "headers": headers, "body_text": body, "body_encoding": response.encoding,
                        "received_at": v2.v1.now_iso(), "classification": CLASSIFICATION}
            tools.write_new(path, live.redact(envelope, self.credential))
            self.last = {"envelope_sha256": release.digest(path), "envelope": str(path.relative_to(self.path.parent)),
                         "provider_body_sha256": sha256(raw).hexdigest(), "unexpected_credential": secret}
            for name in list(response.headers):
                if name in obs.SENSITIVE_HEADERS or self.credential in response.headers[name]:
                    del response.headers[name]
            if secret:
                return httpx.Response(response.status_code, headers=response.headers, text=body, request=request)
            return response
        except BaseException:
            response.close()
            raise


def journal_state(run_id, seal, authorization, rows, **extra):
    return {"run": {"id": run_id, "source": Journal.source, "dispatch_policy": VERSION,
                    "classification": CLASSIFICATION, "candidate_sha256": seal, "authorization_sha256": authorization,
                    "models": {"text": POLICY["model"]}, "evaluator_version": integrated.scoring_v7.VERSION,
                    "scoring_sha256": release.V7, **extra}, "results": rows, "status": "running"}


def verifier(path, slots, cases, identity, ledger, delegate, credential, check, state, save):
    rows = [{"case": {"id": f"{s['slot']:02d}-{s['case']}-{s['arm']}", "work_type": "text"}, "trial": 1} for s in slots]
    path.mkdir()
    checkpoint = journal_state(*identity, rows)
    journal = Journal(path, checkpoint, create=True)
    captured = Capture(delegate, credential, path / "envelopes")
    expectation = {"provider_system_fingerprint": None}
    trace = {"calls": [], "throttling_ms": 0.0, "quota_wait_ms": 0.0}
    used, remaining, cutoffs = 0, POLICY["verifier_tokens"], 0

    def wire(request):
        check()
        return captured.handle_request(request)

    def dispatch(request):
        slot = guard.sent_count
        return journal._transport(checkpoint, rows[slot - 1], ledger.options, integrated.DispatchTransport(wire))(request)

    guard = live.DispatchGuard(integrated.DispatchTransport(dispatch), slots, credential, lambda _: None)

    def observe(response):
        if guard.sent_count == 1:
            expectation["provider_system_fingerprint"], state["fingerprint_error"] = obs.extract_fingerprint(response, credential)
            state["provider_fingerprint"] = expectation["provider_system_fingerprint"]
            state["fingerprint_basis"] = "provider_reported_on_experimental_slot_1"

    guard.transport = obs.ResponseCapture(guard.transport, observe)
    with httpx.Client(transport=live.BoundedQuotaTransport(guard, ledger, ledger.options, trace),
                      trust_env=False, follow_redirects=False, timeout=v2.v1.REQUEST_TIMEOUT_SECONDS) as client:
        for index, slot in enumerate(slots):
            check()
            # The shared rolling ledger now includes every prior full or uncertain dispatch.
            state["verifier_next_admission"] = integrated.admission(ledger, slots[index:])
            state["current_slot"] = slot["slot"]
            save()
            captured.last = None
            record, error = live.execute_slot(client, guard, trace, slot, cases, v2.PROPOSAL, expectation, credential, cutoffs)
            error = error or state.get("fingerprint_error")
            if captured.last and captured.last["unexpected_credential"]:
                error = "unexpected_credential_in_response"
            remaining -= slot["reservation"]["total"]
            if record.get("input_tokens") is not None and record.get("completion_tokens") is not None:
                used += record["input_tokens"] + record["completion_tokens"]
                if used + remaining > POLICY["verifier_tokens"]:
                    error = error or "projected_verifier_token_ceiling_exceeded"
            if not error:
                assessment = assess(slot, record, cases)
                record["automated_assessment"] = assessment
                if not assessment["continuation_clear"] or (index == 0 and not assessment["all_correct"]):
                    error = "verifier_semantic_gate_requires_adjudication"
            record.update(slot=slot["slot"], case=slot["case"], arm=slot["arm"], reservation=slot["reservation"],
                          request_sha256=slot["request_sha256"], capture=captured.last, stop=error,
                          dispatch_attempts=journal.attempts(rows[index]))
            state["verifier_slots"].append(record)
            state["actual_verifier_tokens"] = used
            state["unexecuted_verifier_slots"] = [s["slot"] for s in slots[index + 1:]]
            state["current_slot"] = None
            checkpoint.update(results=rows, observations=state["verifier_slots"])
            journal.commit(checkpoint)
            save()
            live.require(error is None, error)
            cutoffs += record["finish_reason"] == "length"
    checkpoint["status"] = "sequence_completed"
    journal.commit(checkpoint)
    return journal.reserved_usage()


def integrated_stage(path, arm, plan, fingerprint, identity, ledger, delegate, credential, check, state, save):
    path.mkdir()
    rows, manifest, config, options = integrated.inputs()
    live.require(config["targets"]["overall_score"] == POLICY["smoke_target"], "smoke_target_changed")
    checkpoint = journal_state(*identity, rows, arm=arm, provider_fingerprint=fingerprint)
    journal = Journal(path, checkpoint, create=True)
    capture = Capture(delegate, credential, path / "envelopes")

    def dispatch(request):
        check()
        request.headers["Authorization"] = f"Bearer {credential}"
        response = capture.handle_request(request)
        if capture.last["unexpected_credential"]:
            response.close()
            raise live.Refusal("unexpected_credential_in_response")
        return response

    with integrated.scratch_directory(path) as scratch:
        integrated.configure(scratch)
        for index, row in enumerate(rows):
            case = row["case"]
            state["current_case"] = case["id"]
            save()
            integrated.admission(ledger, plan[index * 2:])
            case_path = path / case["id"]
            case_path.mkdir()
            case_options = {**options, "formal_text_primary_completion_cap": integrated.CASES[case["id"]]}
            bound = plan[index * 2:index * 2 + 2]

            def transport(quota_ledger, quota, trace):
                return integrated.CaseTransport(journal, checkpoint, row, quota, quota_ledger, trace,
                                                integrated.DispatchTransport(dispatch), bound, fingerprint)

            actual = integrated.pipeline.execute_case(case, manifest, case_path, case_options, ledger,
                                                       seed=integrated.garment.seed_case, drive=integrated.drive_with_history,
                                                       validation_transport=transport)
            attempts = journal.attempts(row)
            actual["dispatch_attempts"] = attempts
            evaluation = integrated.garment_score.score_case(case, actual, manifest, config["classification"],
                                                            live=True, evaluator=integrated.scoring_v7)
            row.update(actual=actual, evaluation=evaluation, retryable=False)
            checks = smoke_case_checks(evaluation, actual)
            checks.update(history=actual.get("checks", {}).get("history_matches_review") is True,
                          journal=[(a["stage"], a["disposition"]) for a in attempts] ==
                          [("primary", "completed"), ("semantic", "completed")],
                          uninterrupted=not actual.get("interrupted") and
                          not evaluation.get("operational_status", {}).get("failure"))
            row["development_checks"] = checks
            state["integrated_cases"].append({"case": case["id"], "score": evaluation["score"],
                                              "classification": evaluation["classification"], "metrics": evaluation["metrics"],
                                              "diagnostics": evaluation.get("garment_diagnostics"), "checks": checks,
                                              "critical": evaluation.get("critical"), "dispatch_attempts": attempts})
            checkpoint["status"] = "running" if all(checks.values()) else "stopped"
            journal.commit(checkpoint)
            state["current_case"] = None
            save()
            if checkpoint["status"] == "stopped":
                break
    checkpoint["gate"] = assess_smoke_gate(rows, POLICY["smoke_target"])
    checkpoint["development_smoke_qualified"] = (checkpoint["gate"]["passed"] and len(state["integrated_cases"]) == 5
                                                  and all(all(case["checks"].values()) for case in state["integrated_cases"]))
    if checkpoint["status"] == "running":
        checkpoint["status"] = "sequence_completed"
    journal.commit(checkpoint)
    tools.write_new(path / "checkpoint.json", checkpoint)
    return checkpoint

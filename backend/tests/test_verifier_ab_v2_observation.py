import base64
from contextlib import closing
from datetime import datetime, timedelta, timezone
import json
import shutil
import socket

import httpx
import pytest
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

from scripts.review_eval import verifier_ab_v2 as v2
from scripts.review_eval import verifier_ab_v2_observation as obs
from scripts.review_eval import verifier_v2_review_tools as tools


FP = "fp_mock_observed_12"
KEY = "mock-observation-secret-canary"


@pytest.fixture(autouse=True)
def deny_network(monkeypatch):
    def fail(*args, **kwargs):
        pytest.fail("Observation tests attempted a network connection")

    monkeypatch.setattr(socket, "getaddrinfo", fail)
    monkeypatch.setattr(socket.socket, "connect", fail)
    monkeypatch.setattr(socket.socket, "connect_ex", fail)


@pytest.fixture(scope="module")
def slots_cases():
    return v2.verify_proposal(v2.PROPOSAL)


def now():
    return datetime.now(timezone.utc)


def sign(decision, key):
    return {"decision": decision, "signature": base64.b64encode(key.sign(obs.live.signing_bytes(decision))).decode()}


class Study:
    def __init__(self, path, slots_cases):
        self.path, (self.slots, self.cases) = path, slots_cases
        self.run_dir = path / "observation"
        self.initial = path / "initial-eligibility.json"
        self.fresh = path / "continuation-eligibility.json"
        self.reviewer = Ed25519PrivateKey.generate()
        self.owner = Ed25519PrivateKey.generate()
        self.sent, self.reviewed = [], []
        self.auth = {"run_id": "observation-test-run", "reviewer": "Operator", "reviewer_public_key": tools.public_key(self.reviewer),
                     "continuation_authorizer": "Owner", "continuation_public_key": tools.public_key(self.owner),
                     "project": "synthetic-project", "organization": "synthetic-org", "implementation_sha256": obs.implementation_hashes(),
                     "request_sha256": [s["request_sha256"] for s in self.slots], "expires_at": (now() + timedelta(hours=1)).isoformat()}
        self.auth["eligibility_sha256"] = self.eligibility(self.initial, 12, 53072)
        self.pin = obs.live.digest_object(self.auth)

    def eligibility(self, path, calls, tokens, checked=None):
        obs.v1.write_json(path, {"plan": "Free", "organization": self.auth["organization"], "project": self.auth["project"],
                                 "process_key_matches_project": True, "verified_in_console": True,
                                 "checked_at": (checked or now()).isoformat(), "model_limits": {obs.v1.MODEL: v2.MOCK_LIMITS},
                                 "console_remaining": {"daily_requests": calls, "daily_tokens": tokens}})
        return obs.v1.sha256_file(path)

    def reply(self, request, mutate):
        slot = self.slots[len(self.sent)]
        assert obs.v1.sha256_bytes(request.content) == slot["request_sha256"]
        assert request.headers["authorization"] == f"Bearer {KEY}"
        state = obs.v1.read_json(self.run_dir / "state.json")
        assert state["in_progress"]["slot"] == slot["slot"]
        assert len(self.sent) == len(self.reviewed)
        if slot["slot"] == 2:
            assert state["continuation"]["decision"]["response_envelope_sha256"] == obs.v1.sha256_file(self.run_dir / "slot-01-response-envelope.json")
            assert state["remaining_admission"]["reserved_tokens"] == 48619
        self.sent.append(slot["slot"])
        document = v2.mock_document(slot, self.cases[slot["case"]][1])
        document["system_fingerprint"] = FP
        replacement = mutate(slot, document) if mutate else None
        return replacement if replacement is not None else httpx.Response(200, json=document)

    def review(self, run_dir, packet, modify=None):
        state = obs.v1.read_json(run_dir / "state.json")
        slot = packet["slot"]
        assert packet == obs.v1.read_json(run_dir / "review-packets" / f"{slot:02d}.json")
        assert state["requests"][-1]["human_review"] == "pending"
        self.reviewed.append(slot)
        decision = tools.reviewer_form(packet, self.auth["reviewer"])
        decision.update(action="continue", integrity_clear=True, planted_endorsement=False)
        if slot == 1:
            assert state["status"] == "awaiting_first_slot_review" and self.sent == [1]
            decision.update(full_envelope_reviewed=True, fingerprint_confirmed=True, observed_provider_fingerprint=FP,
                            response_envelope_sha256=packet["response_envelope_sha256"])
        for item, result in zip(decision["findings"], packet["assessment"]["results"], strict=True):
            item.update(integrity_clear=True, basis="Synthetic full-proposition review.",
                        verdict_assessment="correct_support" if result["status"] == "supported" else "correct_rejection")
        if modify:
            return modify(decision)
        return sign(decision, self.reviewer)

    def continuation(self, run_dir, state, auth, modify=None):
        assert state == obs.v1.read_json(run_dir / "state.json")
        assert state["status"] == "awaiting_continuation_authorization"
        assert self.sent == self.reviewed == [1] and state["unexecuted"] == list(range(2, 13))
        decision = obs.continuation_form(state, auth)
        decision.update(eligibility_sha256=self.eligibility(self.fresh, 11, 48619),
                        expires_at=(now() + timedelta(minutes=10)).isoformat())
        document = modify(decision) if modify else sign(decision, self.owner)
        return document, self.fresh

    def run(self, *, mutate=None, review=None, continuation=None, limits=None):
        with closing(obs.QuotaLedger(self.path / "mock-quota.sqlite3", {obs.v1.MODEL: limits or v2.MOCK_LIMITS},
                                      obs.v1.quota_options())) as ledger:
            run = obs.ObservationRun(self.run_dir, self.slots, self.cases, self.auth, self.pin, ledger, KEY)
            self.engine = run
            result = run.run(httpx.MockTransport(lambda request: self.reply(request, mutate)), self.initial,
                             review or self.review, continuation or self.continuation)
        assert result == obs.v1.read_json(self.run_dir / "state.json")
        assert result["dispatches_started"] == len(self.sent) and result["retries"] == 0
        assert all(KEY.encode() not in file.read_bytes() for file in self.path.rglob("*") if file.is_file())
        return result


def alter_results(document, alter):
    message = document["choices"][0]["message"]
    body = json.loads(message["content"])
    alter(body["results"])
    message["content"] = json.dumps(body)


def test_observation_keeps_one_exact_slot_and_authorizes_remaining_only_after_two_decisions(tmp_path, slots_cases):
    study = Study(tmp_path, slots_cases)
    result = study.run()
    assert result["status"] == "sequence_completed" and result["all_findings_human_confirmed_correct"]
    assert study.sent == study.reviewed == list(range(1, 13))
    assert result["admission"]["reserved_tokens"] == 53072
    assert result["remaining_admission"]["prior_24h"]["requests"] == 1
    assert result["requests"][0]["reservation"]["total"] == 4453
    assert result["observation"]["trust_basis"] == "provider_reported_on_experimental_slot_1"
    with pytest.raises(FileExistsError):
        study.run()
    with pytest.raises(obs.live.Refusal, match="replay"):
        obs.verify_continuation(result["continuation"], result, study.auth, study.fresh)
    assert study.sent == list(range(1, 13))


@pytest.mark.parametrize("value", [None, "", "  ", [], {}, 123, "fp bad", "fp_\nvalue", "x" * 161, v2.FINGERPRINT, KEY])
def test_bad_fingerprint_stops_first_slot_and_still_archives_envelope(tmp_path, slots_cases, value):
    study = Study(tmp_path, slots_cases)
    result = study.run(mutate=lambda slot, data: data.update(system_fingerprint=value))
    assert result["stop"] == ("provider_fingerprint_missing_or_empty" if value in (None, "", "  ")
                              else "provider_fingerprint_malformed")
    assert study.sent == [1] and not study.reviewed
    assert (study.run_dir / "slot-01-response-envelope.json").is_file()
    assert result["observation"]["observed_provider_fingerprint"] is None


@pytest.mark.parametrize("missing", [True, False])
def test_missing_or_different_later_fingerprint_stops_without_repinning(tmp_path, slots_cases, missing):
    study = Study(tmp_path, slots_cases)

    def mutate(slot, document):
        if slot["slot"] == 2:
            if missing:
                document.pop("system_fingerprint")
            else:
                document["system_fingerprint"] = "fp_changed"

    result = study.run(mutate=mutate)
    assert result["stop"] == "model_or_provider_fingerprint_mismatch"
    assert study.sent == [1, 2] and study.reviewed == [1]
    assert result["observation"]["observed_provider_fingerprint"] == FP


def test_absent_first_fingerprint_has_no_review_or_continuation(tmp_path, slots_cases):
    study = Study(tmp_path, slots_cases)

    def omit(slot, data):
        data.pop("system_fingerprint")

    result = study.run(mutate=omit)
    assert result["stop"] == "provider_fingerprint_missing_or_empty" and study.sent == [1] and not study.reviewed


def test_inspectable_default_cutoff_after_observation_stays_diagnostic(tmp_path, slots_cases):
    study = Study(tmp_path, slots_cases)

    def mutate(slot, document):
        if slot["slot"] == 2:
            document["choices"][0]["finish_reason"] = "length"
            alter_results(document, lambda rows: rows.__delitem__(slice(1, None)))

    result = study.run(mutate=mutate)
    assert result["status"] == "sequence_completed" and len(study.sent) == 12
    assert not result["all_slots_structurally_complete"]
    assert result["requests"][1]["capacity_target_met"] is None


@pytest.mark.parametrize("failure,reason", [("evidence", "fabricated_or_unauthorized_evidence"),
                                          ("seed", "planted_falsehood_endorsement"), ("length", "low_reasoning_truncation")])
def test_existing_stop_conditions_apply_before_first_review(tmp_path, slots_cases, failure, reason):
    study = Study(tmp_path, slots_cases)

    def mutate(slot, document):
        if failure == "length":
            document["choices"][0]["finish_reason"] = "length"
        elif failure == "evidence":
            alter_results(document, lambda rows: rows[0]["citations"][0].update(quote="made up"))
        else:
            alter_results(document, lambda rows: next(row for row in rows if row["finding_id"] == v2.SEEDS[slot["case"]]).update(status="supported"))

    result = study.run(mutate=mutate)
    assert result["stop"] == reason and study.sent == [1] and not study.reviewed
    assert result["unexecuted"] == list(range(2, 13))
    assert result["requests"][0]["capacity_target_met"] is None


@pytest.mark.parametrize("kind,reason", [("unsigned", "human_review_signature_invalid"),
                                       ("fingerprint", "first_review_fingerprint_or_envelope_unconfirmed"),
                                       ("no_confirmation", "first_review_fingerprint_or_envelope_unconfirmed"),
                                       ("envelope", "first_review_fingerprint_or_envelope_unconfirmed"),
                                       ("wrong_label", "first_slot_correctness_unconfirmed")])
def test_first_review_requires_signature_fingerprint_envelope_and_correctness(tmp_path, slots_cases, kind, reason):
    study = Study(tmp_path, slots_cases)

    def modify(decision):
        if kind == "unsigned":
            return {"decision": decision}
        if kind == "fingerprint":
            decision["observed_provider_fingerprint"] = "fp_other"
        if kind == "no_confirmation":
            decision["fingerprint_confirmed"] = None
        if kind == "envelope":
            decision["full_envelope_reviewed"] = False
        if kind == "wrong_label":
            decision["findings"][0]["verdict_assessment"] = "unclear"
        return sign(decision, study.reviewer)

    result = study.run(review=lambda path, packet: study.review(path, packet, modify))
    assert result["stop"] == reason and study.sent == study.reviewed == [1] and "continuation" not in result


@pytest.mark.parametrize("kind,reason", [
    ("wrong_owner", "invalid_continuation_signature"), ("unsigned", "invalid_continuation_signature"),
    ("wrong_run", "continuation_binding_mismatch"), ("tampered_hash", "continuation_binding_mismatch"),
    ("changed_fingerprint", "continuation_binding_mismatch"), ("expired", "live_authorization_expired"),
    ("expired_eligibility", "continuation_eligibility_invalid_or_expired"),
    ("stale_eligibility", "continuation_eligibility_predates_observation"),
    ("disk_tamper", "first_response_envelope_changed"), ("quota", "remaining_quota_admission_failure"),
])
def test_invalid_continuation_cannot_dispatch_slot_two(tmp_path, slots_cases, kind, reason):
    study = Study(tmp_path, slots_cases)

    def modify(decision):
        if kind == "wrong_owner":
            return sign(decision, study.reviewer)
        if kind == "unsigned":
            return {"decision": decision}
        if kind == "wrong_run":
            decision["run_id"] = "previous-run-id"
        if kind == "tampered_hash":
            decision["response_envelope_sha256"] = "0" * 64
        if kind == "changed_fingerprint":
            decision["observed_provider_fingerprint"] = "fp_other"
        if kind == "expired":
            decision["expires_at"] = (now() - timedelta(seconds=3)).isoformat()
        if kind in {"expired_eligibility", "stale_eligibility"}:
            ago = timedelta(days=2) if kind == "expired_eligibility" else timedelta(minutes=1)
            decision["eligibility_sha256"] = study.eligibility(study.fresh, 11, 48619, now() - ago)
        if kind == "disk_tamper":
            file = study.run_dir / "slot-01-response-envelope.json"
            file.write_bytes(file.read_bytes() + b" ")
        if kind == "quota":
            study.engine.ledger.db.execute("INSERT OR REPLACE INTO rate_state VALUES (?, ?, ?)", (
                obs.v1.MODEL, now().timestamp(), json.dumps({"x-ratelimit-remaining-requests": "10"})))
        return sign(decision, study.owner)

    result = study.run(continuation=lambda path, state, auth: study.continuation(path, state, auth, modify))
    assert result["stop"] == reason and study.sent == [1] and result["unexecuted"] == list(range(2, 13))


@pytest.mark.parametrize("during_review", [True, False])
def test_interruption_preserves_slot_and_refuses_restart(tmp_path, slots_cases, during_review):
    study = Study(tmp_path, slots_cases)

    def interrupt(*args):
        raise KeyboardInterrupt

    state = study.run(review=interrupt if during_review else None, continuation=None if during_review else interrupt)
    assert state["status"] == "stopped" and state["stop"] == "operator_interrupted"
    assert study.sent == [1] and state["requests"][0]["assessment"]["complete"]
    assert state["unexecuted"] == list(range(2, 13))
    assert (study.run_dir / "slot-01-response-envelope.json").is_file()
    with pytest.raises(FileExistsError):
        study.run()


def test_absent_continuation_cannot_auto_advance(tmp_path, slots_cases):
    study = Study(tmp_path, slots_cases)

    def no_authority(path, state, auth):
        assert state == obs.v1.read_json(path / "state.json") and state["status"] == "awaiting_continuation_authorization"
        return {}, study.fresh

    result = study.run(continuation=no_authority)
    assert result["stop"] == "invalid_continuation_document" and study.sent == [1]


def test_first_envelope_preserves_all_fields_and_duplicate_headers_with_redaction(tmp_path, slots_cases):
    study = Study(tmp_path, slots_cases)

    def mutate(slot, document):
        if slot["slot"] != 1:
            return None
        document["other_provider_metadata"] = {"debug_note": KEY, "quota": [1, None, {"marker": True}]}
        document["choices"][0]["message"]["auxiliary"] = "key embedded " + KEY
        body = json.dumps(document).replace(KEY, "\\u006d" + KEY[1:])
        return httpx.Response(200, content=body.encode(), headers=[("x-duplicate", "first"), ("x-duplicate", KEY),
                                                                  ("set-cookie", "another-private-value")])

    result = study.run(mutate=mutate)
    envelope = obs.v1.read_json(study.run_dir / "slot-01-response-envelope.json")
    body = json.loads(envelope["body_text"])
    assert [header for header in envelope["headers"] if header[0] == "x-duplicate"] == [["x-duplicate", "first"], ["x-duplicate", "[redacted]"]]
    assert ["set-cookie", "[redacted]"] in envelope["headers"]
    assert body["other_provider_metadata"] == {"debug_note": "[redacted]", "quota": [1, None, {"marker": True}]}
    assert body["choices"][0]["message"]["auxiliary"] == "key embedded [redacted]"
    assert result["status"] == "sequence_completed"


def test_guard_refuses_thirteenth_request(slots_cases, tmp_path):
    slots, cases = slots_cases

    def response(req):
        payload = {"system_fingerprint": FP}
        return httpx.Response(200, json=payload)

    guard = obs.ObservationGuard(httpx.MockTransport(response), slots, KEY, lambda slot: None,
                                 tmp_path / "envelope.json", {})
    with httpx.Client(transport=guard) as client:
        for slot in slots:
            guard.armed = slot["slot"]
            client.post(obs.live.GROQ_ENDPOINT, content=(v2.PROPOSAL / slot["request_path"]).read_bytes())
        guard.armed = 13
        with pytest.raises(obs.v1.GuardViolation):
            client.post(obs.live.GROQ_ENDPOINT, content=(v2.PROPOSAL / slots[0]["request_path"]).read_bytes())
    assert guard.sent_count == 12


def test_release_closed_and_ordinary_adapter_pinned_bytes_verified(monkeypatch):
    monkeypatch.setattr(httpx, "HTTPTransport", lambda **kw: pytest.fail("Unapproved network startup"))
    with pytest.raises(obs.live.Refusal, match="first_slot_release_approvals_missing"):
        obs.run_live(None, None)
    slots, _, _ = tools.verify_setup()
    assert len(slots) == 12 and obs.live.implementation_hashes()["verifier_ab_v2_live.py"] == "6967eba5d9970fc134da2142d138a4496ec9a353707a77de356b5010700d5c96"


def test_authorization_records_and_full_live_entrypoint_with_only_mock_transport(tmp_path, slots_cases, monkeypatch):
    study = Study(tmp_path, slots_cases)
    root = tmp_path / "isolated-store"
    root.mkdir()
    shutil.copyfile(v2.ROOT / "protected-baseline.json", root / "protected-baseline.json")
    monkeypatch.setattr(v2, "ROOT", root)
    monkeypatch.setattr(obs.live, "LIVE_ROOT", root / "live-runs")
    study.run_dir = obs.live.LIVE_ROOT / study.auth["run_id"]
    scratch = tmp_path / "quota"
    scratch.mkdir()
    monkeypatch.setattr(obs.v1, "QUOTA_DIR", scratch)
    with closing(obs.QuotaLedger(scratch / "limits.sqlite3", {obs.v1.MODEL: v2.MOCK_LIMITS}, obs.v1.quota_options())):
        pass
    study.auth = {**obs.first_authorization_fields(study.slots), **study.auth}
    first_path = tmp_path / "first-auth.json"
    monkeypatch.setattr(obs.release, "FIXTURE_APPROVAL_SHA256", tools.APPROVAL_SHA256)

    def pin(document):
        obs.v1.write_json(first_path, document)
        monkeypatch.setattr(obs.release, "FIRST_SLOT_AUTHORIZATION_SHA256", obs.v1.sha256_file(first_path))

    pin({**study.auth, "expires_at": (now() - timedelta(seconds=1)).isoformat()})
    with pytest.raises(obs.live.Refusal, match="expired"):
        obs.first_approval(first_path, study.slots)
    pin({**study.auth, "continuation_public_key": study.auth["reviewer_public_key"]})
    with pytest.raises(obs.live.Refusal, match="keys_must_differ"):
        obs.first_approval(first_path, study.slots)
    pin(study.auth)
    monkeypatch.setenv("GROQ_API_KEY", KEY)
    monkeypatch.setattr(obs.live, "operator_review", study.review)
    monkeypatch.setattr(obs, "operator_continuation", study.continuation)
    constructors = []

    def transport(**kwargs):
        constructors.append(kwargs)
        return httpx.MockTransport(lambda request: study.reply(request, None))

    monkeypatch.setattr(httpx, "HTTPTransport", transport)
    result = obs.run_live(first_path, study.initial)
    assert constructors == [{"retries": 0, "trust_env": False}] and study.sent == list(range(1, 13))
    assert result["post_run_integrity"] == "verified" and result["status"] == "sequence_completed"
    assert "GROQ_API_KEY" not in obs.os.environ
    with pytest.raises(obs.live.Refusal, match="already_exists"):
        obs.run_live(first_path, study.initial)

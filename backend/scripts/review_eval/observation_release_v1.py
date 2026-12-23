"""Versioned executable release for the unchanged verifier v2 observation protocol."""

from __future__ import annotations

import argparse
import base64
from contextlib import closing
from importlib.metadata import distribution
from importlib.util import find_spec
import json
import os
from pathlib import Path
import re
import ssl
from statistics import median

import certifi
import httpx

from . import validation_release as release
from . import verifier_ab_v2_observation as obs, verifier_ab_v2_observation_operator as operator


live, v2, tools = obs.live, obs.v2, obs.tools
VERSION = "kalai-executable-observation-v1"
RUNS = v2.ROOT / "observation-release-v1-runs"


def verify_fixture():
    """Verify the original approval, transport, v1 ancestry, and frozen bodies against their original pins."""
    approval = live.read_document(tools.APPROVAL, tools.APPROVAL_SHA256)
    evidence = live.read_document(tools.APPROVAL.with_name("verification-evidence.json"),
                                  approval["independent_verification_evidence_sha256"])
    snapshot = evidence["transport"]
    content = {name: value for name, value in snapshot.items() if name != "local_transport_snapshot_sha256"}
    live.require(snapshot["local_transport_snapshot_sha256"] == tools.SNAPSHOT_SHA256 == live.digest_object(content)
                 and live.implementation_hashes() == snapshot["adapter_implementation_sha256"]
                 and live.GROQ_ENDPOINT == snapshot["endpoint"] and ssl.OPENSSL_VERSION == snapshot["openssl"]
                 and release.digest(Path(find_spec("_ssl").origin)) == snapshot["ssl_binding_sha256"]
                 and release.digest(Path(certifi.where())) == snapshot["ca_bundle_sha256"], "frozen_transport_changed")
    for package, pinned in snapshot["installed_transport"].items():
        installed = distribution(package)
        live.require(installed.version == pinned["version"] and all(
            release.digest(installed.locate_file(name)) == checksum for name, checksum in pinned["files_sha256"].items()),
            "frozen_transport_dependency_changed")
    checkpoint = v2.v1.PREP / "integrated-correctness-v1/prepared-version-b-integrated/checkpoint.json"
    parent = live.read_document(release.PARENT / "candidate-source.json", release.PARENT_SOURCE)
    historical = v2.v1.verify_integrity()
    live.require(release.digest(checkpoint) == v2.INTEGRATED_CHECKPOINT_SHA256
                 and historical["historical_checkpoints"] == parent["historical_checkpoints"], "historical_checkpoint_changed")
    slots, cases = v2.verify_proposal(v2.PROPOSAL)
    live.require(approval["decision"] == "approve_fixtures" and approval["fixture_version"] == live.FIXTURE_VERSION
                 and approval["manifest_sha256"] == v2.MANIFEST_SHA256 and approval["request_sha256"]
                 == parent["request_sha256"] == [slot["request_sha256"] for slot in slots], "frozen_fixture_approval_changed")
    return slots, cases


def inspect_candidate():
    candidate = release.verify_candidate()
    slots, cases = verify_fixture()
    decision = release.approval("observation-release", adapter=VERSION, **candidate,
                                fixture_approval_sha256=tools.APPROVAL_SHA256, fixture_manifest_sha256=v2.MANIFEST_SHA256,
                                transport_sha256=tools.SNAPSHOT_SHA256, observation_protocol_sha256=obs.implementation_hashes())
    return decision, slots, cases


def first_record(path, slots, authorities):
    pin = release.digest(path)
    live.require(pin != tools.APPROVAL_SHA256, "fixture_and_execution_pins_must_differ")
    document = live.read_document(path, pin)
    validate_first(document, slots, authorities)
    return document, pin


def validate_first(document, slots, authorities):
    expected = obs.first_authorization_fields(slots)
    identities = {"run_id", "reviewer", "reviewer_public_key", "continuation_authorizer", "continuation_public_key",
                  "organization", "project", "eligibility_sha256", "expires_at", "executable_release_sha256",
                  "reviewer_enrollment_sha256", "continuation_enrollment_sha256"}
    live.require(set(document) == expected.keys() | identities
                 and live.signing_bytes({key: document[key] for key in expected}) == live.signing_bytes(expected),
                 "first_slot_authorization_mismatch")
    for name in ("organization", "project"):
        value = document[name]
        live.require(isinstance(value, str) and value == value.strip() and 0 < len(value) <= 160, "missing_account_scope")
    live.require(re.fullmatch(r"[a-z0-9][a-z0-9-]{7,63}", document["run_id"])
                 and all(re.fullmatch(r"[0-9a-f]{64}", document[name]) for name in identities if name.endswith("_sha256")),
                 "invalid_first_authorization_identity")
    reviewer = release.identity(document["reviewer"], document["reviewer_public_key"])
    continuation = release.identity(document["continuation_authorizer"], document["continuation_public_key"])
    live.require(reviewer != continuation and document["reviewer"].casefold() != document["continuation_authorizer"].casefold(),
                 "reviewer_and_continuation_authorizer_must_be_distinct")
    for role in ("release_owner", "execution_owner", "account_owner"):
        owner = authorities[role]
        live.require(reviewer != release.identity(owner["name"], owner["public_key"])
                     and document["reviewer"].casefold() != owner["name"].casefold(), "reviewer_must_be_independent")


def enrolled_ids(directory, candidate):
    results = {}
    for role, prefix in (("reviewer", "reviewer"), ("continuation_authorizer", "continuation")):
        path = release.member(directory, f"{role}-enrollment.json")
        checksum = release.digest(path)
        entry = release.enrolled(path, role, candidate)
        live.require(release.digest(path) == checksum, "enrollment_changed")
        results.update({role: entry["name"], f"{prefix}_public_key": entry["public_key"],
                        f"{prefix}_enrollment_sha256": checksum})
    return results


def launch_decisions(release_decision, auth, pin):
    account = release.approval("observation-eligibility", run_id=auth["run_id"], organization=auth["organization"],
                               project=auth["project"], eligibility_sha256=auth["eligibility_sha256"])
    launch = release.approval("observation-first-slot", run_id=auth["run_id"],
                              release_sha256=live.digest_object(release_decision),
                              fixture_approval_sha256=tools.APPROVAL_SHA256, first_slot_authorization_sha256=pin)
    return account, launch


def verify_launch(directory, *, active=True):
    approved_release, slots, cases = inspect_candidate()
    authorities = release.trust()
    release.verify_approval(directory, approved_release, authorities, "release_owner", "release_reviewer")
    auth, pin = first_record(directory / "first-slot-authorization.json", slots, authorities)
    live.require(auth["executable_release_sha256"] == live.digest_object(approved_release)
                 and all(auth[name] == value for name, value in enrolled_ids(directory, approved_release).items()),
                 "first_slot_release_or_enrollment_binding_changed")
    account, launch = launch_decisions(approved_release, auth, pin)
    release.verify_approval(directory, account, authorities, "account_owner")
    release.verify_approval(directory, launch, authorities, "execution_owner", "release_owner")
    eligibility = directory / "eligibility.json"
    if active:
        live.validate_expiry(auth)
        release.console_limits(eligibility, slots)
        live.eligible(eligibility, auth)
    else:
        live.read_document(eligibility, auth["eligibility_sha256"])
    return approved_release, slots, cases, authorities, auth, pin, eligibility


def enroll(path, role, name, output):
    candidate = release.verify_candidate()
    release.identity(name, base64.b64encode(bytes(32)).decode("ascii"))
    output = release.public_path(output)
    live.require(not output.exists(), "enrollment_already_exists")
    key = release.encrypted_key(path, create=True)
    tools.write_new(output, release.enrollment(role, name, key, candidate))


def draft_first(directory, run_id, expiry):
    approved_release, slots, _ = inspect_candidate()
    authorities = release.trust()
    release.verify_approval(directory, approved_release, authorities, "release_owner", "release_reviewer")
    eligible = release.console_limits(directory / "eligibility.json", slots)
    auth = {**obs.first_authorization_fields(slots), "run_id": run_id, "expires_at": expiry,
            **enrolled_ids(directory, approved_release), "executable_release_sha256": live.digest_object(approved_release),
            "organization": eligible["organization"], "project": eligible["project"],
            "eligibility_sha256": release.digest(directory / "eligibility.json")}
    live.validate_expiry(auth)
    live.eligible(directory / "eligibility.json", auth)
    validate_first(auth, slots, authorities)
    path = directory / "first-slot-authorization.json"
    tools.write_new(path, auth)
    auth, pin = first_record(path, slots, authorities)
    for decision in launch_decisions(approved_release, auth, pin):
        tools.write_new(directory / f"{decision['action']}.draft.json", decision)
    return {"first_slot_authorization_sha256": pin}


def continuation_account(eligibility, auth):
    return release.approval("observation-continuation-eligibility", run_id=auth["run_id"],
                            organization=auth["organization"], project=auth["project"],
                            eligibility_sha256=release.digest(eligibility))


def run_live(directory):
    approved_release, slots, cases, authorities, auth, pin, eligibility = verify_launch(directory)
    ledger_path = v2.v1.QUOTA_DIR / "limits.sqlite3"
    run_dir = release.member(RUNS, auth["run_id"])
    live.require(ledger_path.is_file() and not run_dir.exists(), "quota_ledger_missing_or_run_already_exists")
    limits = live.eligible(eligibility, auth)
    credential = release.credential_for(live.read_document(eligibility, auth["eligibility_sha256"]))
    with live.exclusive_run(ledger_path.with_name("live.lock")):
        live.require(not run_dir.exists(), "authorized_run_already_exists")
        live.require(tools.admission(eligibility, slots)["admitted"], "whole_experiment_admission_refused")
        run = obs.ObservationRun(run_dir, slots, cases, auth, pin, None, credential)
        with release.quota_ledger(limits, v2.v1.quota_options(), run_dir / "quota-before-run.sqlite3") as ledger:
            run.ledger = ledger
            run.state.update(executable_release=VERSION, executable_release_sha256=live.digest_object(approved_release))
            run.persist()

            def continue_with_account(path, state, authorization):
                document, refreshed = obs.operator_continuation(path, state, authorization)
                updated = release.console_limits(refreshed, slots[1:])
                live.require(updated["credential_binding"] == release.credential_commitment(
                    authorization["organization"], authorization["project"], credential), "continuation_credential_changed")
                release.verify_approval(path, continuation_account(refreshed, authorization), authorities, "account_owner")
                return document, refreshed

            def check_dispatch():
                current, _, _, _, current_auth, current_pin, _ = verify_launch(directory)
                live.require(current == approved_release and current_auth == auth and current_pin == pin,
                             "launch_authority_changed")

            with closing(httpx.HTTPTransport(retries=0, trust_env=False)) as transport:
                run.run(release.CheckedTransport(transport, check_dispatch), eligibility, live.operator_review, continue_with_account)
            try:
                checked, *_ = inspect_candidate()
                live.require(checked == approved_release, "executable_release_changed")
                run.state["post_run_integrity"] = "verified"
            except (OSError, ValueError, KeyError, TypeError, RuntimeError):
                run.state.update(status="stopped", prior_stop=run.state["stop"], stop="post_run_integrity_mismatch",
                                 post_run_integrity="failed")
            run.persist()
            return {name: run.state[name] for name in ("run_id", "status", "dispatches_started", "stop")}


def review(directory, command, slot_number, form=None, key=None):
    approved_release, slots, cases, authorities, auth, pin, _ = verify_launch(directory, active=command != "show")
    run_dir = release.member(RUNS, auth["run_id"])
    state, slot, record, packet = tools.load_response(run_dir, slot_number, slots)
    live.require(state["first_slot_authorization_sha256"] == pin and state["run_id"] == auth["run_id"]
                 and state["executable_release_sha256"] == live.digest_object(approved_release), "wrong_observation_run")
    envelope = operator.response_envelope(run_dir, state)
    if command == "show":
        return {**tools.display(slot, record, packet, cases), "run_status": state["status"],
                "observation": state.get("observation"), "first_response_envelope": envelope}
    if command in {"draft-continuation", "continue"}:
        live.require(slot_number == 1 and state["status"] == "awaiting_continuation_authorization" and packet is not None,
                     "no_pending_continuation")
        obs.review_first(record["human_review"], packet, auth)
        refreshed = directory / "continuation-eligibility.json"
        updated = release.console_limits(refreshed, slots[1:])
        initial = live.read_document(directory / "eligibility.json", auth["eligibility_sha256"])
        live.require(updated["credential_binding"] == initial["credential_binding"], "continuation_credential_changed")
        decision = continuation_account(refreshed, auth)
        if command == "draft-continuation":
            values = {**obs.continuation_form(state, auth), "eligibility_sha256": decision["eligibility_sha256"],
                      "expires_at": auth["expires_at"]}
            obs.continuation_eligibility(values, state, auth, refreshed)
            tools.write_new(directory / "observation-continuation-eligibility.draft.json", decision)
            tools.write_new(form, values)
            return {"unsigned_form": str(form)}
        release.verify_approval(directory, decision, authorities, "account_owner")
        values = live.read_document(form)
        signing_key = release.encrypted_key(key)
        live.require(tools.public_key(signing_key) == auth["continuation_public_key"], "wrong_continuation_key")
        signed = {"decision": values, "signature": base64.b64encode(signing_key.sign(live.signing_bytes(values))).decode("ascii")}
        obs.verify_continuation(signed, state, auth, refreshed)
        raw = release.public_path(refreshed).read_bytes()
        live.require(v2.v1.sha256_bytes(raw) == decision["eligibility_sha256"], "continuation_eligibility_changed")
        copied = run_dir / refreshed.name
        if not copied.exists():
            with copied.open("xb") as handle:
                handle.write(raw)
        live.read_document(copied, decision["eligibility_sha256"])
        approval_name = "observation-continuation-eligibility.account_owner.json"
        if not (run_dir / approval_name).exists():
            operator.publish(run_dir / approval_name, live.read_document(directory / approval_name))
        release.verify_approval(run_dir, decision, authorities, "account_owner")
        operator.publish(run_dir / obs.CONTINUATION_PATH, signed)
        return {"published": obs.CONTINUATION_PATH}
    pending = "awaiting_first_slot_review" if slot_number == 1 else "running"
    live.require(packet is not None and state["status"] == pending and state["requests"][-1]["slot"] == slot_number
                 and record.get("human_review") == "pending", "no_pending_observation_review")
    if command == "form":
        values = tools.reviewer_form(packet, auth["reviewer"])
        if slot_number == 1:
            values.update(full_envelope_reviewed=None, fingerprint_confirmed=None,
                          response_envelope_sha256=packet["response_envelope_sha256"],
                          observed_provider_fingerprint=packet["observed_provider_fingerprint"])
        tools.write_new(form, values)
        return {"unsigned_form": str(form)}
    values = live.read_document(form)
    signed = tools.signed_decision(values, packet, auth, release.encrypted_key(key))
    if slot_number == 1 and values["action"] == "continue":
        obs.review_first(signed, packet, auth)
    operator.publish(run_dir / "reviews" / f"{slot_number:02d}.json", signed)
    return {"published_review_for_slot": slot_number}


def qualified_arms(directory):
    approved_release, slots, _, authorities, auth, pin, _ = verify_launch(directory, active=False)
    run_dir = release.member(RUNS, auth["run_id"])
    state_path = run_dir / "state.json"
    state_sha = release.digest(state_path)
    state = live.read_document(state_path, state_sha)
    live.require(state["status"] == "sequence_completed" and state["dispatches_started"] == 12
                 and state["post_run_integrity"] == "verified" and state["retries"] == 0
                 and state["run_id"] == auth["run_id"] and state["first_slot_authorization_sha256"] == pin
                 and state["executable_release_sha256"] == live.digest_object(approved_release), "observation_not_qualified")
    envelope = operator.response_envelope(run_dir, state)
    live.require(envelope is not None, "missing_observation_envelope")
    observation = state["observation"]
    fingerprint = observation["observed_provider_fingerprint"]
    live.require(isinstance(fingerprint, str) and obs.FINGERPRINT.fullmatch(fingerprint), "missing_observation_fingerprint")
    continuation = live.read_document(run_dir / obs.CONTINUATION_PATH)
    live.require(continuation == state["continuation"], "observation_continuation_changed")
    decision = continuation["decision"]
    form = obs.continuation_form(state, auth)
    live.require(set(form) == set(decision) and all(form[field] == decision[field] for field in form
                 if field not in {"eligibility_sha256", "expires_at"}), "observation_continuation_binding_changed")
    obs.owner_key(auth).verify(base64.b64decode(continuation["signature"], validate=True), live.signing_bytes(decision))
    refreshed = run_dir / "continuation-eligibility.json"
    live.read_document(refreshed, decision["eligibility_sha256"])
    release.verify_approval(run_dir, continuation_account(refreshed, auth), authorities, "account_owner")
    measured = {arm: [] for arm in "ABCD"}
    for number in range(1, 13):
        current, slot, record, packet = tools.load_response(run_dir, number, slots)
        live.require(current == state and packet is not None and not record["stop"], "observation_evidence_changed")
        signed = live.read_document(run_dir / "reviews" / f"{number:02d}.json")
        live.require(signed == record["human_review"] and record["provider_fingerprint"] == fingerprint,
                     "observation_signed_evidence_changed")
        if number == 1:
            expected = {**obs.approval_packet(state, slot, {k: v for k, v in record.items() if k != "human_review"}),
                        **observation, "response_envelope_path": "slot-01-response-envelope.json"}
            live.require(packet == expected, "observation_first_packet_changed")
            obs.review_first(signed, packet, auth)
        else:
            live.verify_review(signed, packet, live.reviewer_key(auth), auth["reviewer"])
        complete = (record["assessment"]["complete"] and record["capacity_target_met"] is True
                    and record["provider_latency_ms"] is not None and all(item["verdict_assessment"] in
                    {"correct_support", "correct_rejection"} for item in signed["decision"]["findings"]))
        measured[slot["arm"]].append((record["completion_tokens"], record["provider_latency_ms"]) if complete else None)
    qualified = {arm: {"median_completion_tokens": median(row[0] for row in rows),
                       "median_latency_ms": median(row[1] for row in rows)}
                 for arm, rows in measured.items() if len(rows) == 3 and all(row is not None for row in rows)}
    live.require(qualified and release.digest(state_path) == state_sha, "no_qualified_verifier_arm")
    return {"observation_state_sha256": state_sha, "observation_run_id": auth["run_id"],
            "provider_fingerprint": fingerprint, "qualified_arms": qualified}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", choices=("seal", "verify", "custody", "release-draft", "enroll", "trust-draft", "credential-bind",
                                            "sign", "first-draft", "inspect", "run", "show", "form", "review-sign",
                                            "draft-continuation", "continue", "qualify"))
    parser.add_argument("--work", type=Path)
    parser.add_argument("--key", type=Path)
    parser.add_argument("--form", type=Path)
    parser.add_argument("--name")
    parser.add_argument("--role", choices=release.ENROLLMENT_ROLES)
    parser.add_argument("--output", type=Path)
    parser.add_argument("--run-id")
    parser.add_argument("--expiry")
    parser.add_argument("--slot", type=int, default=1)
    args = parser.parse_args()
    os.environ["PYTHON_DOTENV_DISABLED"] = "1"
    try:
        work = release.public_path(args.work) if args.work is not None else None
        form = release.public_path(args.form) if args.form is not None else None
        command = args.command
        if command != "run":
            release.offline_only()
        result = None
        if command == "seal":
            release.seal_source()
        elif command == "custody":
            release.verify_candidate()
            slots, _ = verify_fixture()
            result = {**release.historical_custody(), "frozen_v2_requests": len(slots)}
        elif command in {"verify", "release-draft"}:
            result, _, _ = inspect_candidate()
            if command == "release-draft":
                tools.write_new(work / "observation-release.draft.json", result)
        elif command == "enroll":
            enroll(args.key, args.role, args.name, form)
        elif command == "trust-draft":
            release.trust_draft(work, args.output, release.verify_candidate())
        elif command == "credential-bind":
            release.bind_credential(form, args.output)
        elif command == "sign":
            release.sign(form, args.role, args.key, work)
        elif command == "first-draft":
            result = draft_first(work, args.run_id, args.expiry)
        elif command == "inspect":
            _, slots, _, _, _, pin, eligible = verify_launch(work)
            result = tools.admission(eligible, slots)
            live.require(result["admitted"], "whole_experiment_admission_refused")
            result.update(fixture_approval_pin=tools.APPROVAL_SHA256, first_slot_authorization_pin=pin)
        elif command == "run":
            result = run_live(work)
        elif command == "qualify":
            result = qualified_arms(work)
        else:
            result = review(work, command, args.slot, form, args.key)
        if result is not None:
            print(json.dumps(result, ensure_ascii=True, indent=2))
        return 3 if command == "run" and result["status"] != "sequence_completed" else 0
    except (release.InvalidSignature, release.GetPassWarning, EOFError, AttributeError, OSError, ValueError, KeyError,
            TypeError, RuntimeError) as exc:
        print(f"Observation refused: {exc if isinstance(exc, live.Refusal) else type(exc).__name__}")
        return 3


if __name__ == "__main__":
    raise SystemExit(main())

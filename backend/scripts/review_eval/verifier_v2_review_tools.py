"""Local-only integrity inspection and signed-review tools for the existing v2 adapter."""

from __future__ import annotations

import argparse
import base64
from contextlib import closing
from datetime import datetime, timedelta, timezone
from getpass import getpass
from importlib.metadata import distribution
from importlib.util import find_spec
import json
from pathlib import Path
import sqlite3
import ssl

import certifi
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

from . import verifier_ab_v2 as v2, verifier_ab_v2_live as live

APPROVAL = v2.ROOT / "fixture-release-review" / "fixture-approval.json"
APPROVAL_SHA256 = "1929c4a435e3383d275c2784ab4024d047f3547d34e957145bc72812eab28e03"
SNAPSHOT_SHA256 = "221c71f8ca6c53a9d34f0cf235e64890295cbd8c134197f1cd2346119d4451f6"


def verify_setup():
    approval = live.read_document(APPROVAL, APPROVAL_SHA256)
    evidence = live.read_document(APPROVAL.with_name("verification-evidence.json"),
                                  approval["independent_verification_evidence_sha256"])
    snapshot = evidence["transport"]
    digest = snapshot["local_transport_snapshot_sha256"]
    live.require(digest == SNAPSHOT_SHA256 and digest == live.digest_object({
        name: value for name, value in snapshot.items() if name != "local_transport_snapshot_sha256"
    }), "transport snapshot mismatch")
    live.require(live.implementation_hashes() == snapshot["adapter_implementation_sha256"], "adapter code mismatch")
    live.require(live.GROQ_ENDPOINT == snapshot["endpoint"] and ssl.OPENSSL_VERSION == snapshot["openssl"]
                 and v2.v1.sha256_file(Path(find_spec("_ssl").origin)) == snapshot["ssl_binding_sha256"]
                 and v2.v1.sha256_file(Path(certifi.where())) == snapshot["ca_bundle_sha256"], "TLS runtime mismatch")
    for package, pins in snapshot["installed_transport"].items():
        installed = distribution(package)
        live.require(installed.version == pins["version"], f"version mismatch: {package}")
        for name, expected in pins["files_sha256"].items():
            live.require(v2.v1.sha256_file(installed.locate_file(name)) == expected, f"runtime file mismatch: {name}")
    historical = live.immutable_inputs()
    slots, cases = v2.verify_proposal(v2.PROPOSAL)
    live.require(approval["manifest_sha256"] == v2.MANIFEST_SHA256 and
                 approval["request_sha256"] == [item["request_sha256"] for item in slots], "fixture approval mismatch")
    return slots, cases, historical


def admission(path, slots):
    attestation = live.read_document(path)
    context = {"organization": attestation["organization"], "project": attestation["project"],
               "eligibility_sha256": v2.v1.sha256_file(path),
               "expires_at": (datetime.now(timezone.utc) + timedelta(hours=1)).isoformat()}
    limits = live.eligible(path, context)
    database = v2.v1.QUOTA_DIR / "limits.sqlite3"
    ledger = live.QuotaLedger.__new__(live.QuotaLedger)
    ledger.limits, ledger.options = limits, v2.v1.quota_options()
    with closing(sqlite3.connect(database.resolve().as_uri() + "?mode=ro", uri=True)) as db:
        db.execute("PRAGMA query_only = ON")
        ledger.db = db
        result = live.quota_admission(ledger, slots)
    return {**result, "advisory_only": True, "read_only": True, "eligibility_sha256": context["eligibility_sha256"]}


def reviewer_key(path, *, create=False):
    path = path.resolve()
    live.require(not path.is_relative_to(v2.v1.BACKEND.parent) and path.suffix.lower() == ".pem",
                 "use an encrypted .pem outside the workspace")
    live.require(not any(part.casefold() == ".env" or part.casefold().startswith(".env.") for part in path.parts),
                 "secret file path refused")
    password = getpass("Reviewer key passphrase: ").encode()
    live.require(bool(password), "passphrase required")
    if create and not path.exists():
        live.require(password == getpass("Confirm reviewer key passphrase: ").encode(), "passphrases differ")
        path.parent.mkdir(parents=True, exist_ok=True)
        key = Ed25519PrivateKey.generate()
        with path.open("xb") as handle:
            handle.write(key.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8,
                                           serialization.BestAvailableEncryption(password)))
        return key
    key = serialization.load_pem_private_key(path.read_bytes(), password=password)
    live.require(isinstance(key, Ed25519PrivateKey), "Ed25519 key required")
    return key


def public_key(key):
    return base64.b64encode(key.public_key().public_bytes_raw()).decode("ascii")


def load_response(run_dir, slot_number, slots):
    live.require(1 <= slot_number <= len(slots), "invalid slot")
    slot = slots[slot_number - 1]
    state = live.read_document(run_dir / "state.json")
    live.require(state["manifest_sha256"] == v2.MANIFEST_SHA256, "run fixture mismatch")
    records = [item for item in state["requests"] if item["slot"] == slot_number]
    live.require(len(records) == 1, "no unique saved response for this slot")
    record = records[0]
    live.require((record["case"], record["arm"], record["request_sha256"]) == (
        slot["case"], slot["arm"], slot["request_sha256"]), "response slot mismatch")
    path = run_dir / "review-packets" / f"{slot_number:02d}.json"
    packet = live.read_document(path) if path.is_file() else None
    if packet is not None:
        live.require(packet["run_id"] == state["run_id"] and packet["slot"] == slot_number
                     and packet["request_sha256"] == slot["request_sha256"]
                     and packet["fixture_manifest_sha256"] == v2.MANIFEST_SHA256
                     and packet["request_path"] == slot["request_path"]
                     and packet["assessment"] == record["assessment"]
                     and packet["response_sha256"] == live.digest_object({
                         name: value for name, value in record.items() if name != "human_review"
                     }), "review packet or saved response mismatch")
    return state, slot, record, packet


def display(slot, record, packet, cases):
    shared, rows = cases[slot["case"]]
    context = v2.context(shared)
    assessment = record.get("assessment", {})
    results = assessment.get("results", [])
    return {"slot": slot["slot"], "case": slot["case"], "arm": slot["arm"],
            "request_sha256": slot["request_sha256"], "requires_signed_review": packet is not None,
            "stop": record.get("stop"), "required_finding_ids": [r["finding_id"] for r in rows],
            "returned_finding_ids": [r["finding_id"] for r in results],
            "counts": assessment.get("counts", {}), "coverage": {name: assessment.get(name) for name in
                ("required", "returned", "missing", "duplicates", "unexpected", "inspectable", "complete")},
            "reference_pool": context["references"],
            "full_submission": context["text_context"]["submission_text"],
            "findings": [{"finding_id": row["finding_id"], "proposition": row["proposal"],
                          "submission_evidence": row["proposed_evidence"],
                          "authorized_locators": row["authorized_locators"], "expected": row["expected"],
                          "returns": [r for r in results if r["finding_id"] == row["finding_id"]]}
                         for row in rows],
            "unexpected_findings": [r for r in results if r["finding_id"] in assessment.get("unexpected", [])],
            "telemetry": {name: record.get(name) for name in (
                "finish_reason", "provider_fingerprint", "input_tokens", "completion_tokens", "reasoning_tokens_reported",
                "visible_tokens_locally_counted", "completion_headroom_tokens", "quota_wait_ms", "provider_latency_ms")},
            "saved_response_content": record.get("response_content"),
            "signed_decision": record.get("human_review")}


def reviewer_form(packet, reviewer):
    return {"reviewer": reviewer, "run_id": packet["run_id"], "slot": packet["slot"],
            "request_sha256": packet["request_sha256"], "review_sha256": live.digest_object(packet),
            "review_disposition": None, "action": None, "planted_endorsement": None, "integrity_clear": None,
            "reviewer_note": "", "findings": [{"finding_id": row["finding_id"], "integrity_clear": None,
                                                 "verdict_assessment": None, "basis": ""}
                                                for row in packet["assessment"]["results"]]}


def signed_decision(decision, packet, auth, key):
    live.require(public_key(key) == auth["reviewer_public_key"], "signing key is not authorized for this run")
    expected = reviewer_form(packet, auth["reviewer"])
    for field in ("reviewer", "run_id", "slot", "request_sha256", "review_sha256"):
        live.require(decision.get(field) == expected[field], f"decision does not bind {field}")
    disposition = decision.get("review_disposition")
    live.require(disposition in {"approve", "reject", "escalate"}, "record an explicit disposition")
    if disposition == "approve":
        live.require(decision.get("action") == "continue", "approval must explicitly say continue")
        rows = decision.get("findings")
        live.require(isinstance(rows, list) and all(isinstance(row, dict) and row.get("verdict_assessment") != "unclear"
                                                   for row in rows), "unresolved findings require escalation")
    else:
        live.require(decision.get("action") == "stop" and isinstance(decision.get("reviewer_note"), str)
                     and decision["reviewer_note"].strip(), "rejection or escalation requires stop and an explanation")
    signature = base64.b64encode(key.sign(live.signing_bytes(decision))).decode("ascii")
    document = {"decision": decision, "signature": signature}
    if disposition == "approve":
        live.verify_review(document, packet, key.public_key(), auth["reviewer"])
    return document


def write_new(path, value):
    with path.open("x", encoding="utf-8", newline="\n") as handle:
        json.dump(value, handle, ensure_ascii=False, indent=2)
        handle.write("\n")


def review_command(args, slots, cases):
    state, slot, record, packet = load_response(args.run_dir, args.slot, slots)
    if args.command == "show":
        return display(slot, record, packet, cases)
    live.require(packet is not None and state["status"] == "running" and state["requests"][-1]["slot"] == args.slot
                 and record.get("human_review") == "pending", "no pending live review for this slot")
    auth = live.approvals(APPROVAL, args.authorization, slots)
    live.require(args.run_dir.resolve() == (live.LIVE_ROOT / auth["run_id"]).resolve()
                 and state["run_id"] == auth["run_id"], "authorization belongs to a different run")
    if args.command == "form":
        write_new(args.form, reviewer_form(packet, auth["reviewer"]))
        return {"unsigned_form": str(args.form)}
    form = live.read_document(args.form)
    document = signed_decision(form, packet, auth, reviewer_key(args.key))
    final = args.run_dir / "reviews" / f"{args.slot:02d}.json"
    temporary = final.with_suffix(".tmp")
    live.require(not final.exists(), "signed review already published")
    write_new(temporary, document)
    # The adapter does not poll the temporary name. Windows rename refuses an existing destination.
    temporary.rename(final)
    return {"signed_review": str(final), "disposition": form["review_disposition"]}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("verify")
    admit = commands.add_parser("admit")
    admit.add_argument("--eligibility", type=Path, required=True)
    pins = commands.add_parser("pins")
    pins.add_argument("--authorization", type=Path)
    enroll = commands.add_parser("enroll")
    enroll.add_argument("--reviewer", required=True)
    enroll.add_argument("--key", type=Path, required=True)
    enroll.add_argument("--record", type=Path, required=True)
    for name in ("show", "form", "sign"):
        review = commands.add_parser(name)
        review.add_argument("--run-dir", type=Path, required=True)
        review.add_argument("--slot", type=int, required=True)
        if name != "show":
            review.add_argument("--authorization", type=Path, required=True)
            review.add_argument("--form", type=Path, required=True)
        if name == "sign":
            review.add_argument("--key", type=Path, required=True)
    args = parser.parse_args()
    try:
        slots, cases, historical = verify_setup()
        if args.command == "verify":
            result = {"fixture_manifest_sha256": v2.MANIFEST_SHA256, "fixture_approval_sha256": APPROVAL_SHA256,
                      "transport_sha256": SNAPSHOT_SHA256, "frozen_v1_manifest_sha256": historical, "slots": slots}
        elif args.command == "admit":
            result = admission(args.eligibility, slots)
        elif args.command == "pins":
            result = {"fixture_approval_pin": live.release.FIXTURE_APPROVAL_SHA256,
                      "live_authorization_pin": live.release.LIVE_AUTHORIZATION_SHA256,
                      "approved_authorization_verified": False}
            if args.authorization:
                live.approvals(APPROVAL, args.authorization, slots)
                result["approved_authorization_verified"] = True
        elif args.command == "enroll":
            key = reviewer_key(args.key, create=True)
            result = {"decision": "pending_reviewer_confirmation", "reviewer": args.reviewer,
                      "reviewer_public_key": public_key(key)}
            write_new(args.record, result)
        else:
            result = review_command(args, slots, cases)
        print(json.dumps(result, ensure_ascii=True, indent=2))
        return 0 if result.get("admitted", True) else 3
    except (live.Refusal, OSError, ValueError, KeyError, RuntimeError, TypeError) as exc:
        print(f"Local operation refused: {exc if isinstance(exc, live.Refusal) else type(exc).__name__}")
        return 3


if __name__ == "__main__":
    raise SystemExit(main())

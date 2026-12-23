"""Local development authority. The Windows account and its enrolled key are the trust boundary."""

import base64
from datetime import datetime, timedelta, timezone
from hmac import compare_digest
import json
from pathlib import Path
import re
import subprocess

from scripts.review_eval import integrated_release_v1 as integrated
from scripts.review_eval import observation_release_v1 as formal
from scripts.review_eval import validation_release as release


live, v2, tools = formal.live, formal.v2, formal.tools
HERE = Path(__file__).resolve().parent
RUNS = release.BACKEND / "storage/autonomous-development-validation"
VERSION = "kalai-single-owner-development-v1"
REGISTRY = r"SOFTWARE\Kalai\SingleOwnerDevelopmentV1"
PACKAGE_SHA = "c687d322af315de7845856c6b31d5b5465a5e4ff0cd40d0010edb850b68129c6"
SOURCE_SHA = "dc9d7f68ce11957e7b6b39aca931c7c47b828887c3f1ebb0c21cc2353063d7f5"
PROTECTED_SHA = "6c7bfd174d76b4bfee233fc4f5bd6d388721241cc47647bc28eb3493b5d09c6d"
CLASSIFICATION = "automated_development_assessment"
POLICY = {
    "model": v2.v1.MODEL, "plan": "Free", "verifier_requests": 12, "verifier_tokens": 53072,
    "verifier_completion_cap": 1800, "verifier_completion_target": 1440,
    "integrated_requests": 10, "integrated_tokens": 58850, "primary_caps": integrated.CASES,
    "semantic_input_ceiling": 4000, "semantic_completion_cap": 1800,
    "max_requests": 22, "max_reserved_tokens": 111922, "retries": 0, "fallbacks": 0,
    "extra_probes": 0, "smoke_target": 85, "max_authority_minutes": 120,
    "continuation": "stop on integrity, semantic ambiguity, incorrect verdict, contract, fingerprint, usage, or admission failure",
    "truncation": "stop on low or uninspectable truncation; at most one inspectable and integrity-safe default truncation",
    "integrated_condition": "completed verifier sequence, qualified arm, same fingerprint and renewed ledger and headroom admission",
}
FILES = ("authority.py", "execute.py", "kalai-development.py", "open-development.ps1", "test_development.py")


def candidate():
    formal_candidate = release.verify_candidate()
    live.require(formal_candidate["candidate_source_sha256"] == SOURCE_SHA
                 and formal_candidate["candidate_protected_sha256"] == PROTECTED_SHA
                 and integrated.scoring_v7.VERSION == "kalai-review-evaluator-v7", "development_parent_or_evaluator_changed")
    slots, cases = formal.verify_fixture()
    package = live.read_document(integrated.PACKAGE, PACKAGE_SHA)
    live.require(release.digest(integrated.DATASET) == package["dataset_sha256"]
                 and release.digest(integrated.CONFIG) == package["config_sha256"], "integrated_inputs_changed")
    source_files = {name: release.digest(HERE / name) for name in FILES}
    manifest = {"version": VERSION, "classification": CLASSIFICATION, "parent": formal_candidate,
                "source_files": source_files, "development_source_sha256": live.digest_object(source_files),
                "policy_sha256": live.digest_object(POLICY), "policy": POLICY,
                "fixture_approval_sha256": tools.APPROVAL_SHA256, "fixture_manifest_sha256": v2.MANIFEST_SHA256,
                "transport_sha256": tools.SNAPSHOT_SHA256, "integrated_candidate_sha256": PACKAGE_SHA,
                "verifier_slots": slots}
    return manifest, slots, cases, package


def sealed():
    manifest, *plan = candidate()
    path = HERE / "candidate.json"
    digest = release.digest(path)
    live.require(live.signing_bytes(live.read_document(path, digest)) == live.signing_bytes(manifest),
                 "development_seal_mismatch")
    return digest, *plan


def principal():
    import csv
    output = subprocess.check_output(["whoami.exe", "/user", "/fo", "csv", "/nh"], text=True)
    name, sid = next(csv.reader(output.strip().splitlines()))
    live.require(bool(re.fullmatch(r"S-1-(?:[0-9]+-)+[0-9]+", sid)), "windows_owner_sid_unavailable")
    return {"windows_account": name, "windows_sid": sid}


def enrolled_owner():
    import winreg
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, REGISTRY) as handle:
            raw, kind = winreg.QueryValueEx(handle, "Owner")
    except FileNotFoundError:
        return None
    owner = json.loads(raw, object_pairs_hook=v2.unique_fields)
    windows = principal()
    live.require(kind == winreg.REG_SZ and set(owner) == {"windows_account", "windows_sid", "public_key"}
                 and {k: owner[k] for k in windows} == windows, "development_owner_enrollment_invalid")
    release.identity(owner["windows_account"], owner["public_key"])
    return owner


def enroll(key):
    import winreg
    owner = {**principal(), "public_key": tools.public_key(key)}
    with live.exclusive_run(RUNS / "owner-enrollment.lock"):
        live.require(enrolled_owner() is None, "development_owner_already_enrolled")
        with winreg.CreateKey(winreg.HKEY_CURRENT_USER, REGISTRY) as handle:
            winreg.SetValueEx(handle, "Owner", 0, winreg.REG_SZ, json.dumps(owner))
            winreg.FlushKey(handle)
    return owner


def consume(run_id, authorization_sha):
    """Persist a second replay guard outside the execution directory, under the owner account."""
    import winreg
    with winreg.CreateKey(winreg.HKEY_CURRENT_USER, REGISTRY + r"\ConsumedRuns") as handle:
        try:
            winreg.QueryValueEx(handle, run_id)
        except FileNotFoundError:
            winreg.SetValueEx(handle, run_id, 0, winreg.REG_SZ, authorization_sha)
            winreg.FlushKey(handle)
        else:
            raise live.Refusal("development_authorization_already_consumed")


def evidence_anchor(run_id, digest=None):
    import winreg
    name = REGISTRY + r"\Evidence"
    if digest is not None:
        with winreg.CreateKey(winreg.HKEY_CURRENT_USER, name) as handle:
            winreg.SetValueEx(handle, run_id, 0, winreg.REG_SZ, digest)
            winreg.FlushKey(handle)
        return digest
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, name) as handle:
            return winreg.QueryValueEx(handle, run_id)[0]
    except FileNotFoundError:
        return None


def decision(owner, run_id, seal, evidence_path, evidence, issued_at):
    return {"version": VERSION, "classification": CLASSIFICATION, "owner": owner, "run_id": run_id,
            "candidate_sha256": seal, "parent_source_sha256": SOURCE_SHA, "protected_sha256": PROTECTED_SHA,
            "evaluator_v7_sha256": release.V7, "policy_sha256": live.digest_object(POLICY),
            "fixture_manifest_sha256": v2.MANIFEST_SHA256, "integrated_candidate_sha256": PACKAGE_SHA,
            "organization": evidence["organization"], "project": evidence["project"],
            "eligibility_sha256": release.digest(evidence_path), "issued_at": issued_at.isoformat(),
            "expires_at": (issued_at + timedelta(minutes=POLICY["max_authority_minutes"])).isoformat(),
            "conditional_continuation": True, "conditional_integrated": True}


def authorize(path, evidence_path, owner, seal, run_id):
    live.require(owner is not None and re.fullmatch(r"kalai-dev-[a-z0-9-]{12,52}", run_id),
                 "development_owner_or_run_id_missing")
    document = live.read_document(release.public_path(path))
    live.require(set(document) == {"decision", "signature"} and isinstance(document["decision"], dict),
                 "development_authorization_invalid")
    auth = document["decision"]
    live.validate_expiry(auth)
    issued = datetime.fromisoformat(auth["issued_at"])
    live.require(issued.utcoffset() is not None and issued <= datetime.now(timezone.utc), "development_issued_at_invalid")
    evidence = live.read_document(release.public_path(evidence_path), auth["eligibility_sha256"])
    expected = decision(owner, run_id, seal, evidence_path, evidence, issued)
    live.require(live.signing_bytes(auth) == live.signing_bytes(expected), "development_envelope_mismatch")
    release.verify_signature(document["signature"], expected, owner["public_key"])
    return auth, live.digest_object(document), evidence


def sign(key, auth):
    return {"decision": auth, "signature": base64.b64encode(key.sign(live.signing_bytes(auth))).decode("ascii")}


def eligibility(path, auth, slots, credential, *, spent_requests=0, spent_tokens=0):
    limits = live.read_document(path, auth["eligibility_sha256"])
    remaining = limits.get("console_remaining", {})
    live.require(type(remaining.get("daily_requests")) is int and type(remaining.get("daily_tokens")) is int
                 and remaining["daily_requests"] >= spent_requests + len(slots)
                 and remaining["daily_tokens"] >= spent_tokens + sum(s["reservation"]["total"] for s in slots),
                 "development_console_headroom_insufficient")
    current = integrated.eligibility(path, auth, slots)
    actual = release.credential_commitment(auth["organization"], auth["project"], credential)
    live.require(compare_digest(limits["credential_binding"], actual), "development_project_credential_mismatch")
    return current

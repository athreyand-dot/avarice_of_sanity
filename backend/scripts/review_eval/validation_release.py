"""Candidate custody and independently signed release authority for Kalai validation."""

from __future__ import annotations

import base64
import binascii
from contextlib import closing, contextmanager
from getpass import getpass, GetPassWarning
from hashlib import sha256
from hmac import compare_digest
import json
from pathlib import Path
import re
import sqlite3
import subprocess
import sys
import warnings

from cryptography.exceptions import InvalidSignature
import httpx

from . import verifier_ab_v2_live as live, verifier_v2_review_tools as tools


BACKEND = live.v1.BACKEND
REPO = BACKEND.parent
RELEASE = BACKEND / "release" / "validation-v1"
PARENT = BACKEND / "storage/autonomous-validation/authorized-20261221-v3"
PARENT_SOURCE = "0d2977bef7d2fb8ae155f8b5e4ffef043a483d408373f47bb97ea8bda76c7082"
PARENT_PROTECTED = "9cf4944a5e954ede1ad6848eaacbb11ffc676848d7e1bf82fceb3a557ef0c3c8"
HANDOFF = PARENT.parent / "live-execution-from-authorized-20261221-v3"
HANDOFF_PREFLIGHT = "2c658298bc447c5a434e18f6936a350101a45697840e7188b2e5ed5a59c9cdcf"
V7 = "f94097b91207fb03e5a8ef03dee9ee6e362007bc45b92a81025bbccf6c749972"
REGISTRY = r"SOFTWARE\Kalai\ValidationReleaseV1"
ROLES = ("release_owner", "release_reviewer", "execution_owner", "account_owner")
ENROLLMENT_ROLES = (*ROLES, "reviewer", "continuation_authorizer")
SOURCE_ROOTS = ("backend/app/", "backend/alembic/", "backend/scripts/", "backend/tests/",
                "backend/evaluation/", "kalai-frontend/", "kalai-sdk/")
SOURCE_FILES = ("backend/alembic.ini", "backend/pytest.ini", "backend/requirements.txt", "backend/requirements-test.txt")
CHANGED = {"backend/scripts/review_eval/pipeline.py", "backend/scripts/review_eval/strict_candidate.py"}
ADDED = {f"backend/scripts/review_eval/{name}.py" for name in (
    "validation_release", "observation_release_v1", "integrated_release_v1",
)} | {"backend/tests/test_validation_release_v1.py"}


def public_path(path):
    resolved = path.resolve()
    live.require(not any(part.casefold() == ".env" or part.casefold().startswith(".env.")
                         for part in (*path.parts, *resolved.parts)), "secret_file_path_refused")
    return resolved


def member(root, name):
    path = public_path(root / name)
    live.require(path.is_relative_to(root.resolve()), "release_member_escaped_root")
    return path


def digest(path):
    return sha256(public_path(path).read_bytes()).hexdigest()


def source_inventory():
    names = subprocess.check_output(["git", "ls-files", "-z", "--cached", "--others", "--exclude-standard"], cwd=REPO)
    return {name for name in names.decode("utf-8").split("\0")
            if (name.startswith(SOURCE_ROOTS) or name in SOURCE_FILES)
            and not any(part.casefold() == ".env" or part.casefold().startswith(".env.") for part in Path(name).parts)
            and (REPO / name).is_file()}


def candidate_contents():
    parent = live.read_document(PARENT / "candidate-source.json", PARENT_SOURCE)
    historical_protected = live.read_document(PARENT / "qualified-verifier/protected-baseline.json", PARENT_PROTECTED)
    expected = parent["source_sha256"]
    names = source_inventory()
    live.require(names == set(expected) | ADDED, "candidate_source_inventory_changed")
    sources = {name: digest(member(REPO, name)) for name in sorted(names)}
    live.require({name for name in expected if sources[name] != expected[name]} == CHANGED,
                 "candidate_source_delta_changed")
    protected = dict(historical_protected)
    for name, checksum in historical_protected.items():
        if name in live.MUTABLE_QUOTA_FILES:
            continue
        expected_hash = sources[f"backend/{name}"] if f"backend/{name}" in CHANGED else checksum
        live.require(digest(member(BACKEND, name)) == expected_hash, "candidate_protected_input_changed")
        protected[name] = expected_hash
    live.require(sources["backend/scripts/review_eval/scoring_v7.py"] == V7, "evaluator_v7_changed")
    historical = live.v2.ROOT / "protected-baseline.json"
    live.require(digest(historical) == live.v2.BASELINE_SHA256, "historical_protected_manifest_changed")
    original = live.read_document(historical, live.v2.BASELINE_SHA256)
    live.require(set(original) == set(protected), "protected_membership_changed")
    for name, checksum in parent["stopped_run_sha256"].items():
        live.require(digest(member(BACKEND, name)) == checksum, "stopped_experiment_changed")
    return protected, {"version": "kalai-executable-candidate-v1", "parent_candidate_sha256": PARENT_SOURCE,
                       "parent_protected_sha256": PARENT_PROTECTED, "evaluator_v7_sha256": V7, "source_sha256": sources,
                       "historical_protected_sha256": live.v2.BASELINE_SHA256,
                       "historical_protected_deltas": {name: {"historical": original[name], "candidate": protected[name]}
                                                       for name in sorted(protected) if original[name] != protected[name]},
                       "changed_sources": {name: {"previous": expected[name], "candidate": sources[name]} for name in sorted(CHANGED)},
                       "added_sources": sorted(ADDED), "historical_shared_quota_sha256": parent["shared_quota_sha256"],
                       "stopped_v1_sha256": parent["stopped_run_sha256"],
                       "operator_workflow_sha256": digest(RELEASE / "kalai-validation.ps1")}


def historical_custody():
    parent = live.read_document(PARENT / "candidate-source.json", PARENT_SOURCE)
    handoff = live.read_document(HANDOFF / "preflight-evidence.json", HANDOFF_PREFLIGHT)
    state = live.read_document(HANDOFF / "run-state.json")
    live.require(state["preflight_evidence_sha256"] == HANDOFF_PREFLIGHT and state["actual_inference"]["requests"] == 0,
                 "historical_handoff_changed")
    history = handoff["historical_custody"]
    results = {}
    for label, directory in (("earlier_run", "20261220T125514Z"), ("previous_closure", "final-20261221")):
        path = PARENT.parent / directory / "artifact-manifest.sha256"
        live.require(digest(path) == history[label]["manifest_sha256"], "historical_artifact_manifest_changed")
        entries = [line.split("  ", 1) for line in path.read_text(encoding="utf-8-sig").splitlines()]
        live.require(len(entries) == history[label]["checked"] and len({name for _, name in entries}) == len(entries)
                     and all(digest(member(REPO, name)) == value for value, name in entries), "historical_artifact_changed")
        results[label] = len(entries)
    past = live.read_document(PARENT.parent / "20261220T125514Z/retrospective-v7.json",
                              history["archived_scores_and_checkpoints"]["manifest_sha256"])
    groups = {
        "archived_scores_and_checkpoints": past["archives_sha256"], "stopped_v1": parent["stopped_run_sha256"],
        "historical_quota": {"storage/ai-review-quota/limits.sqlite3": parent["shared_quota_sha256"],
                             "storage/ai-review-quota/live.lock": "5feceb66ffc86f38d952786c6d696c79c2dbc239dd4e91b46729d73a27fb57e9"},
    }
    for label, entries in groups.items():
        live.require(all(digest(member(BACKEND, name)) == value for name, value in entries.items()), "historical_record_changed")
        results[label] = len(entries)
    return results


def seal_source():
    protected, content = candidate_contents()
    live.require(digest(live.v1.QUOTA_DIR / "limits.sqlite3") == content["historical_shared_quota_sha256"],
                 "shared_quota_changed_during_qualification")
    tools.write_new(RELEASE / "protected-baseline.json", protected)
    tools.write_new(RELEASE / "candidate-source.json", {**content,
                    "protected_baseline_sha256": digest(RELEASE / "protected-baseline.json")})


def verify_candidate():
    source = RELEASE / "candidate-source.json"
    protected_file = RELEASE / "protected-baseline.json"
    source_hash, protected_hash = digest(source), digest(protected_file)
    protected, content = candidate_contents()
    live.require(live.read_document(source, source_hash) == {**content, "protected_baseline_sha256": protected_hash}
                 and live.read_document(protected_file, protected_hash) == protected, "executable_candidate_changed")
    return {"candidate_source_sha256": source_hash, "candidate_protected_sha256": protected_hash,
            "evaluator_v7_sha256": V7}


def identity(name, key):
    live.require(isinstance(name, str) and name == name.strip() and 0 < len(name) <= 160, "missing_authority_identity")
    return live.reviewer_key({"reviewer_public_key": key}).public_bytes_raw()


def checked_trust(document):
    live.require(document.get("version") == "kalai-validation-trust-v1" and set(document.get("roles", {})) == set(ROLES),
                 "invalid_validation_trust")
    authorities = document["roles"]
    keys = {identity(entry["name"], entry["public_key"]) for entry in authorities.values()}
    names = {entry["name"].casefold() for entry in authorities.values()}
    live.require(len(keys) == len(names) == len(ROLES), "machine_authorities_must_be_independent")
    return authorities


def trust():
    """Only a Windows administrator can provision the machine trust roots used by the CLI."""
    try:
        import winreg

        with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, REGISTRY, 0, winreg.KEY_READ | winreg.KEY_WOW64_64KEY) as key:
            raw, kind = winreg.QueryValueEx(key, "TrustJson")
        live.require(kind == winreg.REG_SZ, "invalid_validation_trust")
    except (ImportError, OSError) as exc:
        raise live.Refusal("machine_validation_trust_missing") from exc
    return checked_trust(json.loads(raw, object_pairs_hook=live.v2.unique_fields))


def verify_signature(signature, decision, public_key):
    try:
        key = live.reviewer_key({"reviewer_public_key": public_key})
        key.verify(base64.b64decode(signature, validate=True), live.signing_bytes(decision))
    except (InvalidSignature, TypeError, ValueError, binascii.Error) as exc:
        raise live.Refusal("approval_signature_invalid") from exc


def enrollment(role, name, key, candidate):
    public_key = tools.public_key(key)
    identity(name, public_key)
    live.require(role in ENROLLMENT_ROLES, "unknown_enrollment_role")
    decision = {"version": "kalai-validation-enrollment-v1", "role": role, "name": name,
                "public_key": public_key, "candidate_source_sha256": candidate["candidate_source_sha256"]}
    return {"decision": decision, "signature": base64.b64encode(key.sign(live.signing_bytes(decision))).decode("ascii")}


def enrolled(path, role, candidate):
    document = live.read_document(path)
    live.require(set(document) == {"decision", "signature"}, "invalid_enrollment_record")
    decision = document["decision"]
    live.require(set(decision) == {"version", "role", "name", "public_key", "candidate_source_sha256"}
                 and decision["version"] == "kalai-validation-enrollment-v1" and decision["role"] == role
                 and decision["candidate_source_sha256"] == candidate["candidate_source_sha256"],
                 "enrollment_scope_mismatch")
    identity(decision["name"], decision["public_key"])
    verify_signature(document["signature"], decision, decision["public_key"])
    return {name: decision[name] for name in ("name", "public_key")}


def trust_draft(directory, output, candidate):
    document = {"version": "kalai-validation-trust-v1", "roles": {
        role: enrolled(member(directory, f"{role}-enrollment.json"), role, candidate) for role in ROLES}}
    checked_trust(document)
    tools.write_new(public_path(output), document)


def approval(action, **bindings):
    return {"version": "kalai-validation-approval-v1", "action": action, **bindings}


def verify_approval(directory, expected, authorities, *roles):
    for role in roles:
        path = member(directory, f"{expected['action']}.{role}.json")
        live.require(path.is_file(), f"missing_signed_approval:{path.name}")
        decision = live.read_document(path)
        live.require(set(decision) == {"decision", "role", "signature"} and decision["role"] == role
                     and live.signing_bytes(decision["decision"]) == live.signing_bytes(expected),
                     "approval_binding_mismatch")
        verify_signature(decision["signature"], {"decision": expected, "role": role}, authorities[role]["public_key"])


def sign(draft, role, key_path, destination):
    decision = live.read_document(draft)
    live.require(decision.get("version") == "kalai-validation-approval-v1"
                 and isinstance(decision.get("action"), str)
                 and re.fullmatch(r"[a-z0-9-]+", decision["action"]) and role in ROLES,
                 "invalid_approval_draft")
    key = encrypted_key(key_path)
    live.require(tools.public_key(key) == trust()[role]["public_key"], "signing_key_does_not_match_machine_trust")
    document = {"decision": decision, "role": role}
    signature = base64.b64encode(key.sign(live.signing_bytes(document))).decode("ascii")
    tools.write_new(public_path(destination / f"{decision['action']}.{role}.json"), {**document, "signature": signature})


def console_limits(path, slots):
    evidence = live.read_document(path)
    limits = evidence.get("model_wire_limits", {})
    context, completion = limits.get("context_tokens"), limits.get("max_completion_tokens")
    live.require(type(context) is int and context >= max(s["reservation"]["total"] for s in slots)
                 and type(completion) is int and completion >= max(s["reservation"]["completion"] for s in slots)
                 and evidence.get("model_available_in_project") is True
                 and re.fullmatch(r"[0-9a-f]{64}", str(evidence.get("credential_binding", "")))
                 and isinstance(evidence.get("console_evidence_reference"), str)
                 and evidence["console_evidence_reference"].strip(), "account_model_limits_or_console_evidence_missing")
    if "max_input_tokens" in limits:
        wire_input = limits["max_input_tokens"]
        live.require(type(wire_input) is int and wire_input >= max(s["reservation"]["input"] for s in slots),
                     "account_model_input_limit_too_small")
    return evidence


def credential_commitment(organization, project, credential):
    return live.digest_object({"purpose": "kalai-validation-process-credential-v1", "organization": organization,
                               "project": project, "credential": credential})


def prompt_credential():
    with warnings.catch_warnings():
        warnings.simplefilter("error", GetPassWarning)
        value = getpass("Approved Groq project credential: ").strip()
    live.require(len(value) >= 24 and value.isascii() and not any(c.isspace() for c in value),
                 "invalid_process_credential")
    return value


def encrypted_key(path, *, create=False):
    with warnings.catch_warnings():
        warnings.simplefilter("error", GetPassWarning)
        return tools.reviewer_key(path, create=create)


def bind_credential(source, output):
    evidence = live.read_document(source)
    live.require("credential_binding" not in evidence or evidence["credential_binding"] is None,
                 "credential_binding_already_present")
    evidence["credential_binding"] = credential_commitment(evidence["organization"], evidence["project"], prompt_credential())
    tools.write_new(public_path(output), evidence)


def credential_for(evidence):
    credential = prompt_credential()
    actual = credential_commitment(evidence["organization"], evidence["project"], credential)
    live.require(compare_digest(evidence["credential_binding"], actual), "process_credential_does_not_match_attestation")
    return credential


def deny_network(event, args):
    # On Windows asyncio implements its private wakeup socket pair over numeric loopback.
    if event == "socket.connect" and isinstance(args[1], tuple) and args[1][0] in {"127.0.0.1", "::1"}:
        return
    if event in {"socket.connect", "socket.sendto", "socket.sendmsg", "socket.getaddrinfo",
                 "socket.gethostbyname", "socket.gethostbyaddr", "socket.getnameinfo"}:
        raise live.Refusal("network_disabled_for_offline_release_control")


def offline_only():
    sys.addaudithook(deny_network)


class CheckedTransport(httpx.BaseTransport):
    def __init__(self, delegate, check):
        self.delegate, self.check = delegate, check

    def handle_request(self, request):
        self.check()
        return self.delegate.handle_request(request)

    def close(self):
        self.delegate.close()


@contextmanager
def quota_ledger(limits, options, snapshot=None):
    database = live.v1.QUOTA_DIR / "limits.sqlite3"
    mode = "rw" if snapshot is not None else "ro"
    ledger = live.QuotaLedger.__new__(live.QuotaLedger)
    ledger.limits, ledger.options = limits, options
    with closing(sqlite3.connect(public_path(database).as_uri() + f"?mode={mode}", uri=True,
                                 check_same_thread=False)) as db:
        ledger.db = db
        if snapshot is not None:
            with public_path(snapshot).open("xb"):
                pass
            with closing(sqlite3.connect(snapshot)) as archived:
                db.backup(archived)
        else:
            db.execute("PRAGMA query_only = ON")
        yield ledger

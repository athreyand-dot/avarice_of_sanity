"""Explicit local-only entry point for Kalai's single-owner development validation."""

import argparse
from contextlib import closing
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import sqlite3
import sys
from uuid import uuid4

os.environ["PYTHON_DOTENV_DISABLED"] = "1"
entry = Path(__file__).resolve()
sys.path[:0] = [str(entry.parent), str(entry.parents[2])]

import httpx

import authority
from authority import CLASSIFICATION, HERE, POLICY, RUNS, integrated, live, release, tools, v2
from execute import compare, integrated_stage, verifier


def prepare():
    seal, slots, _, _ = authority.sealed()
    run_id = f"kalai-dev-{datetime.now(timezone.utc):%Y%m%d%H%M%S}-{uuid4().hex[:12]}"
    directory = release.member(RUNS, run_id)
    directory.mkdir(parents=True)
    prior = release.BACKEND / "storage/operator/kalai-obs-20261222040936/eligibility.console.json"
    form = live.read_document(prior)
    tools.write_new(directory / "eligibility.console.json", form)
    tools.write_new(directory / "state.json", {
        "run_id": run_id, "classification": CLASSIFICATION, "candidate_sha256": seal,
        "status": "awaiting_owner", "stage": "owner_intake", "stop": None,
        "completed_operations": ["candidate_and_frozen_inputs_verified"],
        "verifier_slots": [], "unexecuted_verifier_slots": [s["slot"] for s in slots], "integrated_cases": [],
        "actual_verifier_tokens": 0, "development_smoke_qualified": False,
        "pending": ["owner confirmation", "current Free-plan eligibility", "process credential", "signed execution envelope"],
    })
    return run_id


def run(directory):
    live.require(sys.stdin.isatty() and sys.stdout.isatty(), "interactive_owner_console_required")
    state_path = directory / "state.json"
    state = live.read_document(state_path)
    seal, slots, cases, package = authority.sealed()
    live.require(state["status"] == "awaiting_owner" and state["candidate_sha256"] == seal
                 and state["run_id"] == directory.name, "development_run_is_closed_or_candidate_changed")
    print(f"Complete the current Groq Console evidence in {directory / 'eligibility.console.json'}", flush=True)
    print("Enter only nonsecret plan, organization, project, model permissions and limits, current headroom, check time and evidence reference there.")
    print("Enter split model limits if present. Record the actual console check time as ISO 8601 with a UTC offset.")
    live.require(input("Type VERIFIED after checking the approved Free project and its credential in Groq Console: ") == "VERIFIED",
                 "owner_console_evidence_not_confirmed")
    evidence_path = directory / "eligibility.json"
    auth_path = directory / "authorization.json"
    owner = authority.enrolled_owner()
    print(f"Windows owner session: {authority.principal()['windows_account']}")
    key_path = Path(os.environ["LOCALAPPDATA"]) / "Kalai" / "SingleOwnerDevelopmentV1" / "owner.pem"
    if owner is None:
        live.require(input("Type ENROLL to bind this Windows account as the local development owner: ") == "ENROLL",
                     "owner_enrollment_not_confirmed")
        key = release.encrypted_key(key_path, create=True)
        owner = authority.enroll(key)
    else:
        key = release.encrypted_key(key_path)
        live.require(owner["public_key"] == tools.public_key(key), "development_owner_key_mismatch")
    form = directory / "eligibility.console.json"
    evidence = live.read_document(release.public_path(form))
    limits, reason = live.read_eligibility(form, {POLICY["model"]})
    live.require(reason is None, "current_free_plan_evidence_missing_or_invalid")
    credential = release.prompt_credential()
    evidence["credential_binding"] = release.credential_commitment(evidence["organization"], evidence["project"], credential)
    # The file contains only public console fields and a credential commitment.
    tools.write_new(evidence_path, evidence)
    auth = authority.decision(owner, directory.name, seal, evidence_path, evidence, datetime.now(timezone.utc))
    try:
        authority.eligibility(evidence_path, auth, slots, credential)
        with release.quota_ledger(limits, v2.v1.quota_options()) as ledger:
            integrated.admission(ledger, slots)
        print(json.dumps({"execution": auth, "policy": POLICY}, indent=2), flush=True)
        live.require(input("Type the displayed run ID to sign this exact development execution: ") == directory.name,
                     "owner_execution_envelope_not_confirmed")
        tools.write_new(auth_path, authority.sign(key, auth))
    except BaseException:
        state.update(status="stopped", stop="owner_intake_or_preflight_incomplete", stage="owner_intake")
        v2.v1.write_json(state_path, state)
        raise
    del key
    execute(directory, state, slots, cases, package, seal, credential, auth_path, evidence_path)


def execute(directory, state, slots, cases, package, seal, credential, auth_path, evidence_path):
    auth, authorization_sha, _ = authority.authorize(auth_path, evidence_path, authority.enrolled_owner(), seal, directory.name)
    identity = (directory.name, seal, authorization_sha)
    phase_slots = slots
    spent_requests = spent_tokens = 0

    def save():
        v2.v1.write_json(directory / "state.json", live.redact(state, credential))

    def check():
        live.require(authority.sealed()[0] == seal, "development_seal_changed")
        current, current_sha, _ = authority.authorize(auth_path, evidence_path, authority.enrolled_owner(), seal, directory.name)
        live.require(current == auth and current_sha == authorization_sha, "development_authority_changed")
        return authority.eligibility(evidence_path, auth, phase_slots, credential,
                                     spent_requests=spent_requests, spent_tokens=spent_tokens)

    with live.exclusive_run(v2.v1.QUOTA_DIR / "live.lock"):
        verify_limits = check()
        with release.quota_ledger(verify_limits, v2.v1.quota_options()) as ledger:
            state["verifier_admission"] = integrated.admission(ledger, slots)
        authority.consume(directory.name, authorization_sha)
        state.update(status="running", stage="verifier", pending=[], authorization_sha256=authorization_sha,
                     authorization_expiry=auth["expires_at"])
        state["completed_operations"].append("owner_authorization_and_full_verifier_admission_verified")
        save()
        print("Verifier experiment admitted. GAR-05 D is first.", flush=True)
        try:
            with (release.quota_ledger(verify_limits, v2.v1.quota_options(), directory / "quota-before-verifier.sqlite3") as ledger,
                  closing(httpx.HTTPTransport(retries=0, trust_env=False)) as provider):
                count, reserved = verifier(directory / "verifier", slots, cases, identity, ledger, provider,
                                           credential, check, state, save)
            comparison, arm = compare(state["verifier_slots"])
            state.update(factorial_comparison=comparison, selected_arm=arm, verifier_dispatches=count,
                         verifier_reserved_tokens=reserved, stage="verifier_qualification")
            state["completed_operations"].append("verifier_sequence_completed")
            save()
            live.require(arm is not None, "p0_no_development_verifier_arm_qualified")
            state["stage"] = "integrated_admission"
            phase_slots = package["arm_plans"][arm]["slots"]
            spent_requests, spent_tokens = count, max(reserved, state["actual_verifier_tokens"])
            live.require(count + len(phase_slots) <= POLICY["max_requests"] and
                         spent_tokens + sum(s["reservation"]["total"] for s in phase_slots) <= POLICY["max_reserved_tokens"],
                         "combined_development_envelope_exhausted")
            # Revalidate account attestation freshness, subtract consumed budget and refresh rolling-ledger admission.
            integrated_limits = check()
            _, _, _, options = integrated.inputs()
            with release.quota_ledger(integrated_limits, options) as ledger:
                state["integrated_admission"] = integrated.admission(ledger, phase_slots)
            state["stage"] = "integrated"
            save()
            print(f"Verifier arm {arm} qualified. Integrated GAR-01 through GAR-05 admitted.", flush=True)
            with (release.quota_ledger(integrated_limits, options, directory / "quota-before-integrated.sqlite3") as ledger,
                  closing(httpx.HTTPTransport(retries=0, trust_env=False)) as provider):
                result = integrated_stage(directory / "integrated", arm, phase_slots, state["provider_fingerprint"],
                                          identity, ledger, provider, credential, check, state, save)
            check()
            state.update(status="completed" if result["development_smoke_qualified"] else "stopped",
                         stage="development_smoke", development_smoke_qualified=result["development_smoke_qualified"],
                         integrated_gate=result["gate"], stop=None if result["development_smoke_qualified"] else "integrated_gate_failed")
            state["completed_operations"].append("integrated_gate_assessed")
        except (KeyboardInterrupt, EOFError):
            state.update(status="stopped", stop="interrupted_dispatch_may_have_been_consumed")
        except (live.Refusal, v2.v1.IntegrityError) as exc:
            state.update(status="stopped", stop=live.redact(str(exc), credential))
        except (OSError, ValueError, TypeError, KeyError, RuntimeError, sqlite3.Error):
            state.update(status="stopped", stop="development_adapter_or_artifact_failure")
        finally:
            state["factorial_comparison"] = compare(state["verifier_slots"])[0]
            state["dispatch_accounting"] = accounting(directory)
            state["evidence_sha256"] = {file.relative_to(directory).as_posix(): release.digest(file)
                                        for file in directory.rglob("*") if file.is_file() and
                                        file.suffix in {".json", ".sqlite3"} and file != directory / "state.json"}
            save()
            authority.evidence_anchor(directory.name, release.digest(directory / "state.json"))
        print(json.dumps({key: state[key] for key in ("run_id", "stage", "status", "stop", "development_smoke_qualified")},
                         indent=2), flush=True)


def accounting(directory):
    result = {}
    for stage in ("verifier", "integrated"):
        path = directory / stage / "one-attempt.sqlite3"
        if not path.is_file():
            continue
        with closing(sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True)) as db:
            db.row_factory = sqlite3.Row
            rows = [dict(row) for row in db.execute("SELECT * FROM attempts WHERE disposition <> 'undispatched' ORDER BY rowid")]
        for row in rows:
            row["usage"] = json.loads(row["usage"]) if row["usage"] else None
            if row["disposition"] == "dispatched":
                row["disposition"] = "uncertain"
        usage = [r["usage"] for r in rows if r["usage"]]
        result[stage] = {"requests_started": len(rows), "reserved_tokens": sum(r["input_reserved"] + r["output_reserved"] for r in rows),
                         "reported_input_tokens": sum(u.get("prompt_tokens", 0) for u in usage),
                         "reported_completion_tokens": sum(u.get("completion_tokens", 0) for u in usage),
                         "attempts_without_reported_usage": len(rows) - len(usage), "attempts": rows}
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("seal", "verify", "prepare", "run", "status"))
    parser.add_argument("--run-id")
    args = parser.parse_args()
    if args.action == "seal":
        release.offline_only()
        tools.write_new(HERE / "candidate.json", authority.candidate()[0])
        print(authority.sealed()[0])
    elif args.action == "verify":
        release.offline_only()
        print(authority.sealed()[0])
    elif args.action == "prepare":
        release.offline_only()
        print(prepare())
    else:
        live.require(bool(args.run_id) and args.run_id.startswith("kalai-dev-") and Path(args.run_id).name == args.run_id,
                     "development_run_id_required")
        directory = release.member(RUNS, args.run_id)
        if args.action == "run":
            with live.exclusive_run(directory / "session.lock"):
                run(directory)
        else:
            anchor = authority.evidence_anchor(directory.name)
            state = live.read_document(directory / "state.json", anchor)
            if anchor:
                live.require(all(release.digest(release.member(directory, file)) == digest
                                 for file, digest in state["evidence_sha256"].items()), "development_evidence_changed")
            elif state["status"] == "running":
                try:
                    with live.exclusive_run(directory / "session.lock"):
                        state.update(status="interrupted", stop="execution_process_ended_with_unsealed_evidence")
                except RuntimeError:
                    pass
            state["dispatch_accounting"] = accounting(directory)
            print(json.dumps(state, indent=2, ensure_ascii=True))


if __name__ == "__main__":
    try:
        main()
    except (live.Refusal, v2.v1.IntegrityError) as exc:
        sys.exit(str(exc))
    except (OSError, ValueError, KeyError, TypeError, EOFError, RuntimeError):
        sys.exit("development_input_or_environment_unavailable")

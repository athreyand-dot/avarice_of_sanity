"""Separately approved, journaled GAR-01 through GAR-05 release candidate."""

from __future__ import annotations

import argparse
from contextlib import closing, contextmanager
from hashlib import sha256
import json
import os
from pathlib import Path
import re
import shutil
from time import time
from types import SimpleNamespace
from uuid import uuid4

import httpx

from . import observation_release_v1 as observation, validation_release as release
from . import garment, garment_score, pipeline, scoring_v7
from . import strict_candidate as strict
from .quota import GROQ_ENDPOINT, QuotaStop, estimate_payload, extract_response, number, reset_seconds


live, v2, tools = observation.live, observation.v2, observation.tools
VERSION = "gar-integrated-executable-v1"
POLICY = "release-one-attempt-v1"
MODEL = v2.v1.MODEL
DATASET = release.BACKEND / "evaluation/garment_validation_v1/dataset-manifest.json"
CONFIG = release.PARENT / "integrated-config.json"
CONFIG_SHA256 = "81ac8fcf211850c1f94c6f6637bf69c473857a390fa2e064068e0e6f215db53b"
CASES = {f"GAR-{index:02}": 2800 if index == 1 else 1600 for index in range(1, 6)}
ARMS = tuple("ABCD")
VERIFIER_CAP = 1800
VERIFIER_INPUT_LIMIT = 4000
RUNS = release.BACKEND / "storage" / VERSION
PACKAGE = release.RELEASE / "integrated-candidate.json"
FIXTURE_KEY = "integrated-local-fixture-no-network-credential"


class ReleaseJournal(strict.Journal):
    source = "live"
    policy = POLICY


def inputs():
    from scripts import ai_review_eval as runner

    manifest = garment.load(DATASET)
    previous = live.read_document(CONFIG, CONFIG_SHA256)
    options = {**runner.effective_quota(previous["quota"], {MODEL}), "max_retries": 0}
    if options["tokenizer_files"].get(MODEL) != str(v2.v1.TOKENIZER):
        raise live.Refusal("integrated_tokenizer_missing")
    rows = runner.build_plan(SimpleNamespace(mode="smoke", offline=True), manifest, None)
    live.require([(row["case"]["id"], row["case"].get("variant", "original"), row["case"]["work_type"], row["trial"])
                  for row in rows] == [(case, "original", "text", 1) for case in CASES], "integrated_case_scope_changed")
    return rows, manifest, previous, options


def new_state(rows, candidate, arm, run_id, *, authorization=None):
    return {"run": {"id": run_id, "source": "live" if authorization else "offline",
                    "dispatch_policy": POLICY if authorization else strict.POLICY, "models": {"text": MODEL},
                    "integrated_release": VERSION, "candidate_source_sha256": candidate["candidate_source_sha256"],
                    "evaluator_version": scoring_v7.VERSION, "scoring_sha256": candidate["evaluator_v7_sha256"],
                    "authorization_sha256": authorization, "arm": arm, "max_retries": 0, "max_fallbacks": 0},
            "results": rows, "status": "running"}


def configure(scratch):
    from scripts import ai_review_eval as runner

    runner.configure_application(scratch, FIXTURE_KEY)
    os.environ.update(GROQ_MODEL=MODEL, SEMANTIC_EVIDENCE_VERIFICATION_ENABLED="true", GROQ_TIMEOUT_SECONDS="120",
                      EMBEDDING_CACHE_DIR=str(scratch / "embeddings"), TRANSFORMERS_OFFLINE="1")
    from app.config import settings

    live.require(settings.GROQ_MODEL == MODEL and settings.SEMANTIC_EVIDENCE_VERIFICATION_ENABLED
                 and settings.GROQ_API_KEY == FIXTURE_KEY and settings.DATABASE_URL == "sqlite:///:memory:",
                 "integrated_application_configuration_changed")


@contextmanager
def scratch_directory(parent):
    root = parent.resolve()
    path = release.member(root, f".scratch-{uuid4().hex}")
    path.mkdir()
    try:
        yield path
    finally:
        if path.resolve().parent == root:
            shutil.rmtree(path)


def verifier_request(request, payload, arm):
    from app.model_context import serialize_model_context

    if arm in "BD":
        payload["reasoning_effort"] = "low"
    if arm in "CD":
        context = v2.context(payload)
        for finding in context["findings"]:
            locators = v2.locators(finding, context["references"])
            del finding["reference_ids"], finding["allowed_chunks"]
            finding["authorized_reference_locators"] = locators
        payload["messages"][1]["content"] = serialize_model_context(context)
    headers = {name: value for name, value in request.headers.items() if name != "content-length"}
    return httpx.Request(request.method, request.url, headers=headers, json=payload, extensions=request.extensions)


class DispatchTransport(httpx.BaseTransport):
    def __init__(self, dispatch):
        self.handle_request = dispatch


class CaseTransport(httpx.BaseTransport):
    def __init__(self, journal, state, row, options, ledger, trace, delegate, bound, fingerprint):
        self.journal, self.row, self.options, self.bound, self.fingerprint = journal, row, options, bound, fingerprint
        self.arm = state["run"]["arm"]
        self.send = (journal._transport(state, row, options, delegate) if bound
                     else journal.transport(state, row, options, delegate))
        self.quota = live.BoundedQuotaTransport(DispatchTransport(self.dispatch), ledger, options, trace)

    def handle_request(self, request):
        from app.ai_provider import formal_text_response_format, semantic_response_format

        payload = json.loads(request.read())
        semantic = "findings" in v2.context(payload)
        expected_schema = semantic_response_format(MODEL) if semantic else formal_text_response_format(False)
        cap = VERIFIER_CAP if semantic else 1600
        if (request.method != "POST" or str(request.url) != GROQ_ENDPOINT or payload["model"] != MODEL
                or payload.get("response_format") != expected_schema or payload.get("max_completion_tokens") != cap
                or any(name in payload for name in ("tools", "reasoning_effort", "include_reasoning", "reasoning_format"))):
            raise QuotaStop("Integrated request endpoint, model, schema, reasoning or cap changed.")
        attempts = [attempt for attempt in self.journal.attempts(self.row) if attempt["disposition"] != "undispatched"]
        order = [("primary", "completed")] if semantic else []
        if [(attempt["stage"], attempt["disposition"]) for attempt in attempts] != order:
            raise QuotaStop("Integrated request duplicated a stage or skipped primary.")
        if semantic:
            request = verifier_request(request, payload, self.arm)
            if estimate_payload(payload, self.options)[0] > VERIFIER_INPUT_LIMIT:
                raise QuotaStop("Integrated verifier input exceeded its release ceiling.")
        response = self.quota.handle_request(request)
        if self.bound:
            usage, _, finish = extract_response(response)
            if response.status_code != 200 or finish != "stop" or usage is None:
                raise QuotaStop("Integrated response failed completion, status or usage checks.")
            try:
                body = response.json(object_pairs_hook=v2.unique_fields)
            except ValueError as exc:
                raise QuotaStop("Integrated response contains malformed or duplicate JSON fields.") from exc
            if len(body["choices"]) != 1 or body.get("model") != MODEL or body.get("system_fingerprint") != self.fingerprint:
                raise QuotaStop("Integrated response model or provider fingerprint changed.")
            stage = self.bound[int(semantic)]
            allowed = stage["reservation"]
            if usage["input_tokens"] > allowed["input"] or usage["output_tokens"] > allowed["completion"]:
                raise QuotaStop("Integrated response exceeded its authorized token reservation.")
        return response

    def dispatch(self, request):
        payload = json.loads(request.read())
        semantic = "findings" in v2.context(payload)
        cap = VERIFIER_CAP if semantic else CASES[self.row["case"]["id"]]
        if payload["max_completion_tokens"] != cap:
            raise QuotaStop("Integrated completion cap changed after quota preparation.")
        if self.bound:
            slot = self.bound[int(semantic)]
            inputs, outputs, *_ = estimate_payload(payload, self.options)
            if (inputs > slot["reservation"]["input"] or outputs != slot["reservation"]["completion"]
                    or not semantic and sha256(request.content).hexdigest() != slot["body_sha256"]):
                raise QuotaStop("Integrated wire request exceeded or differed from its signed release.")
        return self.send(request)


def mock_response(request):
    # Reuse the established response fixture after translating tuple locators for its test-only lookup.
    payload = json.loads(request.content)
    context = v2.context(payload)
    for finding in context.get("findings", []):
        if "authorized_reference_locators" in finding:
            finding["reference_ids"] = sorted({locator["reference_id"] for locator in finding["authorized_reference_locators"]})
    payload["messages"][1]["content"] = json.dumps(context)
    return pipeline.offline_response(httpx.Request(request.method, request.url, json=payload))


def drive_with_history(client, case, setup, manifest, actual):
    pipeline.drive_endpoints(client, case, setup, manifest, actual)
    if actual.get("review"):
        submission = actual["submission"]["id"]
        history = client.get(f"/api/submissions/{submission}/workflow", headers=setup["headers"][1])
        actual["http"]["history"] = history.status_code
        actual["checks"]["history_matches_review"] = (
            history.is_success and history.json().get("evaluations") == actual["review"])


def execute(directory, state, manifest, config, options, delegate, ledger=None, plan=None, fingerprint=None):
    from .acceptance import assess_smoke_gate

    online = ledger is not None
    journal = (ReleaseJournal if online else strict.Journal)(directory, state, create=True)
    for row in state["results"]:
        case = row["case"]
        case_path = directory / case["id"]
        case_path.mkdir()
        case_options = {**options, "formal_text_primary_completion_cap": CASES[case["id"]]}
        bound = [slot for slot in plan if slot["case"] == case["id"]] if online else None

        def transport(ledger, quota, trace):
            return CaseTransport(journal, state, row, quota, ledger, trace, delegate, bound, fingerprint)

        actual = pipeline.execute_case(case, manifest, case_path, case_options, ledger, seed=garment.seed_case, drive=drive_with_history,
                                       validation_transport=transport)
        if actual.get("interrupted", "").startswith("Execution was interrupted."):
            actual["interrupted"] = "Execution interrupted. The journal preserves any dispatch."
        attempts = journal.attempts(row)
        actual["dispatch_attempts"] = attempts
        result = garment_score.score_case(case, actual, manifest, config["classification"], evaluator=scoring_v7, live=online)
        row.update(actual=actual, evaluation=result, retryable=False)
        complete = (not actual.get("interrupted") and actual["http"].get("review") == 200
                    and actual["checks"].get("history_matches_review") is True
                    and [(a["stage"], a["disposition"]) for a in attempts] == [("primary", "completed"), ("semantic", "completed")]
                    and result["classification"] not in {"CRITICAL FAIL", "OFFLINE ERROR"}
                    and (not online or result.get("model_review_completed")
                         and not result.get("operational_status", {}).get("failure")))
        if not complete:
            state.update(status="stopped", stopped_at=case["id"])
        journal.commit(state)
        if not complete:
            break
    if state["status"] == "running":
        state["status"] = "sequence_completed"
    state["gate"] = assess_smoke_gate(state["results"], config["targets"]["overall_score"])
    state["formal_acceptance"] = "awaiting_independent_review" if online else "offline_simulation"
    journal.commit(state)
    tools.write_new(directory / "checkpoint.json", state)
    return state


def reservation(inputs, completion):
    return {"input": inputs, "completion": completion, "total": inputs + completion}


def qualify_mock():
    candidate = release.verify_candidate()
    qualification = {}
    with scratch_directory(release.RELEASE) as scratch:
        configure(scratch)
        for arm in ARMS:
            rows, manifest, config, quota = inputs()
            state = new_state(rows, candidate, arm, f"offline-integrated-{arm}")
            directory = scratch / arm
            directory.mkdir()
            with closing(httpx.MockTransport(mock_response)) as delegate:
                result = execute(directory, state, manifest, config, quota, delegate)
            live.require(result["status"] == "sequence_completed", "integrated_mock_did_not_complete")
            slots = []
            for row in result["results"]:
                for attempt in row["actual"]["dispatch_attempts"]:
                    inputs_used, outputs = attempt["input_reserved"], attempt["output_reserved"]
                    input_ceiling = inputs_used if attempt["stage"] == "primary" else VERIFIER_INPUT_LIMIT
                    slots.append({"case": row["case"]["id"], "stage": attempt["stage"], "body_sha256": attempt["body_sha256"],
                                  "mock_reservation": reservation(inputs_used, outputs),
                                  "reservation": reservation(input_ceiling, outputs)})
            qualification[arm] = {"slots": slots, "history_matches": len(result["results"]),
                                  "mock_reserved_tokens": sum(s["mock_reservation"]["total"] for s in slots),
                                  "admission_ceiling_tokens": sum(s["reservation"]["total"] for s in slots)}
    return {"version": VERSION, **candidate, "dataset_sha256": release.digest(DATASET), "config_sha256": CONFIG_SHA256, "model": MODEL,
            "scope": "GAR-01 through GAR-05 original text trial 1", "primary_caps": CASES, "verifier_cap": VERIFIER_CAP,
            "dispatch_policy": POLICY, "max_requests": 10, "max_retries": 0, "max_fallbacks": 0,
            "actual_inference_requests": 0, "qualifying_live_rows": 0, "arm_plans": qualification}


def read_package():
    checksum = release.digest(PACKAGE)
    document = live.read_document(PACKAGE, checksum)
    live.require(all(document[name] == value for name, value in release.verify_candidate().items())
                 and document["version"] == VERSION and document["dataset_sha256"] == release.digest(DATASET)
                 and document["config_sha256"] == CONFIG_SHA256 and document["model"] == MODEL
                 and document["primary_caps"] == CASES and document["verifier_cap"] == VERIFIER_CAP
                 and document["dispatch_policy"] == POLICY and document["max_requests"] == 10
                 and document["max_retries"] == document["max_fallbacks"] == document["actual_inference_requests"]
                 == document["qualifying_live_rows"] == 0 and set(document["arm_plans"]) == set(ARMS),
                 "integrated_release_candidate_changed")
    for plan in document["arm_plans"].values():
        slots = plan["slots"]
        live.require([(slot["case"], slot["stage"]) for slot in slots] ==
                     [(case, stage) for case in CASES for stage in ("primary", "semantic")], "integrated_release_order_changed")
        for slot in slots:
            measured = slot["mock_reservation"]
            primary = slot["stage"] == "primary"
            inputs = measured["input"]
            cap = CASES[slot["case"]] if primary else VERIFIER_CAP
            live.require(type(inputs) is int and 0 < inputs and (primary or inputs <= VERIFIER_INPUT_LIMIT)
                         and measured == reservation(inputs, cap)
                         and slot["reservation"] == reservation(inputs if primary else VERIFIER_INPUT_LIMIT, cap)
                         and re.fullmatch(r"[0-9a-f]{64}", slot["body_sha256"]), "integrated_release_reservation_changed")
        live.require(plan["admission_ceiling_tokens"] == sum(s["reservation"]["total"] for s in slots)
                     and plan["mock_reserved_tokens"] == sum(s["mock_reservation"]["total"] for s in slots),
                     "integrated_release_token_total_changed")
    return document, checksum


def eligibility(path, auth, slots):
    live.validate_expiry(auth)
    evidence = release.console_limits(path, slots)
    counters = evidence["console_remaining"]
    live.require(release.digest(path) == auth["eligibility_sha256"] and evidence.get("synthetic_only") is not True
                 and evidence["organization"] == auth["organization"] and evidence["project"] == auth["project"]
                 and type(counters.get("daily_requests")) is int and counters["daily_requests"] >= len(slots)
                 and type(counters.get("daily_tokens")) is int
                 and counters["daily_tokens"] >= sum(slot["reservation"]["total"] for slot in slots),
                 "integrated_account_admission_refused")
    limits, reason = live.read_eligibility(path, {MODEL})
    live.require(reason is None and release.digest(path) == auth["eligibility_sha256"], "integrated_eligibility_changed")
    return limits


def decisions(work, observed, run_id, expiry, arm):
    live.require(re.fullmatch(r"[a-z0-9][a-z0-9-]{7,63}", run_id), "invalid_run_id")
    package, package_hash = read_package()
    qualified = observation.qualified_arms(observed)
    live.require(arm in qualified["qualified_arms"], "selected_verifier_arm_not_qualified")
    observation_auth = observation.verify_launch(observed, active=False)[4]
    approved = release.approval("integrated-release", adapter=VERSION, integrated_candidate_sha256=package_hash,
                                verifier_arm=arm, observation=qualified)
    path = work / "eligibility.json"
    slots = package["arm_plans"][arm]["slots"]
    scope = live.read_document(path)
    live.require((scope["organization"], scope["project"]) == (observation_auth["organization"], observation_auth["project"]),
                 "integrated_project_differs_from_qualified_verifier")
    auth = {"run_id": run_id, "expires_at": expiry, "organization": scope["organization"], "project": scope["project"],
            "eligibility_sha256": release.digest(path)}
    eligibility(path, auth, slots)
    execution = release.approval("integrated-execution", **auth, release_sha256=live.digest_object(approved),
                                 max_requests=10, max_tokens=package["arm_plans"][arm]["admission_ceiling_tokens"],
                                 max_retries=0, max_fallbacks=0)
    account = release.approval("integrated-eligibility", **auth)
    return approved, execution, account, slots, qualified["provider_fingerprint"]


def admission(ledger, slots):
    result = v2.v1.admission_precheck(ledger, slots, ledger.options)
    model_limit = ledger.limits[MODEL]
    observed = ledger.db.execute("SELECT observed_at, headers FROM rate_state WHERE model = ?", (MODEL,)).fetchone()
    headers = json.loads(observed[1]) if observed else {}
    for kind, limit, check in (("requests", "rpd", "model_requests_24h"), ("tokens", "tpm", "single_request_tpm")):
        value = number(headers.get(f"x-ratelimit-limit-{kind}"))
        if value is not None and value > 0:
            hard = min(value, model_limit[limit])
            maximum = ledger.scheduling_limit(hard) if limit == "rpd" else hard
            item = result["checks"][check]
            item.update(limit=maximum, ok=item["projected"] <= maximum)
    remaining = number(headers.get("x-ratelimit-remaining-requests"))
    reset = reset_seconds(headers.get("x-ratelimit-reset-requests"))
    if observed and remaining is not None and observed[0] + (86400 if reset is None else reset) > time():
        result["checks"]["observed_daily_requests_remaining"] = {"projected": len(slots), "limit": remaining,
                                                                 "ok": remaining >= len(slots)}
    if "otpm" in model_limit:
        maximum = max(slot["reservation"]["completion"] for slot in slots)
        result["checks"]["single_request_otpm"] = {"projected": maximum, "limit": model_limit["otpm"],
                                                   "ok": maximum <= model_limit["otpm"]}
    result["admitted"] = all(check["ok"] for check in result["checks"].values())
    live.require(result["admitted"], "integrated_whole_run_quota_admission_refused")
    return result


def launch(work, observed, run_id, expiry, arm, *, send=False):
    def verify():
        approved, auth, account, slots, fingerprint = decisions(work, observed, run_id, expiry, arm)
        authorities = release.trust()
        release.verify_approval(work, approved, authorities, "release_owner", "release_reviewer")
        release.verify_approval(work, auth, authorities, "execution_owner", "release_owner")
        release.verify_approval(work, account, authorities, "account_owner")
        return approved, auth, slots, fingerprint

    approved, auth, slots, fingerprint = verify()
    rows, manifest, config, options = inputs()
    eligible_path = work / "eligibility.json"
    limits = eligibility(eligible_path, auth, slots)
    directory = release.member(RUNS, run_id)
    live.require(not directory.exists(), "integrated_run_already_exists")
    with release.quota_ledger(limits, options) as ledger:
        result = admission(ledger, slots)
    if not send:
        return result
    credential = release.credential_for(live.read_document(eligible_path, auth["eligibility_sha256"]))

    with live.exclusive_run(v2.v1.QUOTA_DIR / "live.lock"):
        live.require(verify() == (approved, auth, slots, fingerprint), "integrated_launch_changed")
        with release.quota_ledger(limits, options) as ledger:
            admission(ledger, slots)
        directory.mkdir(parents=True, exist_ok=False)
        with scratch_directory(directory) as scratch:
            configure(scratch)
            with (release.quota_ledger(limits, options, directory / "quota-before-run.sqlite3") as ledger,
                  closing(httpx.HTTPTransport(retries=0, trust_env=False)) as transport):

                def dispatch(request):
                    live.require(verify() == (approved, auth, slots, fingerprint), "integrated_launch_changed")
                    request.headers["Authorization"] = f"Bearer {credential}"
                    response = transport.handle_request(request)
                    response.read()
                    for name in list(response.headers):
                        if name in observation.obs.SENSITIVE_HEADERS or credential in response.headers[name]:
                            del response.headers[name]
                    if observation.obs.redact_text(response.text, credential) != response.text:
                        response.close()
                        raise QuotaStop("Unexpected credential material in provider response.")
                    return response

                state = new_state(rows, release.verify_candidate(), arm, run_id, authorization=live.digest_object(auth))
                result = execute(directory, state, manifest, config, options, DispatchTransport(dispatch),
                                 ledger, slots, fingerprint)
    return {name: result[name] for name in ("status", "gate", "formal_acceptance")}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", choices=("prepare", "verify", "draft", "inspect", "run"))
    parser.add_argument("--work", type=Path)
    parser.add_argument("--observation-work", type=Path)
    parser.add_argument("--run-id")
    parser.add_argument("--expiry")
    parser.add_argument("--arm", choices=ARMS)
    args = parser.parse_args()
    try:
        if args.command != "run":
            release.offline_only()
        if args.command == "prepare":
            document = qualify_mock()
            tools.write_new(PACKAGE, document)
            result = {**document, "integrated_candidate_sha256": release.digest(PACKAGE)}
        elif args.command == "verify":
            document, checksum = read_package()
            result = {**document, "integrated_candidate_sha256": checksum}
        else:
            work, observed = release.public_path(args.work), release.public_path(args.observation_work)
            values = work, observed, args.run_id, args.expiry, args.arm
            if args.command == "draft":
                approved, execution, account, _, _ = decisions(*values)
                for decision in (approved, execution, account):
                    tools.write_new(work / f"{decision['action']}.draft.json", decision)
                result = {"integrated_execution_sha256": live.digest_object(execution)}
            else:
                result = launch(*values, send=args.command == "run")
        print(json.dumps(result, indent=2))
        return 3 if args.command == "run" and result["status"] != "sequence_completed" else 0
    except (AttributeError, OSError, ValueError, KeyError, TypeError, RuntimeError, EOFError, release.GetPassWarning) as exc:
        print(f"Integrated release refused: {exc if isinstance(exc, live.Refusal) else type(exc).__name__}")
        return 3


if __name__ == "__main__":
    raise SystemExit(main())

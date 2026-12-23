"""Run Kalai's versioned formal review evaluation through its HTTP endpoints."""

from __future__ import annotations

import argparse
import ast
import hashlib
import json
import os
import shutil
import sys
from collections import Counter
from contextlib import ExitStack
from datetime import datetime, timedelta, timezone
from pathlib import Path
from uuid import uuid4

from app.model_context import SERIALIZATION_VERSION
from scripts.review_eval import scoring_v5 as scoring
from scripts.review_eval.acceptance import assess_smoke_gate, smoke_case_checks, smoke_gate_blocker
from scripts.review_eval.quota import QuotaLedger, exclusive_run, read_eligibility
from scripts.review_eval.reporting import FAILURES, compatible, reports, result_key, save_json


BACKEND = Path(__file__).resolve().parents[1]
DEFAULT_CONFIG = BACKEND / "evaluation" / "ai_review_config.json"
ASSERTIONS = BACKEND / "evaluation" / "ai_review_assertions_v3.json"
PROVIDER_CODE = BACKEND / "app" / "ai_provider.py"
APPLICATION_FILES = (
    "ai_provider.py", "model_context.py", "config.py", "evaluations.py", "schemas.py", "evidence_validation.py", "evaluation_context.py",
    "adaptive_retrieval.py", "reference_retrieval.py", "reference_embeddings.py", "responsibility_evaluation.py",
    "evaluation_instrumentation.py", "intelligence.py", "main.py", "visual_grounding.py", "reports.py",
    "criterion_coverage.py", "text_grounding.py", "review_delivery.py",
)
QUOTA_DIR = BACKEND / "storage" / "ai-review-quota"
LOCAL_TOKENIZERS = {
    "openai/gpt-oss-120b": "gpt-oss-120b.json",
    "qwen/qwen3.8-27b": "qwen3.8-27b.json",
}
DEFAULT_SAFETY_BUFFER = 10
REPORT_TZ = timezone(timedelta(hours=5, minutes=30))
GAR01_COMPLETION_CANDIDATE = 2800
CAPABILITIES = [
    "The corpus is synthetic. Company-reference accuracy needs approved documents and reviewed labels.",
    "Visual quality is measured on five generated PNG fixtures. Photography, scanned media and video are outside this dataset.",
    "Behavioral memory has a paired fixture. Published organizational interpretations are exposed through separate discovery and guidance flows, so their effect on this formal review endpoint is unmeasured.",
    "Rubric percentages are benchmark mappings for Kalai's qualitative assessments. An unassessable criterion has no numerical score.",
    "Deterministic claims are bounded by the fixture assertions. Unresolved wording and unsupported visual domains require human adjudication.",
    "The formal task-bound general review is the evaluated route. The copywriting pilot, revisions and external integration endpoints have separate contracts.",
]


def safe_file(path: Path) -> Path:
    resolved = path.resolve()
    if any(part.casefold() == ".env" or part.casefold().startswith(".env.")
           for candidate in (path, resolved) for part in candidate.parts):
        raise ValueError("Use the requested nonsecret JSON file.")
    return resolved


def read_json(path: Path) -> dict:
    return json.loads(safe_file(path).read_text(encoding="utf-8"))


def digest(path: Path) -> str:
    return hashlib.sha256(safe_file(path).read_bytes()).hexdigest()


def validate(manifest: dict, config: dict) -> None:
    cases = manifest["cases"]
    by_id = {case["id"]: case for case in cases}
    distribution = Counter(case["category"] for case in cases)
    garment = manifest.get("suite") == "garment-validation-v1"
    if not garment and (len(cases) != 50 or len(by_id) != 50 or len(distribution) != 10 or set(distribution.values()) != {5}):
        raise ValueError("The initial manifest needs 50 unique original cases with five in each of ten categories.")
    for key, count in (("smoke", 5), ("consistency", 4 if garment else 10)):
        selected = manifest[key]
        if len(set(selected)) != count or len(selected) != count or not set(selected) <= by_id.keys():
            raise ValueError(f"The manifest needs {count} unique original case IDs for {key}.")
    variants = manifest["variants"]
    keys = {(case["id"], case["variant"]) for case in variants}
    if not garment and (len(keys) != len(variants) or {variant for _id, variant in keys} != {
        "absent", "limited", "irrelevant", "contradictory", "history",
    }):
        raise ValueError("The manifest needs each of the paired context and behavioral history variants.")
    for case in [*cases, *variants]:
        id = case["id"]
        for key in ("category", "tenant", "brand", "product", "task", "task_type", "subrole", "objective", "deliverable"):
            if not isinstance(case[key], str) or not case[key].strip():
                raise ValueError(f"Missing {key} label on {id}.")
        if case["work_type"] == "image":
            image = case["image"]
            if (case["submission"] is not None or image["format"] != "png"
                or (not garment and ((image["width"], image["height"]) != (300, 300)
                or image["shape"] not in {"circle", "square", "triangle"}
                or image["region"] not in {"top_left", "center", "bottom_right"}))):
                raise ValueError(f"Unsupported image fixture on {id}.")
        elif case["work_type"] != "text" or not case["submission"] or case["image"] is not None:
            raise ValueError(f"Missing supported text fixture on {id}.")
        if case["matching"] not in {"explicit", "title"}:
            raise ValueError(f"Unrecognized product match strategy on {id}.")
        allowed = {(row["id"], row["version"]) for row in case["references"]
                   if row["status"] == "approved" and row["scope"] == "current"}
        if not scoring.expected_pairs(case) <= allowed or len({row["id"] for row in case["references"]}) != len(case["references"]):
            raise ValueError(f"Reference expectations or IDs are inconsistent on {id}.")
        for key in ("findings", "mandatory_feedback", "forbidden_claims"):
            if not isinstance(case[key], list) or (not garment and key != "forbidden_claims" and not case[key]):
                raise ValueError(f"Missing rules for {key} on {id}.")
            for rule in case[key]:
                if not rule["label"] or not rule["any_of"] or any(not isinstance(term, str) or not term.strip() for term in rule["any_of"]):
                    raise ValueError(f"Empty rule on {id}.")
                if rule["section"] not in {"positive", "issue", "action", "visual", "visible-output"}:
                    raise ValueError(f"Unknown rule section on {id}.")
        expected = case["expected_assessments"]
        score_range = case["expected_rubric_score_range"]
        numeric = [scoring.ASSESSMENT_SCORES[value] for value in expected
                   if scoring.ASSESSMENT_SCORES[value] is not None]
        if not expected or score_range != ([min(numeric), max(numeric)] if numeric else None):
            raise ValueError(f"Rubric range does not match the labeled assessments on {id}.")
        if case["expected_insufficient_behavior"] not in (
            "sufficient", "missing_submission_information", "missing_authoritative_knowledge", "ambiguous",
            "conflicting_requirements", "stale_reference", "unavailable_reference",
        ):
            raise ValueError(f"Unknown sufficiency label on {id}.")
        if case.get("variant"):
            base = by_id[id]
            if not base.get("context_group") or any(case[key] != base[key] for key in (
                "tenant", "brand", "product", "task", "task_type", "subrole", "submission", "work_type", "objective",
            )):
                raise ValueError(f"Context variant changes a controlled input on {id}.")
    if config["concurrency"] != 1:
        raise ValueError("The in-process runner supports one concurrent case.")
    limits = config["quota"]
    for key in (
        "max_calls_per_window", "max_tokens_per_window", "backoff_seconds", "max_wait_seconds",
        "text_completion_cap", "vision_input_reservation", "prompt_token_overhead",
        "input_bytes_per_token", "estimated_primary_input_tokens",
        "estimated_semantic_input_tokens", "estimated_primary_output_tokens", "estimated_semantic_output_tokens",
    ):
        if type(limits[key]) is not int or limits[key] <= 0:
            raise ValueError(f"Quota option {key} must be a positive integer.")
    if type(limits["max_retries"]) is not int or not 0 <= limits["max_retries"] <= 4:
        raise ValueError("max_retries must be within 0–4.")
    if not isinstance(limits["tokenizer_files"], dict):
        raise ValueError("tokenizer_files must map model identifiers to local JSON files.")
    buffer_percent(limits.get("safety_buffer_percent", DEFAULT_SAFETY_BUFFER))
    classification = config["classification"]
    if not 0 <= classification["partial_pass"] < classification["pass"] <= 100:
        raise ValueError("The partial-pass and pass cutoffs must be ascending percentages.")


def pending(case: dict, trial: int, repeated: bool, smoke: bool) -> dict:
    return {
        "case": case, "trial": trial, "consistency": repeated, "smoke": smoke, "reason": "Pending execution.",
        "evaluation": {
            "classification": "PENDING", "score": None, "metrics": dict.fromkeys(scoring.WEIGHTS),
            "critical": [], "root_causes": [], "human_validation": [], "model_review_completed": False,
        },
        "retryable": True,
    }


def build_plan(args, manifest: dict, previous: dict | None) -> list[dict]:
    by_id = {case["id"]: case for case in manifest["cases"]}
    smoke_ids = set(manifest["smoke"])
    repeat_ids = set(manifest["consistency"])
    plan = {}

    def include(case, trial=1, repeated=False, smoke=False):
        row = pending(case, trial, repeated, smoke)
        key = result_key(row)
        if key in plan:
            plan[key]["consistency"] |= repeated
        else:
            plan[key] = row

    if args.mode == "retest":
        if args.case not in smoke_ids:
            raise ValueError("Select an original smoke case for isolated retesting.")
        include(by_id[args.case], smoke=True)
        return list(plan.values())

    for id in manifest["smoke"]:
        if args.mode in {"smoke", "full"} or not args.offline:
            include(by_id[id], smoke=True)
    if args.mode == "smoke":
        return list(plan.values())
    if args.mode in {"case", "text", "image", "diagnostic"}:
        if not manifest.get("suite"):
            raise ValueError("Use a garment configuration for this selection.")
        if args.mode == "case":
            if args.case not in by_id:
                raise ValueError(f"Unknown case {args.case!r}.")
            selected_ids = [args.case]
        elif args.mode == "diagnostic":
            selected_ids = manifest["diagnostic"]
        else:
            selected_ids = [case["id"] for case in manifest["cases"] if case["work_type"] == args.mode]
        for id in selected_ids:
            include(by_id[id])
        return list(plan.values())
    if args.mode == "failed":
        failures = [row for row in previous["results"] if row["evaluation"]["classification"] in (
            *FAILURES, "OFFLINE ERROR",
        )]
        if not failures:
            raise ValueError("The selected prior run has no failed cases.")
        variants = {(row["id"], row["variant"]): row for row in manifest["variants"]}
        for row in failures:
            id, trial, variant = result_key(row)
            include(by_id[id] if variant == "original" else variants[(id, variant)], trial)
    if args.mode in {"full", "category", "consistency", "context"}:
        selected = {
            "full": lambda case: True,
            "category": lambda case: case["category"] == args.category,
            "consistency": lambda case: case["id"] in repeat_ids,
            "context": lambda case: bool(case.get("context_group")),
        }[args.mode]
        for case in manifest["cases"]:
            id = case["id"]
            if not selected(case):
                continue
            repeated = args.mode in {"full", "consistency"} and id in repeat_ids
            include(case, repeated=repeated, smoke=id in smoke_ids and args.mode == "full")
            if repeated:
                for trial in (2, 3):
                    include(case, trial, repeated=True)
        if args.mode == "category" and not any(case["category"] == args.category for case in manifest["cases"]):
            raise ValueError(f"Unknown category {args.category!r}. Choose from {', '.join(sorted({row['category'] for row in by_id.values()}))}.")
    if args.mode in {"full", "context"}:
        for case in manifest["variants"]:
            include(case)
    return list(plan.values())


def estimate(rows: list[dict], quota: dict) -> dict:
    count = len(rows)
    images = sum(row["case"]["work_type"] == "image" for row in rows)
    primary = count * (quota["estimated_primary_input_tokens"] + quota["estimated_primary_output_tokens"])
    primary += images * quota["vision_input_reservation"]
    semantic = count * (quota["estimated_semantic_input_tokens"] + quota["estimated_semantic_output_tokens"])
    return {
        "cases": count, "text_cases": count - images, "image_cases": images,
        "calls_min": count, "calls_max": count * 2,
        "attempt_ceiling_with_retries": count * 2 * (1 + quota["max_retries"]),
        "tokens_min": primary, "tokens_max": primary + semantic,
        "method": "One primary completion and up to one optional same-provider evidence verification per case. Estimates use configured token assumptions and exclude retries.",
    }


def models_from_process() -> dict:
    return {
        "text": os.getenv("GROQ_MODEL", "llama-3.3-70b-versatile"),
        "image": os.getenv("GROQ_VISION_MODEL", "qwen/qwen3.8-27b"),
    }


def prompt_fingerprints() -> dict[str, str]:
    source = PROVIDER_CODE.read_text(encoding="utf-8")
    nodes = ast.parse(source).body
    constants = {
        node.targets[0].id: ast.get_source_segment(source, node)
        for node in nodes if isinstance(node, ast.Assign) and isinstance(node.targets[0], ast.Name)
    }
    methods = {
        method.name: ast.get_source_segment(source, method)
        for node in nodes if isinstance(node, ast.ClassDef) and node.name in {"GroqProvider", "GroqVisionProvider"}
        for method in node.body if isinstance(method, ast.FunctionDef)
    }
    def fingerprint(text: str) -> str:
        return hashlib.sha256(text.encode("utf-8")).hexdigest()

    exact_span_rule = constants["_EXACT_SPAN_RULE"]
    action_rule = constants["_REVIEW_ACTION_RULE"]
    return {
        "primary_text_source_sha256": fingerprint(methods["review"] + exact_span_rule + action_rule),
        "primary_image_source_sha256": fingerprint(methods["review_image"] + action_rule + constants["_VISUAL_EVIDENCE_RULE"]),
        "semantic_verification_source_sha256": fingerprint(constants["SEMANTIC_VERIFICATION_PROMPT"]
                                                            + constants["_TEXT_SEMANTIC_RULE"] + exact_span_rule),
        "semantic_schema_source_sha256": digest(BACKEND / "app" / "evidence_validation.py"),
    }


def implementation_fingerprints() -> dict:
    root = BACKEND / "scripts" / "review_eval"
    return {
        "application_implementation_sha256": dict((name, digest(BACKEND / "app" / name)) for name in APPLICATION_FILES),
        "evaluation_implementation_sha256": dict((name, digest(root / name)) for name in (
            "scoring_v6.py", "scoring_v5.py", "scoring_v4.py", "visual_v4.py", "scoring_v3.py", "claims.py", "visual.py", "scoring.py",
            "scoring_v1.py", "pipeline.py", "quota.py", "acceptance.py",
        )),
        "runner_implementation_sha256": digest(Path(__file__)),
        "assertion_dataset_sha256": digest(ASSERTIONS),
        "serialization_version": SERIALIZATION_VERSION,
        "semantic_verification_enabled": os.getenv("SEMANTIC_EVIDENCE_VERIFICATION_ENABLED", "true").strip().lower()
        in {"1", "true", "yes", "on"},
    }


def selected_evaluator(args):
    if getattr(args, "evaluator", "v5") == "v7":
        from scripts.review_eval import scoring_v7
        return scoring_v7
    if getattr(args, "evaluator", "v5") == "v6":
        from scripts.review_eval import scoring_v6
        return scoring_v6
    return scoring


def run_metadata(args, manifest, dataset, config, config_hash):
    now = datetime.now(REPORT_TZ)
    evaluator = selected_evaluator(args)
    candidate = {}
    if getattr(args, "strict_one_attempt", False):
        from scripts.review_eval import strict_candidate

        candidate.update(dispatch_policy=strict_candidate.POLICY,
                         dispatch_implementation_sha256=digest(Path(strict_candidate.__file__)))
    if getattr(args, "evaluator", "v5") == "v7":
        candidate["evaluator_activation"] = "offline_candidate"
    if getattr(args, "integrated_candidate", False):
        from scripts.review_eval import integrated_candidate

        candidate.update(integrated_adapter=integrated_candidate.VERSION,
                         integrated_adapter_sha256=digest(Path(integrated_candidate.__file__)))
    return {
        "id": now.strftime("%Y%m%dT%H%M%S%f%z"), "started_at": now.isoformat(),
        "source": "offline" if args.offline else "live", "mode": args.mode,
        "dataset_version": manifest["version"], "dataset_sha256": digest(dataset),
        "assertion_dataset_version": manifest["assertions"]["version"],
        "dataset_cases": len(manifest["cases"]), "config_sha256": config_hash,
        "scoring_sha256": digest(Path(evaluator.__file__)), "targets": config["targets"],
        "evaluator_version": evaluator.VERSION, "prompt_fingerprints": prompt_fingerprints(),
        "provider_prompt_code_sha256": digest(PROVIDER_CODE),
        "models": models_from_process(), "free_plan_attested": False,
        **suite_fingerprints(manifest),
        **implementation_fingerprints(),
        **candidate,
    }


def suite_fingerprints(manifest: dict) -> dict:
    if not manifest.get("suite"):
        return {}
    root = BACKEND / "scripts" / "review_eval"
    return {
        "suite": manifest["suite"], "bundle_sha256": manifest["bundle_sha256"],
        "suite_implementation_sha256": {name: digest(root / name) for name in
                                        ("garment.py", "garment_assets.py", "garment_score.py", "garment_report.py")},
    }


def configure_application(scratch: Path, api_key: str) -> None:
    # Set these before importing any app module. Neither app startup provisioning
    # nor the configured workspace database and secret files participate.
    os.environ.update(
        PYTHON_DOTENV_DISABLED="1", ENVIRONMENT="test", DATABASE_URL="sqlite:///:memory:",
        SECRET_KEY=uuid4().hex + uuid4().hex, STORAGE_BACKEND="local",
        STORAGE_PATH=str(scratch / "uploads"), HF_HUB_OFFLINE="1",
        GROQ_API_KEY=api_key,
    )


def persist(path, state):
    save_json(path / "checkpoint.json", state)


def mark_pending(rows, reason):
    for row in rows:
        if row["retryable"] and "actual" not in row:
            row["reason"] = reason


def smoke_case_verified(evaluation: dict, actual: dict) -> bool:
    return all(smoke_case_checks(evaluation, actual).values())


def smoke_verified(rows, target=85) -> bool:
    return assess_smoke_gate(rows, target)["passed"]


def fitted_models(state: dict, rows: list[dict]) -> set[str]:
    return {state["run"]["models"][row["case"]["work_type"]] for row in rows}


def scoped_rows(rows: list[dict], through: str) -> list[dict]:
    if through == "full":
        return rows
    smoke = [row for row in rows if row["smoke"]]
    return smoke[:1] if through == "first-smoke" else smoke


def case_quota(run: dict, row: dict, quota: dict) -> dict:
    case = row["case"]
    if (run.get("gar01_completion_candidate") and row["smoke"] and row["trial"] == 1
            and case["id"] == "GAR-01" and case.get("variant", "original") == "original"):
        return {**quota, "formal_text_primary_completion_cap": GAR01_COMPLETION_CANDIDATE}
    return quota


def application_groq_key() -> str:
    from dotenv.main import DotEnv

    # Use the app's dotenv location without importing its other settings.
    key = ""
    try:
        source = DotEnv(BACKEND / ".env", interpolate=False, verbose=False, encoding="utf-8")
        for name, value in source.parse():
            if name == "GROQ_API_KEY":
                key = value or ""
    except (OSError, UnicodeError):
        return ""
    return key.strip()


def live_gate(args, models: set[str]) -> tuple[dict | None, str, list[str]]:
    attestation = safe_file(args.eligibility) if args.eligibility else None
    limits, reason = read_eligibility(attestation, models)
    blockers = [reason] if reason else []
    api_key = os.environ.get("GROQ_API_KEY", "").strip()
    if not api_key:
        if args.use_app_dotenv and limits is not None:
            api_key = application_groq_key()
        if not api_key:
            blockers.append(
                "Application dotenv credential lookup requires a valid Free-plan attestation."
                if args.use_app_dotenv and limits is None
                else "GROQ_API_KEY is unavailable from the enabled credential sources."
            )
    return limits, api_key, blockers


def buffer_percent(value: int) -> int:
    if type(value) is not int or not 0 <= value < 100:
        raise ValueError("The quota safety buffer must be a whole percentage from 0 to 99.")
    return value


def effective_quota(options: dict, models: set[str], buffer_override: int | None = None) -> dict:
    configured = options["tokenizer_files"]
    tokenizers = {}
    for model in sorted(models):
        if model in configured:
            path = safe_file(BACKEND / configured[model])
            if not path.is_file():
                raise ValueError(f"Local tokenizer JSON for {model} is missing.")
        elif model in LOCAL_TOKENIZERS:
            path = safe_file(BACKEND / "storage" / "ai-review-tokenizers" / LOCAL_TOKENIZERS[model])
            if not path.is_file():
                continue
        else:
            continue
        tokenizers[model] = str(path)
    buffer = options.get("safety_buffer_percent", DEFAULT_SAFETY_BUFFER) if buffer_override is None else buffer_override
    return {**options, "safety_buffer_percent": buffer_percent(buffer), "tokenizer_files": tokenizers}


def exceeds_hard_limit(call: dict) -> bool:
    rejection = call.get("quota_rejection")
    if not rejection:
        return False
    if rejection["source"] == "groq":
        return True
    if call.get("token_counting_method") != "model_tokenizer_with_framing_allowance":
        return False
    allowance = call["prompt_framing_allowance"] if rejection["metric"] != "otpm" else 0
    return rejection["reserved_tokens"] - allowance > rejection["verified_limit"]


def execute(path, state, args, manifest, config) -> None:
    require_candidate_scope(state["run"], args)
    if state["run"].get("dispatch_policy"):
        return execute_one_attempt(path, state, args, manifest, config)
    rows = state["results"]
    through = getattr(args, "through", "full")
    selected = scoped_rows(rows, through)
    todo = [row for row in selected if row["retryable"]]
    if not todo:
        return
    offline = state["run"]["source"] == "offline"
    state["blockers"] = []
    if not offline and any(row["smoke"] and row["evaluation"]["classification"] == "CRITICAL FAIL" for row in rows):
        state["blockers"].append("The checkpoint contains a critical smoke failure.")
        mark_pending(rows, state["blockers"][-1])
        persist(path, state)
        return
    models = fitted_models(state, todo)
    quota = effective_quota(config["quota"], models, args.quota_safety_buffer_percent)
    state["run"]["quota_policy"] = {
        **state["run"].get("quota_policy", {}),
        "safety_buffer_percent": quota["safety_buffer_percent"],
        "model_tokenizers": sorted(quota["tokenizer_files"]),
    }
    limits, api_key = None, "offline-fixture-token"
    if not offline:
        limits, api_key, state["blockers"] = live_gate(args, models)
        if state["blockers"]:
            mark_pending(rows, " ".join(state["blockers"]))
            persist(path, state)
            return
        state["run"]["free_plan_attested"] = True
        state["run"]["quota_policy"]["verified_model_limits"] = limits
    scratch = path / ("scratch-" + uuid4().hex)
    scratch.mkdir()
    configure_application(scratch, api_key)
    from scripts.review_eval.pipeline import execute_case

    execution_options = {}
    evaluator = selected_evaluator(args)
    score_case = evaluator.score_case
    if manifest.get("suite"):
        from scripts.review_eval import garment, garment_score

        execution_options["seed"] = garment.seed_case
        def score_case(*args, **kwargs):
            return garment_score.score_case(*args, evaluator=evaluator, **kwargs)
    with ExitStack() as stack:
        try:
            ledger = None
            if not offline:
                stack.enter_context(exclusive_run(QUOTA_DIR / "live.lock"))
                ledger = QuotaLedger(QUOTA_DIR / "limits.sqlite3", limits, quota)
                stack.callback(ledger.close)
            for row in todo:
                if not offline and not row["smoke"] and not state["run"].get("smoke_report_verified"):
                    gate = assess_smoke_gate(rows, config["targets"]["overall_score"])
                    if not gate["passed"]:
                        state["blockers"].append(smoke_gate_blocker(gate))
                        mark_pending(rows, state["blockers"][-1])
                        break
                    smoke_report = reports(path, state)
                    if not smoke_verified(smoke_report["results"], config["targets"]["overall_score"]):
                        raise RuntimeError("The generated reports did not include all five live smoke results.")
                    state["run"]["smoke_report_verified"] = True
                    persist(path, state)
                    print("Five live smoke results and their reports verified.", flush=True)
                case_path = scratch / ("case-" + uuid4().hex)
                case_path.mkdir()
                try:
                    actual = execute_case(row["case"], manifest, case_path, case_quota(state["run"], row, quota),
                                          ledger, **execution_options)
                except KeyboardInterrupt:
                    state["blockers"].append("Execution was interrupted. Resume this checkpoint to retry the unfinished case.")
                    mark_pending(rows, state["blockers"][-1])
                    break
                if "actual" in row:
                    row.setdefault("prior_attempts", []).append(row["actual"])
                evaluation = score_case(row["case"], actual, manifest, config["classification"], live=not offline)
                statuses = [item["status"] for call in actual["provider_trace"] for item in call["attempts"]]
                model_unavailable = not offline and any(status in (401, 403, 404) for status in statuses)
                reason = actual.get("interrupted")
                if model_unavailable:
                    reason = "Groq returned an authorization or model-availability error."
                oversized = actual.get("quota_status") == "request_exceeds_model_limit"
                size_decidable = any(exceeds_hard_limit(call) for call in actual["provider_trace"])
                retryable = not offline and (
                    evaluation["classification"] == "BLOCKED"
                    or (row["smoke"] and evaluation["classification"] != "CRITICAL FAIL"
                        and not smoke_case_verified(evaluation, actual))
                ) and not evaluation["model_review_completed"] and not (oversized and size_decidable and not row["smoke"])
                row.update(actual=actual, evaluation=evaluation, retryable=retryable, reason=reason)
                persist(path, state)
                print(f"{row['case']['id']} trial {row['trial']} {row['case'].get('variant', 'original')}: {evaluation['classification']}", flush=True)
                if oversized and size_decidable and evaluation["classification"] != "CRITICAL FAIL":
                    continue
                if reason or (not offline and evaluation["classification"] == "CRITICAL FAIL"):
                    state["blockers"].append(reason or "A smoke case produced a critical failure.")
                    mark_pending(rows, state["blockers"][-1])
                    break
            if not offline and (state["run"]["mode"] == "smoke" or through == "smoke") and not state["blockers"]:
                gate = assess_smoke_gate(rows, config["targets"]["overall_score"])
                if not gate["passed"]:
                    state["blockers"].append(smoke_gate_blocker(gate))
            if (not offline and through == "first-smoke" and not state["blockers"]
                and not smoke_case_verified(selected[0]["evaluation"], selected[0].get("actual", {}))):
                state["blockers"].append("The first smoke case did not meet the response, scoring, rubric and usage checks.")
        finally:
            persist(path, state)
            if scratch.resolve().parent == path.resolve() and scratch.name.startswith("scratch-"):
                shutil.rmtree(scratch)


def compare_payload(path: Path, header: dict) -> dict:
    payload = read_json(path)
    if not compatible(payload["run"], header) or any(payload["run"].get(key) != header.get(key) for key in
            ("dispatch_policy", "dispatch_implementation_sha256", "evaluator_activation",
             "integrated_adapter", "integrated_adapter_sha256")):
        raise ValueError("Baseline uses a different dataset, prompt version, scoring code or execution source.")
    return payload


def re_evaluate(source: Path, output: Path, manifest: dict, config: dict, dataset: Path, *, evaluator=scoring) -> None:
    archive = read_json(source)
    run = archive["run"]
    if run["source"] != "live" or run["dataset_sha256"] != digest(dataset):
        raise ValueError("Select a saved live results JSON for the configured dataset.")
    rows = []
    for row in archive["results"]:
        if "actual" not in row:
            continue
        corrected = evaluator.score_case(row["case"], row["actual"], manifest, config["classification"], live=True)
        missed_findings = {(item["section"], item["label"]) for item in row["evaluation"].get("matching_findings", [])
                           if not item["matched"]}
        if any(item.get("match_source") == "affirmed_exact_span_and_reference" and item["matched"]
               and (item["section"], item["label"]) in missed_findings for item in corrected["matching_findings"]):
            corrected["failure_types"] = sorted(set(corrected["failure_types"]) | {"evaluation_scoring_defect"})
        rows.append({"case": row["case"]["id"], "trial": row["trial"], "variant": row["case"].get("variant", "original"),
                     "saved_evaluation": row["evaluation"], "re_evaluation": corrected})
    target = safe_file(output)
    with target.open("x", encoding="utf-8") as handle:
        json.dump({"source": "re_evaluated", "new_groq_calls": 0, "source_run": run["id"],
                   "dataset_version": run["dataset_version"], "evaluator_version": evaluator.VERSION,
                   "models": run["models"], "results": rows}, handle, indent=2, ensure_ascii=False, allow_nan=False)
        handle.write("\n")
    print(f"Re-evaluated {len(rows)} saved executions. Results: {target}", flush=True)


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config", type=Path, default=DEFAULT_CONFIG)
    parser.add_argument("--eligibility", type=Path, help="Nonsecret Groq Console Free-plan verification")
    parser.add_argument(
        "--use-app-dotenv", action="store_true",
        help="Use the app's dotenv key when the process key is absent and Free-plan verification passes",
    )
    parser.add_argument("--quota-safety-buffer-percent", type=int, help="Headroom for routine quota scheduling")
    parser.add_argument("--offline", action="store_true", help="Use the offline transport fixture, with zero Groq requests")
    parser.add_argument("--strict-one-attempt", action="store_true", help="Use the offline durable one-attempt candidate")
    parser.add_argument("--integrated-candidate", action="store_true", help="Qualify the GAR smoke adapter offline")
    parser.add_argument("--evaluator", choices=("v5", "v6", "v7"), default="v5",
                        help="Select the evaluator. v7 requires explicit offline mode.")
    parser.add_argument("--prepare-only", action="store_true", help="Write a new checkpoint and reports without inference")
    parser.add_argument("--baseline-run", type=Path, action="append", help="Link a prior run directory as provenance")
    sub = parser.add_subparsers(dest="mode", required=True)
    for mode in ("validate", "smoke", "full", "consistency", "context", "text", "image", "diagnostic"):
        sub.add_parser(mode)
    sub.add_parser("case").add_argument("case")
    sub.add_parser("category").add_argument("category")
    sub.add_parser("retest", help="Prepare or execute an isolated original smoke case").add_argument("case")
    sub.add_parser("failed").add_argument("previous", type=Path)
    offline_replay = sub.add_parser("re-evaluate", help="Score archived live responses using the current evaluator")
    offline_replay.add_argument("archive", type=Path)
    offline_replay.add_argument("output", type=Path)
    for mode in ("resume", "report", "compare"):
        sub.add_parser(mode).add_argument("run", type=Path)
    sub.choices["compare"].add_argument("previous", type=Path)
    sub.choices["resume"].add_argument(
        "--through", choices=("first-smoke", "smoke", "full"), default="full",
        help="Stop after the first smoke case, all smoke cases, or the full checkpoint",
    )
    args = parser.parse_args(argv)
    if (args.strict_one_attempt or args.evaluator == "v7") and (not args.offline or args.use_app_dotenv):
        parser.error("The one-attempt and v7 candidates require --offline and disallow application dotenv.")
    if args.integrated_candidate and (not args.strict_one_attempt or args.evaluator != "v7"
                                      or args.mode not in {"smoke", "resume", "report", "compare"}):
        parser.error("The integrated candidate requires offline smoke, strict one-attempt dispatch and evaluator v7.")
    if args.evaluator == "v6" and not (args.prepare_only or args.mode == "re-evaluate"
                                       or (args.offline and args.mode not in {"resume", "report", "compare"})):
        parser.error("Evaluator v6 is limited to offline scoring and prepare-only runs.")
    try:
        if args.mode in {"resume", "report", "compare"}:
            if args.prepare_only or args.baseline_run is not None:
                raise ValueError("--prepare-only and --baseline-run apply to new runs.")
            path = safe_file(args.run)
            if not (path / "checkpoint.json").is_file():
                raise ValueError("The specified run directory has no checkpoint.json.")
            with exclusive_run(path / ".run.lock"):
                state = read_json(path / "checkpoint.json")
                if args.mode in {"report", "compare"}:
                    require_candidate_scope(state["run"], args)
                    if state["run"].get("evaluator_version") != selected_evaluator(args).VERSION:
                        raise ValueError("This archive uses another evaluator version. Use its original reporting code or re-evaluate to a separate file.")
                    if state["run"].get("evaluator_activation") or state["run"].get("dispatch_policy"):
                        verify_checkpoint_state(state, args)
                    if state["run"].get("dispatch_policy"):
                        from scripts.review_eval.strict_candidate import Journal

                        state = Journal(path, state).state()
                    baseline = compare_payload(args.previous, state["run"]) if args.mode == "compare" else None
                    if baseline is not None and baseline["run"]["id"] == state["run"]["id"]:
                        raise ValueError("Select a different compatible run for comparison.")
                    reports(path, state, baseline)
                    print(f"Reports: {path}")
                    return 0
                return run_resume(path, state, args)

        config = read_json(args.config)
        config_hash = digest(args.config)
        dataset = safe_file(BACKEND / config["dataset"])
        manifest = load_manifest(dataset, config, args)
        validate(manifest, config)
        if args.mode == "validate":
            print(json.dumps({
                "version": manifest["version"], "sha256": digest(dataset),
                "categories": Counter(case["category"] for case in manifest["cases"]),
                "originals": len(manifest["cases"]), "smoke": len(manifest["smoke"]),
                "consistency": len(manifest["consistency"]), "variants": len(manifest["variants"]),
            }, indent=2))
            return 0
        if args.mode == "re-evaluate":
            if manifest.get("suite"):
                raise ValueError("Use report with a garment checkpoint. Archive rescoring targets the original V4 fixtures.")
            re_evaluate(args.archive, args.output, manifest, config, dataset, evaluator=selected_evaluator(args))
            return 0
        header = run_metadata(args, manifest, dataset, config, config_hash)
        models = set(header["models"].values())
        options = effective_quota(config["quota"], models, args.quota_safety_buffer_percent)
        header["quota_policy"] = {"safety_buffer_percent": options["safety_buffer_percent"],
                                  "model_tokenizers": sorted(options["tokenizer_files"]),
                                  "configured_quota": config["quota"]}
        estimate_options = config["quota"]
        if header.get("dispatch_policy"):
            header["quota_policy"]["effective_max_retries"] = 0
            estimate_options = {**estimate_options, "max_retries": 0}
        if args.integrated_candidate:
            from scripts.review_eval import integrated_candidate

            header["quota_policy"]["text_tokenizer_sha256"] = digest(
                Path(options["tokenizer_files"][integrated_candidate.MODEL]))
            estimate_options.update(estimated_primary_output_tokens=integrated_candidate.PRIMARY_COMPLETION,
                                    estimated_semantic_output_tokens=integrated_candidate.VERIFIER_COMPLETION)
        if args.eligibility and (args.prepare_only or (args.offline and manifest.get("suite"))):
            limits, reason = read_eligibility(safe_file(args.eligibility), models)
            if reason:
                raise ValueError(reason)
            header["quota_policy"]["preflight_verified_model_limits"] = limits
        if args.baseline_run is not None:
            baselines = [read_json(path / "checkpoint.json")["run"] for path in args.baseline_run]
            if any(baseline.get(key) != header[key] for baseline in baselines
                   for key in ("dataset_sha256", "models")):
                raise ValueError("A linked baseline must use the same fixture dataset and models.")
            header["linked_baselines"] = [{
                "id": baseline["id"], "source": baseline["source"],
                "evaluator_version": baseline.get("evaluator_version", "legacy-v1"),
                "serialization_version": baseline.get("serialization_version", "legacy-json"),
                "provider_prompt_code_sha256": baseline.get("provider_prompt_code_sha256"),
            } for baseline in baselines]
        previous = compare_payload(args.previous, header) if args.mode == "failed" else None
        rows = build_plan(args, manifest, previous)
        capabilities = CAPABILITIES
        if manifest.get("suite"):
            from scripts.review_eval.garment import CAPABILITIES as garment_capabilities

            capabilities = garment_capabilities
        state = {"run": header, "estimate": estimate(rows, estimate_options), "results": rows,
                 "blockers": [], "capabilities": capabilities}
        if args.integrated_candidate:
            from scripts.review_eval.integrated_candidate import require_plan

            require_plan(state)
        path = safe_file(BACKEND / config["reports"] / header["id"])
        path.mkdir(parents=True, exist_ok=False)
        if header.get("dispatch_policy"):
            from scripts.review_eval.strict_candidate import Journal

            Journal(path, state, create=True)
        save_json(path / "estimate.json", state["estimate"])
        persist(path, state)
        print(f"Run directory: {path}", flush=True)
        print(json.dumps(state["estimate"], ensure_ascii=False), flush=True)
        with exclusive_run(path / ".run.lock"):
            if args.prepare_only:
                state["blockers"] = ["Prepared for a separately authorized execution."]
                mark_pending(rows, state["blockers"][0])
                persist(path, state)
                reports(path, state, previous)
                return 0
            return finish(path, state, args, manifest, config, previous)
    except (OSError, ValueError, KeyError, TypeError, RuntimeError) as exc:
        print(f"Evaluation could not continue: {exc}", file=sys.stderr)
        return 2


def require_candidate_scope(run, args):
    from scripts.review_eval import integrated_candidate, strict_candidate

    strict = run.get("dispatch_policy")
    selected_strict = getattr(args, "strict_one_attempt", False)
    candidate = (run.get("evaluator_activation") or run.get("evaluator_version") == "kalai-review-evaluator-v7"
                 or getattr(args, "evaluator", "v5") == "v7")
    if bool(strict) != selected_strict or (strict and strict != strict_candidate.POLICY):
        raise ValueError("Select the checkpoint's original dispatch policy.")
    if (strict or candidate) and (run["source"] != "offline" or not args.offline or args.use_app_dotenv):
        raise ValueError("Candidate checkpoints require explicit offline mode and no application dotenv.")
    if strict and run.get("dispatch_implementation_sha256") != digest(Path(strict_candidate.__file__)):
        raise ValueError("The dispatch implementation changed. Prepare a new offline checkpoint.")
    if candidate and (run.get("evaluator_activation") != "offline_candidate"
                      or getattr(args, "evaluator", "v5") != "v7"):
        raise ValueError("Select the checkpoint's original evaluator candidate.")
    adapter = run.get("integrated_adapter")
    if bool(adapter) != getattr(args, "integrated_candidate", False) or (adapter and (
            adapter != integrated_candidate.VERSION or run.get("integrated_adapter_sha256") !=
            digest(Path(integrated_candidate.__file__)))):
        raise ValueError("Select the checkpoint's original integrated adapter and implementation.")


def verify_checkpoint_state(state, args):
    require_candidate_scope(state["run"], args)
    config = read_json(args.config)
    dataset = safe_file(BACKEND / config["dataset"])
    manifest = load_manifest(dataset, config, args)
    validate(manifest, config)
    old = state["run"]
    if (old.get("provider_prompt_code_sha256") != digest(PROVIDER_CODE)
        or old.get("prompt_fingerprints") != prompt_fingerprints()):
        raise ValueError("The checkpoint uses a different or unrecorded prompt version. Prepare a new linked run.")
    if (old["config_sha256"] != digest(args.config) or old["dataset_sha256"] != digest(dataset)
        or old["models"] != models_from_process() or old["evaluator_version"] != selected_evaluator(args).VERSION
        or old["scoring_sha256"] != digest(Path(selected_evaluator(args).__file__))):
        raise ValueError("Resume requires the original config, dataset, process models and scoring code. Regenerate reports or start a fresh run.")
    if any(old.get(key) != value for key, value in
           {**implementation_fingerprints(), **suite_fingerprints(manifest)}.items()):
        raise ValueError("Application or evaluation implementation changed. Prepare a new linked run.")
    if args.offline and old["source"] != "offline":
        raise ValueError("A live checkpoint cannot be resumed with the offline fixture.")
    if old.get("integrated_adapter"):
        from scripts.review_eval.integrated_candidate import MODEL

        options = effective_quota(config["quota"], {MODEL}, getattr(args, "quota_safety_buffer_percent", None))
        tokenizer = options["tokenizer_files"].get(MODEL)
        if (tokenizer is None or old["quota_policy"]["text_tokenizer_sha256"] != digest(Path(tokenizer))
                or old["quota_policy"]["safety_buffer_percent"] != options["safety_buffer_percent"]):
            raise ValueError("Select the checkpoint's original tokenizer and quota policy.")
    return manifest, config


def run_resume(path, state, args):
    manifest, config = verify_checkpoint_state(state, args)
    return finish(path, state, args, manifest, config)


def execute_one_attempt(path, state, args, manifest, config):
    import httpx
    from scripts.review_eval import integrated_candidate
    from scripts.review_eval.strict_candidate import Journal

    journal = Journal(path, state)
    stored = journal.state()
    state.clear()
    state.update(stored)
    integrated = bool(state["run"].get("integrated_adapter"))
    if integrated:
        integrated_candidate.require_plan(state)
    journal.recover(state)
    selected = scoped_rows(state["results"], getattr(args, "through", "full"))
    todo = [row for row in selected if journal.can_run(row)]
    refused = any(row.get("reason", "") and "Automatic replay is prohibited" in row["reason"] for row in selected)
    state["blockers"] = ["An earlier attempt is ineligible for automatic replay."] if refused else []
    if not todo:
        journal.commit(state)
        persist(path, state)
        return
    quota = effective_quota(config["quota"], fitted_models(state, todo), args.quota_safety_buffer_percent)
    quota["max_retries"] = 0
    scratch = path / ("scratch-" + uuid4().hex)
    scratch.mkdir()
    configure_application(scratch, "offline-fixture-token")
    from scripts.review_eval import pipeline

    options = {}
    scorer = selected_evaluator(args)
    score_case = scorer.score_case
    if manifest.get("suite"):
        from scripts.review_eval import garment, garment_score

        options["seed"] = garment.seed_case
        def score_case(*values, **kwargs):
            return garment_score.score_case(*values, evaluator=scorer, **kwargs)
    try:
        for row in todo:
            case_path = scratch / uuid4().hex
            case_path.mkdir()
            case_options = case_quota(state["run"], row, quota)
            transport = httpx.MockTransport(pipeline.offline_response)
            response = (integrated_candidate.bind_transport(journal, state, row, case_options, transport)
                        if integrated else journal.transport(state, row, case_options, transport))
            actual = pipeline.execute_case(row["case"], manifest, case_path, case_options,
                                           fixture_response=response, **options)
            attempts = journal.attempts(row)
            actual["dispatch_attempts"] = attempts
            interrupted = bool(actual.get("interrupted"))
            touched = any(item["disposition"] != "undispatched" for item in attempts)
            reason = ("Prior inference may have been consumed. Automatic replay is prohibited." if touched
                      else "Interrupted before dispatch. The case is eligible for explicit offline resume.") if interrupted else None
            evaluation = score_case(row["case"], actual, manifest, config["classification"], live=False)
            row.update(actual=actual, evaluation=evaluation, retryable=interrupted and not touched, reason=reason)
            if reason:
                state["blockers"].append(reason)
            journal.commit(state)
            persist(path, state)
            if interrupted:
                break
    finally:
        if scratch.resolve().parent == path.resolve():
            shutil.rmtree(scratch)


def load_manifest(dataset: Path, config: dict, args) -> dict:
    if config.get("suite") == "garment-validation-v1":
        from scripts.review_eval.garment import load

        if args.use_app_dotenv:
            raise ValueError("The garment runner uses process credentials. Disable application dotenv lookup.")
        return load(dataset)
    manifest = read_json(dataset)
    manifest["assertions"] = read_json(ASSERTIONS)
    return manifest


def finish(path, state, args, manifest, config, previous=None):
    report = None
    try:
        execute(path, state, args, manifest, config)
    finally:
        report = reports(path, state, previous)
        if state["run"].get("evaluator_activation") == "offline_candidate":
            save_json(path / "candidate-gate.json", {
                "evaluator_version": state["run"]["evaluator_version"], "scoring_sha256": state["run"]["scoring_sha256"],
                "mode": "offline_simulation", "qualifying_live_rows": 0,
                "gate": assess_smoke_gate(state["results"], config["targets"]["overall_score"]),
            })
        print(f"Reports: {path}", flush=True)
    selected = scoped_rows(report["results"], getattr(args, "through", "full"))
    if state["run"]["mode"] == "retest" and state["run"]["source"] == "live" and (
        len(selected) != 1 or not smoke_case_verified(selected[0]["evaluation"], selected[0].get("actual", {}))
    ):
        return 2
    if state["blockers"] or any(row["evaluation"]["classification"] in {
        "BLOCKED", "PENDING", "ADJUDICATION REQUIRED", "OFFLINE ERROR", "CRITICAL FAIL",
    } for row in selected):
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

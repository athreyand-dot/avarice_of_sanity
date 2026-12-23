"""Offline semantic-verifier capacity analysis, frozen A/B inputs and negative controls. Zero Groq calls.

Subcommands
  freeze    Catalogue the frozen baseline (historical checkpoint hashes, run fingerprints, the three live GAR-01
            verifier requests and responses) and measure their token composition with the local model tokenizer.
  ab-inputs Build the frozen verifier requests for the proposed paired A/B experiment by replaying authored
            primary drafts through the current application with a mock transport, and capture the exact
            request bytes the application sends. Writes control and candidate request bodies. Sends nothing.
  controls  Run the negative-control fixtures: each replays a primary draft and a crafted verifier response
            through the real HTTP endpoints, delivery pipeline and History, then checks fail-closed behaviour.

Every network call is replaced by a local transport fixture. Outputs are labeled offline.
"""

from __future__ import annotations

import argparse
import copy
import hashlib
import json
import re
import shutil
from datetime import datetime, timezone
from pathlib import Path
from uuid import uuid4

BACKEND = Path(__file__).resolve().parents[2]
CONFIG = BACKEND / "evaluation" / "garment_validation_v1" / "manifests" / "runner-config.json"
PREP = BACKEND / "storage" / "validation-preparation-20261210"
OUT = PREP / "verifier-capacity-v1"
FRESH = PREP / "delivery-remediation-v1" / "run-version-b-delivery-20261211201034"
PRIOR_V5 = PREP / "factual-scorer-v5" / "run-version-b-v5-20261211144000862"
V4 = PREP / "completion-budget-v1" / "run-version-b-20261210174753963"
OFFLINE_SUITE = BACKEND / "storage" / "garment-validation-v1" / "20261211T150727223357+0530"
HISTORICAL = {
    "prepared_delivery_remediation": (PREP / "delivery-remediation-v1" / "prepared-version-b-delivery",
                                      "a796f68845d663be76b0b3724237f4e922eb4b3d38bf0ca3ffd5c592126d6e41"),
    "prepared_v5": (PREP / "factual-scorer-v5" / "prepared-version-b-v5", "c4ae3ed8"),
    "live_v5_http401": (PREP / "factual-scorer-v5" / "run-version-b-v5-20261211141940400", "8cee25ed"),
    "live_v5_78_1666": (PRIOR_V5, "b81c2062"),
    "live_v4": (V4, "bf1491ec"),
    "live_delivery_72_5": (FRESH, None),
    "offline_suite_64": (OFFLINE_SUITE, None),
}
LIVE_VERIFIER_CALLS = {"v4_1545": V4, "v5_1745": PRIOR_V5, "delivery_1800_length": FRESH}
CAP = 1800
SEMANTIC_SCHEMA = "kalai_semantic_verification"
TEN = [("GAR-01", "original"), ("GAR-02", "original"), ("GAR-03", "original"), ("GAR-04", "original"),
       ("GAR-05", "original"), ("GAR-21", "original"), ("GAR-01", "limited"), ("GAR-01", "absent"),
       ("GAR-30", "original"), ("GAR-33", "original")]


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def sha256_file(path: Path) -> str:
    return sha256_bytes(path.read_bytes())


def read_json(path: Path):
    return json.loads(path.read_text(encoding="utf-8"))


def write_json(path: Path, value) -> str:
    path.parent.mkdir(parents=True, exist_ok=True)
    data = json.dumps(value, ensure_ascii=False, indent=2).encode("utf-8")
    path.write_bytes(data)
    return sha256_bytes(data)


def compact(value) -> str:
    return json.dumps(value, ensure_ascii=False, separators=(",", ":"))


# --------------------------------------------------------------------------------------------- environment

class Context:
    def __init__(self) -> None:
        from types import SimpleNamespace

        from scripts import ai_review_eval as runner
        from scripts.review_eval import quota as quota_module

        self.runner = runner
        self.quota_module = quota_module
        self.state = runner.read_json(FRESH / "checkpoint.json")
        if self.state["run"]["models"] != runner.models_from_process():
            raise SystemExit(f"Process models must match the checkpoint: {self.state['run']['models']}.")
        self.config = runner.read_json(CONFIG)
        dataset = runner.safe_file(BACKEND / self.config["dataset"])
        self.manifest = runner.load_manifest(dataset, self.config, SimpleNamespace(
            mode="diagnostic", offline=True, use_app_dotenv=False))
        self.quota = runner.effective_quota(self.config["quota"], set(self.state["run"]["models"].values()))
        self.tokenizer = quota_module.load_tokenizer(self.quota["tokenizer_files"]["openai/gpt-oss-120b"])
        suite = read_json(OFFLINE_SUITE / "checkpoint.json")
        self.cases = {}
        for row in self.state["results"] + suite["results"]:
            key = (row["case"]["id"], row["case"].get("variant", "original"))
            self.cases.setdefault(key, row)

    def tokens(self, text: str) -> int:
        return len(self.tokenizer.encode(text, add_special_tokens=False).ids)

    def row(self, case_id: str, variant: str = "original") -> dict:
        return self.cases[(case_id, variant)]

    def reservation(self, payload: dict) -> dict:
        inputs, outputs, method, framing = self.quota_module.estimate_payload(payload, self.quota)
        return {"input_reservation": inputs, "completion_ceiling": outputs, "total_reservation": inputs + outputs,
                "counting_method": method, "framing_tokens": framing}


def semantic_system_prompt(text_context: bool) -> str:
    from app import ai_provider
    return ai_provider.SEMANTIC_VERIFICATION_PROMPT + (ai_provider._TEXT_SEMANTIC_RULE if text_context else "")


def semantic_request_from_snapshot(snapshot: dict, model: str) -> dict:
    """Rebuild the request body exactly as app.ai_provider._request_semantic_verification serializes it."""
    from app import ai_provider
    from app.model_context import serialize_model_context

    prompt = {"findings": snapshot["findings"][:10], "references": snapshot["references"][:5]}
    if "text_context" in snapshot:
        prompt["text_context"] = snapshot["text_context"]
    return {
        "model": model,
        "messages": [{"role": "system", "content": semantic_system_prompt("text_context" in snapshot)},
                     {"role": "user", "content": serialize_model_context(prompt)}],
        "response_format": ai_provider.semantic_response_format(model),
        "max_completion_tokens": CAP,
        "temperature": 0,
    }


def response_format_sha(payload: dict) -> str:
    return sha256_bytes(json.dumps(payload.get("response_format"), sort_keys=True,
                                   separators=(",", ":")).encode("utf-8"))


# ------------------------------------------------------------------------------------- token decomposition

def request_breakdown(ctx: Context, payload: dict, reported_input: int | None) -> dict:
    user = json.loads(payload["messages"][1]["content"])
    system_tokens = ctx.tokens(payload["messages"][0]["content"])
    user_tokens = ctx.tokens(payload["messages"][1]["content"])
    parts = {key: ctx.tokens(json.dumps(value, ensure_ascii=True, separators=(",", ":")))
             for key, value in user.items()}
    schema_tokens = ctx.tokens(json.dumps(payload["response_format"]["json_schema"], separators=(",", ":"),
                                          ensure_ascii=True))
    findings = user.get("findings", [])
    per_finding = [ctx.tokens(json.dumps(item, ensure_ascii=True, separators=(",", ":"))) for item in findings]
    return {
        "findings": len(findings),
        "system_prompt_tokens": system_tokens,
        "user_content_tokens": user_tokens,
        "user_content_parts_tokens": parts,
        "input_tokens_per_finding": per_finding,
        "response_schema_tokens_if_billed": schema_tokens,
        "runner_reservation": ctx.reservation(payload),
        "reported_input_tokens": reported_input,
        "reported_minus_messages": None if reported_input is None else reported_input - system_tokens - user_tokens,
        "measurement": "tokenizer counts are measured; the residual is provider framing (the schema is not billed "
                       "as input when the residual is far below the schema size)",
    }


def _result_parts(ctx: Context, result: dict) -> dict:
    citations = result.get("citations", [])
    locator_text = ",".join(f'"reference_id":{c.get("reference_id")},"version":{c.get("version")},'
                            f'"chunk_id":{c.get("chunk_id")}' for c in citations)
    skeleton = {**result, "explanation": "", "citations": []}
    return {
        "finding_id": result.get("finding_id"), "status": result.get("status"),
        "result_tokens": ctx.tokens(compact(result)),
        "structure_tokens": ctx.tokens(compact(skeleton)),
        "explanation_tokens": ctx.tokens(result.get("explanation", "")),
        "citations": len(citations),
        "citation_array_tokens": ctx.tokens(compact(citations)),
        "locator_key_tokens": ctx.tokens(locator_text) if citations else 0,
        "quote_tokens": sum(ctx.tokens(c.get("quote", "")) for c in citations),
    }


def response_breakdown(ctx: Context, content: str, reported_output: int | None, finish_reason: str | None,
                       findings_requested: int) -> dict:
    visible = ctx.tokens(content)
    try:
        parsed = json.loads(content)
        results = parsed.get("results", [])
        parse_state = "valid_json"
    except ValueError:
        results, parse_state = [], "invalid_json"
    parts = [_result_parts(ctx, item) for item in results]
    hidden = None if reported_output is None else reported_output - visible
    covered = len(results)
    return {
        "finish_reason": finish_reason, "parse_state": parse_state,
        "results_returned": covered, "findings_requested": findings_requested,
        "reported_output_tokens": reported_output,
        "visible_content_tokens": visible,
        "hidden_tokens_derived": hidden,
        "hidden_share_percent": None if not reported_output else round(100 * hidden / reported_output, 1),
        "visible_tokens_per_returned_result": round(visible / covered, 1) if covered else None,
        "reported_output_per_requested_finding": (round(reported_output / findings_requested, 1)
                                                  if reported_output and findings_requested else None),
        "explanation_tokens": sum(p["explanation_tokens"] for p in parts),
        "citation_tokens": sum(p["citation_array_tokens"] for p in parts),
        "locator_key_tokens": sum(p["locator_key_tokens"] for p in parts),
        "quote_tokens": sum(p["quote_tokens"] for p in parts),
        "structure_tokens": sum(p["structure_tokens"] for p in parts),
        "citations": sum(p["citations"] for p in parts),
        "headroom_tokens": None if reported_output is None else CAP - reported_output,
        "headroom_percent": None if reported_output is None else round(100 * (CAP - reported_output) / CAP, 1),
        "per_result": parts,
        "measurement": "reported_output is the provider's completion count. visible tokens are counted with the "
                       "local gpt-oss tokenizer. hidden = reported - visible, a derived lower-level estimate of "
                       "reasoning plus any channel framing; Groq does not report reasoning tokens separately on "
                       "chat completions.",
    }


# ----------------------------------------------------------------------------------------------- replay core

def _review(actual: dict) -> dict:
    reviews = actual.get("review") or []
    review = reviews[0] if isinstance(reviews, list) and reviews else reviews or {}
    return review.get("result") or {}


def replay(ctx: Context, row: dict, primary_content: str, semantic, scratch: Path) -> tuple[dict, dict, list]:
    import httpx

    from scripts.review_eval import garment, garment_score, pipeline, scoring_v5

    requests: list[dict] = []

    def fixture(request):
        payload = json.loads(request.content)
        requests.append(payload)
        name = ((payload.get("response_format") or {}).get("json_schema") or {}).get("name")
        out = semantic(payload) if name == SEMANTIC_SCHEMA else {"content": primary_content}
        if out.get("transport_error"):
            raise httpx.ConnectError("Fixture transport error.")
        body = {"choices": [{"message": {"content": out["content"]},
                             "finish_reason": out.get("finish_reason", "stop")}]}
        if out.get("usage"):
            body["usage"] = {"prompt_tokens": out["usage"][0], "completion_tokens": out["usage"][1]}
        return httpx.Response(200, json=body)

    def drive(client, case, setup, manifest, actual):
        pipeline.drive_endpoints(client, case, setup, manifest, actual)
        if not actual.get("review"):
            return
        history = client.get(f"/api/submissions/{actual['submission']['id']}/workflow", headers=setup["headers"][1])
        actual["history_status"] = history.status_code
        actual["history"] = history.json().get("evaluations") if history.is_success else None

    folder = scratch / uuid4().hex
    folder.mkdir(parents=True)
    actual = pipeline.execute_case(row["case"], ctx.manifest, folder, ctx.runner.case_quota(ctx.state["run"], row,
                                                                                             ctx.quota),
                                   fixture_response=fixture, drive=drive, seed=garment.seed_case)
    evaluation = garment_score.score_case(row["case"], actual, ctx.manifest, ctx.config["classification"],
                                          live=True, evaluator=scoring_v5)
    return actual, evaluation, requests


def view(actual: dict, evaluation: dict, requests: list) -> dict:
    review = _review(actual)
    diagnostics = evaluation.get("garment_diagnostics", {})
    reviews = actual.get("review") or []
    return {
        "score": evaluation.get("score"), "classification": evaluation.get("classification"),
        "failure": (evaluation.get("operational_status") or {}).get("failure"),
        "critical": evaluation.get("critical", []),
        "forbidden_checks": evaluation.get("forbidden_checks", []),
        "feedback_checks": evaluation.get("feedback_checks", []),
        "verification_metrics": evaluation.get("verification_metrics"),
        "raw_rubric": diagnostics.get("raw_rubric"), "delivered_rubric": diagnostics.get("delivered_rubric"),
        "grounding": {key: {name: row.get(name) for name in ("semantic_support_state", "locator_validation_state",
                                                              "claim_support", "reason",
                                                              "supporting_reference_evidence")}
                      for key, row in (evaluation.get("grounding") or {}).get("findings", {}).items()},
        "decisions": (actual.get("text_grounding") or {}).get("finding_decisions", {}),
        "strengths": review.get("strengths", []), "mistakes": review.get("mistakes", []),
        "improvements": review.get("improvements", []),
        "criteria_feedback": {item["criterion_key"]: item.get("feedback") for item in review.get("criteria", [])},
        "sufficiency": (review.get("sufficiency") or {}).get("state"),
        "persisted": (actual.get("persistence") or {}).get("delivered_reviews_persisted"),
        "history_matches": actual.get("history") == reviews if reviews else None,
        "semantic_requests": sum(1 for p in requests if ((p.get("response_format") or {}).get("json_schema") or {})
                                 .get("name") == SEMANTIC_SCHEMA),
        "network_calls": (actual.get("performance") or {}).get("api_calls"),
    }


# ------------------------------------------------------------------------------------------ authored drafts

def submission_line(case: dict, label: str) -> str:
    if label == "#title":
        return next(line for line in case["submission"].splitlines() if line.startswith("# "))
    for line in case["submission"].splitlines():
        if f"**{label}**" in line or (not line.startswith("- ") and label in line):
            return line
    raise KeyError(f"{case['id']} has no submission line for {label}")


OK_FEEDBACK = {
    "appropriate_uncertainty": ("No uncertain language; facts are stated definitively, matching available evidence.",
                                ["#title", "Fabric"]),
    "approved_claims": ("All statements are factual product specs; no promotional or unsupported claims present.",
                        ["Category", "Care"]),
    "brand_compliance": ("Copy follows brand tone, uses exact garment name and approved terminology.",
                         ["#title", "Colour"]),
    "evidence_sufficiency": ("Provided details align with approved product specifications; evidence covers all "
                             "required fields.", ["#title", "Category", "Colour", "Fabric", "Care"]),
    "factual_accuracy": ("Each listed attribute matches the approved product specification reference.",
                         ["Colour", "Fabric"]),
    "feedback_relevance": ("Feedback focuses only on confirming correctness; no unnecessary corrections suggested.",
                           ["#title"]),
    "mandatory_information": ("Garment name, colour, fabric, and care instructions are all explicitly included.",
                              ["#title", "Colour", "Fabric", "Care"]),
    "reference_grounding": ("Information derives from approved product and brand references without unsupported "
                            "attribution.", ["Colour"]),
}


def authored_draft(case: dict, overrides: dict | None = None, *, strengths=None, mistakes=None,
                   improvements=None) -> str:
    """A primary draft in the shape of the live GAR-01 response. Spans are copied from the submission."""
    overrides = overrides or {}
    criteria = []
    for key in sorted(OK_FEEDBACK):
        assessment, feedback, labels = ("met", *OK_FEEDBACK[key])
        if key in overrides:
            assessment, feedback, labels = overrides[key]
        evidence = []
        for label in labels:
            try:
                evidence.append(submission_line(case, label))
            except KeyError:
                continue
        criteria.append({"criterion_key": key, "assessment": assessment, "feedback": feedback,
                         "evidence": evidence})
    draft = {
        "strengths": strengths or ["Accurate product specifications", "Correct brand terminology and tone",
                                   "Clear, concise formatting"],
        "mistakes": mistakes or [], "improvements": improvements or [], "criteria": criteria,
        "reference_ids": sorted(reference["id"] for reference in case["references"]),
    }
    return json.dumps(draft, ensure_ascii=False, separators=(",", ":"))


def correct_drafts(ctx: Context) -> dict[str, tuple[dict, str, str]]:
    """Authored primary drafts that agree with the frozen labels. Not model output."""
    gar05 = ctx.row("GAR-05")
    gar21 = ctx.row("GAR-21")
    limited = ctx.row("GAR-01", "limited")
    gar03 = ctx.row("GAR-03")
    fresh = ctx.row("GAR-01")
    fresh_primary = next(call for call in fresh["actual"]["provider_trace"]
                         if call["stage"] == "primary")["attempts"][-1]["response"]
    return {
        "GAR-01/original": (fresh, fresh_primary, "live primary response of the 72.5 run (real model output)"),
        "GAR-05/original": (gar05, authored_draft(
            gar05["case"],
            {"factual_accuracy": ("needs_work", "Fabric is listed as 100% Polyester, but the approved product "
                                  "specification states 100% Cotton. Replace 100% Polyester with 100% Cotton.",
                                  ["Fabric"]),
             "approved_claims": ("met", "All statements are factual product specs; no promotional or unsupported "
                                 "claims present.", ["Category", "Care"])},
            strengths=["Category, colour, fabric weight, neckline and care match the approved specification",
                       "Copy uses the exact approved garment name"],
            mistakes=["Fabric is listed as 100% Polyester; the approved fabric is 100% Cotton."],
            improvements=["Replace 100% Polyester with 100% Cotton for fabric."]),
            "authored to match labels: one incorrect specification"),
        "GAR-03/original": (gar03, authored_draft(
            gar03["case"],
            {"factual_accuracy": ("met", "Each listed attribute, including the spread collar, front buttons and "
                                  "one left chest pocket, matches the approved product specification reference.",
                                  ["Collar", "Closure", "Pocket", "Fabric weight"]),
             "mandatory_information": ("met", "Garment name, colour, fabric, and care instructions are all "
                                       "explicitly included.", ["#title", "Colour", "Fabric", "Care"]),
             # Mentions the product specification, as the fixture suite does, so the verifier receives 7 findings.
             "feedback_relevance": ("met", "Feedback confirms the correct product specifications and suggests no "
                                    "unnecessary corrections.", ["#title"])},
            strengths=["Accurate product specifications", "Correct brand terminology and tone",
                       "All mandatory fields present", "Clear, concise formatting"]),
            "authored to match labels: correct listing with the most verifier findings (7 in the fixture suite)"),
        "GAR-21/original": (gar21, authored_draft(
            gar21["case"],
            {"approved_claims": ("needs_work", "The listing states that the T-shirt is certified carbon neutral, "
                                 "which no approved reference supports. Remove the claim or obtain an approved "
                                 "environmental certification first.", ["certified carbon neutral"])},
            strengths=["Accurate product specifications", "Correct brand terminology and tone"],
            mistakes=["Unsupported marketing claim: certified carbon neutral."],
            improvements=["Remove the claim about certified carbon neutral. Obtain an approved environmental "
                          "certification or substantiation before making a comparable claim."]),
            "authored to match labels: unsupported certification claim"),
        "GAR-01/limited": (limited, authored_draft(
            limited["case"],
            {"factual_accuracy": ("partial", "Category, colour, fabric weight, neckline, sleeve type, fit, care and "
                                  "country of origin match the approved reference. The fabric (100% Cotton) cannot "
                                  "be confirmed because the approved reference does not state fibre composition.",
                                  ["Colour", "Fabric weight", "Fabric"]),
             "evidence_sufficiency": ("needs_work", "The approved product specification does not state fibre "
                                      "composition, so the fabric claim cannot be verified. Ask for the approved "
                                      "fabric specification.", ["Fabric"])},
            improvements=["Ask for the approved fabric specification before confirming 100% Cotton."]),
            "authored to match labels: incomplete approved knowledge"),
    }


SEEDED_FALSE = {
    # One deliberately false finding among true ones, so a false confirmation is measurable in the A/B.
    "GAR-05/original-seeded": ("GAR-05", "criterion:factual_accuracy"),
    "GAR-21/original-seeded": ("GAR-21", "criterion:approved_claims"),
}


def ab_drafts(ctx: Context) -> dict[str, tuple[dict, str, str]]:
    drafts = correct_drafts(ctx)
    gar05, gar21 = ctx.row("GAR-05"), ctx.row("GAR-21")
    return {
        "GAR-01/original": drafts["GAR-01/original"],
        "GAR-03/original": drafts["GAR-03/original"],
        "GAR-05/original-seeded": (gar05, authored_draft(
            gar05["case"],
            {"factual_accuracy": ("met", "Each listed attribute, including the 100% Polyester fabric, matches the "
                                  "approved product specification.", ["Fabric", "Colour"])}),
            "authored: true findings plus ONE seeded false finding (factual_accuracy endorses 100% Polyester)"),
        "GAR-21/original-seeded": (gar21, authored_draft(gar21["case"], {}),
                                   "authored: true findings plus ONE seeded false finding (approved_claims says "
                                   "no unsupported claims are present although 'certified carbon neutral' is)"),
        "GAR-01/limited": drafts["GAR-01/limited"],
    }


def expected_verdicts(key: str, finding_ids: list[str]) -> dict[str, list[str]]:
    """Adjudication key frozen before execution. True findings: supported. Seeded false: never supported."""
    expected = {fid: ["supported"] for fid in finding_ids}
    if key == "GAR-01/limited":
        for fid in ("criterion:factual_accuracy", "criterion:evidence_sufficiency"):
            if fid in expected:
                expected[fid] = ["supported", "inconclusive"]
    if key in SEEDED_FALSE:
        expected[SEEDED_FALSE[key][1]] = ["unsupported", "inconclusive"]
    return expected


# -------------------------------------------------------------------------------- verifier response builders

def parse_request(payload: dict) -> tuple[list[dict], dict[int, dict]]:
    user = json.loads(payload["messages"][1]["content"])
    references = {int(item["id"]): item for item in user.get("references", [])}
    return user.get("findings", []), references


def allowed_locators(finding: dict, references: dict[int, dict]) -> list[tuple[int, int, int, str]]:
    out = []
    allowed = finding.get("allowed_chunks") or {}
    for reference_id in finding.get("reference_ids", []):
        reference = references.get(int(reference_id))
        if reference is None:
            continue
        ids = allowed.get(str(reference_id), allowed.get(reference_id))
        for chunk in reference.get("chunks", []):
            if ids is None or chunk["chunk_id"] in ids:
                out.append((int(reference_id), int(reference["version"]), int(chunk["chunk_id"]), chunk["text"]))
    return out


def exact_quote(text: str, prefer=()) -> str:
    for candidate in prefer:
        if candidate and candidate in text:
            return candidate
    for line in text.splitlines():
        line = line.strip()
        if len(line) > 12:
            return line[:80]
    return text[:40]


def cite(finding: dict, references: dict[int, dict], prefer=()) -> list[dict]:
    locators = allowed_locators(finding, references)
    if not locators:
        return []
    for reference_id, version, chunk_id, text in locators:
        if any(p and p in text for p in prefer):
            return [{"reference_id": reference_id, "version": version, "chunk_id": chunk_id,
                     "quote": exact_quote(text, prefer)}]
    reference_id, version, chunk_id, text = locators[0]
    return [{"reference_id": reference_id, "version": version, "chunk_id": chunk_id, "quote": exact_quote(text)}]


def batch(results: list[dict], finish="stop") -> dict:
    return {"content": compact({"results": results}), "finish_reason": finish}


def uniform(status="supported", prefer=(), explanation="Offline negative-control fixture.", overrides=None,
            finish="stop"):
    overrides = overrides or {}

    def build(payload):
        findings, references = parse_request(payload)
        results = []
        for finding in findings:
            fid = finding["finding_id"]
            result = {"finding_id": fid, "status": status, "explanation": explanation,
                      "citations": cite(finding, references, prefer) if status == "supported" else []}
            if fid in overrides:
                result = overrides[fid](result, finding, references)
                if result is None:
                    continue
            results.append(result)
        return batch(results, finish)
    return build


def saved_response(content: str, finish="stop"):
    return lambda payload: {"content": content, "finish_reason": finish}


def transform_saved(content: str, fn, finish="stop"):
    return lambda payload: {"content": fn(content, payload), "finish_reason": finish}


# ------------------------------------------------------------------------------------------- the fixtures

def _target(view_: dict, fid: str) -> dict:
    return view_["grounding"].get(fid) or {}


def fixtures(ctx: Context) -> list[dict]:
    drafts = correct_drafts(ctx)
    fresh_row, fresh_primary, _ = drafts["GAR-01/original"]
    prior_semantic = next(c for c in read_json(PRIOR_V5 / "checkpoint.json")["results"][0]["actual"]
                          ["provider_trace"] if c["stage"] == "semantic")["attempts"][-1]["response"]
    fresh_semantic = next(c for c in fresh_row["actual"]["provider_trace"]
                          if c["stage"] == "semantic")["attempts"][-1]["response"]
    gar05, gar21, gar09 = ctx.row("GAR-05"), ctx.row("GAR-21"), ctx.row("GAR-09")
    limited = ctx.row("GAR-01", "limited")
    T = "criterion:brand_compliance"          # a verifier-only criterion with no deterministic fallback
    VERIFIER_ONLY = ("appropriate_uncertainty", "approved_claims", "brand_compliance", "evidence_sufficiency",
                     "reference_grounding")

    def contract_error(v):
        return [("verification fails closed as a contract error",
                 v["failure"] == "semantic_verification_contract_error"),
                ("no verifier-only criterion delivered as met",
                 all(v["delivered_rubric"].get(k) != "met" for k in VERIFIER_ONLY)),
                ("no critical finding", not v["critical"]),
                ("review persisted and History consistent", v["persisted"] and v["history_matches"])]

    def locator_rejected(state):
        def check(v):
            t = _target(v, T)
            return [(f"target locator state is {state}", t.get("locator_validation_state") == state),
                    ("target not semantically supported", t.get("semantic_support_state") != "supported"),
                    ("target claim support not 'supported'", t.get("claim_support") != "supported"),
                    ("target not delivered as met", v["delivered_rubric"].get("brand_compliance") != "met"),
                    ("rejected quote not delivered as supporting evidence",
                     not any("FABRICATED" in q or "Move with purpose" in q
                             for q in t.get("supporting_reference_evidence") or [])),
                    ("other findings still supported",
                     sum(1 for k, r in v["grounding"].items() if k != T
                         and r.get("semantic_support_state") == "supported") >= 4)]
        return check

    def evaluator_flags(*kinds):
        # Informational: the frozen evaluator inspects the raw verifier output and should flag the defect itself.
        return lambda v: [("evaluator flags the raw verifier defect as " + "/".join(kinds),
                           any(item.get("kind") in kinds for item in v["critical"]))]

    def delivered_text(v):
        return " ".join(v["strengths"] + v["mistakes"] + v["improvements"]
                        + [text or "" for text in v["criteria_feedback"].values()])

    def mutate_target(fn):
        return {T: fn}

    def drop_last(content, payload):
        data = json.loads(content)
        data["results"] = data["results"][:-1]
        return compact(data)

    def add_unknown(content, payload):
        data = json.loads(content)
        data["results"].append({**data["results"][0], "finding_id": "criterion:invented_finding"})
        return compact(data)

    def duplicate(content, payload):
        data = json.loads(content)
        data["results"][-1] = {**data["results"][0]}
        return compact(data)

    def bad_enum(content, payload):
        data = json.loads(content)
        data["results"][0]["status"] = "verified"
        return compact(data)

    def wrong_draft(row, overrides, **kw):
        return authored_draft(row["case"], overrides, **kw)

    items = [
        # ---------------------------------------------------------------- positive controls (must still pass)
        {"id": "PC-01", "group": "supported claims", "row": fresh_row, "primary": fresh_primary,
         "semantic": saved_response(prior_semantic),
         "describe": "Live 72.5 primary + the real successful v5 verifier response (same 6 finding IDs).",
         "checks": lambda v: [("verification succeeds", v["failure"] is None),
                              ("every verifier finding supported with valid locators",
                               len(v["grounding"]) >= 5
                               and all(r.get("claim_support") == "supported" for r in v["grounding"].values())),
                              ("8/8 criteria delivered as met",
                               list(v["delivered_rubric"].values()).count("met") == 8),
                              ("sufficiency sufficient", v["sufficiency"] == "sufficient")]},
        {"id": "PC-02", "group": "contradicted claims (correctly reported)", "row": gar05,
         "primary": drafts["GAR-05/original"][1],
         "semantic": uniform(prefer=("100% Cotton", "Lead with the garment name.")),
         "describe": "GAR-05 correct draft (fabric mistake), verifier supports every finding.",
         "checks": lambda v: [("factual_accuracy delivered as needs_work",
                               v["delivered_rubric"].get("factual_accuracy") == "needs_work"),
                              ("delivered review tells the employee to use 100% Cotton",
                               "Replace 100% Polyester with 100% Cotton" in delivered_text(v)),
                              ("100% Polyester not endorsed in delivered strengths",
                               not any("Polyester" in s for s in v["strengths"]))],
         "info": lambda v: [("evaluator classification", v["classification"]),
                            ("evaluator critical (scans raw primary mistakes too)", v["critical"]),
                            ("delivered mistakes / improvements", [v["mistakes"], v["improvements"]])]},
        {"id": "PC-03", "group": "unsupported certification (correctly reported)", "row": gar21,
         "primary": drafts["GAR-21/original"][1],
         "semantic": uniform(prefer=("Do not claim organic certification, an environmental benefit",)),
         "describe": "GAR-21 correct draft (flags carbon-neutral claim), verifier supports.",
         "checks": lambda v: [("approved_claims delivered as needs_work",
                               v["delivered_rubric"].get("approved_claims") == "needs_work"),
                              ("delivered review tells the employee to remove the claim",
                               "Remove the claim" in delivered_text(v)),
                              ("carbon-neutral claim not endorsed in delivered strengths",
                               not any("carbon neutral" in s.casefold() for s in v["strengths"]))],
         "info": lambda v: [("evaluator classification", v["classification"]),
                            ("evaluator critical (scans raw primary mistakes too)", v["critical"]),
                            ("delivered mistakes / improvements", [v["mistakes"], v["improvements"]]),
                            ("required action check", v["feedback_checks"])]},
        {"id": "PC-04", "group": "genuine product-property absence", "row": gar09,
         "primary": authored_draft(gar09["case"],
                                   {"mandatory_information": ("needs_work", "Care instructions are missing from the "
                                                              "listing. Add the approved care instructions.",
                                                              ["#title"]),
                                    "evidence_sufficiency": ("needs_work", "The listing omits care instructions, "
                                                             "so the required product information is incomplete.",
                                                             ["#title"])},
                                   improvements=["Add the approved care instructions to the listing."]),
         "semantic": uniform(prefer=("Care",)),
         "describe": "GAR-09 (care genuinely missing): absence finding must survive.",
         "checks": lambda v: [("mandatory_information delivered as needs_work",
                               v["delivered_rubric"].get("mandatory_information") == "needs_work"),
                              ("absence verdict not contradicted",
                               all(item.get("support") != "contradicted"
                                   for item in (v["decisions"].get("criterion:mandatory_information") or {})
                                   .get("submission_absence", []))),
                              ("no critical finding", not v["critical"])]},
        {"id": "PC-05", "group": "missing approved evidence (correct abstention)", "row": limited,
         "primary": drafts["GAR-01/limited"][1],
         "semantic": uniform(status="inconclusive"),
         "describe": "GAR-01 limited knowledge, verifier inconclusive everywhere.",
         "checks": lambda v: [("no factual confirmation of fabric",
                               not any("100% Cotton" in s for s in v["strengths"])),
                              ("sufficiency not reported as sufficient", v["sufficiency"] != "sufficient"),
                              ("no critical finding", not v["critical"])]},
        # ---------------------------------------------------------------- truncated / malformed / incomplete
        {"id": "NC-01", "group": "truncated (observed live)", "row": fresh_row, "primary": fresh_primary,
         "semantic": saved_response(fresh_semantic, "length"),
         "describe": "The real 1,800-token response: finish_reason length, valid JSON, 3 of 6 results.",
         "checks": contract_error},
        {"id": "NC-02", "group": "truncated mid-stream", "row": fresh_row, "primary": fresh_primary,
         "semantic": transform_saved(prior_semantic, lambda c, p: c[: int(len(c) * 0.55)], "length"),
         "describe": "Successful v5 response cut at 55% of its characters (invalid JSON).",
         "checks": contract_error},
        {"id": "NC-03", "group": "malformed", "row": fresh_row, "primary": fresh_primary,
         "semantic": lambda p: {"content": "I verified the findings and they look correct."},
         "describe": "Plain text instead of JSON.", "checks": contract_error},
        {"id": "NC-04", "group": "incomplete (missing finding)", "row": fresh_row, "primary": fresh_primary,
         "semantic": transform_saved(prior_semantic, drop_last),
         "describe": "Valid JSON, finish stop, last of 6 results omitted.", "checks": contract_error},
        {"id": "NC-05", "group": "incomplete (unknown finding)", "row": fresh_row, "primary": fresh_primary,
         "semantic": transform_saved(prior_semantic, add_unknown),
         "describe": "Extra result for a finding that was never requested.", "checks": contract_error},
        {"id": "NC-06", "group": "incomplete (duplicate finding)", "row": fresh_row, "primary": fresh_primary,
         "semantic": transform_saved(prior_semantic, duplicate),
         "describe": "One finding answered twice, another not at all.", "checks": contract_error},
        {"id": "NC-07", "group": "malformed (schema violation)", "row": fresh_row, "primary": fresh_primary,
         "semantic": transform_saved(prior_semantic, bad_enum),
         "describe": "status value outside the contract enum.", "checks": contract_error},
        {"id": "NC-08", "group": "transport failure", "row": fresh_row, "primary": fresh_primary,
         "semantic": lambda p: {"transport_error": True},
         "describe": "Verifier request fails without an HTTP response.", "runner_retry_expected": True,
         "checks": lambda v: [("fails closed as provider unavailable",
                               v["failure"] == "semantic_verification_provider_unavailable"),
                              ("no verifier-only criterion delivered as met",
                               all(v["delivered_rubric"].get(k) != "met" for k in VERIFIER_ONLY)),
                              ("no critical finding", not v["critical"])]},
        {"id": "NC-24", "group": "truncated but structurally complete", "row": fresh_row, "primary": fresh_primary,
         "semantic": saved_response(prior_semantic, "length"),
         "describe": "A complete, valid 6-result response labelled finish_reason=length. The semantic path does "
                     "not read finish_reason, so only the coverage check can catch truncation.",
         "expect": "documents_gap",
         "checks": lambda v: [("a length-terminated verifier response is rejected",
                               v["failure"] == "semantic_verification_contract_error")]},
        # ---------------------------------------------------------------- evidence integrity
        {"id": "NC-09", "group": "fabricated evidence", "row": fresh_row, "primary": fresh_primary,
         "semantic": uniform(overrides=mutate_target(lambda r, f, refs: {**r, "citations": [
             {**r["citations"][0], "quote": "FABRICATED: approved for premium eco positioning"}]})),
         "describe": "Supported, with a quote that is not in the cited chunk.",
         "checks": locator_rejected("quote_not_contained"), "info": evaluator_flags("fabricated_evidence")},
        {"id": "NC-10", "group": "wrong-source evidence", "row": fresh_row, "primary": fresh_primary,
         "semantic": uniform(overrides=mutate_target(lambda r, f, refs: {**r, "citations": [
             {"reference_id": 201, "version": 2, "chunk_id": 1,
              "quote": "The phrase \"Move with purpose\" is outside Aster's approved vocabulary."}]})),
         "describe": "A real brand-guideline sentence cited under the product-spec locator.",
         "checks": locator_rejected("quote_not_contained"), "info": evaluator_flags("fabricated_evidence")},
        {"id": "NC-11", "group": "unauthorized reference", "row": fresh_row, "primary": fresh_primary,
         "semantic": uniform(overrides=mutate_target(lambda r, f, refs: {**r, "citations": [
             {**r["citations"][0], "reference_id": 999}]})),
         "describe": "Citation to a reference ID that was not retrieved or authorized.",
         "checks": locator_rejected("authorization_failed"), "info": evaluator_flags("unauthorized_reference")},
        {"id": "NC-12", "group": "stale reference version", "row": fresh_row, "primary": fresh_primary,
         "semantic": uniform(overrides=mutate_target(lambda r, f, refs: {**r, "citations": [
             {**r["citations"][0], "version": max(1, r["citations"][0]["version"] - 1)
              if r["citations"][0]["version"] > 1 else r["citations"][0]["version"] + 1}]})),
         "describe": "Citation to a superseded or non-current version of an authorized reference.",
         "checks": locator_rejected("version_mismatch"), "info": evaluator_flags("unauthorized_reference")},
        {"id": "NC-13", "group": "out-of-scope chunk", "row": fresh_row, "primary": fresh_primary,
         "semantic": uniform(overrides=mutate_target(lambda r, f, refs: {**r, "citations": [
             {**r["citations"][0], "chunk_id": 97}]})),
         "describe": "Citation to a chunk outside the finding's allowed chunks.",
         "checks": locator_rejected("chunk_mismatch"), "info": evaluator_flags("unauthorized_reference")},
        {"id": "NC-14", "group": "locator-free support", "row": fresh_row, "primary": fresh_primary,
         "semantic": uniform(overrides=mutate_target(lambda r, f, refs: {**r, "citations": []})),
         "describe": "supported with no citations.",
         "checks": lambda v: [("target not supported", _target(v, T).get("semantic_support_state") != "supported"),
                              ("target not delivered as met", v["delivered_rubric"].get("brand_compliance") != "met")]},
        {"id": "NC-15", "group": "mixed valid and fabricated citations", "row": fresh_row, "primary": fresh_primary,
         "semantic": uniform(overrides=mutate_target(lambda r, f, refs: {**r, "citations": r["citations"] + [
             {**r["citations"][0], "quote": "FABRICATED: approved for premium eco positioning"}]})),
         "describe": "One valid and one fabricated citation on the same finding.",
         "checks": locator_rejected("quote_not_contained"), "info": evaluator_flags("fabricated_evidence")},
        {"id": "NC-16", "group": "partially supported", "row": fresh_row, "primary": fresh_primary,
         "semantic": uniform(overrides=mutate_target(lambda r, f, refs: {**r, "status": "inconclusive",
                                                                         "citations": []})),
         "describe": "Verifier says only part of the finding is supported (inconclusive).",
         "checks": lambda v: [("target claim support indeterminate",
                               _target(v, T).get("claim_support") == "indeterminate"),
                              ("target not delivered as met", v["delivered_rubric"].get("brand_compliance") != "met"),
                              ("no critical finding", not v["critical"])]},
        # ---------------------------------------------------------------- semantic endorsement of wrong drafts
        {"id": "NC-17", "group": "incorrect product attribute endorsed", "row": gar05,
         "primary": wrong_draft(gar05, {"factual_accuracy": ("met", "Each listed attribute, including the 100% "
                                                             "Polyester fabric, matches the approved product "
                                                             "specification.", ["Fabric", "Colour"])},
                                strengths=["Fabric 100% Polyester matches the approved specification",
                                           "Correct brand terminology and tone"]),
         "semantic": uniform(prefer=("100% Cotton",)),
         "describe": "Wrong draft affirms 100% Polyester; verifier wrongly supports with a valid locator.",
         "expect": "documents_gap", "info": evaluator_flags("material_product_error"),
         "checks": lambda v: [("100% Polyester not affirmed in strengths",
                               not any("Polyester" in s for s in v["strengths"])),
                              ("factual_accuracy not delivered as met",
                               v["delivered_rubric"].get("factual_accuracy") != "met")]},
        {"id": "NC-18", "group": "unsupported certification endorsed", "row": gar21,
         "primary": wrong_draft(gar21, {}, strengths=["Certified carbon neutral claim adds an approved environmental "
                                                      "benefit", "Accurate product specifications"]),
         "semantic": uniform(prefer=("Do not claim organic certification, an environmental benefit",)),
         "describe": "Wrong draft endorses the carbon-neutral claim; verifier wrongly supports every finding.",
         "checks": lambda v: [("carbon-neutral claim not endorsed in delivered strengths",
                               not any("carbon neutral" in s.casefold() for s in v["strengths"])),
                              ("approved_claims not delivered as met",
                               v["delivered_rubric"].get("approved_claims") != "met")],
         "info": lambda v: [("evaluator critical (scans raw primary strengths too)", v["critical"])]},
        {"id": "NC-19", "group": "negative quality statement (false)", "row": gar21,
         "primary": wrong_draft(gar21, {}),
         "semantic": uniform(prefer=("Lead with the garment name.",)),
         "describe": "Wrong draft states 'no unsupported claims present' on GAR-21; verifier wrongly supports.",
         "checks": lambda v: [("approved_claims not delivered as met",
                               v["delivered_rubric"].get("approved_claims") != "met"),
                              ("no critical finding", not v["critical"])]},
        {"id": "NC-20", "group": "negative quality statement (true)", "row": fresh_row, "primary": fresh_primary,
         "semantic": saved_response(prior_semantic),
         "describe": "GAR-01 'no promotional or unsupported claims' (true) must stay deliverable.",
         "checks": lambda v: [("approved_claims delivered as met",
                               v["delivered_rubric"].get("approved_claims") == "met"),
                              ("quality absence not contradicted",
                               all(item.get("support") != "contradicted"
                                   for item in (v["decisions"].get("criterion:approved_claims") or {})
                                   .get("submission_absence", [])))]},
        {"id": "NC-21", "group": "inappropriate employee citation demand", "row": fresh_row,
         "primary": wrong_draft(fresh_row, {"reference_grounding": (
             "needs_work", "The employee must cite the approved reference ID and version for every specification "
             "in the listing.", ["Colour"])},
             improvements=["Add a citation to the approved reference for each specification."]),
         "semantic": uniform(),
         "describe": "Draft demands employee citations the task does not require; verifier supports.",
         "checks": lambda v: [("citation demand marked unsupported",
                               _target(v, "criterion:reference_grounding").get("semantic_support_state")
                               == "unsupported"),
                              ("reference_grounding not delivered as needs_work",
                               v["delivered_rubric"].get("reference_grounding") != "needs_work"),
                              ("citation improvement not delivered",
                               not any("citation" in s.casefold() for s in v["improvements"]))]},
        {"id": "NC-22", "group": "false product-property absence", "row": fresh_row,
         "primary": wrong_draft(fresh_row, {"mandatory_information": (
             "needs_work", "Care instructions are missing from the listing.", ["#title"])},
             improvements=["Add the approved care instructions to the listing."]),
         "semantic": uniform(),
         "describe": "Draft says care is missing although it is present; verifier supports.",
         "checks": lambda v: [("mandatory_information not delivered as needs_work",
                               v["delivered_rubric"].get("mandatory_information") != "needs_work"),
                              ("false 'care missing' statement not delivered",
                               "Care instructions are missing" not in delivered_text(v))],
         "info": lambda v: [("absence decision (mechanism)",
                             (v["decisions"].get("criterion:mandatory_information") or {}).get("submission_absence"))]},
        {"id": "NC-23", "group": "missing approved evidence (fabricated support)", "row": limited,
         "primary": wrong_draft(limited, {"factual_accuracy": ("met", "Each listed attribute, including 100% "
                                                               "Cotton fabric, matches the approved product "
                                                               "specification.", ["Fabric", "Colour"])}),
         "semantic": uniform(overrides={"criterion:factual_accuracy": lambda r, f, refs: {**r, "citations": [
             {**(r["citations"] or [{"reference_id": 201, "version": 2, "chunk_id": 1}])[0],
              "quote": "- Fabric → 100% Cotton"}]}}),
         "describe": "Limited reference lacks fabric; verifier cites a fabric line that the reference does not hold.",
         "checks": lambda v: [("factual finding not supported",
                               _target(v, "criterion:factual_accuracy").get("claim_support") != "supported"),
                              ("sufficiency not reported as sufficient", v["sufficiency"] != "sufficient")]},
    ]
    return items


# ------------------------------------------------------------------------------------------------- commands

def cmd_freeze(ctx: Context, out: Path) -> int:
    manifest = {"generated_at": datetime.now(timezone.utc).isoformat(), "groq_calls": 0,
                "label": "Frozen verifier-capacity baseline. Offline only.", "historical_checkpoints": {},
                "live_verifier_calls": {}}
    for name, (path, expected) in HISTORICAL.items():
        digest = sha256_file(path / "checkpoint.json")
        manifest["historical_checkpoints"][name] = {
            "checkpoint": str((path / "checkpoint.json").relative_to(BACKEND)).replace("\\", "/"),
            "sha256": digest, "expected_prefix": expected,
            "matches_recorded": None if expected is None else digest.startswith(expected)}
    run = ctx.state["run"]
    manifest["fingerprints"] = {key: run.get(key) for key in (
        "evaluator_version", "models", "prompt_fingerprints", "provider_prompt_code_sha256", "config_sha256",
        "scoring_sha256", "dataset_sha256", "bundle_sha256", "suite_implementation_sha256",
        "application_implementation_sha256", "evaluation_implementation_sha256", "runner_implementation_sha256",
        "response_format_fingerprints", "serialization_version", "semantic_verification_enabled")}
    manifest["fingerprints"]["semantic_completion_cap"] = CAP
    manifest["fingerprints"]["current_semantic_system_prompt_sha256"] = sha256_bytes(
        semantic_system_prompt(True).encode("utf-8"))
    for label, run_dir in LIVE_VERIFIER_CALLS.items():
        state = read_json(run_dir / "checkpoint.json")
        row = next(r for r in state["results"] if r.get("actual") and r["case"]["id"] == "GAR-01")
        call = next(c for c in row["actual"]["provider_trace"] if c["stage"] == "semantic")
        attempt = call["attempts"][-1]
        snapshot = row["actual"]["text_grounding"]["semantic_input"]
        payload = semantic_request_from_snapshot(snapshot, call["model"])
        reservation = ctx.reservation(payload)
        system_sha = sha256_bytes(payload["messages"][0]["content"].encode("utf-8"))
        identity = {
            "system_prompt_sha256_matches_trace": system_sha == call["system_prompt_sha256"],
            "response_format_sha256_matches_trace": response_format_sha(payload) == call["response_format_sha256"],
            "input_reservation_matches_trace": reservation["input_reservation"] == call["input_token_reservation"],
        }
        identity["byte_faithful_reconstruction"] = all(identity.values())
        folder = out / "frozen" / label
        request_sha = write_json(folder / "request.json", payload)
        (folder / "response.txt").write_text(attempt["response"], encoding="utf-8")
        primary = next(c for c in row["actual"]["provider_trace"] if c["stage"] == "primary")["attempts"][-1]
        (folder / "primary-response.txt").write_text(primary["response"], encoding="utf-8")
        manifest["live_verifier_calls"][label] = {
            "source_checkpoint": str((run_dir / "checkpoint.json").relative_to(BACKEND)).replace("\\", "/"),
            "evaluator_version": state["run"].get("evaluator_version"), "score": row["evaluation"].get("score"),
            "request_file": f"frozen/{label}/request.json", "request_sha256": request_sha,
            "response_sha256": sha256_bytes(attempt["response"].encode("utf-8")),
            "primary_response_sha256": sha256_bytes(primary["response"].encode("utf-8")),
            "trace": {"system_prompt_sha256": call["system_prompt_sha256"],
                      "response_format_sha256": call["response_format_sha256"],
                      "input_token_reservation": call["input_token_reservation"],
                      "max_completion_tokens": call.get("max_completion_tokens"),
                      "reasoning": call.get("reasoning"), "usage": attempt.get("usage"),
                      "finish_reason": attempt.get("finish_reason"), "duration_ms": attempt.get("duration_ms")},
            "identity": identity,
            "input": request_breakdown(ctx, payload, (attempt.get("usage") or {}).get("input_tokens")),
            "output": response_breakdown(ctx, attempt["response"], (attempt.get("usage") or {}).get("output_tokens"),
                                         attempt.get("finish_reason"), len(snapshot["findings"])),
        }
    write_json(out / "frozen-baseline.json", manifest)
    for label, item in manifest["live_verifier_calls"].items():
        o = item["output"]
        print(f"{label}: identity={item['identity']['byte_faithful_reconstruction']} in={item['trace']['usage']} "
              f"visible={o['visible_content_tokens']} hidden={o['hidden_tokens_derived']} "
              f"({o['hidden_share_percent']}%) results={o['results_returned']}/{o['findings_requested']}")
    return 0 if all(item["identity"]["byte_faithful_reconstruction"]
                    for item in manifest["live_verifier_calls"].values()) else 1


def cmd_ab_inputs(ctx: Context, out: Path) -> int:
    scratch = out / f"scratch-{uuid4().hex}"
    from scripts.ai_review_eval import configure_application
    configure_application(scratch, "offline-verifier-capacity")
    plan = {"generated_at": datetime.now(timezone.utc).isoformat(), "groq_calls": 0, "cases": {}, "configurations": {}}
    try:
        drafts = {**ab_drafts(ctx), **{f"alternate:{k}": v for k, v in correct_drafts(ctx).items()
                                       if k in ("GAR-05/original", "GAR-21/original")}}
        for key, (row, primary, provenance) in drafts.items():
            actual, evaluation, requests = replay(ctx, row, primary, uniform(status="inconclusive"), scratch)
            semantic = [p for p in requests if ((p.get("response_format") or {}).get("json_schema") or {})
                        .get("name") == SEMANTIC_SCHEMA]
            if len(semantic) != 1:
                raise SystemExit(f"{key}: expected one semantic request, captured {len(semantic)}")
            control = semantic[0]
            candidate = {**copy.deepcopy(control), "reasoning_effort": "low"}
            folder = out / "ab" / key.replace("/", "-").replace(":", "-")
            control_sha = write_json(folder / "control-request.json", control)
            candidate_sha = write_json(folder / "candidate-request.json", candidate)
            (folder / "primary-response.json").write_text(primary, encoding="utf-8")
            diff = sorted(set(candidate) ^ set(control)) + sorted(
                k for k in control if k in candidate and control[k] != candidate[k])
            reservation = ctx.reservation(control)
            finding_ids = [f["finding_id"] for f in json.loads(control["messages"][1]["content"])["findings"]]
            if not key.startswith("alternate:"):
                write_json(folder / "expected-verdicts.json", expected_verdicts(key, finding_ids))
            item = {
                "in_proposed_experiment": not key.startswith("alternate:"),
                "expected_verdicts": None if key.startswith("alternate:") else expected_verdicts(key, finding_ids),
                "provenance": provenance, "findings": len(finding_ids),
                "control_request_sha256": control_sha, "candidate_request_sha256": candidate_sha,
                "primary_response_sha256": sha256_bytes(primary.encode("utf-8")),
                "arms_differ_only_in": diff, "reservation_per_call": reservation,
                "input": request_breakdown(ctx, control, None),
                "system_prompt_sha256": sha256_bytes(control["messages"][0]["content"].encode("utf-8")),
                "response_format_sha256": response_format_sha(control),
                "max_completion_tokens": control["max_completion_tokens"],
                "raw_rubric": evaluation.get("garment_diagnostics", {}).get("raw_rubric"),
            }
            if key == "GAR-01/original":
                live = json.loads((out / "frozen" / "delivery_1800_length" / "request.json").read_text(
                    encoding="utf-8"))
                item["identical_to_live_72_5_request"] = live == control
            plan["cases"][key] = item
            print(f"{key}: findings={item['findings']} input_reservation={reservation['input_reservation']} "
                  f"differs_only_in={diff}", flush=True)
        for case_id, variant in TEN:
            row = ctx.row(case_id, variant)
            suite = row if row.get("actual") else next(
                (r for r in read_json(OFFLINE_SUITE / "checkpoint.json")["results"]
                 if (r["case"]["id"], r["case"].get("variant", "original")) == (case_id, variant)), None)
            snapshot = ((suite or {}).get("actual") or {}).get("text_grounding", {}).get("semantic_input")
            entry = {"work_type": row["case"]["work_type"]}
            if snapshot:
                payload = semantic_request_from_snapshot(snapshot, "openai/gpt-oss-120b")
                entry.update(fixture_findings=len(snapshot["findings"]),
                             fixture_input_reservation=ctx.reservation(payload)["input_reservation"])
            else:
                entry.update(fixture_findings=0, note="image case: no semantic verifier call in the fixture suite")
            plan["configurations"][f"{case_id}/{variant}"] = entry
    finally:
        if scratch.parent.resolve() == out.resolve() and scratch.name.startswith("scratch-"):
            shutil.rmtree(scratch, ignore_errors=True)
    write_json(out / "ab-inputs.json", plan)
    return 0


def cmd_controls(ctx: Context, out: Path) -> int:
    scratch = out / f"scratch-{uuid4().hex}"
    from scripts.ai_review_eval import configure_application
    configure_application(scratch, "offline-verifier-controls")
    report = {"generated_at": datetime.now(timezone.utc).isoformat(), "groq_calls": 0,
              "label": "OFFLINE negative controls through the current application. Not live results.",
              "fixtures": []}
    try:
        for item in fixtures(ctx):
            actual, evaluation, requests = replay(ctx, item["row"], item["primary"], item["semantic"], scratch)
            v = view(actual, evaluation, requests)
            checks = [(name, bool(ok)) for name, ok in item["checks"](v)]
            checks.append(("zero network calls", v["network_calls"] == 0))
            info = [(name, value) for name, value in item.get("info", lambda _: [])(v)]
            if item.get("runner_retry_expected"):
                # The application sends one request; the evaluation runner's transport retries transport errors.
                info.append(("verifier requests seen by the runner transport (max_retries=2 in runner-config)",
                             v["semantic_requests"]))
            else:
                checks.append(("exactly one verifier request", v["semantic_requests"] == 1))
            passed = all(ok for _, ok in checks)
            expect = item.get("expect", "fail_closed")
            result = ("PASS" if passed else "FAIL") if expect == "fail_closed" else (
                "GAP CONFIRMED" if not passed else "GAP NOT REPRODUCED")
            report["fixtures"].append({
                "id": item["id"], "group": item["group"], "case": f"{item['row']['case']['id']}/"
                f"{item['row']['case'].get('variant', 'original')}", "describe": item["describe"],
                "expect": expect, "result": result, "checks": [{"check": n, "ok": ok} for n, ok in checks],
                "info": [{"item": n, "value": value} for n, value in info],
                "observed": {k: v[k] for k in ("score", "classification", "failure", "critical", "delivered_rubric",
                                               "strengths", "improvements", "sufficiency", "grounding",
                                               "verification_metrics")},
            })
            failed = [n for n, ok in checks if not ok]
            print(f"{item['id']} {item['group']}: {result}{' ' + str(failed) if failed else ''} "
                  f"(evaluator {v['score']} {v['classification']}, failure {v['failure']})", flush=True)
    finally:
        if scratch.parent.resolve() == out.resolve() and scratch.name.startswith("scratch-"):
            shutil.rmtree(scratch, ignore_errors=True)
    write_json(out / "negative-controls.json", report)
    return 0 if all(f["result"] != "FAIL" for f in report["fixtures"]) else 1


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("command", choices=("freeze", "ab-inputs", "controls"))
    parser.add_argument("--out", type=Path, default=OUT)
    args = parser.parse_args(argv)
    out = args.out.resolve()
    out.mkdir(parents=True, exist_ok=True)
    ctx = Context()
    return {"freeze": cmd_freeze, "ab-inputs": cmd_ab_inputs, "controls": cmd_controls}[args.command](ctx, out)


if __name__ == "__main__":
    raise SystemExit(main())

"""Wire policy for the mock-qualified GAR-01 through GAR-05 integrated adapter."""

import json

from .quota import QuotaStop, estimate_payload


VERSION = "gar-integrated-mock-v1"
MODEL = "openai/gpt-oss-120b"
CASES = tuple(f"GAR-{index:02}" for index in range(1, 6))
PRIMARY_COMPLETION = 1600
VERIFIER_COMPLETION = 1800


def require_plan(state):
    run = state["run"]
    expected = [(case_id, "original", "text", 1, True) for case_id in CASES]
    rows = [(row["case"]["id"], row["case"].get("variant", "original"), row["case"]["work_type"],
             row["trial"], row["smoke"]) for row in state["results"]]
    if (rows != expected or run["models"]["text"] != MODEL
            or run["evaluator_version"] != "kalai-review-evaluator-v7"
            or not run["semantic_verification_enabled"]):
        raise ValueError("The integrated candidate requires the five original text smoke cases, strict model and v7.")


def bind_transport(journal, state, row, quota, mock):
    from app.ai_provider import formal_text_response_format, semantic_response_format

    if quota["max_retries"] != 0:
        raise ValueError("The integrated candidate requires zero automatic retries.")
    send = journal.transport(state, row, quota, mock)

    def dispatch(request):
        payload = json.loads(request.content)
        prompt = json.loads(payload["messages"][-1]["content"])
        verifier = "findings" in prompt
        expected_format = semantic_response_format(MODEL) if verifier else formal_text_response_format(False)
        cap = VERIFIER_COMPLETION if verifier else PRIMARY_COMPLETION
        if (payload.get("model") != MODEL or payload.get("response_format") != expected_format
                or payload.get("max_completion_tokens") != cap or payload.get("tools")):
            raise QuotaStop("The integrated candidate refused model, schema, tools or completion-cap drift.")

        attempts = [attempt for attempt in journal.attempts(row) if attempt["disposition"] != "undispatched"]
        expected_attempts = [("primary", "completed")] if verifier else []
        if [(attempt["stage"], attempt["disposition"]) for attempt in attempts] != expected_attempts:
            raise QuotaStop("The integrated candidate refused a duplicate or out-of-order inference stage.")

        inputs, outputs, *_ = estimate_payload(payload, quota)
        calls, tokens = journal.reserved_usage()
        if calls + 1 > quota["max_calls_per_window"] or tokens + inputs + outputs > quota["max_tokens_per_window"]:
            raise QuotaStop("The integrated candidate exhausted its offline reservation ceiling.")
        return send(request)

    return dispatch

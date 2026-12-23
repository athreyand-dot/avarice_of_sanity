"""Deterministic, transport-free qualification for formal policy candidates."""

import json
import sqlite3
from types import SimpleNamespace

import httpx
import pytest

from scripts import ai_review_eval as runner
from scripts.review_eval import integrated_candidate, quota, scoring_v5, scoring_v7
from scripts.review_eval.strict_candidate import Journal, POLICY


class Interruption(BaseException):
    pass


def interrupt():
    raise Interruption


@pytest.fixture
def study(tmp_path):
    rows = [{"case": {"id": case, "work_type": "text"}, "retryable": True, "trial": 1}
            for case in ("first", "untouched")]
    state = {"run": {"id": "test-offline-candidate", "source": "offline", "dispatch_policy": POLICY,
                     "models": {"text": "mock-model"}}, "results": rows}
    options = {"tokenizer_files": {}, "prompt_token_overhead": 100,
               "input_bytes_per_token": 4, "vision_input_reservation": 0}
    request = httpx.Request("POST", quota.GROQ_ENDPOINT, json={"model": "mock-model", "max_completion_tokens": 17,
                            "messages": [{"role": "user", "content": json.dumps({"text": "offline"})}]})
    return tmp_path, state, rows, options, request


@pytest.mark.parametrize(("point", "disposition", "replayable", "sent"), [
    ("before_dispatch", "undispatched", True, 0),
    ("during_dispatch", "uncertain", False, 1),
    ("after_receive", "uncertain", False, 1),
    ("after_response", "completed", False, 1),
    ("before_case_persistence", "completed", False, 1),
])
def test_journal_recovers_each_interruption_boundary(study, point, disposition, replayable, sent):
    path, state, rows, options, request = study
    journal = Journal(path, state, create=True)
    sends = []

    def respond(request):
        intent, = journal.attempts(rows[0])
        assert intent["disposition"] == "dispatched" and intent["output_reserved"] == 17
        sends.append(request)
        if point == "during_dispatch":
            interrupt()
        return httpx.Response(200, json={"usage": {"prompt_tokens": 3, "completion_tokens": 5, "total_tokens": 8}})

    send = journal.transport(state, rows[0], options, httpx.MockTransport(respond),
                             before_dispatch=interrupt if point == "before_dispatch" else None,
                             after_receive=interrupt if point == "after_receive" else None,
                             after_response=interrupt if point == "after_response" else None)
    with pytest.raises(Interruption):
        send(request)
        interrupt()
    resumed = Journal(path, state)
    checkpoint = resumed.state()
    resumed.recover(checkpoint)
    first, untouched = checkpoint["results"]
    attempt, = resumed.attempts(first)
    assert len(sends) == sent and attempt["disposition"] == disposition
    assert resumed.can_run(first) is replayable and resumed.can_run(untouched)
    assert attempt["output_reserved"] == 17
    assert attempt["usage"] == ({"prompt_tokens": 3, "completion_tokens": 5, "total_tokens": 8}
                                if disposition == "completed" else None)


def test_failed_provider_response_preserves_reservation_and_disallows_replay(study):
    path, state, rows, options, request = study
    journal = Journal(path, state, create=True)
    send = journal.transport(state, rows[0], options, httpx.MockTransport(lambda _: httpx.Response(503)))
    assert send(request).status_code == 503
    attempt, = journal.attempts(rows[0])
    assert (attempt["status"], attempt["disposition"]) == (503, "failed")
    assert not journal.can_run(rows[0]) and journal.can_run(rows[1])


def test_rejects_live_transport_alternate_model_and_missing_journal(study):
    path, state, rows, options, request = study
    with pytest.raises(sqlite3.OperationalError, match="unable to open"):
        Journal(path, state)
    journal = Journal(path, state, create=True)
    with httpx.HTTPTransport() as transport, pytest.raises(ValueError, match="MockTransport"):
        journal.transport(state, rows[0], options, transport)
    send = journal.transport(state, rows[0], options, httpx.MockTransport(lambda _: pytest.fail("Fallback dispatched")))
    payload = json.loads(request.content)
    payload["model"] = "unapproved-fallback"
    with pytest.raises(ValueError, match="pinned endpoint or model"):
        send(httpx.Request("POST", quota.GROQ_ENDPOINT, json=payload))
    assert journal.attempts(rows[0]) == []


def test_candidate_version_binding_and_formal_default():
    assert runner.selected_evaluator(SimpleNamespace()) is scoring_v5
    assert runner.selected_evaluator(SimpleNamespace(evaluator="v7")) is scoring_v7
    with pytest.raises(SystemExit) as failure:
        runner.main(["--evaluator", "v7", "smoke"])
    assert failure.value.code == 2
    args = SimpleNamespace(offline=True, use_app_dotenv=False, evaluator="v7")
    with pytest.raises(ValueError, match="original evaluator"):
        runner.require_candidate_scope({"source": "offline"}, args)
    with pytest.raises(ValueError, match="explicit offline mode"):
        runner.require_candidate_scope({"source": "live", "evaluator_activation": "offline_candidate"}, args)


def test_integrated_wire_policy_and_reservation_precede_mock_dispatch(study):
    from app.ai_provider import formal_text_response_format, semantic_response_format

    path, state, rows, options, _ = study
    model = integrated_candidate.MODEL
    state["run"]["models"]["text"] = model
    options.update(max_retries=0, max_calls_per_window=2, max_tokens_per_window=20000)
    journal = Journal(path, state, create=True)
    dispatched = []

    def mock(request):
        dispatched.append(request)
        assert journal.attempts(rows[0])[-1]["disposition"] == "dispatched"
        return httpx.Response(200, json={"usage": {"total_tokens": 4}})

    primary = {"model": model, "max_completion_tokens": 1600,
               "response_format": formal_text_response_format(False),
               "messages": [{"role": "user", "content": "{}"}]}
    semantic = {**primary, "max_completion_tokens": 1800, "response_format": semantic_response_format(model),
                "messages": [{"role": "user", "content": '{"findings":[]}'}]}
    send = integrated_candidate.bind_transport(journal, state, rows[0], options, httpx.MockTransport(mock))

    def request(payload):
        return httpx.Request("POST", quota.GROQ_ENDPOINT, json=payload)

    for changed in ({**primary, "max_completion_tokens": 2800}, {**primary, "model": "fallback"},
                    {**primary, "response_format": {"type": "json_object"}}):
        with pytest.raises(quota.QuotaStop, match="drift"):
            send(request(changed))
    with pytest.raises(quota.QuotaStop, match="out-of-order"):
        send(request(semantic))
    assert journal.reserved_usage() == (0, 0)
    assert send(request(primary)).status_code == 200
    with pytest.raises(quota.QuotaStop, match="duplicate"):
        send(request(primary))
    assert send(request(semantic)).status_code == 200
    with pytest.raises(quota.QuotaStop, match="duplicate"):
        send(request(semantic))

    second_case = integrated_candidate.bind_transport(journal, state, rows[1], options, httpx.MockTransport(mock))
    with pytest.raises(quota.QuotaStop, match="reservation ceiling"):
        second_case(request(primary))
    assert len(dispatched) == 2
    assert [attempt["output_reserved"] for attempt in journal.attempts(rows[0])] == [1600, 1800]

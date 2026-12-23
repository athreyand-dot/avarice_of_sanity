"""Durable inference accounting for the offline one-attempt evaluation candidate."""

from contextlib import closing
import hashlib
import json
from pathlib import Path
import sqlite3
from uuid import uuid4

import httpx

from .quota import GROQ_ENDPOINT, estimate_payload


POLICY = "offline-one-attempt-v1"
JOURNAL = "one-attempt.sqlite3"


def encoded(value):
    return json.dumps(value, sort_keys=True, separators=(",", ":"), allow_nan=False)


def case_key(row):
    case = row["case"]
    return encoded([case["id"], case.get("variant", "original"), row["trial"]])


class Journal:
    """SQLite is authoritative. JSON checkpoint exports can lag a committed transaction."""

    source = "offline"
    policy = POLICY

    def __init__(self, path: Path, state, *, create=False):
        if state["run"].get("source") != self.source or state["run"].get("dispatch_policy") != self.policy:
            raise ValueError("The one-attempt journal requires its candidate source and policy.")
        self.path = path / JOURNAL
        if create:
            self.path.touch(exist_ok=False)
        self.binding = encoded({"run": state["run"], "plan": [case_key(row) for row in state["results"]]})
        with self.connect() as db, db:
            if create:
                db.execute("CREATE TABLE checkpoint (id INTEGER PRIMARY KEY CHECK (id=1), binding TEXT, state TEXT)")
                db.execute("""CREATE TABLE attempts (
                    id TEXT PRIMARY KEY, case_id TEXT NOT NULL, stage TEXT NOT NULL, model TEXT NOT NULL,
                    body_sha256 TEXT NOT NULL, disposition TEXT NOT NULL, input_reserved INTEGER NOT NULL,
                    output_reserved INTEGER NOT NULL, status INTEGER, usage TEXT, response_sha256 TEXT
                )""")
                db.execute("""CREATE UNIQUE INDEX one_dispatched ON attempts(case_id, stage)
                           WHERE disposition <> 'undispatched'""")
                db.execute("INSERT INTO checkpoint VALUES (1, ?, ?)", (self.binding, encoded(state)))
            binding, _ = db.execute("SELECT binding, state FROM checkpoint WHERE id=1").fetchone()
            if binding != self.binding:
                raise ValueError("The one-attempt journal does not match this run and case plan.")

    def connect(self):
        db = sqlite3.connect(self.path.resolve().as_uri() + "?mode=rw", uri=True)
        db.row_factory = sqlite3.Row
        return closing(db)

    def state(self):
        with self.connect() as db:
            return json.loads(db.execute("SELECT state FROM checkpoint WHERE id=1").fetchone()[0])

    def _save(self, db, state):
        db.execute("UPDATE checkpoint SET state=? WHERE id=1", (encoded(state),))

    def commit(self, state):
        with self.connect() as db, db:
            self._save(db, state)

    def attempts(self, row):
        with self.connect() as db:
            attempts = db.execute("SELECT * FROM attempts WHERE case_id=? ORDER BY rowid", (case_key(row),))
            return [{**attempt, "usage": json.loads(attempt["usage"]) if attempt["usage"] else None}
                    for attempt in map(dict, attempts)]

    def can_run(self, row):
        return row.get("retryable") and all(a["disposition"] == "undispatched" for a in self.attempts(row))

    def reserved_usage(self):
        with self.connect() as db:
            return tuple(db.execute("""SELECT count(*), coalesce(sum(input_reserved + output_reserved), 0)
                FROM attempts WHERE disposition <> 'undispatched'""").fetchone())

    def recover(self, state):
        with self.connect() as db, db:
            db.execute("UPDATE attempts SET disposition='uncertain' WHERE disposition='dispatched'")
            touched = {item[0] for item in db.execute("SELECT case_id FROM attempts WHERE disposition <> 'undispatched'")}
            for row in state["results"]:
                if row.get("retryable") and case_key(row) in touched:
                    row.update(retryable=False, reason="Prior inference may have been consumed. Automatic replay is prohibited.")
            self._save(db, state)

    def transport(self, state, row, quota, mock, *, before_dispatch=None, after_receive=None, after_response=None):
        if not isinstance(mock, httpx.MockTransport):
            raise ValueError("The one-attempt candidate accepts only an in-process MockTransport.")
        return self._transport(state, row, quota, mock, before_dispatch=before_dispatch,
                               after_receive=after_receive, after_response=after_response)

    def _transport(self, state, row, quota, delegate, *, before_dispatch=None, after_receive=None, after_response=None):
        expected_model = state["run"]["models"][row["case"]["work_type"]]
        identity = case_key(row)

        def request_fixture(request):
            payload = json.loads(request.content)
            model = payload.get("model")
            if str(request.url) != GROQ_ENDPOINT or request.method != "POST" or model != expected_model:
                raise ValueError("The candidate request does not match its pinned endpoint or model.")
            user_message = payload["messages"][-1]["content"]
            if isinstance(user_message, list):
                user_message = next(item["text"] for item in user_message if item["type"] == "text")
            stage = "semantic" if "findings" in json.loads(user_message) else "primary"
            inputs, outputs, *_ = estimate_payload(payload, quota)
            attempt_id = uuid4().hex
            with self.connect() as db, db:
                db.execute("INSERT INTO attempts VALUES (?, ?, ?, ?, ?, 'undispatched', ?, ?, NULL, NULL, NULL)",
                           (attempt_id, identity, stage, model, hashlib.sha256(request.content).hexdigest(), inputs, outputs))
                self._save(db, state)

            if before_dispatch is not None:
                before_dispatch()
            with self.connect() as db, db:
                db.execute("UPDATE attempts SET disposition='dispatched' WHERE id=?", (attempt_id,))
                self._save(db, state)
            try:
                response = delegate.handle_request(request)
                body = response.read()
                if after_receive is not None:
                    after_receive()
                try:
                    usage = response.json().get("usage")
                    usage = {name: value for name, value in (usage.items() if isinstance(usage, dict) else ())
                             if name in ("prompt_tokens", "completion_tokens", "total_tokens")
                             and type(value) is int and value >= 0}
                except (AttributeError, ValueError):
                    usage = {}
                with self.connect() as db, db:
                    db.execute("UPDATE attempts SET disposition=?, status=?, usage=?, response_sha256=? WHERE id=?",
                               ("completed" if response.is_success else "failed", response.status_code, encoded(usage),
                                hashlib.sha256(body).hexdigest(), attempt_id))
                    self._save(db, state)
                if after_response is not None:
                    after_response()
                return response
            except BaseException:
                with self.connect() as db, db:
                    db.execute("UPDATE attempts SET disposition='uncertain' WHERE id=? AND disposition='dispatched'",
                               (attempt_id,))
                    self._save(db, state)
                raise

        return request_fixture

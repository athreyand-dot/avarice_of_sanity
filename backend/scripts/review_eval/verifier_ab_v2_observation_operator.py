"""Inspect fingerprint observations and publish separately signed review and continuation records."""

from __future__ import annotations

import argparse
import base64
import json
from pathlib import Path

from . import verifier_ab_v2_live as live
from . import verifier_ab_v2_observation as obs
from . import verifier_v2_review_tools as tools


def publish(path, document):
    path.parent.mkdir(exist_ok=True)
    live.require(not path.exists(), "already published")
    temporary = path.with_suffix(".tmp")
    tools.write_new(temporary, document)
    temporary.rename(path)


def response_envelope(run_dir, state):
    observation = state.get("observation")
    if observation is None:
        return None
    return live.read_document(run_dir / "slot-01-response-envelope.json", observation["response_envelope_sha256"])


def review(args, slots, cases):
    state, slot, record, packet = tools.load_response(args.run_dir, args.slot, slots)
    if args.command == "show":
        return {**tools.display(slot, record, packet, cases), "run_status": state["status"],
                "observation": state.get("observation"), "first_response_envelope": response_envelope(args.run_dir, state)}
    auth, pin = obs.first_approval(args.first_authorization, slots)
    live.require(args.run_dir.resolve() == (live.LIVE_ROOT / auth["run_id"]).resolve()
                 and state["run_id"] == auth["run_id"] and state["first_slot_authorization_sha256"] == pin,
                 "wrong_authorization_for_run")
    first = args.slot == 1
    if args.command == "sign-continuation":
        live.require(first and state["status"] == "awaiting_continuation_authorization" and packet is not None,
                     "no pending first-slot continuation")
        response_envelope(args.run_dir, state)
        obs.review_first(record["human_review"], packet, auth)
        form = live.read_document(args.form)
        key = tools.reviewer_key(args.key)
        live.require(key.public_key().public_bytes_raw() == obs.owner_key(auth).public_bytes_raw(), "wrong continuation key")
        signed = {"decision": form, "signature": base64.b64encode(key.sign(live.signing_bytes(form))).decode("ascii")}
        verified_limits = obs.verify_continuation(signed, state, auth, args.eligibility)
        destination = args.run_dir / "continuation-eligibility.json"
        live.read_document(args.eligibility, form["eligibility_sha256"])
        raw = args.eligibility.read_bytes()
        live.require(obs.v1.sha256_bytes(raw) == form["eligibility_sha256"], "continuation_eligibility_changed")
        if destination.exists():
            live.require(obs.v1.sha256_file(destination) == form["eligibility_sha256"], "different_eligibility_already_staged")
        else:
            with destination.open("xb") as handle:
                handle.write(raw)
        publish(args.run_dir / obs.CONTINUATION_PATH, signed)
        return {"published": obs.CONTINUATION_PATH, "attested_limits": verified_limits}
    pending = "awaiting_first_slot_review" if first else "running"
    live.require(packet is not None and state["status"] == pending and state["requests"][-1]["slot"] == args.slot
                 and record.get("human_review") == "pending", "no pending observation review")
    if first:
        response_envelope(args.run_dir, state)
    if args.command == "form":
        form = tools.reviewer_form(packet, auth["reviewer"])
        if first:
            form.update(full_envelope_reviewed=None, fingerprint_confirmed=None,
                        response_envelope_sha256=packet["response_envelope_sha256"],
                        observed_provider_fingerprint=packet["observed_provider_fingerprint"])
        tools.write_new(args.form, form)
        return {"unsigned_form": str(args.form)}
    form = live.read_document(args.form)
    signed = tools.signed_decision(form, packet, auth, tools.reviewer_key(args.key))
    if first and form["action"] == "continue":
        obs.review_first(signed, packet, auth)
    publish(args.run_dir / "reviews" / f"{args.slot:02d}.json", signed)
    return {"review_published_for_slot": args.slot, "disposition": form["review_disposition"]}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    for name in ("show", "form", "sign", "sign-continuation"):
        cmd = commands.add_parser(name)
        cmd.add_argument("--run-dir", type=Path, required=True)
        cmd.add_argument("--slot", type=int, required=True)
        if name != "show":
            cmd.add_argument("--first-authorization", type=Path, required=True)
            cmd.add_argument("--form", type=Path, required=True)
        if name in {"sign", "sign-continuation"}:
            cmd.add_argument("--key", type=Path, required=True)
        if name == "sign-continuation":
            cmd.add_argument("--eligibility", type=Path, required=True)
    args = parser.parse_args()
    try:
        slots, cases, _ = tools.verify_setup()
        print(json.dumps(review(args, slots, cases), ensure_ascii=True, indent=2))
        return 0
    except (OSError, ValueError, KeyError, TypeError, RuntimeError) as exc:
        print(f"Observation operator refused: {exc if isinstance(exc, live.Refusal) else type(exc).__name__}")
        return 3


if __name__ == "__main__":
    raise SystemExit(main())

"""Check process credentials and an unused Stage 1 checkpoint without executing it."""

from __future__ import annotations

import argparse
import os
import sys
from pathlib import Path
from unittest.mock import patch


def deny_network(event: str, _args: tuple) -> None:
    if event.startswith("socket."):
        raise RuntimeError("Network access is disabled during credential preflight.")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config", type=Path, required=True)
    parser.add_argument("--eligibility", type=Path, required=True)
    parser.add_argument("--expect-sha256", required=True)
    parser.add_argument("run", type=Path)
    args = parser.parse_args()
    args.use_app_dotenv = False
    args.offline = False  # Validate against the live checkpoint's source, without executing it.
    args.through = "first-smoke"

    os.environ["PYTHON_DOTENV_DISABLED"] = "1"
    sys.addaudithook(deny_network)
    from scripts import ai_review_eval as runner

    def check_gate(_path, state, options, _manifest, _config) -> int:
        selected = runner.scoped_rows(state["results"], options.through)
        scope = [(row["case"]["id"], row["case"].get("variant", "original"), row["trial"]) for row in selected]
        if scope != [("GAR-01", "original", 1)] or state["run"]["source"] != "live":
            raise ValueError("Expected a live checkpoint scoped to GAR-01 original, trial 1.")
        if any("actual" in row or row.get("prior_attempts") or
               row["evaluation"]["classification"] != "PENDING" or not row["retryable"]
               for row in state["results"]):
            raise ValueError("Expected a working checkpoint with all cases pending and no attempts.")
        limits, credential, blockers = runner.live_gate(options, runner.fitted_models(state, selected))
        print(f"Credential available: {bool(credential)}")
        print(f"Free-plan attestation valid for GAR-01: {limits is not None}")
        for blocker in blockers:
            print(blocker)
        return 2 if blockers else 0

    try:
        path = runner.safe_file(args.run)
        checkpoint = path / "checkpoint.json"
        if runner.digest(checkpoint) != args.expect_sha256.lower():
            raise ValueError("The working checkpoint SHA-256 has changed.")
        state = runner.read_json(checkpoint)
        # run_resume checks the real compatibility fingerprints. Replace its
        # final execution hook so this process never initializes the live pipeline.
        with patch.object(runner, "finish", side_effect=check_gate):
            return runner.run_resume(path, state, args)
    except (OSError, ValueError, KeyError, TypeError, RuntimeError) as exc:
        print(f"Credential preflight stopped: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())

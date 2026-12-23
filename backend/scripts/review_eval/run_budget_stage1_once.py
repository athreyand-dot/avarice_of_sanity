"""Launch the prepared completion-budget diagnostic with zero transport retries."""

import argparse
import os
from pathlib import Path
from unittest.mock import patch

RUN_ID = "20261210T174516573548+0530"
PREPARED_SHA256 = "c6042bc2bf9d91db3a28ced3012bad07805cca676ba2503e44f4e087ad2d80e7"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config", type=Path, required=True)
    parser.add_argument("--eligibility", type=Path, required=True)
    parser.add_argument("run", type=Path)
    args = parser.parse_args()
    os.environ["PYTHON_DOTENV_DISABLED"] = "1"
    from scripts import ai_review_eval as runner

    original_resume = runner.run_resume
    original_quota = runner.case_quota

    def resume_once(path, state, options):
        if (state["run"]["id"] != RUN_ID or state["run"]["source"] != "live"
                or state["run"].get("gar01_completion_candidate") is not True
                or runner.digest(path / "checkpoint.json") != PREPARED_SHA256):
            raise ValueError("Expected an unused copy of the authorized completion-budget checkpoint.")
        selected = runner.scoped_rows(state["results"], options.through)
        if len(selected) != 1 or original_quota(state["run"], selected[0], {}) != {
            "formal_text_primary_completion_cap": 2800,
        }:
            raise ValueError("The working checkpoint does not select the GAR-01 completion candidate.")
        return original_resume(path, state, options)

    def quota_once(run, row, quota):
        return {**original_quota(run, row, quota), "max_retries": 0}

    with patch.object(runner, "run_resume", resume_once), patch.object(runner, "case_quota", quota_once):
        return runner.main(["--config", str(args.config), "--eligibility", str(args.eligibility),
                            "resume", str(args.run), "--through", "first-smoke"])


if __name__ == "__main__":
    raise SystemExit(main())

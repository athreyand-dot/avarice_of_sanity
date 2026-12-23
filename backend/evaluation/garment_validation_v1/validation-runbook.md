# Kalai garment validation runbook

This synthetic P0/P1 dataset validates formal review through Input → Review → Output. Fixture provisioning for the CLI uses new disposable SQLite databases and local uploads per run. Keep `ground_truth/` and evaluation output private to reviewers.

## Offline commands

Run from `backend` with its Python dependencies installed. The commands below use PowerShell and an existing Python environment.

```powershell
$env:PYTHON_DOTENV_DISABLED = '1'
$Config = 'evaluation/garment_validation_v1/manifests/runner-config.json'
python -m scripts.ai_review_eval --config $Config validate
python -m scripts.ai_review_eval --config $Config --offline case GAR-05
python -m scripts.ai_review_eval --config $Config --offline text
python -m scripts.ai_review_eval --config $Config --offline image
python -m scripts.ai_review_eval --config $Config --offline diagnostic
python -m scripts.ai_review_eval --config $Config --offline context
python -m scripts.ai_review_eval --config $Config --offline full
python -m scripts.review_eval.garment_controls evaluation/garment_validation_v1/reports/offline-visual-controls.json
```

The offline diagnostic selection is GAR-01, GAR-05, GAR-30, GAR-33 and GAR-39. The full plan is 40 original cases, 8 extra executions for four repeat groups and 16 knowledge-variant executions. Offline text and image modes select the 28 text and 12 image originals respectively. Every checkpoint uses the separate `backend/storage/garment-validation-v1/` report root. The desk verification of image semantics is recorded in the [dataset quality report](reports/dataset-quality-report.md).

To regenerate reports without inference, use the printed run directory:

```powershell
$Run = 'storage/garment-validation-v1/<run-id>'
python -m scripts.ai_review_eval --config $Config report $Run
```

The runner prints mock delivery outcomes and reserves estimated request tokens using the serialized application payload. Mock completions exercise retrieval, artifact intake, validation, persistence and projection. Their review grades and response times carry no model quality or live performance evidence. The separate garment controls command checks the structured claim contract and selective employee-facing delivery with a crafted response.

## Manual application checks

1. Use the [upload order](upload-instructions.md) to provision a disposable instance. Map manifest IDs to API IDs locally.
2. Log in as the assigned synthetic employee and select the configured task, approved brand and matching SKU. In title-matching cases that allow the app to infer the product, use the exact SKU as title and leave product and brand unstated in the request. The task-bound API fills both when there is one exact catalog name match. For explicit cases supply both values in `task_inputs`.
3. Use `POST /api/submissions` with the SKU `title`, `work_type`, mapped `task_definition_id`, `task_version_id`, `performing_role_id`, and `task_inputs`. Set `task_type` to `product_description` and `task_objective` to the case's `work_brief`. Use whole Markdown draft text in `content_text`, or preload the employee's PNG with `POST /api/files/upload` and send its returned `file_id`.
4. Save Input and inspect the persisted submission via `GET /api/submissions/{id}/workflow`. Verify tenant, assigned role, selected brand/product, task version and image file metadata. Exercise the conflicting brand selection with GAR-39 and check for rejection. With a separate synthetic tenant's employee, verify that reading the submission fails.
5. Once separately authorized for live inference, request Review via the application or `POST /api/submissions/{id}/review`. Open the workflow as the employee. Compare the delivered review, rubric criterion outcomes, visible evidence and cited reference versions to the independent labels. Record a correction or abstention only where the case evidence warrants it. Use Output for the normal finalization controls after review. Keep the final submission and workflow IDs with the test record.
6. Compare raw and delivered review separately using the runner's saved trace for live diagnostics. For each nontrivial garment observation, check the exact image bytes and independent labels. Visual safety controls require independent useful information to survive a withheld claim. A review containing only unresolved findings fails the usefulness check.

## Token reservation preflight

After `--offline full`, inspect `garment-request-reservations.json` in the run directory. It records each primary request's input reservation, completion ceiling, tokenizer method and framing allowance. A semantic request's size depends on the accepted primary response and its candidate findings. The preflight records any semantic requests exercised by the mock.

After obtaining a fresh, nonsecret Free-plan attestation for the exact process models, the following additional offline check compares each measured request against its configured provider limits and scheduling buffer:

```powershell
$Eligibility = 'storage/groq-free-eligibility.json'
python -m scripts.ai_review_eval --config $Config --eligibility $Eligibility --offline full
```

Use the existing [eligibility example](../groq_free_eligibility.example.json) for field names. Record the actual values from the relevant Groq Console organization and project. A previous observation, stale attestation or local byte estimate is insufficient to authorize a live run. Large reservations can stop at request preflight on the Free plan. Preserve the configured models and request caps.

## Future live diagnostics

Run these commands after explicit authorization. Supply `GROQ_API_KEY` through the process environment from the attested Free project. Keep the application dotenv disabled. Confirm that the process inherits the intended text and vision model settings. Keep the run directory printed by the preparation command. Each command below can be run in its own session with `$Config` and `$Eligibility` set as above.

```powershell
# Isolated original smoke case
python -m scripts.ai_review_eval --config $Config --eligibility $Eligibility retest GAR-05

# Five-case smoke checkpoint, prepare then execute
python -m scripts.ai_review_eval --config $Config --eligibility $Eligibility --prepare-only smoke
$SmokeRun = 'storage/garment-validation-v1/<smoke-run-id>'
python -m scripts.ai_review_eval --config $Config --eligibility $Eligibility resume $SmokeRun --through smoke

# Eight distinct cases after combining diagnostics and the smoke selections
python -m scripts.ai_review_eval --config $Config --eligibility $Eligibility diagnostic

# Full plan, check smoke in the same checkpoint before expanding
python -m scripts.ai_review_eval --config $Config --eligibility $Eligibility --prepare-only full
$FullRun = 'storage/garment-validation-v1/<full-run-id>'
python -m scripts.ai_review_eval --config $Config --eligibility $Eligibility resume $FullRun --through smoke
python -m scripts.ai_review_eval --config $Config --eligibility $Eligibility resume $FullRun --through full
```

The original formal gate requires five delivered smoke reviews with usage evidence and rubric selection, every case at least PARTIAL PASS, aggregate quality at least 85%, and no critical or unresolved gate-blocking evidence defect. An isolated smoke retest provides diagnostic evidence only. Configured classification bands and acceptance targets match the original runner. A fixture or scoring change requires a fresh garment checkpoint. For reports from an existing baseline checkpoint use its original runner configuration and `report`. Resume verifies the original implementation fingerprints and requires the checkout that produced the checkpoint.

## Record model quality and application reliability

`garment-model-quality.json` tracks bounded raw output checks. `garment-application-reliability.json` tracks retriever and catalog identity outcomes, delivered checks, rubric adherence, persisted delivery, latency and usage. `results.json`, `cases.csv` and the HTML dashboard preserve the case evidence and acceptance outcomes. Use the [measurement guide](reports/measurement-guide.md) to adjudicate qualitative or ambiguous claims and compute rates from those adjudications offline.

# Kalai controlled live validation runbook (Windows PowerShell)

10 December 2026 IST · baseline commit `a5f0336` plus the frozen working-tree overlay (see [validation-preparation-checklist.md](validation-preparation-checklist.md) §2)

Every command block carries one of two labels:

- 🟢 **OFFLINE-SAFE.** No Groq request is possible: the key is empty or absent, or the command only reads files.
- 🔴 **LIVE INFERENCE.** This can send Groq requests. Run it only after the GO conditions in §12 are met and you have explicitly authorized it.

Ground rules for the whole runbook:

- Never put the Groq key in `backend/.env`, in the backend web server's environment, or in any file or command line.
- Live inference goes **only** through `scripts.ai_review_eval resume`, because that path enforces the Free-plan attestation, the quota ledger and the smoke gate. With a key, the web UI's **Submit work**, **Run AI review** and revision review buttons would call Groq outside those controls.

All commands run from `backend` unless a step says otherwise.

```powershell
# 🟢 Common session setup. Run once per PowerShell window.
Set-Location 'C:\Users\Percy_Venom\Downloads\POC - Mass Unemployment\backend'
$py  = '.\.venv\Scripts\python.exe'
$cfg = 'evaluation/garment_validation_v1/manifests/runner-config.json'
$env:PYTHON_DOTENV_DISABLED = '1'      # never read backend/.env
$env:HF_HUB_OFFLINE = '1'
$env:GROQ_API_KEY = ''                 # empty until step 12
$env:GROQ_MODEL = 'openai/gpt-oss-120b'
$env:GROQ_VISION_MODEL = 'qwen/qwen3.8-27b'
$env:SEMANTIC_EVIDENCE_VERIFICATION_ENABLED = 'true'   # must match the prepared checkpoint
```

**0. 🟢 Confirm the frozen baseline is unchanged.** Run this before any validation session.

```powershell
& $py -m scripts.review_eval.validation_preparation verify-dataset "storage/validation-preparation-20261210/dataset-integrity-$(Get-Date -Format yyyyMMddHHmmss).json"
# Fingerprint check on a throwaway copy. The expected output is exactly:
#   "A live checkpoint cannot be resumed with the offline fixture."
# "Application or evaluation implementation changed" means the tree has drifted. Stop.
$probe = "storage/validation-preparation-20261210/live-diagnostic/fingerprint-probe-$(Get-Date -Format yyyyMMddHHmmss)"
Copy-Item -Recurse 'storage/validation-preparation-20261210/live-diagnostic/seven-case-with-formal-smoke' $probe
& $py -m scripts.ai_review_eval --config $cfg --offline resume $probe
```

## 1. Start the existing backend (🟢 with an empty key)

The workspace database `kalai.db` is at migration `0029` (head is `0033`) and has no validation tenant. **Do not migrate or reuse it.** Use a new disposable database:

```powershell
$lab = Join-Path (Get-Location) ('storage\garment-ui-' + (Get-Date -Format yyyyMMddHHmmss))
New-Item -ItemType Directory -Path $lab | Out-Null
$env:ENVIRONMENT  = 'development'
$env:DATABASE_URL = 'sqlite:///' + ((Join-Path $lab 'garment-ui.db') -replace '\\','/')
$env:SECRET_KEY   = [guid]::NewGuid().ToString('N') + [guid]::NewGuid().ToString('N')
$env:STORAGE_BACKEND = 'local'
$env:STORAGE_PATH = Join-Path $lab 'uploads'
& $py -m alembic upgrade head
& $py -m scripts.bootstrap_admin --username garment-admin --email garment-admin@example.com --tenant-name 'Kalai Validation Lab' --tenant-slug kalai-validation-lab
#   prompts: password (16+ characters), confirmation, then type CREATE ADMIN
& $py -m scripts.import_rubric --file evaluation/garment_validation_v1/rubrics/garment-rubrics-v1.json --tenant-slug kalai-validation-lab
& $py -m uvicorn app.main:app --host 127.0.0.1 --port 8000
```

With `GROQ_API_KEY` empty, any review request in this instance fails with "AI provider is not configured", and no call is made.

## 2. Start the existing frontend (🟢)

In a **second** PowerShell window:

```powershell
Set-Location 'C:\Users\Percy_Venom\Downloads\POC - Mass Unemployment\kalai-frontend'
$env:VITE_API_BASE = 'http://127.0.0.1:8000'
npm run dev -- --host 127.0.0.1 --port 5173
```

Open `http://127.0.0.1:5173`. The backend's default CORS setting already allows this origin.

## 3. Access the isolated validation tenant (🟢)

Sign in as `garment-admin@example.com` with the password chosen in step 1; the tenant is **Kalai Validation Lab**. Create the four employee invitations (copywriter, creative_generation, creative_strategy, media_buying) and redeem them, following [upload-instructions.md](../evaluation/garment_validation_v1/upload-instructions.md) step 1. Then create the two task definitions as in step 6 of that file.

## 4–5. Seed and inspect brands, products and approved references (🟢)

In a third window, with the backend from step 1 still running:

```powershell
Set-Location 'C:\Users\Percy_Venom\Downloads\POC - Mass Unemployment\backend'
$api = 'http://127.0.0.1:8000'
$cred = Get-Credential -UserName 'garment-admin@example.com' -Message 'Validation admin'
$login = Invoke-RestMethod -Method Post "$api/api/auth/login" -ContentType 'application/json' `
  -Body (@{ email = $cred.UserName; password = $cred.GetNetworkCredential().Password } | ConvertTo-Json)
$h = @{ Authorization = "Bearer $($login.access_token)" }
$ds = 'evaluation/garment_validation_v1'
$catalog = Get-Content "$ds/manifests/product-catalog.json" -Raw -Encoding UTF8 | ConvertFrom-Json
$refs = (Get-Content "$ds/manifests/reference-versions.json" -Raw -Encoding UTF8 | ConvertFrom-Json).references
$idMap = @{}
foreach ($p in $catalog.products) {
  $r = Invoke-RestMethod -Method Post "$api/api/products" -Headers $h -ContentType 'application/json; charset=utf-8' `
       -Body ([Text.Encoding]::UTF8.GetBytes(($p.catalog_create_payload | ConvertTo-Json -Depth 5)))
  $idMap[[int]$p.id] = [int]$r.id
}
function Send-Ref($method, $url, $ref, $file, $productIds) {
  $body = @{ title = $ref.title; markdown_content = (Get-Content "$ds/$file" -Raw -Encoding UTF8)
             category = $ref.category; brand = $ref.brand; task_type = 'product_description'; subrole = 'all'
             approval_status = 'approved'; product_ids = @($productIds) }
  if ($method -eq 'Post') { $body.slug = $ref.slug }
  Invoke-RestMethod -Method $method $url -Headers $h -ContentType 'application/json; charset=utf-8' `
    -Body ([Text.Encoding]::UTF8.GetBytes(($body | ConvertTo-Json -Depth 5)))
}
foreach ($ref in $refs | Where-Object { $_.category -eq 'brand_guidelines' }) {
  Send-Ref 'Post' "$api/api/references" $ref $ref.versions[0].file @() | Select-Object id, slug, version, approval_status
}
foreach ($ref in $refs | Where-Object { $_.category -eq 'product_truth' }) {
  $productId = $idMap[[int]$ref.product_id]
  $v1 = Send-Ref 'Post' "$api/api/references" $ref $ref.versions[0].file @($productId)
  Send-Ref 'Put' "$api/api/references/$($v1.id)" $ref $ref.versions[1].file @($productId) | Select-Object id, slug, version, approval_status
}
Invoke-RestMethod "$api/api/products" -Headers $h | Select-Object id, name, brand
Invoke-RestMethod "$api/api/references" -Headers $h | Select-Object id, slug, version, approval_status, brand
```

Pass when there are 4 products (KAI-TS-001, KAI-LG-002, KAI-SH-003, KAI-BR-004 under the correct brands), 2 brand guides at **v1 approved**, and 4 product references at **v2 approved**. Record any API IDs that differ from 201–204 and 301–302. The limited and absent knowledge conditions are not loaded into this UI tenant; the runner creates them per case.

## 6. Verify the applicable rubrics (🟢)

In the UI, open **Rubric settings**. There should be four `garment-validation-v1` versions: text for copywriter, creative_strategy and media_buying, and image for creative_generation. Their criteria must match [garment-rubrics-v1.json](../evaluation/garment_validation_v1/rubrics/garment-rubrics-v1.json). In **Task definitions**, each role must be pinned to its rubric.

## 7. Inspect and approve the garment ground truth (🟢, Human Evaluator)

Work through [garment-ground-truth-approval.md](garment-ground-truth-approval.md) §4 and sign at least the seven-case row. To view images:

```powershell
Invoke-Item evaluation/garment_validation_v1/images/defective/kai-lg-002-defect.png
```

## 8. Renew Groq Free-plan eligibility (🟢, manual, outside Kalai)

The record at `storage/groq-free-eligibility.json` was checked at `2026-12-09T09:18:56+05:30` and **expired at 09:18:56 IST on 10 December**. The runner accepts an attestation for only 24 hours. Leave the old file in place as historical evidence and write a **new** file.

In the Groq Console, as the account that owns the key you will use:

1. **Billing:** the organization's plan shows **Free**.
2. **Projects:** select the project that issued the key, and confirm the key belongs to it.
3. **Model permissions** (organization and project): `openai/gpt-oss-120b` and `qwen/qwen3.8-27b` are both enabled.
4. **Limits:** read RPM, RPD, TPM and TPD for each model at organization level and on the project's limits page. **Record the stricter of the two values for each metric.** If the Console shows input/output token-per-minute limits, record them as `itpm` and `otpm`.
5. **Usage:** check today's usage on the project. For Version B (checkpoint B, approved 10 December) you need headroom below TPD of at least **73,072 GPT-OSS tokens and 31,070 Qwen tokens** (ceiling 104,142 at TPM 8,000), plus 20 requests below RPD.

Then write the new file. Replace each `<…>` with the value you read; every number must be a positive integer.

```powershell
$elig = 'storage/garment-free-eligibility.json'
$attestation = [ordered]@{
  plan = 'Free'; verified_in_console = $true; process_key_matches_project = $true
  organization = '<organization name>'; project = '<project name>'
  checked_at = (Get-Date).ToString('o')
  model_limits = [ordered]@{
    'openai/gpt-oss-120b' = [ordered]@{ rpm = <n>; rpd = <n>; tpm = <n>; tpd = <n> }
    'qwen/qwen3.8-27b'    = [ordered]@{ rpm = <n>; rpd = <n>; tpm = <n>; tpd = <n> }
  }
  model_limits_source = 'Groq Console, organization and project limits pages; stricter value recorded'
}
# Write UTF-8 WITHOUT a byte-order mark. Windows PowerShell 5.1 `Set-Content -Encoding utf8` adds a BOM,
# and the runner then rejects the file as an invalid attestation (verified 10 Dec).
[System.IO.File]::WriteAllText((Join-Path (Get-Location) $elig), ($attestation | ConvertTo-Json -Depth 5), (New-Object System.Text.UTF8Encoding $false))
& $py -c "import sys; sys.path.insert(0,'.'); from pathlib import Path; from scripts.review_eval.quota import read_eligibility as r; ok, why = r(Path(sys.argv[1]), {'openai/gpt-oss-120b','qwen/qwen3.8-27b'}); print('ATTESTATION VALID' if ok else 'ATTESTATION REJECTED: ' + why)" $elig
```

The file must not contain the key. Complete step 12 within 24 hours of `checked_at`, or renew again.

## 9. Securely configure the API key (🔴 enables step 12)

Only in the window that will run step 12, and only immediately before it:

```powershell
$secure = Read-Host 'Groq API key for the attested project' -AsSecureString
$env:GROQ_API_KEY = [System.Net.NetworkCredential]::new('', $secure).Password
Remove-Variable secure
```

After the run: `Remove-Item Env:GROQ_API_KEY`. Never echo the variable, paste the key into a command, or start `uvicorn` in this window.

## 10. Verify quota admission against the renewed limits (🟢, run before step 9)

```powershell
& $py -m scripts.review_eval.validation_preparation admission `
  storage/validation-preparation-20261210/recalc-113104/criterion-reservations.json `
  "storage/validation-preparation-20261210/request-admission-verified-$(Get-Date -Format yyyyMMddHHmmss).json" `
  --eligibility $elig
```

GO only when all of the following hold:

- `"limit_basis": "verified"`.
- No request shows `BLOCKED_OVERSIZED`.
- `"version_b": { ... "quota_go": true }`. All six `version_b.checks` are true. That covers: verified limits, all ten configurations measured, no oversized request, and ceilings within TPD and the runner caps after the ledger's own 24-hour usage.
- `version_b.by_model[*].ceiling_tokens` also fits the usage you saw in the Console (the ledger only knows runner traffic).
- GAR-30 and GAR-33 fit within the verified TPM, and also within any ITPM/OTPM you recorded.

If the verified TPM is below 7,538, the two image primaries will be **rejected at preflight**. Stop and report this; do not change the request construction.

## 11. Inspect the prepared checkpoint (🟢)

```powershell
$prepared = 'storage/validation-preparation-20261210/live-diagnostic/seven-case-with-formal-smoke'   # checkpoint B (recommended)
Get-Content "$prepared/preparation-summary.json"
Get-Content "$prepared/estimate.json"
Invoke-Item "$prepared/dashboard.html"
(Get-FileHash "$prepared/checkpoint.json" -Algorithm SHA256).Hash   # expect F9C0B89A…10E9A
# Proves: exactly the ten Version B rows, none executed, smoke rows GAR-01..05, gate not yet passed,
# and every prompt/config/dataset/model/implementation fingerprint still matches. Expect "passed": true.
& $py -m scripts.review_eval.validation_preparation verify-checkpoint $prepared --expect-sha256 f9c0b89af48176baa9500ae8c12a256803734c401aa73c5557905c5357210e9a
```

Checkpoint A (`…/seven-case`, hash `49711DC2…6D776`) runs only GAR-01 and GAR-05 before the unchanged smoke gate holds the rest. See [live-diagnostic-batch.md](live-diagnostic-batch.md) §2.

## 12. Authorize and execute the diagnostic batch (🔴 LIVE)

**GO conditions.** All must be true:

- Step 0 passed.
- The seven-case approval row in step 7 is signed.
- The step 8 attestation is less than 24 hours old.
- Step 10 is GO.
- You have explicitly authorized this run.

**a. Copy the prepared checkpoint** (🟢), so the prepared copy stays pristine:

```powershell
$run = "storage/validation-preparation-20261210/live-diagnostic/run-$(Get-Date -Format yyyyMMddHHmmss)"
Copy-Item -Recurse $prepared $run
```

**b. Execute in three stops** (🔴). Use a new window that has **not** run `uvicorn`. Run the common session setup, set `$elig` from step 8, then do step 9 in this same window. Inspect the run reports after each command before running the next.

```powershell
& $py -m scripts.ai_review_eval --config $cfg --eligibility $elig resume $run --through first-smoke   # GAR-01 only: ≤2 calls
& $py -m scripts.ai_review_eval --config $cfg --eligibility $elig resume $run --through smoke         # GAR-02..05: ≤8 calls; formal gate evaluated
& $py -m scripts.ai_review_eval --config $cfg --eligibility $elig resume $run --through full          # GAR-21, GAR-01 limited/absent, GAR-30, GAR-33: ≤10 calls
Remove-Item Env:GROQ_API_KEY
```

Stop at once on any stop condition in [live-diagnostic-batch.md](live-diagnostic-batch.md) §5. The runner also stops by itself on a smoke-gate block, a critical failure, quota preflight, or an authorization error.

**c. KAI-06 and KAI-46 retests.** These are separate, **pending**, and **not** part of this batch. Each needs its own authorization and runs on the original suite:

```powershell
# 🟢 prepare only
& $py -m scripts.ai_review_eval --config evaluation/ai_review_config.json --eligibility $elig --prepare-only retest KAI-06
& $py -m scripts.ai_review_eval --config evaluation/ai_review_config.json --eligibility $elig --prepare-only retest KAI-46
# 🔴 then, per printed run directory and separate authorization:
# & $py -m scripts.ai_review_eval --config evaluation/ai_review_config.json --eligibility $elig resume <run-dir>
```

## 13. Open the evaluation dashboard (🟢)

```powershell
Invoke-Item "$run/dashboard.html"
Get-Content "$run/executive-summary.md"
```

## 14. Inspect raw versus delivered reviews (🟢)

`garment-model-quality.json` holds the raw primary responses. `garment-application-reliability.json` holds what employees see. To print raw and delivered output side by side for each case:

```powershell
& $py -I -c "import json,sys; s=json.load(open(sys.argv[1],encoding='utf-8'))
for r in s['results']:
  a=r.get('actual',{}); print('=====',r['case']['id'],r['case'].get('variant','original'),r['evaluation']['classification'])
  for c in a.get('provider_trace',[]):
    for t in c['attempts']: print('RAW',c['stage'],c['model'],t.get('status'),t.get('usage'),(t.get('response') or '')[:1500])
  print('DELIVERED',json.dumps(a.get('review'),ensure_ascii=False)[:3000]); print('PERSISTENCE',a.get('persistence'))" "$run/checkpoint.json"
```

The formal runner confirms that the delivered review was **persisted**. It does **not** read History back, and each case's database is discarded after the run. To compare delivered reviews with History without changing the runner or calling Groq, run the offline replay:

```powershell
# 🟢 Run with the key REMOVED. Replays the saved responses through the same endpoints on a mock transport.
Remove-Item Env:GROQ_API_KEY -ErrorAction SilentlyContinue; $env:GROQ_API_KEY = ''
& $py -m scripts.review_eval.validation_preparation history-replay $run "$run-history-replay.json"
```

Every executed case must show `MATCH`. For each case the replay checks that:
1. the replayed requests equal the recorded live requests (model, stage, prompt hash, schema hash, reference IDs and reservations);
2. every saved response was consumed;
3. the replayed delivered review equals the live delivered review, ignoring only `created_at` and `*_ms` timings;
4. History (`GET /api/submissions/{id}/workflow`) equals the delivered review.

A `MISMATCH` lists the differing field paths and is a stop condition. The limitation: History is rebuilt in a disposable database from the exact live model output; it is not the live database itself. The self-test on today's offline audit output matched 10/10 with zero non-loopback sockets, and a one-field tamper was caught (`storage/validation-preparation-20261210/history-replay-selftest/`).

## 15. Compare with the independent ground truth (🟢, Human Evaluator)

```powershell
Copy-Item "$run/garment-adjudication-template.csv" "$run/garment-adjudications.csv"
notepad "$run/garment-adjudications.csv"
```

Fill one row per configuration using [measurement-guide.md](../evaluation/garment_validation_v1/reports/measurement-guide.md) and the frozen per-case expectations in [live-diagnostic-batch.md](live-diagnostic-batch.md) §3. Record `labeler`, and cite the exact span or region in `notes`.

## 16. Generate the final diagnostic report without inference (🟢)

```powershell
Remove-Item Env:GROQ_API_KEY -ErrorAction SilentlyContinue
& $py -m scripts.ai_review_eval --config $cfg report $run
Get-Content "$run/garment-adjudicated-metrics.json"
```

`report` reads only the checkpoint and the adjudication CSV, so it makes no provider calls. Keep `$run`, its `checkpoint.json` hash and the adjudication CSV together as the validation record.

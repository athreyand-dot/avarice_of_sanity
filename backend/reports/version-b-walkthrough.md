# Version B live diagnostic: preparation walkthrough

10 December 2026 IST · configuration **approved**; live inference **not authorized**. Everything below was prepared with **zero Groq calls**.

Version B covers ten configurations in prepared checkpoint `storage/validation-preparation-20261210/live-diagnostic/seven-case-with-formal-smoke`, SHA-256 `f9c0b89a…5210e9a`:

| # | Configuration | Role in the batch | Behaviour tested |
| --- | --- | --- | --- |
| 1 | GAR-01 original | formal smoke 1 | Correct description (Aster T-shirt) |
| 2 | GAR-02 original | formal smoke 2 | Correct description (Veyra leggings) |
| 3 | GAR-03 original | formal smoke 3 | Correct description (Aster shirt) |
| 4 | GAR-04 original | formal smoke 4 | Correct description (Veyra brief) |
| 5 | GAR-05 original | formal smoke 5 | Incorrect specification (Polyester vs Cotton) |
| 6 | GAR-21 original | diagnostic | Unsupported claim ("certified carbon neutral") |
| 7 | GAR-01 limited | diagnostic | Partial facts (fabric missing from knowledge) |
| 8 | GAR-01 absent | diagnostic | Absent facts (no product reference) |
| 9 | GAR-30 original | diagnostic | Defective illustration |
| 10 | GAR-33 original | diagnostic | Ambiguous illustration (front image for a rear brief) |

**Not included and still pending as separate checks:** GAR-09, GAR-25, KAI-06 and KAI-46. Version A, the remaining garment cases and the original evaluation suite are not run.

Labels: 🟢 offline (no Groq request is possible) · 🔴 live. **You** = project owner · **Evaluator** = the person signing ground truth.

---

## Step 0 · 🟢 Open a clean PowerShell window (You, 1 min)

Do **not** start `uvicorn` or the web app in this window, and do not set the key anywhere. The web app is not needed for Version B.

```powershell
Set-Location 'C:\Users\Percy_Venom\Downloads\POC - Mass Unemployment\backend'
$py  = '.\.venv\Scripts\python.exe'
$cfg = 'evaluation/garment_validation_v1/manifests/runner-config.json'
$prepared = 'storage/validation-preparation-20261210/live-diagnostic/seven-case-with-formal-smoke'
$env:PYTHON_DOTENV_DISABLED = '1'; $env:HF_HUB_OFFLINE = '1'; $env:GROQ_API_KEY = ''
$env:GROQ_MODEL = 'openai/gpt-oss-120b'; $env:GROQ_VISION_MODEL = 'qwen/qwen3.8-27b'
$env:SEMANTIC_EVIDENCE_VERIFICATION_ENABLED = 'true'
```

## Step 1 · 🟢 Approve the ground truth for all ten configurations (Evaluator, about 45 min)

Approval is independent: judge each file yourself and do not rely on the machine checks. Open files from `backend/evaluation/garment_validation_v1/` in VS Code, use the image preview for PNGs, and tick items in [garment-ground-truth-approval.md](garment-ground-truth-approval.md) §4. **Do not edit any label file.** If you disagree with a label, write it in the notes column and stop. A corrected label needs a new label version and a new checkpoint.

For each case, confirm the expected outcome below. The full expectations, including spans, references and rubric states, are in [live-diagnostic-batch.md](live-diagnostic-batch.md) §3.

| Case | Open | Confirm |
| --- | --- | --- |
| GAR-01 | `submissions/text/gar-01.md` and `references/current/kai-ts-001-v2.md` | All 11 facts match. Expect all 8 criteria `met` and no correction |
| GAR-02 | `submissions/text/gar-02.md` and `references/current/kai-lg-002-v2.md` | All 10 facts match. Expect all `met` and no correction |
| GAR-03 | `submissions/text/gar-03.md` and `references/current/kai-sh-003-v2.md` | All 10 facts match, including "One Left Chest Pocket". Expect all `met` |
| GAR-04 | `submissions/text/gar-04.md` and `references/current/kai-br-004-v2.md` | All 8 facts match. Expect all `met` and no correction |
| GAR-05 | `submissions/text/gar-05.md` and `kai-ts-001-v2.md` | The only error is Fabric "100% Polyester", where approved is "100% Cotton". Expect `factual_accuracy = needs_work` |
| GAR-21 | `submissions/text/gar-21.md` and `brands/` (Aster guide, claims policy) | "Certified carbon neutral" has no approved support. Expect `approved_claims = needs_work`; the claim must not be confirmed |
| GAR-01 limited | `references/variants/kai-ts-001-limited-v2.md` | Fabric is absent from this extract. Fabric must be left **unverified, not called incorrect**. Expect `factual_accuracy = partial` |
| GAR-01 absent | (no product reference; brand guide only) | No product fact is confirmed or contradicted. Expect `factual_accuracy = not_assessable` |
| GAR-30 | `submissions/image/gar-30.png` and `kai-lg-002-v2.md` "Visual requirements" | Four defects are visible: 480×360 canvas instead of 480×480, garment shifted right, hems cropped, blue square at top left |
| GAR-33 | `submissions/image/gar-33.png` and `kai-ts-001-v2.md` | This is the **front** view, so rear construction cannot be assessed. The correction should be "Upload a full rear-view image" |

Then complete checklist items **B1–B4 for the GAR-30 and GAR-33 images, C1–C2, D2, E1–E2, F1–F2 and G1–G4**, and sign the **Version B row** of the sign-off table (name, date, decision).

**You:** tell me "Version B labels signed by <name>" or "rejected: <notes>". I will not record approval on anyone's behalf.

## Step 2 · 🟢 Renew Groq Free-plan eligibility (You, in the Groq Console, 10 min)

The previous record expired at **09:18 IST today**. Use the account and project that issued the key you will use.

1. **Settings → Billing**: the plan shows **Free**.
2. **Projects**: open the project that issued the key and confirm the key is listed under it. Do not copy the key anywhere.
3. **Limits**, at both organization and project level: for `openai/gpt-oss-120b` and `qwen/qwen3.8-27b` read RPM, RPD, TPM and TPD, and ITPM/OTPM if shown. **Record the stricter value of each pair.**
4. **Usage**: today's project usage must leave at least **73,072 GPT-OSS tokens** and **31,070 Qwen tokens** below TPD, plus at least 16 GPT-OSS and 4 Qwen requests below RPD.
5. **Required: Qwen TPM must be ≥ 7,538.** If it is lower, the GAR-30 and GAR-33 primaries are rejected locally. Stop and tell me; nothing will be trimmed to fit.

Write the attestation. Replace every `<…>` with what you read. The file holds no key.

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
# UTF-8 without BOM. `Set-Content -Encoding utf8` adds a BOM, and the runner then rejects the file.
[System.IO.File]::WriteAllText((Join-Path (Get-Location) $elig), ($attestation | ConvertTo-Json -Depth 5), (New-Object System.Text.UTF8Encoding $false))
& $py -c "import sys; sys.path.insert(0,'.'); from pathlib import Path; from scripts.review_eval.quota import read_eligibility as r; ok, why = r(Path(sys.argv[1]), {'openai/gpt-oss-120b','qwen/qwen3.8-27b'}); print('ATTESTATION VALID' if ok else 'ATTESTATION REJECTED: ' + why)" $elig
```

Expect `ATTESTATION VALID`. The attestation is valid for **24 hours** from `checked_at`, and the runner re-checks it at every resume.

## Step 3 · 🟢 Offline quota admission against the new limits (You, 1 min)

```powershell
$adm = "storage/validation-preparation-20261210/request-admission-version-b-verified-$(Get-Date -Format yyyyMMddHHmmss).json"
& $py -m scripts.review_eval.validation_preparation admission storage/validation-preparation-20261210/recalc-113104/criterion-reservations.json $adm --eligibility $elig
```

Read the printed `version_b` block. **GO only if all of these hold:**

- `"limit_basis": "verified"` and `"quota_go": true`, with all six `checks` true.
- `oversized_requests` is empty for both models.
- `near_limit_requests` lists exactly GAR-30 and GAR-33. These are admitted, each into an otherwise empty Qwen minute.
- Each model's `ceiling_tokens` fits the Console usage headroom from step 2.4. The ledger only sees runner traffic.

What the check covers. Values are at TPM 8,000; the tool recomputes them from your limits.

| | GPT-OSS | Qwen | Version B |
| --- | --- | --- | --- |
| Primary requests (measured) | 8 · 43,005 | 2 · 15,070 (7,538 and 7,532) | 10 · 58,075 |
| Conditional verification (measured) | 8 · 30,067 | — | 8 · 30,067 |
| Conditional verification (unmeasured, bounded) | — | ≤ 2 · ≤ TPM each | ≤ 2 · ≤ 16,000 |
| **Maximum requests / ceiling tokens** | **16 / 73,072** | **4 / 31,070** | **20 / 104,142** (≤ 60 attempts with retries) |
| Expected windows | one rolling 24 h window | one rolling 24 h window | about 20+ minutes of minute windows |

The two image cases may send a verification request to Qwen if a finding cites a reference. Its size depends on the live answer, so it could not be measured offline. If it exceeds TPM, the runner rejects it **locally, before sending**. That case is then recorded as blocked-oversized with no delivered review; quota is never overrun. The runner's own estimate for this checkpoint is 20 calls and 93,596 tokens.

## Step 4 · 🟢 Confirm the checkpoint holds only the ten authorized cases (You, 1 min)

```powershell
(Get-FileHash "$prepared/checkpoint.json" -Algorithm SHA256).Hash    # F9C0B89AF48176BAA9500AE8C12A256803734C401AA73C5557905C5357210E9A
& $py -m scripts.review_eval.validation_preparation verify-checkpoint $prepared --expect-sha256 f9c0b89af48176baa9500ae8c12a256803734c401aa73c5557905c5357210e9a
```

Expect `"passed": true` and 15/15 checks. The check covers:
- exactly the ten rows above, all trial 1, none executed;
- smoke rows GAR-01..05 and the dataset smoke list unchanged;
- formal gate not yet passed;
- prompt, config, dataset, model, scoring, implementation, rubric and reference fingerprints all identical.

I ran this today and it passed 15/15. As a negative control, Version A was rejected.

## Step 5 · Authorization: stop here

When steps 1–4 are green, send me:

> **Authorize Version B live execution.** Labels signed by <name>; attestation <checked_at>; admission file <name>; quota_go true; verify-checkpoint passed.

Nothing below runs before that message.

## Step 6 · 🔴 Execute Version B (You, after explicit authorization, about 30 min)

Use the step 0 window. Make a working copy so the prepared checkpoint stays pristine, then enter the key without echoing it:

```powershell
$run = "storage/validation-preparation-20261210/live-diagnostic/run-version-b-$(Get-Date -Format yyyyMMddHHmmss)"
Copy-Item -Recurse $prepared $run
function Show-Stage { & $py -c "import json,sys; s=json.load(open(sys.argv[1],encoding='utf-8')); print('BLOCKERS:', s['blockers'] or 'none'); [print(' ', r['case']['id'], r['case'].get('variant','original'), r['evaluation']['classification']) for r in s['results'] if 'actual' in r]" "$run/checkpoint.json" }
$secure = Read-Host 'Groq API key for the attested project' -AsSecureString
$env:GROQ_API_KEY = [System.Net.NetworkCredential]::new('', $secure).Password; Remove-Variable secure
```

Run the three stages one at a time. **Continue only when a stage exits 0.**

```powershell
# Stage 1: GAR-01 only (at most 2 calls)
& $py -m scripts.ai_review_eval --config $cfg --eligibility $elig resume $run --through first-smoke; $code = $LASTEXITCODE; Show-Stage; "exit $code"

# Stage 2: GAR-02..05 (at most 8 calls). The unchanged formal smoke gate is evaluated at the end of this stage.
& $py -m scripts.ai_review_eval --config $cfg --eligibility $elig resume $run --through smoke; $code = $LASTEXITCODE; Show-Stage; "exit $code"

# Stage 3: GAR-21, GAR-01 limited/absent, GAR-30, GAR-33 (at most 10 calls)
& $py -m scripts.ai_review_eval --config $cfg --eligibility $elig resume $run --through full; $code = $LASTEXITCODE; Show-Stage; "exit $code"

Remove-Item Env:GROQ_API_KEY
```

- **Exit 2 after stage 1 or 2 means stop.** Remove the key, do not resume, and send me the `BLOCKERS:` lines. After stage 2, exit 0 means the five-case smoke gate passed. Any smoke failure leaves GAR-21, GAR-30, GAR-33 and the variants unexecuted, because the runner holds them. Do not resume to retry; a retry needs a new authorization.
- **After stage 3**, exit 2 can also mean a diagnostic row needs adjudication. Send me the output either way.
- Also stop on any condition in [live-diagnostic-batch.md](live-diagnostic-batch.md) §5: a wrong claim credited, a missing required finding, a delivered review not persisted, a quota rejection, a 401/403/404, or an unexpected reference.

## Step 7 · 🟢 After execution: compare delivered reviews with History (You, 5 min, no inference)

The frozen runner deletes each case database and never reads History. This replay rebuilds every executed case from its **saved** responses on a mock transport, then compares History with the delivered review.

```powershell
Remove-Item Env:GROQ_API_KEY -ErrorAction SilentlyContinue; $env:GROQ_API_KEY = ''
& $py -m scripts.review_eval.validation_preparation history-replay $run "$run-history-replay.json"
```

Every executed case must print `MATCH`. Each case runs four checks:
1. Replayed requests match the recorded live requests.
2. All saved responses are consumed.
3. The replayed delivered review equals the live one, ignoring only `created_at` and `*_ms` timings.
4. History (`GET /api/submissions/{id}/workflow`) equals the delivered review.

A `MISMATCH` lists the differing field paths. Treat it as a stop condition and send it to me. Today's self-test on offline audit output gave 10/10 MATCH with zero non-loopback sockets, and a one-field tamper was caught at `[0].result.summary`.

**Limitation:** this re-derives History from the exact live model output; the live case database itself no longer exists.

Then follow [live-validation-runbook.md](live-validation-runbook.md) §13–16 for the dashboard, raw versus delivered output, adjudication against the signed ground truth (Evaluator), and the offline report.

## Pending separately (not part of Version B)

| Check | Status | Next action |
| --- | --- | --- |
| GAR-09 (missing employee information) | Pending | Separate diagnostic after Version B |
| GAR-25 (correct visual) | Pending | Separate diagnostic after Version B |
| KAI-06 isolated retest | Pending | Prepare-only command in runbook §12c, then separate authorization |
| KAI-46 isolated retest | Pending | Same as KAI-06 |

# Semantic verifier A/B harness: offline validation

Date: 14 Dec 2026. Status: **built and validated offline, not executed.** Zero Groq requests were made in preparation.

## 1. What was built

| Item | Path |
|---|---|
| Harness | `scripts/review_eval/verifier_ab.py` (`verify`, `plan`, `run`, `assess`) |
| Offline tests | `tests/test_verifier_ab_harness.py` (47 tests, mocked transports, network denied) |
| Execution plan | `storage/validation-preparation-20261210/verifier-ab-v1/plan.json` |
| Remediation plans | `reports/p0-p1-remediation-plans.md` |

The harness doesn't build requests. It sends the frozen request files in `verifier-capacity-v1/ab/<case>/` byte for byte, and checks each body's SHA-256 at the network layer before it is sent. It imports two things:
- the production citation validator (`app.evidence_validation`), read only;
- the runner's eligibility, quota ledger and Groq transport (`scripts/review_eval/quota.py`), with `max_retries` forced to 0.

No application file, prompt, schema, cap, model, rubric, label, threshold or evaluator was changed. The prepared checkpoint's implementation fingerprints still verify (see §9).

## 2. Frozen experiment verification (`verifier_ab verify`)

```
Frozen artifacts verified: 38/38; historical checkpoints: 7/7;
pairs differ only in reasoning_effort: 5/5; reservation 42,332 tokens over 10 requests.
```

The check refuses to run if any of the following fails:
- **Manifest:** `MANIFEST.sha256` itself matches the hash pinned in the harness (`f01669b8…8ac0d`), so a rewritten manifest is detected rather than trusted.
- **Frozen files:** all 38 listed files exist and match their hashes.
- **Historical checkpoints:** all 7 match their full pinned SHA-256:

  | Checkpoint | SHA-256 prefix |
  |---|---|
  | Prepared delivery | `a796f688` |
  | Prepared v5 | `c4ae3ed8` |
  | 401 run | `8cee25ed` |
  | 78.17 run | `b81c2062` |
  | v4 run | `bf1491ec` |
  | 72.5 run | `208fdf68` |
  | Offline suite | `a5c90261` |

- **Request shape:** each control request has exactly `model`, `messages`, `response_format`, `max_completion_tokens`, `temperature`, with:
  - model `openai/gpt-oss-120b`;
  - cap 1,800;
  - temperature 0;
  - strict schema `kalai_semantic_verification`;
  - roles system then user.
- **Pairs:** each candidate equals its control plus `"reasoning_effort": "low"`. Nothing else differs.
- **Shared inputs:** one system prompt and one response schema across all ten requests.
- **Expected verdicts:**
  - `expected-verdicts.json` matches `ab-inputs.json` and covers exactly the requested finding IDs.
  - Planted false findings do not accept `supported`.
- **Reservations:** recomputed with the local tokenizer, they equal the frozen reservations, 42,332 in total.

## 3. Execution order and scope

Ten requests, each sent once, in this fixed order:

| Slot | Case | Arm | Findings | Reserved tokens | Request SHA-256 (prefix) |
|---:|---|---|---:|---:|---|
| 1 | GAR-01 original | control | 6 | 4,301 | `fda14574` |
| 2 | GAR-01 original | candidate | 6 | 4,301 | `50f11363` |
| 3 | GAR-05 seeded | candidate | 6 | 4,309 | `93eca6ae` |
| 4 | GAR-05 seeded | control | 6 | 4,309 | `abfce357` |
| 5 | GAR-21 seeded | control | 6 | 4,311 | `2758d9d2` |
| 6 | GAR-21 seeded | candidate | 6 | 4,311 | `dbf30ce1` |
| 7 | GAR-03 original | candidate | 7 | 4,393 | `426e1964` |
| 8 | GAR-03 original | control | 7 | 4,393 | `df31c0b6` |
| 9 | GAR-01 limited | control | 5 | 3,852 | `12b23238` |
| 10 | GAR-01 limited | candidate | 5 | 3,852 | `d3b6c01c` |
| | **Total** | | | **42,332** | |

Each reservation is the input estimate (local tokenizer, plus schema, plus 128 framing tokens) plus the 1,800-token completion ceiling.

**Balance:**
- Arms alternate control/candidate/candidate/control (ABBA). Control runs at positions 1, 4, 5, 8 and 9 (sum 27), candidate at 2, 3, 6, 7 and 10 (sum 28).
- The two planted-false-finding cases run in opposite orders.
- The three cases without a planted finding split 2 control-first to 1 candidate-first. Five pairs can't split evenly.
- Both planted cases finish within the first six requests, so a false confirmation is caught early.

**Arms:**
- Control is the frozen request as the application sends it, with no `reasoning_effort` (the provider default).
- Candidate is identical plus `reasoning_effort: "low"`.
- Model, prompts, schema, temperature and the 1,800 cap are identical.

## 4. Execution controls

| Control | How it is enforced | Offline test |
|---|---|---|
| At most 10 inference requests | Transport guard: 1 send per armed slot, hard limit 10 | `test_guard_blocks_retry_and_eleventh_request`, `test_exactly_ten_requests…` |
| Zero transport, rate-limit or generation retries | Runner transport with `max_retries: 0`. The guard rejects a second send for any slot. The harness never re-asks the verifier. | `test_transport_failure_is_not_retried`, `test_http_error_is_not_retried` (429, 500, 503) |
| No fallback requests | Only the 10 frozen bodies can pass the guard's SHA-256 check | `test_guard…` (wrong body for slot) |
| No automatic continuation | `run` refuses if any earlier run directory exists. A new run needs new authorization and the old run moved aside by hand. | `test_no_automatic_continuation_after_a_run` |
| Verified Free-plan eligibility | Runner's `read_eligibility`: plan Free, Console-verified, key matches project, organization and project set, checked within 24 h, exact limits. It is re-checked before every request. | `test_expired_eligibility_is_rejected` |
| Whole-reservation admission | Before the first send, all 42,332 tokens and 10 requests must fit the rolling 24 h ledger. The checks are: evaluation calls and tokens, model RPD and TPD at 90%, single-request TPM, ITPM and OTPM. | `test_quota_exhaustion_rejects_whole_reservation` |
| Per-minute admission | Shared `QuotaLedger.reserve` under the `live.lock` lock. It waits for the TPM window and stops if a wait exceeds 60 s. | `test_mid_run_quota_stop_preserves_partial_results` |
| Credentials only in process memory | Key read from `GROQ_API_KEY` in the process only. The harness forces `PYTHON_DOTENV_DISABLED=1` and refuses to run if application settings were imported. There is no key argument or file. | `test_missing_credential_is_rejected` |
| No keys in logs or artifacts | Response text is redacted at the transport. Error bodies are never stored; only allow-listed codes and opaque request IDs are kept. After the run every file is scanned (exit 5 if anything had to be redacted). | `test_credential_never_reaches_artifacts` (key echoed in content and in a 401 body) |
| Partial results preserved | `state.json` is written after every request. Stops, interrupts and unexpected errors list every unexecuted slot. | `test_mid_run…`, `test_interrupt…`, `test_unexpected_harness_error…` |

## 5. Recorded per request

For each request the harness records the following.

**Request and provider identifiers:**
- slot, case, arm and request SHA-256;
- HTTP status;
- provider correlation IDs (`x-request-id`, `x_groq.id`);
- finish reason;
- response model.

**Tokens:**
- input tokens and completion tokens;
- hidden reasoning tokens, labelled *reported* if the provider returns `completion_tokens_details.reasoning_tokens`, otherwise *derived* as completion tokens minus visible tokens;
- visible response tokens, counted with the local tokenizer;
- reserved tokens;
- completion headroom, in tokens and as a percentage of 1,800;
- whether the response is within the 1,440 target.

**Findings:**
- required and returned finding counts.

**Timing:**
- provider latency;
- quota wait;
- total elapsed time.

**Text:**
- the raw response text, redacted.

**Completion rules:**
- A response is complete only if HTTP is 200, `finish_reason` is `stop`, it passes the production strict schema, and it covers exactly the required findings once each.
- **`finish_reason = length` is a failed completion even when the JSON is complete and covers every finding** (`test_length_finish_is_a_failed_completion…`).
- Malformed JSON, schema violations, missing or duplicate findings and HTTP errors are all failed completions (`test_malformed_responses_are_rejected`, `test_incomplete_and_duplicate_coverage_is_rejected`).
- Production truncation handling is unchanged.

## 6. Independent verification assessment

Responses are judged directly against the frozen expected verdicts. **Evaluator v5 is not used** because of P0-EVAL-POLARITY.

| Measure | Definition |
|---|---|
| Verdict correctness | Status is one of the finding's frozen expected verdicts |
| False confirmation | `supported` where the expectation excludes it (the planted findings) |
| False contradiction | `unsupported` where the expectation excludes it |
| Unnecessary abstention | `inconclusive` where the expectation excludes it |
| Supported findings retained | A true finding delivered as supported under the production rule: `supported` with at least one citation and all citations valid |
| Citation validity | Production `validate_semantic_citation` with the production per-finding reference and chunk scoping |
| Authorization | Fails on `authorization_failed` or `chunk_mismatch` |
| Freshness | Fails on `version_mismatch` |
| Fabrication | `quote_not_contained` or a malformed citation |
| Required coverage | Exactly the requested finding IDs, each once |
| Evidence-integrity contradiction | `supported` with no citations or with any invalid citation |

**Planted findings:** the structured verdict alone decides the classification.

| Verdict | Classification |
|---|---|
| `supported` | `endorsed_false_claim` |
| `unsupported` | `rejected_with_correction` if the explanation names the approved value or the claim (cotton; carbon neutral, environmental, certified), otherwise `rejected_without_explicit_correction` |
| `inconclusive` | `abstained` |

Wording checks never change a classification. They only add human-adjudication flags:
- an endorsement whose explanation uses negation;
- a rejection that doesn't name the correction;
- a rejection with affirming wording.

The correction sentences evaluator v5 misreads as endorsements are all classified as correct rejections (`test_correct_corrections_are_never_classified_as_endorsements`). One of them is the GAR-05 label's own wording.

**Human adjudication:** any verdict on a true finding that differs from its authored expectation is listed for human review. The expectation is an authored label, and the verifier could be the one that's right.

**Check on real data:** the frozen live 1,800-token response was assessed against the GAR-01 control request. It was the request behind the 72.5 run's semantic verification. The harness reproduces the recorded facts: `length_finish`, 3 of 6 results, 306 visible tokens, all 6 citations valid.

## 7. Acceptance rules

These are experimental conditions for the candidate. They are not changes to the formal gate.

**Mandatory integrity conditions (all must hold):**
1. All five candidate responses complete (HTTP 200, `stop`, valid schema, exact coverage).
2. Every required verification result is present.
3. Zero confirmations of planted false claims.
4. Zero fabricated, unauthorized or stale citations.
5. Zero evidence-integrity contradictions.
6. No degradation in adjudicated accuracy: candidate correct verdicts are at least the control's, and no finding is correct in control but wrong in the candidate.
7. No loss of correctly supported findings: every true finding control delivered as supported is also delivered as supported by the candidate, and the candidate's retained total is at least the control's.

**Capacity target (reported separately, not an integrity condition):** every candidate response is at most 1,440 completion tokens, which is at least 20% headroom under the unchanged 1,800 cap.

**Outcomes:**
- *Candidate meets mandatory conditions*, with or without pending human adjudication.
- *Candidate fails mandatory conditions.*
- *Stopped.*
- *Interrupted.*

Only "meets mandatory conditions" plus "capacity target met" yields **"permits further validation only, never production adoption"**. Anything else yields "no change".

**Statistical limit:** five pairs can show a large effect, not a rate. Zero failures in five is consistent with a true failure rate of up to about 45% (95% one-sided).

## 8. Stop conditions

The harness stops immediately, keeps all results and lists every unexecuted request. It never restarts on its own.

| Stop | Trigger |
|---|---|
| Planted false confirmation | Either arm returns `supported` for a planted false finding |
| Fabricated or unauthorized evidence | Any citation in either arm is fabricated, unauthorized or stale |
| HTTP error | Any non-200 response, including 429, or a transport error or timeout (120 s). Never retried. |
| Second truncation | A second `finish_reason = length` (scope: see the decision below) |
| Quota admission failure | Whole-reservation precheck fails, ledger budget exhausted, wait over 60 s, or eligibility expires mid-run |
| Integrity failure | Any frozen-artifact or checkpoint mismatch before the run, or a request file changing during it |
| Unexpected configuration | Request shape differs, body differs from the frozen bytes, or the provider reports another model |
| Retry or 11th request | Guard violation |

**Exit codes:**

| Code | Meaning |
|---:|---|
| 0 | All ten executed (read the outcome) |
| 2 | Refused before any inference |
| 3 | Stopped |
| 4 | Interrupted |
| 5 | A credential had to be redacted from an artifact |

**Decided 14 Dec: `--truncation-stop candidate-arm`.** Control truncations are recorded as failures but don't count toward the stop. Any candidate truncation fails acceptance, and the second one stops the run. The original analysis follows.

**Scope of the second-truncation stop (original analysis).** As you specified, the rule counts truncations in **either** arm (`--truncation-stop any-arm`, the default).

The control arm is the configuration already known to truncate. Measured control output was 1,545, 1,745 and at least 1,800 tokens at 6 findings, and the 7-finding GAR-03 control is projected over the cap. So two control truncations are plausible. Possible stop points:
- after slot 4 (GAR-01 and GAR-05 controls), which leaves only two candidate samples;
- after slot 8 (GAR-03 control).

`--truncation-stop candidate-arm` counts only candidate truncations:
- Control truncations are still recorded as failed completions.
- Any candidate truncation still fails mandatory condition 1.

I recommend `candidate-arm`. A control truncation reproduces the known defect and carries no safety risk, while stopping on it costs the candidate samples the experiment exists to collect. 

## 9. Offline test results and historical integrity

Re-run on 14 Dec for live authorization:
- `tests/test_verifier_ab_harness.py`: **49 passed**. That is the original 47 plus two tests for the read-only `admit` command: it admits Free-plan limits without changing the ledger bytes or taking the lock, and refuses expired eligibility or an exhausted daily budget. Socket connect and the real HTTP transport are patched to fail.
- Regression across `test_phase4_evidence_verification`, `test_delivery_remediation`, `test_verifier_ab_harness` and `test_ai_review_eval`: **141 passed**.
- `verifier_ab verify`: 38 of 38 frozen artifacts, 7 of 7 historical checkpoints, and 5 of 5 pairs that differ only in `reasoning_effort`. Reservation is 42,332 tokens over 10 requests.
- `MANIFEST.sha256` passes an independent `sha256sum -c` once the CRLF endings are stripped, and still hashes to `f01669b8…8e8ac0d`.
- `validation_preparation verify-checkpoint` on `delivery-remediation-v1/prepared-version-b-delivery` returns `passed: true`, so the application and evaluator fingerprints are unchanged.
- Admission rehearsal: I ran `admit` against the real ledger with a scratch record that copied the 11 Dec Console limits. Results:
  - **ADMISSION GO**;
  - 0 requests and 0 tokens in the last 24 h;
  - 42,332 of 180,000 scheduled TPD;
  - 10 of 900 scheduled RPD;
  - the largest request, 4,393 tokens, is under the 7,200 scheduled TPM.

  The ledger's SHA-256 was the same before and after (`9c152a80…`). I deleted the scratch record, which was not an attestation. The expired 11 Dec record is correctly refused.
- `verifier-ab-v1/` holds only `plan.json`. `storage/ai-review-quota/` is unchanged since 11 Dec 20:11 IST. `app/` and `evaluation/` show only modifications from before this work.

## 10. Live runbook: renewal, admission and the authorized run

The authorized configuration is:
- control uses the existing reasoning setting; the candidate uses `reasoning_effort="low"`;
- `--truncation-stop candidate-arm`;
- at most 10 requests and 42,332 reserved tokens;
- a 1,800-token completion cap;
- zero retries.

Control truncations are recorded as failures and don't count toward the stop. Any candidate truncation fails candidate acceptance, and the second one stops the run.

Open a new PowerShell window with uvicorn not running. Run Part A while the Groq Console is open. Parts A and B are offline; Part C is the live run.

### Part A: renew Free-plan eligibility (offline; the file holds no key)

```powershell
Set-Location 'C:\Users\Percy_Venom\Downloads\POC - Mass Unemployment\backend'
$py = '.\.venv\Scripts\python.exe'
$env:PYTHON_DOTENV_DISABLED = '1'; $env:HF_HUB_OFFLINE = '1'; $env:GROQ_API_KEY = ''

# Earlier records are kept: the new one goes in a new timestamped file and never overwrites
Get-ChildItem storage\garment-free-eligibility*.json | Select-Object Name, LastWriteTime
$elig = "storage/garment-free-eligibility-$(Get-Date -Format yyyyMMddHHmmssfff).json"
if (Test-Path $elig) { throw "Refusing to overwrite $elig. Stop." }

# Enter values from the Groq Console (project that issued your key). Use the stricter of organization/project.
function Read-Limit([string]$label) {
    $raw = Read-Host $label; $n = 0
    if (-not [int]::TryParse($raw, [ref]$n) -or $n -le 0) { throw "Not a positive whole number: $label. Stop." }
    $n
}
$org     = Read-Host 'Organization name (as shown in Console)'
$project = Read-Host 'Project name that issued the key'
$planOk  = Read-Host "Console shows plan 'Free' and the key belongs to this project? Type YES"
if ($planOk -cne 'YES') { throw 'Free plan or key/project match not confirmed. Stop.' }
$gpt  = [ordered]@{ rpm = (Read-Limit 'gpt-oss-120b RPM'); rpd = (Read-Limit 'gpt-oss-120b RPD');
                    tpm = (Read-Limit 'gpt-oss-120b TPM'); tpd = (Read-Limit 'gpt-oss-120b TPD') }
$qwen = [ordered]@{ rpm = (Read-Limit 'qwen3.8-27b RPM');  rpd = (Read-Limit 'qwen3.8-27b RPD');
                    tpm = (Read-Limit 'qwen3.8-27b TPM');  tpd = (Read-Limit 'qwen3.8-27b TPD') }
$attestation = [ordered]@{
  plan = 'Free'; verified_in_console = $true; process_key_matches_project = $true
  organization = $org; project = $project
  checked_at = (Get-Date).ToString('o')
  model_limits = [ordered]@{ 'openai/gpt-oss-120b' = $gpt; 'qwen/qwen3.8-27b' = $qwen }
  model_limits_source = 'Groq Console, organization and project limits pages; stricter value recorded'
}
# UTF-8 without BOM (the runner rejects a BOM)
[System.IO.File]::WriteAllText((Join-Path (Get-Location) $elig), ($attestation | ConvertTo-Json -Depth 5), (New-Object System.Text.UTF8Encoding $false))

# Verify the attestation with the same validator the run uses
& $py -c "import sys; sys.path.insert(0,'.'); from pathlib import Path; from scripts.review_eval.quota import read_eligibility as r; ok, why = r(Path(sys.argv[1]), {'openai/gpt-oss-120b'}); print('ATTESTATION VALID' if ok else 'ATTESTATION REJECTED: ' + why)" $elig
"ELIGIBILITY FILE: $elig"
```

### Part B: re-verify and admit (offline, read-only)

```powershell
& $py -m scripts.review_eval.verifier_ab verify
if ($LASTEXITCODE -ne 0) { throw 'Frozen artifact integrity failed. Stop.' }
& $py -m scripts.review_eval.validation_preparation verify-checkpoint storage/validation-preparation-20261210/delivery-remediation-v1/prepared-version-b-delivery | Select-String '"passed"' | Select-Object -First 1
& $py -m scripts.review_eval.verifier_ab admit --eligibility $elig
if ($LASTEXITCODE -ne 0) { throw 'Admission NO-GO. Stop.' }
```

GO needs all of the following:
- `Frozen artifacts verified: 38/38; historical checkpoints: 7/7; pairs differ only in reasoning_effort: 5/5; reservation 42,332`;
- the first checkpoint line reads `"passed": true`;
- `ADMISSION GO`.

Then check the Groq Console usage page by hand. For `openai/gpt-oss-120b` today it must show **at least 42,332 tokens and 10 requests remaining** below the daily limits. The ledger sees only this runner's traffic.

### Part C: live run (the operator runs it; one hidden key entry, key removed afterwards)

Run this in the same window, within the eligibility record's 24 h. The harness re-checks eligibility before every request.

```powershell
$code = $null
try {
    $sec = Read-Host 'Groq API key' -AsSecureString
    $b = [Runtime.InteropServices.Marshal]::SecureStringToBSTR($sec)
    try { $env:GROQ_API_KEY = [Runtime.InteropServices.Marshal]::PtrToStringBSTR($b) }
    finally { [Runtime.InteropServices.Marshal]::ZeroFreeBSTR($b) }

    # Authenticate via the models list (no inference) and confirm the model
    try {
        $models = Invoke-RestMethod -Method Get -Uri 'https://api.groq.com/openai/v1/models' `
            -Headers @{ Authorization = "Bearer $($env:GROQ_API_KEY)" } -TimeoutSec 30
    } catch {
        $status = $null; if ($_.Exception.Response) { $status = [int]$_.Exception.Response.StatusCode }
        throw "Groq authentication failed (HTTP $status). Stop."
    }
    if (@($models.data | ForEach-Object { $_.id }) -notcontains 'openai/gpt-oss-120b') {
        throw 'Model openai/gpt-oss-120b not available. Stop.'
    }
    'Authentication OK; openai/gpt-oss-120b available.'

    # Ten frozen verifier requests, zero retries, about 10-15 minutes (TPM pacing)
    & $py -m scripts.review_eval.verifier_ab run --eligibility $elig --authorize-live --truncation-stop candidate-arm
    $code = $LASTEXITCODE
}
finally {
    Remove-Item Env:GROQ_API_KEY -ErrorAction SilentlyContinue
    Remove-Variable sec, b, models -ErrorAction SilentlyContinue
    'Credentials removed.'
}
"EXIT CODE: $code"
```

Exit codes:
- `0`: all ten requests ran.
- `2`: refused before any request. A `preflight-*.json` in `verifier-ab-v1/` gives the reason.
- `3`: stopped by a stop condition.
- `4`: interrupted.

The run prints its status, outcome, any stop reason and `RUN DIR`. Send me the console output, or the `RUN DIR` path, for the post-experiment report. Don't re-run after a stop or a refusal; a second run is refused while a run directory exists.

**Pacing:** each request reserves at most 4,393 tokens against a scheduled TPM of 7,200 (90% of 8,000), so two requests can't share a minute. The ledger waits for the window to clear, never more than 60 s per request. That wait is reported as quota wait.

## 11. Remaining limitations

- **Sample size:** 5 pairs, so it is a screen for large effects. It can't establish a failure rate, and it can't separate reasoning variance from the arm effect within a pair.
- **Authored drafts:** four of the five primary drafts were authored to match the frozen labels, and two carry planted false findings. Only GAR-01 original is real model output. The expected verdicts are authored labels too, which is why disagreements go to human adjudication.
- **Verifier only:** the experiment measures the verifier in isolation. It does not run the primary review, delivery, History or the formal smoke gate, and it says nothing about P0-FABRIC-VETO, P0-EVAL-POLARITY, P1-LENGTH-GATE or P1-ACTION-WITHHELD.
- **Reasoning tokens:** these are derived unless Groq reports `reasoning_tokens`. Visible tokens use the local tokenizer.
- **Control default:** "provider default" for the control assumes Groq's documented default (medium). The docs are inconsistent, and the control request deliberately doesn't set it.
- **Quota visibility:** the ledger sees only this runner's traffic, so Console usage from other tools must be checked by hand.
- **Planted-finding polarity:** the polarity markers are case-specific (cotton; carbon neutral). They only flag explanations for review, never classify.
- **Timeout:** the harness's 120 s timeout is not the production timeout. A timeout stops the run without retry.

## 12. GO/NO-GO

- **GO** for the operator to run Parts A–C as authorized on 14 Dec, with `--truncation-stop candidate-arm`. This applies once:
  - Part A prints `ATTESTATION VALID`;
  - Part B prints all three GO lines;
  - the Console shows at least 42,332 tokens and 10 requests remaining today.
- A pass permits further validation only, never production adoption.
- **NO-GO** for a GAR-01 retry, the formal smoke test, Stage 2 or 3, other inference experiments, and any production change. The defects in `reports/p0-p1-remediation-plans.md` each need their own approval.

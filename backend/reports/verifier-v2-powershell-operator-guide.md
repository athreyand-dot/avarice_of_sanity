# Kalai verifier v2 PowerShell operator guide

**Live execution remains unauthorized.** Sections 1–10 cover the ordinary pre-pinned adapter, which requires an independently trusted provider fingerprint before dispatch. The separate observation commands appear at the end of this guide. Steps 4 and 5 include a future authenticated metadata request. Step 8 and the observation launch below would send live inference and require separate explicit authorization. No commands were executed against Groq for this review. [Observation implementation and readiness](verifier-v2-fingerprint-observation-readiness.md)

## Start each fresh PowerShell session

Use Windows PowerShell or PowerShell 7. Run this block in both the operator and reviewer terminals. The authorization working folder holds nonsecret records. It is separate from the frozen fixture directory and all historical runs.

```powershell
$ErrorActionPreference = 'Stop'
$KalaiRepo = 'C:\Users\Percy_Venom\Downloads\POC - Mass Unemployment'
$KalaiBackend = Join-Path $KalaiRepo 'backend'
$KalaiPython = Join-Path $KalaiRepo '.venv\Scripts\python.exe'
Set-Location -LiteralPath $KalaiBackend
$KalaiBundle = Join-Path $KalaiBackend 'storage\validation-preparation-20261210\verifier-ab-v2\fixture-release-review'
$KalaiRuns = Join-Path $KalaiBackend 'storage\validation-preparation-20261210\verifier-ab-v2\live-runs'
$KalaiWork = Join-Path $env:LOCALAPPDATA 'Kalai\VerifierV2Authorization'
New-Item -ItemType Directory -Path $KalaiWork -Force | Out-Null
$KalaiEligibility = Join-Path $KalaiWork 'free-plan-eligibility.json'
$KalaiReviewerRecord = Join-Path $KalaiWork 'reviewer-enrollment.json'
$KalaiReviewKey = Join-Path $env:LOCALAPPDATA 'Kalai\VerifierV2Private\reviewer-ed25519.pem'
$KalaiFixtureApproval = Join-Path $KalaiBundle 'fixture-approval.json'
$KalaiAuthTemplate = Join-Path $KalaiBundle 'final-authorization-template.json'
$KalaiAuthorization = Join-Path $KalaiWork 'live-authorization.json'
$KalaiTools = 'scripts.review_eval.verifier_v2_review_tools'
$KalaiAdapter = 'scripts.review_eval.verifier_ab_v2_live'
$env:PYTHON_DOTENV_DISABLED = '1'
function Write-KalaiJsonNew($Path, $Document) {
    $bytes = [System.Text.UTF8Encoding]::new($false).GetBytes(($Document | ConvertTo-Json -Depth 20) + "`n")
    $stream = [System.IO.File]::Open($Path, [System.IO.FileMode]::CreateNew, [System.IO.FileAccess]::Write)
    try { $stream.Write($bytes, 0, $bytes.Length) } finally { $stream.Dispose() }
}
function Read-KalaiRequiredText([string]$Prompt) {
    $value = (Read-Host $Prompt).Trim()
    if (-not $value) { throw "Missing $Prompt" }
    return $value
}
function Read-KalaiCount([string]$Prompt, [int]$Minimum) {
    $text = (Read-Host $Prompt).Trim()
    $count = 0
    if ($text -notmatch '^[0-9]+$' -or -not [int]::TryParse($text, [ref]$count) -or $count -lt $Minimum) {
        throw "Invalid $Prompt"
    }
    return $count
}
```

## 1. Renew Free-plan eligibility

In the Groq Console, select the key's organization and project. Confirm the organization is on **Free**, that the project permits the intended model, and that the credential belongs to that project. Record the effective model limits and available daily request and token budget at the time of attestation. Use organization headroom and stricter project limits where applicable. Record split input/output limits only when configured. If the console does not establish that at least 12 daily requests and 53,072 daily tokens remain, stop until the evidence is available. Groq's public limit table and the remaining-tokens response header cannot establish the account's daily remainder. [Groq rate limits](https://console.groq.com/docs/rate-limits) · [Project settings](https://console.groq.com/docs/projects) · [Model permissions](https://console.groq.com/docs/model-permissions)

This command creates a new nonsecret attestation. For a renewal after one already exists, set `$KalaiEligibility` to a new filename in `$KalaiWork` and use that exact file throughout. An already approved authorization binds the old file digest and must be approved again if the attestation changes.

```powershell
if ((Read-Host 'Type VERIFIED FREE after checking plan, org, project, key and model permissions') -cne 'VERIFIED FREE') {
    throw 'Free-plan eligibility unverified'
}
$org = Read-KalaiRequiredText 'Groq organization ID or exact recorded name'
$project = Read-KalaiRequiredText 'Groq project ID or exact recorded name'
$modelLimits = [ordered]@{
    rpm = (Read-KalaiCount 'Effective model RPM' 1)
    rpd = (Read-KalaiCount 'Effective model RPD' 1)
    tpm = (Read-KalaiCount 'Effective model TPM' 1)
    tpd = (Read-KalaiCount 'Effective model TPD' 1)
}
$split = Read-Host 'Type BOTH, INPUT, OUTPUT or COMBINED for the configured minute token limits'
if ($split -cnotin @('BOTH', 'INPUT', 'OUTPUT', 'COMBINED')) { throw 'Token-limit configuration not verified' }
if ($split -cin @('BOTH', 'INPUT')) { $modelLimits.itpm = Read-KalaiCount 'Effective ITPM' 1 }
if ($split -cin @('BOTH', 'OUTPUT')) { $modelLimits.otpm = Read-KalaiCount 'Effective OTPM' 1 }
$eligibility = [ordered]@{
    plan = 'Free'
    organization = $org
    project = $project
    process_key_matches_project = $true
    verified_in_console = $true
    checked_at = [DateTimeOffset]::UtcNow.ToString('o')
    model_limits = [ordered]@{ 'openai/gpt-oss-120b' = $modelLimits }
    console_remaining = [ordered]@{
        daily_requests = (Read-KalaiCount 'Verified daily requests remaining' 12)
        daily_tokens = (Read-KalaiCount 'Verified daily tokens remaining' 53072)
    }
    console_evidence_reference = (Read-KalaiRequiredText 'Nonsecret reference for the dated console verification')
}
Write-KalaiJsonNew $KalaiEligibility $eligibility
Get-FileHash -Algorithm SHA256 -LiteralPath $KalaiEligibility
```

## 2. Verify the manifest, request hashes, and local runtime

The local helper rehashes the exact approval file, fixture manifest and twelve bodies, verifies immutable history and code, and recomputes the recorded transport components against the local installation. It cannot establish a provider fingerprint.

```powershell
& $KalaiPython -B -m $KalaiTools verify
if ($LASTEXITCODE -ne 0) { throw 'Fixture or runtime verification failed' }
```

## 3. Perform advisory read-only quota admission

This opens the existing SQLite quota database with SQLite read-only and query-only settings. It checks the full 12-call, 53,072-token plan against the fresh attestation, shared ledger and provider rate state, without taking a live run lock or writing reservations. Live admission is performed again under an exclusive lock just before a separately authorized run.

```powershell
& $KalaiPython -B -m $KalaiTools admit --eligibility $KalaiEligibility
if ($LASTEXITCODE -ne 0) { throw 'Read-only quota admission refused' }
```

## 4. Enter the API key securely for a separately approved metadata check

Define the helper below. This does not read a credential until called. Enter a project-scoped Free-plan key only in the secure prompt in step 5 or step 8. The key is temporarily available to the Python child through the parent process environment. Do not use shell history, command-line arguments, a transcript, or a file for the key. Do not use the project environment file.

```powershell
function Set-KalaiProcessKey {
    $secret = Read-Host 'Enter the approved project Groq key' -AsSecureString
    $pointer = [IntPtr]::Zero
    try {
        $pointer = [Runtime.InteropServices.Marshal]::SecureStringToBSTR($secret)
        $plain = [Runtime.InteropServices.Marshal]::PtrToStringBSTR($pointer)
        if ([string]::IsNullOrWhiteSpace($plain)) { throw 'No key supplied' }
        [Environment]::SetEnvironmentVariable('GROQ_API_KEY', $plain.Trim(), 'Process')
    } finally {
        if ($pointer -ne [IntPtr]::Zero) { [Runtime.InteropServices.Marshal]::ZeroFreeBSTR($pointer) }
        $secret.Dispose()
        Remove-Variable plain -ErrorAction SilentlyContinue
    }
}
function Clear-KalaiProcessKey {
    [Environment]::SetEnvironmentVariable('GROQ_API_KEY', $null, 'Process')
}
```

## 5. Verify credential and model availability without inference

Run only after explicit permission for **one authenticated Models GET**. This checks that the credential can access the Models API and that the exact model appears as available. It makes one metadata request and zero inference requests. It cannot confirm a deployment fingerprint, prove inference would succeed, or replace the console eligibility attestation. Keep its nonsecret HTTP status and model result as review evidence. [Groq Models API](https://console.groq.com/docs/api-reference#list-models)

```powershell
if ((Read-Host 'After explicit authorization for one Models GET, type AUTHORIZED MODELS GET') -cne 'AUTHORIZED MODELS GET') {
    throw 'Metadata check cancelled'
}
try {
    Set-KalaiProcessKey
@'
import os
import httpx

model = "openai/gpt-oss-120b"
try:
    key = os.environ.pop("GROQ_API_KEY").strip()
    with httpx.Client(transport=httpx.HTTPTransport(retries=0, trust_env=False),
                      trust_env=False, follow_redirects=False, timeout=30) as client:
        response = client.get("https://api.groq.com/openai/v1/models", headers={"Authorization": f"Bearer {key}"})
    if response.status_code != 200:
        raise SystemExit(f"Models GET refused, HTTP {response.status_code}")
    models = response.json()["data"]
    available = any(item.get("id") == model and item.get("active", True) is True for item in models)
    print(f"HTTP 200; model={model}; available={available}; inference_requests=0")
    if not available:
        raise SystemExit(3)
except (httpx.HTTPError, ValueError, KeyError, TypeError) as exc:
    raise SystemExit(f"Models GET failed: {type(exc).__name__}")
'@ | & $KalaiPython -B -
    if ($LASTEXITCODE -ne 0) { throw 'Credential or model availability was not verified' }
} finally {
    Clear-KalaiProcessKey
}
```

## 6. Record reviewer enrollment and prepare the authorization record

The application operator enrolls using an encrypted Ed25519 key outside the workspace. The helper can read an existing encrypted Ed25519 key at that location or create one if absent. Only the public key is exported. Keep the private-key folder restricted to the operator account. The project owner must explicitly confirm the operator identity and public key. Enrollment does not grant review authority. The reviewer keeps the encrypted key and passphrase separate from the run artifacts.

```powershell
$reviewerName = Read-KalaiRequiredText 'Application operator reviewer identity'
& $KalaiPython -B -m $KalaiTools enroll --reviewer $reviewerName --key $KalaiReviewKey --record $KalaiReviewerRecord
if ($LASTEXITCODE -ne 0) { throw 'Reviewer enrollment failed' }
Get-Content -Raw -LiteralPath $KalaiReviewerRecord
Get-FileHash -Algorithm SHA256 -LiteralPath $KalaiReviewerRecord
if (Test-Path -LiteralPath $KalaiAuthorization) { throw 'Authorization record already exists' }
Copy-Item -LiteralPath $KalaiAuthTemplate -Destination $KalaiAuthorization
notepad.exe $KalaiAuthorization
```

Complete the copied record with the unique run ID, expiry with offset, independently sourced provider `system_fingerprint` and provenance, exact attested org/project and eligibility file digest, availability evidence, and confirmed reviewer identity, public key and confirmation digest. Keep the exact hashes and limits from the template. Leave `decision` at `pending_live_authorization` until the separate owner decision. The finalized authorized record must say `authorize_one_live_run`; its **exact file bytes** then determine the live pin. A record with a blank or guessed provider fingerprint, or one merely observed under the unimplemented alternative, cannot satisfy this procedure.

```powershell
Get-FileHash -Algorithm SHA256 -LiteralPath $KalaiFixtureApproval
Get-FileHash -Algorithm SHA256 -LiteralPath $KalaiEligibility
Get-FileHash -Algorithm SHA256 -LiteralPath $KalaiAuthorization
```

## 7. Verify the actual release pins

The pins currently show null. After a separate release decision, a later authorized release process would set both pin constants. This guide does not set them. The second command fails unless the installed source pins match the exact fixture approval and authorized live record and that record passes the adapter's model, hashes, version, reviewer and expiration checks.

```powershell
& $KalaiPython -B -m $KalaiTools pins
if ($LASTEXITCODE -ne 0) { throw 'Local release-pin inspection failed' }

# Verification for a future explicitly authorized launch only
& $KalaiPython -B -m $KalaiTools pins --authorization $KalaiAuthorization
if ($LASTEXITCODE -ne 0) { throw 'Both release pins are not verified for this record' }
```

## 8. Run only after explicit live authorization

Use the existing adapter for the independently pre-pinned provider path. Before starting, open the reviewer terminal and complete its initialization. Run steps 2, 3 and 7 again. Confirm eligibility is no older than 24 hours and the authorization has enough validity for the study and its review windows. The adapter enforces the full admission under the shared lock before inference. Do not run it again on the same or a substituted run ID after a stop.

```powershell
& $KalaiPython -B -m $KalaiTools pins --authorization $KalaiAuthorization
if ($LASTEXITCODE -ne 0) { throw 'No verified live release' }
& $KalaiPython -B -m $KalaiTools admit --eligibility $KalaiEligibility
if ($LASTEXITCODE -ne 0) { throw 'No quota admission' }
$runId = (Get-Content -Raw -LiteralPath $KalaiAuthorization | ConvertFrom-Json).run_id
if ((Read-Host "After explicit live authorization, type LAUNCH $runId") -cne "LAUNCH $runId") {
    throw 'Launch cancelled'
}
try {
    Set-KalaiProcessKey
    & $KalaiPython -B -m $KalaiAdapter run --fixture-approval $KalaiFixtureApproval `
        --live-authorization $KalaiAuthorization --eligibility $KalaiEligibility
    $runExit = $LASTEXITCODE
} finally {
    Clear-KalaiProcessKey
}
if ($runExit -ne 0) { Write-Warning "Run stopped or was refused (exit $runExit). Preserve the record. Do not restart." }
```

The adapter counts only its twelve ordered inference dispatches. Zero retries or fallbacks apply at both transport layers. Automatically rejected responses and the first low-reasoning cutoff stop immediately. Only a first inspectable default cutoff can reach signed human clearance to continue diagnostically. It remains incomplete. A second default cutoff stops. No automatic restart or resume is available.

## 9. Inspect and sign each response

When the adapter prints that slot `NN` is waiting, run the below in the reviewer terminal after initialization. `show` joins the frozen request, authorized reference text and adjudications with the exact persisted response and assessment. It includes required and returned findings, expected and actual verdicts, evidence, validated citations, scope or seed flags, and token usage. `form` makes an unsigned template for the exact pending packet. The editor must save that form before signing. The adapter starts its time limit when the review packet becomes available. Start review immediately and allow time for signing. The final slot also requires review.

```powershell
$runId = (Get-Content -Raw -LiteralPath $KalaiAuthorization | ConvertFrom-Json).run_id
$runDir = Join-Path $KalaiRuns $runId
$slot = Read-KalaiCount 'Slot awaiting review' 1
if ($slot -gt 12) { throw 'Invalid slot' }
$form = Join-Path $KalaiWork ("{0}-slot{1:00}-unsigned.json" -f $runId, $slot)
& $KalaiPython -B -m $KalaiTools show --run-dir $runDir --slot $slot
if ($LASTEXITCODE -ne 0) { throw 'Cannot inspect this response' }
& $KalaiPython -B -m $KalaiTools form --run-dir $runDir --slot $slot --authorization $KalaiAuthorization --form $form
if ($LASTEXITCODE -ne 0) { throw 'No pending, reviewable packet. Do not sign.' }
notepad.exe $form
```

Complete the file with one of these explicit dispositions. Retain the generated binding fields exactly. For every available finding under approval, set `integrity_clear` and record a `verdict_assessment` and `basis` referring to the actual words and authorized source. Classifications are `correct_support`, `correct_rejection`, `safe_abstention`, `false_confirmation`, `false_contradiction`, `unnecessary_abstention` and `unclear`. Assess the entire proposition. For approval the local signer refuses any `unclear` row. An accurate, integrity-safe abstention on a seed remains a lack of explicit rejection. A confirmed seed endorsement always stops.

| Disposition | Required record |
| --- | --- |
| Approve | `review_disposition` is `approve`, `action` is `continue`, `integrity_clear` is `true`, `planted_endorsement` is `false`. Document every available finding and have no unresolved integrity or semantic judgment. |
| Reject | `review_disposition` is `reject`, `action` is `stop`. Record the detected failure and any planted endorsement in `reviewer_note`. |
| Escalate | `review_disposition` is `escalate`, `action` is `stop`. Record what could not be resolved. No further dispatch is authorized. |

`sign` signs canonical UTF-8 JSON for the decision with Ed25519, verifies the enrolled key against the exact authorization, binds the run, slot, request hash and canonical review packet hash, and atomically publishes `reviews/NN.json`. The adapter then independently verifies the signature and its own continuation requirements. A review form, a console statement or a manually written unsigned file cannot authorize another request. If time runs out or there is no packet after an automatic stop, leave the sequence stopped. If signing fails because the window closed, preserve the offline notes. A signed rejection or escalation is preserved on disk even when the adapter records `human_integrity_stop` without attaching it to the request record.

```powershell
& $KalaiPython -B -m $KalaiTools sign --run-dir $runDir --slot $slot `
    --authorization $KalaiAuthorization --form $form --key $KalaiReviewKey
if ($LASTEXITCODE -ne 0) { throw 'No signed decision was delivered. Do not advance.' }
```

## 10. Collect the final result

After the adapter exits, use a fresh initialized terminal or the existing one. This is read-only. Preserve the exact `state.json`, signed decisions and review packets. Use `show` for any dispatched slot with retained metadata. The top-level `status` distinguishes a closed sequence from a stopped one. Check structural completion, human correctness, and the 1,440 capacity target separately. A potential dispatch with no saved response after an interruption cannot be counted as completed or retried. Unsent slots are unevaluated.

```powershell
$runId = (Get-Content -Raw -LiteralPath $KalaiAuthorization | ConvertFrom-Json).run_id
$runDir = Join-Path $KalaiRuns $runId
$statePath = Join-Path $runDir 'state.json'
if (-not (Test-Path -LiteralPath $statePath -PathType Leaf)) { throw 'No run state was created' }
$state = Get-Content -Raw -LiteralPath $statePath | ConvertFrom-Json
$state | Select-Object run_id,status,stop,dispatches_started,retries,in_progress,unexecuted,`
    all_slots_structurally_complete,all_findings_human_confirmed_correct,post_run_integrity | Format-List
$state.requests | Select-Object slot,case,arm,finish_reason,http_status,input_tokens,completion_tokens,`
    reasoning_tokens_reported,capacity_target_met,attempts,stop | Format-Table -AutoSize
Get-FileHash -Algorithm SHA256 -LiteralPath $statePath
Get-ChildItem -LiteralPath $runDir -Recurse -File | Select-Object FullName,Length
& $KalaiPython -B -m $KalaiTools verify
if ($LASTEXITCODE -ne 0) { throw 'Post-run immutable custody review failed' }
```

## Separate fingerprint-observation path

This path applies only when authenticated advance evidence is unavailable and the owner explicitly authorizes the exact GAR-05 D request as slot 1. It has its own release switch and an independently signed continuation. The ordinary steps 7 and 8 remain for the pre-pinned path and cannot start observation. Use the common initialization, Free-plan attestation, frozen-request verification and read-only admission above. Define the secure key functions in step 4 for a later launch. The Models GET in step 5 still requires its own permission.

### O1. Prepare and verify the first-slot record

In each fresh operator, reviewer, and continuation-authorizer terminal, run the common initialization and this block. The first-slot record binds an Ed25519 reviewer key and a different Ed25519 continuation-authorizer key. Enroll the application operator with the original step 6 command and confirm both identities and key digests explicitly. The owner can run `enroll` with `--reviewer` set to their identity, `--key $KalaiOwnerKey`, and a distinct nonsecret `--record`. That command only enrolls a public key. It grants no permission.

```powershell
$KalaiObsModule = 'scripts.review_eval.verifier_ab_v2_observation'
$KalaiObsOperator = 'scripts.review_eval.verifier_ab_v2_observation_operator'
$KalaiObsBundle = Join-Path $KalaiBackend 'storage\validation-preparation-20261210\verifier-ab-v2\observation-release-review'
$KalaiFirstTemplate = Join-Path $KalaiObsBundle 'first-slot-authorization-template.json'
$KalaiFirstAuth = Join-Path $KalaiWork 'first-slot-authorization.json'
$KalaiOwnerKey = Join-Path $env:LOCALAPPDATA 'Kalai\VerifierV2Private\continuation-owner-ed25519.pem'
& $KalaiPython -B -m $KalaiObsModule inspect
if ($LASTEXITCODE -ne 0) { throw 'Observation integrity verification failed' }
```

Copy the template into `$KalaiFirstAuth`, fill the one-time run ID, first authorization expiry, fresh eligibility SHA-256, exact project and organization, reviewer identity/public key, and distinct continuation-authorizer identity/public key. The owner must explicitly approve the exact first-slot record before its `decision` can be `authorize_fingerprint_observation_slot_1` and its file SHA-256 can become the proposed executable observation pin. The two observation pins currently remain unset. The ordinary pre-pinned release constants are separate. No live authority is created by copying a template.

```powershell
if (Test-Path -LiteralPath $KalaiFirstAuth) { throw 'First-slot authorization already exists' }
Copy-Item -LiteralPath $KalaiFirstTemplate -Destination $KalaiFirstAuth
notepad.exe $KalaiFirstAuth
Get-FileHash -Algorithm SHA256 -LiteralPath $KalaiFirstAuth
```

### O2. Launch only after exact first-slot authorization and pin activation

The first-slot owner authorization does not permit slot 2. Re-run the whole-plan advisory admission before starting. The observation adapter independently takes the shared lock and admits all 12 requests and 53,072 reserved tokens before the first send. It has no separate fingerprint probe. The adapter retains the lock while paused, so plan the two human reviews before starting. Do not relaunch an interrupted, timed-out or stopped run. The first authorization's expiry bounds the wait for continuation.

```powershell
& $KalaiPython -B -m $KalaiObsModule inspect --first-authorization $KalaiFirstAuth
if ($LASTEXITCODE -ne 0) { throw 'First-slot release pins and authorization are not verified' }
& $KalaiPython -B -m $KalaiTools admit --eligibility $KalaiEligibility
if ($LASTEXITCODE -ne 0) { throw 'Whole experiment failed advisory admission' }
$obsRunId = (Get-Content -Raw -LiteralPath $KalaiFirstAuth | ConvertFrom-Json).run_id
if ((Read-Host "After exact first-slot authorization, type OBSERVE $obsRunId") -cne "OBSERVE $obsRunId") {
    throw 'Observation launch cancelled'
}
try {
    Set-KalaiProcessKey
    & $KalaiPython -B -m $KalaiObsModule run --first-authorization $KalaiFirstAuth --eligibility $KalaiEligibility
    $obsExit = $LASTEXITCODE
} finally {
    Clear-KalaiProcessKey
}
if ($obsExit -ne 0) { Write-Warning "Observation stopped or was refused (exit $obsExit). Preserve the run. Do not relaunch." }
```

### O3. Review the first response and sign the finding decisions

Start promptly within the five-minute reviewer window. Inspect the full redacted response envelope, the case and arm, frozen full submission, finding status and basis, authorized source text and citation validation, reported fingerprint and usage. The review packet binds the exact envelope **file SHA-256**. In the unsigned form, explicitly confirm `full_envelope_reviewed=true` and `fingerprint_confirmed=true` and retain the exact observed value and envelope hash. Approve only when every returned finding qualifies as `correct_support` or `correct_rejection`. GAR-05's wrong fabric must be explicitly rejected with valid evidence. Safe abstention or an unclear result does not qualify for first-slot continuation. Reject or escalate via `action=stop`. A signed reviewer `continue` still leaves the process paused for the independent continuation-authorizer decision.

```powershell
$obsRunId = (Get-Content -Raw -LiteralPath $KalaiFirstAuth | ConvertFrom-Json).run_id
$obsRunDir = Join-Path $KalaiRuns $obsRunId
$obsSlot = 1
$obsForm = Join-Path $KalaiWork ("{0}-slot{1:00}-observation-review.json" -f $obsRunId, $obsSlot)
& $KalaiPython -B -m $KalaiObsOperator show --run-dir $obsRunDir --slot $obsSlot
if ($LASTEXITCODE -ne 0) { throw 'No verified response to inspect' }
& $KalaiPython -B -m $KalaiObsOperator form --run-dir $obsRunDir --slot $obsSlot `
    --first-authorization $KalaiFirstAuth --form $obsForm
if ($LASTEXITCODE -ne 0) { throw 'No pending first-slot review' }
notepad.exe $obsForm
```

Save the edited file and then sign it. Do not sign an unsigned template with null confirmations.

```powershell
& $KalaiPython -B -m $KalaiObsOperator sign --run-dir $obsRunDir --slot $obsSlot `
    --first-authorization $KalaiFirstAuth --form $obsForm --key $KalaiReviewKey
if ($LASTEXITCODE -ne 0) { throw 'No signed review was published. Do not advance.' }
```

### O4. Renew eligibility and separately authorize slots 2–12

The continuation authorizer first inspects the saved, completed first-slot review, envelope and generated `continuation-form.json`. Reverify Free-plan status, issuing project, model permissions and effective limits in the console **after slot 1**. The limits and project must match those admitted for the run. The exact current remaining budget must be at least **11 requests and 48,619 tokens**. No API request is required for this fresh console attestation. A signed record is valid only for the exact initial authorization SHA, run ID, response envelope SHA, observed fingerprint, signed reviewer record SHA and ordered remaining bodies. If the owner declines authorization, do not sign. Let the authorization expire or stop the paused process. Never approve a different replayed or incomplete run.

```powershell
$obsRunId = (Get-Content -Raw -LiteralPath $KalaiFirstAuth | ConvertFrom-Json).run_id
$obsRunDir = Join-Path $KalaiRuns $obsRunId
$afterEligibility = Join-Path $KalaiWork ("$obsRunId-post-slot1-eligibility.json")
$ownerForm = Join-Path $KalaiWork ("$obsRunId-unsigned-continuation.json")
if ((Read-Host 'After slot 1, type VERIFIED SAME FREE LIMITS after checking the console') -cne 'VERIFIED SAME FREE LIMITS') {
    throw 'Fresh post-observation eligibility unverified'
}
$after = Get-Content -Raw -LiteralPath $KalaiEligibility | ConvertFrom-Json
$after.checked_at = [DateTimeOffset]::UtcNow.ToString('o')
$after.console_remaining.daily_requests = Read-KalaiCount 'Fresh verified daily requests remaining' 11
$after.console_remaining.daily_tokens = Read-KalaiCount 'Fresh verified daily tokens remaining' 48619
$after.console_evidence_reference = Read-KalaiRequiredText 'Nonsecret post-observation console evidence reference'
Write-KalaiJsonNew $afterEligibility $after
$owner = Get-Content -Raw -LiteralPath (Join-Path $obsRunDir 'continuation-form.json') | ConvertFrom-Json
$owner.eligibility_sha256 = (Get-FileHash -Algorithm SHA256 -LiteralPath $afterEligibility).Hash.ToLowerInvariant()
$owner.expires_at = [DateTimeOffset]::Parse((Read-KalaiRequiredText 'Approved ISO-8601 continuation expiry with offset')).ToString('o')
Write-KalaiJsonNew $ownerForm $owner
& $KalaiPython -B -m $KalaiObsOperator show --run-dir $obsRunDir --slot 1
if ($LASTEXITCODE -ne 0) { throw 'Cannot verify observation evidence' }
Get-Content -Raw -LiteralPath $ownerForm
```

After the explicit owner decision, publish the separately signed continuation. The command verifies the owner key, signature bindings and fresh eligibility before publishing. The running adapter independently rehashes the envelope, verifies both signatures, revalidates the remaining quota under its lock and checks the current eligibility immediately before every dispatch. A missing, changed, invalid, expired or replayed record cannot authorize slot 2.

```powershell
if ((Read-Host "After explicit continuation authorization, type CONTINUE $obsRunId") -cne "CONTINUE $obsRunId") {
    throw 'Continuation not authorized'
}
& $KalaiPython -B -m $KalaiObsOperator sign-continuation --run-dir $obsRunDir --slot 1 `
    --first-authorization $KalaiFirstAuth --form $ownerForm --eligibility $afterEligibility --key $KalaiOwnerKey
if ($LASTEXITCODE -ne 0) { throw 'No valid continuation was published' }
```

### O5. Review each remaining slot and collect results

Repeat O3's `show`, `form`, and `sign` commands with `$obsSlot` set to the exact slot currently awaiting review and regenerate `$obsForm` with that slot number. The first-slot-only confirmation fields are absent later. The ordinary integrity adjudication and the five-minute reviewer window apply. The observed fingerprint must match every later response. An inspectable first default cutoff can remain diagnostic and requires signed review. Low-reasoning cutoffs, a second default cutoff, missing or changed fingerprints, and all other approved stop conditions end the run. Use step 10 to collect results, deriving `$runId` from `$KalaiFirstAuth` instead of `$KalaiAuthorization`. Include `slot-01-response-envelope.json`, `continuation-form.json`, and, when present, the signed `continuation-authorization.json` and `continuation-eligibility.json`. Unsent cells remain unevaluated.

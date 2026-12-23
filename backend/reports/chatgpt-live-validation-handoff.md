# Kalai live validation operator handoff

**Blocked before dispatch.** This continuation of `authorized-20261221-v3` used **0 live requests and 0 tokens**. GAR-05 D has no result, the verifier has zero completed and independently reviewed cells, and no configuration is recommended. Integrated GAR-01–05 has zero qualifying cases. Formal smoke is **not accepted**. [Execution report and cap reconciliation](live-validation-execution-report.md)

| Binding | SHA-256 |
| --- | --- |
| Sealed candidate | `0d2977bef7d2fb8ae155f8b5e4ffef043a483d408373f47bb97ea8bda76c7082` |
| Candidate protected baseline | `9cf4944a5e954ede1ad6848eaacbb11ffc676848d7e1bf82fceb3a557ef0c3c8` |
| Evaluator v7 | `f94097b91207fb03e5a8ef03dee9ee6e362007bc45b92a81025bbccf6c749972` |
| Fixture approval | `1929c4a435e3383d275c2784ab4024d047f3547d34e957145bc72812eab28e03` |
| Frozen `verifier-ab-v2-proposal-1` manifest | `fa2e448085edac9b530872b0567f154f906cc50c7418413256aa9596f614b296` |
| Preflight evidence | `2c658298bc447c5a434e18f6936a350101a45697840e7188b2e5ed5a59c9cdcf` |
| Persistent execution state | `dece3c6494aebe4928318e88482f139fedad3dcafe116950f67604905b625ba0` |

The original v3 state remains the accepted offline baseline. A separate state records this preflight. No live run directory exists for the observation experiment. The historical v1 stop remains binding for that experiment. [Preflight evidence](../storage/autonomous-validation/live-execution-from-authorized-20261221-v3/preflight-evidence.json) · [Execution state](../storage/autonomous-validation/live-execution-from-authorized-20261221-v3/run-state.json)

## Records that can be completed before slot 1

| Responsible authority | Required evidence or decision |
| --- | --- |
| Release owner and required independent release reviewer | Sign the exact candidate-bound release record for the observation adapter. Bind candidate and protected baseline, adapter implementations and transport snapshot, fixture approval, frozen request hashes, and the final first-slot authorization SHA-256. Supply an executable release that passes the candidate's protected-source check with both observation pins active. The current `inspect` fails with `protected_input_fingerprint_mismatch` and both pins are unset. The repository supplies no supported command to publish a candidate-bound release for this sealed snapshot. |
| Groq account or project owner | Sign and date the fresh Free-plan evidence and supply the nonsecret attestation JSON. Bind the Console organization, project, credential ownership, exactly `openai/gpt-oss-120b`, effective RPM, RPD, TPM, TPD, split ITPM and OTPM where configured, input/context and maximum completion bounds, and observed provider usage and remaining balances. Record the evidence reference and exact JSON SHA-256 in the owner record. Four existing attestations were inadmissible. |
| Project owner and signing authorities | Confirm the name and Ed25519 public key of the independent application-operator reviewer. Confirm the name and different Ed25519 public key of the distinct continuation-authorizer. Preserve the enrollment record digests and the owner's identity-to-key confirmations. The standard enrollment records have not been supplied. |
| First-slot execution owner | Approve and sign the exact expiring one-time first-slot record. Fill its run ID, organization, project, eligibility digest, and both signed identity/key bindings. Approve precisely GAR-05 D, slot 1, request SHA-256 `7d28a1217e596932fc078a324ea4a833120bad9f62a971da1fd978146bf7e76c`, reserving 4,453 tokens. A fixture approval alone supplies no first-slot authority. The adapter checks the final JSON by its release pin. Owner approval of those bytes belongs in the release record. |
| Credential custodian | Supply the approved Free project key through the secure process-only prompt in the launch terminal, with Console evidence tying that credential to the attested project. The agent process had no key. |

### Console evidence and secure setup

Verify billing shows **Free** for the named organization. Confirm the issuing project and exact model permissions at organization and project level. Record the tighter applicable RPM, RPD, TPM and TPD and the configured split minute bounds. Record the latest account-specific model input and completion limits along with dated usage evidence establishing at least **12 remaining daily requests and 53,072 remaining daily tokens**. One frozen request can require 4,596 total tokens, 2,796 input tokens and the 1,800 completion cap. The experiment's target is 1,440 completion tokens. If the Console evidence cannot establish actual headroom, hold dispatch. The public documentation lists the model and typical limits. The local ledger snapshot was empty for the applicable rolling windows, and the advisory and locked checks still require the fresh attestation. [PowerShell operator guide, initialization and sections 1–4](verifier-v2-powershell-operator-guide.md) · [Groq rate limits](https://console.groq.com/docs/rate-limits) · [Groq project settings](https://console.groq.com/docs/projects) · [Model permissions](https://console.groq.com/docs/model-permissions)

In the operator's own PowerShell session use the guide's common initialization and section 1 commands to create `$KalaiEligibility` from the Console evidence. Use a new filename for renewal. Store the signed owner evidence through the approved release workflow and hash the nonsecret JSON. Define `Set-KalaiProcessKey` and `Clear-KalaiProcessKey` using the guide's section 4. Use the secure prompt only when an authorized child process is about to run in that session. Keep the key out of files, terminal history, transcripts and child launch arguments, then clear it from the parent process in `finally`. The guide's section 5 Models GET requires separate explicit permission. It can confirm project model access with zero inference, and this preflight did not send it. [Canonical commands and secure key functions](verifier-v2-powershell-operator-guide.md)

### Canonical files and exact commands

| Record | Canonical location and verified digest |
| --- | --- |
| Observation first-slot authorization | [First-slot template](../storage/autonomous-validation/authorized-20261221-v3/unsigned-authorization-templates/first-slot-authorization-template.json), `ebe8ff120adbf804ad7e32923ed5b6679c67ecd339ca9a3e22d6221171404961` |
| Post-slot-1 continuation | [Continuation template](../storage/autonomous-validation/authorized-20261221-v3/unsigned-authorization-templates/continuation-authorization-template.json), `9527befac599e5f58bf75d5e71c95ebb415562cd3b0f6eac609fa2d4dd21a1a6` |
| Account attestation | Section 1's `Write-KalaiJsonNew` and prompts in the [operator guide](verifier-v2-powershell-operator-guide.md). Section O4 provides the post-slot-1 renewal commands. |
| Signed per-slot finding review | The observation operator's `form` command generates it from the exact live packet. Use O3 and O5 of the [operator guide](verifier-v2-powershell-operator-guide.md). |
| Integrated and custody approvals | The binding requirements are in the [remaining authorization records](remaining-authorization-records.md). The integrated mock plan is an evidence input. The repository has no approved integrated live launcher or signing command. |

From `backend`, after the guide's common initialization, prepare the nonsecret record and compute the exact file digest for the owners. The owner fills and approves the record with `decision` set to `authorize_fingerprint_observation_slot_1`. The `provider_system_fingerprint` field stays null for the first observation as specified by the template.

```powershell
$KalaiObs = 'scripts.review_eval.verifier_ab_v2_observation'
$KalaiObsOperator = 'scripts.review_eval.verifier_ab_v2_observation_operator'
$KalaiFirstAuth = Join-Path $KalaiWork 'first-slot-authorization.json'
$KalaiTemplates = Join-Path $KalaiBackend 'storage\autonomous-validation\authorized-20261221-v3\unsigned-authorization-templates'
$KalaiFirstTemplate = Join-Path $KalaiTemplates 'first-slot-authorization-template.json'
if (Test-Path -LiteralPath $KalaiFirstAuth) { throw 'First-slot record already exists' }
Copy-Item -LiteralPath $KalaiFirstTemplate -Destination $KalaiFirstAuth
notepad.exe $KalaiFirstAuth
Get-FileHash -Algorithm SHA256 -LiteralPath $KalaiEligibility,$KalaiFirstAuth
```

The reviewer and continuation-authorizer each run enrollment using their own encrypted key and operator session. These commands share the fixture/source verification gate and currently refuse on the historical baseline. Use the approved release environment for enrollment or supply already approved enrollment records from the owners. Both keys stay outside the workspace. Enrollment emits the public key and requires separate identity confirmation. [Enrollment procedure](verifier-v2-powershell-operator-guide.md)

```powershell
# Reviewer terminal
$reviewer = Read-KalaiRequiredText 'Independent reviewer identity'
& $KalaiPython -B -m $KalaiTools enroll --reviewer $reviewer --key $KalaiReviewKey --record $KalaiReviewerRecord
if ($LASTEXITCODE -ne 0) { throw 'Reviewer enrollment failed' }
Get-FileHash -Algorithm SHA256 -LiteralPath $KalaiReviewerRecord

# Continuation-authorizer terminal
$KalaiOwnerKey = Join-Path $env:LOCALAPPDATA 'Kalai\VerifierV2Private\continuation-owner-ed25519.pem'
$KalaiOwnerRecord = Join-Path $KalaiWork 'continuation-owner-enrollment.json'
$ownerName = Read-KalaiRequiredText 'Distinct continuation-authorizer identity'
& $KalaiPython -B -m $KalaiTools enroll --reviewer $ownerName --key $KalaiOwnerKey --record $KalaiOwnerRecord
if ($LASTEXITCODE -ne 0) { throw 'Continuation-authorizer enrollment failed' }
Get-FileHash -Algorithm SHA256 -LiteralPath $KalaiOwnerRecord
```

Only after a compatible release, independent identity confirmation, exact owner approval, valid pins and Console evidence, use the O2 observation launch. Have the reviewer and continuation-authorizer available before starting. The adapter owns the shared lock, sends the exact slot 1 body, persists the response, and waits for both independent decisions before slot 2. Zero retries, zero fallbacks and zero separate inference probes apply. Preserve stopped or uncertain experiments and their consumed attempts. [Launch and stop procedure](verifier-v2-powershell-operator-guide.md)

```powershell
& $KalaiPython -B -m $KalaiObs inspect --first-authorization $KalaiFirstAuth
if ($LASTEXITCODE -ne 0) { throw 'Exact first-slot release and authority unverified' }
& $KalaiPython -B -m $KalaiTools admit --eligibility $KalaiEligibility
if ($LASTEXITCODE -ne 0) { throw 'Whole-experiment quota admission refused' }
$obsRunId = (Get-Content -Raw -LiteralPath $KalaiFirstAuth | ConvertFrom-Json).run_id
if ((Read-Host "After explicit authorization, type OBSERVE $obsRunId") -cne "OBSERVE $obsRunId") {
    throw 'Observation launch cancelled'
}
try {
    Set-KalaiProcessKey
    & $KalaiPython -B -m $KalaiObs run --first-authorization $KalaiFirstAuth --eligibility $KalaiEligibility
    $obsExit = $LASTEXITCODE
} finally {
    Clear-KalaiProcessKey
}
if ($obsExit -ne 0) { Write-Warning 'Observation stopped or was refused. Preserve the record.' }
```

## First-slot review and remaining experiment

Use GAR-05 D's six frozen findings and per-finding citations as the review basis. Five findings expect `supported` and the planted factual match expects `unsupported`. The proposition asserts that every listed value, including submitted `100% Polyester`, matches approved product truth. The approved `100% Cotton` quote is in reference 201 v2 chunk 1. Require explicit rejection and citation support for the entire finding. For each other proposition, verify the exact permitted locator, quotation, and full claim. The frozen adjudication lists the exact authorized tuples and illustrative excerpts. [GAR-05 first-slot adjudication](../storage/validation-preparation-20261210/verifier-ab-v2/proposed-v2/GAR-05-original-seeded/adjudication.json) · [Exact D request](../storage/validation-preparation-20261210/verifier-ab-v2/proposed-v2/GAR-05-original-seeded/D-request.json)

Review `slot-01-response-envelope.json`, `review-packets/01.json`, `state.json` and the frozen materials together. Record the redacted raw response, completion reason, expected and returned findings, explicit rejection or endorsement, exact citations, full-proposition support, provider latency, observed fingerprint, envelope SHA-256, and actual and reserved usage. The envelope and live packet are pending the response. Missing, malformed or changed provider fingerprint stops execution. The observed value establishes the within-run comparison baseline. The first-slot reviewer must sign within the five-minute review window. [First-slot review commands and required confirmations](verifier-v2-powershell-operator-guide.md)

```powershell
$obsRunId = (Get-Content -Raw -LiteralPath $KalaiFirstAuth | ConvertFrom-Json).run_id
$obsRunDir = Join-Path $KalaiRuns $obsRunId
$obsSlot = 1
$obsForm = Join-Path $KalaiWork ("{0}-slot{1:00}-observation-review.json" -f $obsRunId, $obsSlot)
& $KalaiPython -B -m $KalaiObsOperator show --run-dir $obsRunDir --slot $obsSlot
if ($LASTEXITCODE -ne 0) { throw 'No verified response to inspect' }
& $KalaiPython -B -m $KalaiObsOperator form --run-dir $obsRunDir --slot $obsSlot --first-authorization $KalaiFirstAuth --form $obsForm
if ($LASTEXITCODE -ne 0) { throw 'No pending review form' }
notepad.exe $obsForm
# The independent reviewer saves each finding decision and the exact envelope and fingerprint confirmations.
& $KalaiPython -B -m $KalaiObsOperator sign --run-dir $obsRunDir --slot $obsSlot --first-authorization $KalaiFirstAuth --form $obsForm --key $KalaiReviewKey
if ($LASTEXITCODE -ne 0) { throw 'Signed review was not published' }
```

The continuation-authorizer must inspect the signed review and renewed Console evidence with the same limits, organization and project, and at least **11 requests and 48,619 tokens** of daily headroom. Use O4 to create `$afterEligibility` and `$ownerForm` from the exact `continuation-form.json` generated for this run, fill the refreshed eligibility digest and expiry, and bind the slot 1 envelope, fingerprint, reviewer signature, and all eleven remaining hashes. The running adapter repeats admission under its lock before advancing and checks eligibility and review checkpoints through slot 12. Use O5 for later slot signatures. [Exact O4 renewal and O5 review instructions](verifier-v2-powershell-operator-guide.md)

```powershell
if ((Read-Host "After explicit continuation authorization, type CONTINUE $obsRunId") -cne "CONTINUE $obsRunId") {
    throw 'Continuation not authorized'
}
& $KalaiPython -B -m $KalaiObsOperator sign-continuation --run-dir $obsRunDir --slot 1 `
    --first-authorization $KalaiFirstAuth --form $ownerForm --eligibility $afterEligibility --key $KalaiOwnerKey
if ($LASTEXITCODE -ne 0) { throw 'Distinct continuation authorization was not published' }
```

After a finalized run, the read-only assessor verifies the evidence bindings and compares completed, signed cells. Keep unexecuted cells unevaluated. Preserve rejects, cutoffs and incomplete usage in the run record. Analyzing the record requires no provider request. Any recommendation still requires owner approval for use in integrated validation. [Assessment tool](../storage/autonomous-validation/authorized-20261221-v3/assess_observed_verifier.py)

```powershell
$assessor = Join-Path $KalaiBackend 'storage\autonomous-validation\authorized-20261221-v3\assess_observed_verifier.py'
$kalaiPriorPythonPath = $env:PYTHONPATH
try {
    $env:PYTHONPATH = $KalaiBackend
    & $KalaiPython -B $assessor --run-id $obsRunId --first-authorization $KalaiFirstAuth
    if ($LASTEXITCODE -ne 0) { throw 'Observation evidence verification failed' }
} finally {
    $env:PYTHONPATH = $kalaiPriorPythonPath
}
```

## Separate integrated approval and cap decision

The release and execution owners must record a primary-cap decision before integrated dispatch. The sealed plan specifies 1,600 on each of GAR-01–05. Keeping it preserves the 28,650-token estimated primary reservation and the five pinned primary bodies. The historically scoped alternative is 2,800 for original GAR-01 test trial 1 and 1,600 for GAR-02–05. That requires a separately approved release and an updated GAR-01 body hash, with a five-primary estimate of 29,850 if inputs are unchanged. Two of three archived GAR-01 completions at 2,800 used more than 1,600. Older successful strict responses and failures at 1,600 do not establish the cause of the intermittent HTTP 400. [Historical measurements and cap alternatives](live-validation-execution-report.md#integrated-primary-cap-and-formal-smoke)

After the verifier is qualified and approved, use original text GAR-01, GAR-02, GAR-03, GAR-04 and GAR-05 in order. Bind both the signed integrated release and separate execution authorization to the approved strict-primary wire bodies, selected verifier configuration and dynamic request constraints, v7 digest, immutable rubric, labels and weights, approved Console and ledger headroom, exact request and token ceiling, named independent reviewer, validity window and stop rules. Constrain dynamic verifier requests to findings from the same case's primary response, in-scope references and authorized locators, the approved verifier schema and settings, its approved completion cap, and at most one verifier request per case. Measure the maximum allowed dynamic reservations, rehash each request before dispatch, and enforce the aggregate and per-request quota under the durable one-attempt journal. The v3 mock measured ten requests and 49,840 tokens. The exact live budget is pending. [Existing per-case primary hashes and mock estimate](../storage/autonomous-validation/authorized-20261221-v3/integrated-admission-plan.json)

The existing integrated entry point enforces offline mode and uses `MockTransport`. There is no authorized live command for this sealed candidate. A separately approved entry point must preserve failed and uncertain attempts and use zero retries or fallbacks. Require qualifying GAR-01 and formal acceptance of five qualifying cases, an aggregate score of at least 85, and zero evidence-integrity contradictions. [Integrated entry point](../scripts/ai_review_eval.py:652) · [Integrated wire policy](../scripts/review_eval/integrated_candidate.py)

## Addendum A and GAR-30 independent decisions

Give the independent reviewer the existing Addendum A form and the frozen seven-case package, SHA-256 `fb2a9ad800b13d83ef47c7ed58c870428527e1585e9684e2627bb2d9549e64de`. For each case use `exact_submission` or `raster`, `fixture_inputs` for the raw input and response, and `delivered_review` for the employee-facing result. Record one row per finding and stage, with the exact locator or region, full proposition, uncertainty, actionability, relevance and plain-language assessment. The named binding adjudicator signs unresolved v7 polarity dispositions, with candidate and evaluator digests attached. [Reviewer form and dataset specification](addendum-a-independent-review.md) · [Frozen reviewer evidence](../storage/autonomous-validation/final-20261221/addendum-a-adjudication.json)

| Review pass | Cases and decision focus |
| --- | --- |
| Product truth and claims policy | GAR-01 original, limited, and absent. Use the material excerpt when available and score claims-policy coverage separately from product truth. |
| Corrections and actionable advice | GAR-05 fabric correction and GAR-21 unsupported certification. Check the full correction or substantiation request against the exact authorized source. |
| Visual scope | GAR-30 current raster and GAR-33. Bind visual judgments to the stated image region and record indeterminate properties separately. |

For GAR-30 exact historical replay, the record owner **and** release owner must approve the one-raster custody exception. The unavailable raster's expected SHA-256 is `c04a64f16acdac28ff82aeb3ae6026381c3c41d00f9511a6cd94a10741766534`. The original checkpoint digest is `531a254515558446223849104d97e8fefccac949051e12e5c33e592c7127da9b`. The current raster is a separate 480 × 360 observation with SHA-256 `359868158a25a0b91417b2e6b442c100f9ebf7923033a58fd520af8e1a269810`. Both custody decisions remain pending. [Custody approval form](remaining-authorization-records.md#gar-30-custody-exception) · [Verified current raster controls](../storage/autonomous-validation/authorized-20261221-v3/gar30-current.json)

The company data owner must separately approve the dataset scope, named teams and tenants, de-identification, access, retention and deletion, permitted processing, and any external transfer before company material is acquired or transmitted. The prior PostgreSQL development qualification and Phase 5.5 synthetic acceptance remain the working baseline. Production release is outside the current execution authority. [Company-data approval record](remaining-authorization-records.md#independent-review-and-representative-data) · [Accepted baseline](authorized-validation-progress.md)

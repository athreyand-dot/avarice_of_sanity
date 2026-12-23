# Kalai executable release preparation

Continues `live-execution-from-authorized-20261221-v3`. Offline qualification passed for `kalai-executable-observation-v1` and `gar-integrated-executable-v1`. Live authority is pending. This work made **zero provider requests and consumed zero live tokens**. The signed release and execution records, machine trust, and project credential are operator inputs.

## Candidate and request identities

| Artifact | SHA-256 |
| --- | --- |
| Candidate source manifest, 406 files | `dc9d7f68ce11957e7b6b39aca931c7c47b828887c3f1ebb0c21cc2353063d7f5` |
| Versioned protected baseline, 119 records | `6c7bfd174d76b4bfee233fc4f5bd6d388721241cc47647bc28eb3493b5d09c6d` |
| Observation release approval draft, exact file | `fc0cf0a650f7167635b66de1c3a3dbf497c712508f1b963e2cb7fb137e1f13d6` |
| Integrated candidate and four offline request plans | `c687d322af315de7845856c6b31d5b5465a5e4ff0cd40d0010edb850b68129c6` |
| PowerShell operator workflow | `00f75385161036c763cd6671e86c08d7cc5d764576631c4bdcd0795c6981cd6e` |
| Evaluator v7 | `f94097b91207fb03e5a8ef03dee9ee6e362007bc45b92a81025bbccf6c749972` |
| Historical verifier fixture manifest | `fa2e448085edac9b530872b0567f154f906cc50c7418413256aa9596f614b296` |
| Exact fixture approval pin | `1929c4a435e3383d275c2784ab4024d047f3547d34e957145bc72812eab28e03` |
| Exact first-slot request body, GAR-05 D | `7d28a1217e596932fc078a324ea4a833120bad9f62a971da1fd978146bf7e76c` |

The new observation entry point checks the v3 parent, the separately sealed protected baseline, the existing fixture approval, the exact request bytes and transport, and independent signatures. It validates candidate and launch authority again at each dispatch. The historical fingerprint gate still rejects the four changed protected source files listed in the new candidate manifest. The pre-existing adapter pin modules are unset. Future authorized runs take a pre-run quota snapshot and use the existing shared ledger without pruning its old attempts. [Candidate source manifest](../release/validation-v1/candidate-source.json) · [Versioned protected baseline](../release/validation-v1/protected-baseline.json) · [Unsigned observation release draft](../release/validation-v1/observation-release.draft.json)

`First-Slot-Draft` prints the exact SHA-256 of the generated `first-slot-authorization.json`. It binds the release, fixture, run ID, expiry, ordered body hashes, eligibility bytes, and both signed enrollments. `Inspect` reports both pins only after release-owner and release-reviewer approval, signed account eligibility, and distinct execution-owner and release-owner signatures on that first-slot digest. The future first-slot pin has no value until those exact run inputs exist. Slot 1 reserves **4,453** tokens at a **1,800** completion cap. The other 11 frozen slots reserve **48,619** tokens and require first-response review and separately signed continuation under the observed fingerprint. Total reservation is **53,072**.

## Integrated reservations

The integrated candidate runs the original text cases in GAR-01 through GAR-05 order with evaluator v7. The SQLite journal commits the intent, body hash and reservation before a dispatch, records outcomes, and retains interrupted dispatches as potentially consumed. The policy allows one primary and one semantic request per case, zero retries, and zero provider fallbacks. The signed release must select an arm qualified by the completed independent observation. The integrated run also requires separate execution authority and the same attested project. A missing or different provider fingerprint stops the run.

| Case | Primary input estimate | Primary cap | Primary reservation | Primary request SHA-256 |
| --- | ---: | ---: | ---: | --- |
| GAR-01 | 4,174 | 2,800 | 6,974 | `cba30a23dc97e995cd9d5cff43960f8119540104a51633193fbe53d778966b26` |
| GAR-02 | 4,138 | 1,600 | 5,738 | `b9b6012508bbfa8e61a21b1a6bdcb7146e999863852eda5e233bfbc06c2d5549` |
| GAR-03 | 4,116 | 1,600 | 5,716 | `e0d42cfd39927c4cc679cc0010dfe1c69b69ea1149f2883802ee8bbcadc05c13` |
| GAR-04 | 4,058 | 1,600 | 5,658 | `a26ad38f37d1731dd727b8a10a2f19c85b2c97032aca7c73a88b359037997dd0` |
| GAR-05 | 4,164 | 1,600 | 5,764 | `2757a0754d9ea06d7e9d19125c8dcf258ee02741951b5b2f8fd164fb79ec6ea3` |

The five primaries reserve **29,850** tokens, up **1,200** from the parent integrated mock plan. Measured ten-request estimates are **51,040** for arms A and B and **51,764** for C and D. Live semantic bodies depend on each primary response. The release sets a **4,000-input-token** ceiling per semantic request, plus the **1,800** completion cap. The integrated admission ceiling is therefore **58,850** tokens for ten requests. The package records all 20 exact mock semantic body hashes and their estimates. A live verifier body above its ceiling stops before transmission. The offline fixtures used the isolated application's keyword retrieval path with an empty embedding cache. The primary dispatch guard checks the exact resulting wire hash. [Integrated candidate and per-arm hashes](../release/validation-v1/integrated-candidate.json)

## Targeted offline results

| Control | Result |
| --- | --- |
| Versioned release, historical refusal, protected drift, enrollment, signed pins, key binding, integrated wire integrity, and observed fingerprint stop | 9 passed |
| Affected one-attempt journal and observation regressions | 31 passed, 19 deselected |
| Integrated endpoint, journal and History replays | 20 cases and 40 mock dispatches across all four arms. All 20 delivered reviews matched History. |
| PowerShell workflow | Parsed successfully. Verified both candidates, generated an eligibility form and an unsigned release draft, and refused unsigned inspection because machine trust was absent. |
| Historical custody | 374 earlier artifacts, 80 prior closure artifacts, 100 archived scores and checkpoints, 3 stopped-v1 artifacts, plus the original quota ledger and lock matched their recorded bytes. All 12 v2 requests, the original fixture approval, the transport snapshot, and v1 ancestry verified. |

The initial targeted selection also ran an inherited assertion that expects the historical adapter to accept the current tree. It refused with `protected_input_fingerprint_mismatch` as designed. The new release control directly asserts that refusal and separately verifies the candidate-bound path. The historical assertion and enforcement were preserved. No general regression suite was rerun. [Release controls](../storage/executable-release-v1-controls/release-controls.xml) · [Affected regression controls](../storage/executable-release-v1-controls/affected-regressions-final.xml) · [Initial historical-guard result](../storage/executable-release-v1-controls/affected-regressions.xml)

## Operator commands

Run from the repository root in 64-bit Windows PowerShell. Use a fresh work directory for each run and share only the public enrollment and authorization records between role holders. Each signer sets their own `$…Name` and `$…Key` variables. The key value is a path to an encrypted Ed25519 PEM outside the repository. Enter passphrases and Groq credentials at the hidden prompts. Supply `-Python` only when the verified interpreter is installed somewhere other than the repository's `.venv\Scripts\python.exe`. [Executable PowerShell workflow](../release/validation-v1/kalai-validation.ps1)

```powershell
$Workflow = (Resolve-Path '.\backend\release\validation-v1\kalai-validation.ps1').Path
$Stamp = (Get-Date).ToUniversalTime().ToString('yyyyMMddHHmmss')
$ObservationId = "kalai-obs-$Stamp"
$ObservationWork = Join-Path $PWD "backend\storage\operator\$ObservationId"

& $Workflow -Action Verify
& $Workflow -Action Custody
& $Workflow -Action Integrated-Verify
& $Workflow -Action Release-Draft -Work $ObservationWork
```

### Enroll and approve the observation release

The release owner, release reviewer, execution owner and account owner establish four distinct trust identities. Each executes only their own command. The Windows administrator verifies the enrolled names and public keys through the organization's independent identity channel before installing machine trust. For a machine with independently verified matching trust already installed, use that enrollment. The reviewer and continuation authorizer also enroll with distinct keys and identities. The reviewer must be independent of the release, execution and account owners.

```powershell
& $Workflow -Action Enroll -Work $ObservationWork -Role release_owner -Name $ReleaseOwnerName -Key $ReleaseOwnerKey
& $Workflow -Action Enroll -Work $ObservationWork -Role release_reviewer -Name $ReleaseReviewerName -Key $ReleaseReviewerKey
& $Workflow -Action Enroll -Work $ObservationWork -Role execution_owner -Name $ExecutionOwnerName -Key $ExecutionOwnerKey
& $Workflow -Action Enroll -Work $ObservationWork -Role account_owner -Name $AccountOwnerName -Key $AccountOwnerKey
& $Workflow -Action Trust-Draft -Work $ObservationWork
# Run in the administrator's elevated terminal after independent identity verification.
& $Workflow -Action Install-Trust -Work $ObservationWork

& $Workflow -Action Enroll -Work $ObservationWork -Role reviewer -Name $ReviewerName -Key $ReviewerKey
& $Workflow -Action Enroll -Work $ObservationWork -Role continuation_authorizer -Name $ContinuationName -Key $ContinuationKey
& $Workflow -Action Approve -Work $ObservationWork -Approval observation-release -Role release_owner -Key $ReleaseOwnerKey
& $Workflow -Action Approve -Work $ObservationWork -Approval observation-release -Role release_reviewer -Key $ReleaseReviewerKey
```

### Attest eligibility and authorize slot 1

The account owner verifies the exact Groq Free organization/project, model availability, RPM/RPD/TPM/TPD, any split input/output limits, model context and completion limit, and remaining daily request and token headroom in the provider console. Record the actual check time with a UTC offset and a nonsecret evidence reference in `eligibility.console.json`. The hidden credential prompt binds the exact approved project key to the signed attestation. The execution and release owners check the enrolled identities and authorize only the first observation dispatch before the independent review.

```powershell
& $Workflow -Action Eligibility-Form -Work $ObservationWork
# The account owner fills eligibility.console.json from verified console evidence.
& $Workflow -Action Bind-Credential -Work $ObservationWork

$ObservationExpiry = (Get-Date).ToUniversalTime().AddHours(2).ToString('o')
& $Workflow -Action First-Slot-Draft -Work $ObservationWork -RunId $ObservationId -Expiry $ObservationExpiry
& $Workflow -Action Approve -Work $ObservationWork -Approval observation-eligibility -Role account_owner -Key $AccountOwnerKey
& $Workflow -Action Approve -Work $ObservationWork -Approval observation-first-slot -Role execution_owner -Key $ExecutionOwnerKey
& $Workflow -Action Approve -Work $ObservationWork -Approval observation-first-slot -Role release_owner -Key $ReleaseOwnerKey
& $Workflow -Action Inspect -Work $ObservationWork
```

### Observe, review and continue

`Observe` is the future live dispatch command. Its terminal stays open. The reviewer works in a second terminal with the same `$Workflow` and `$ObservationWork`. The observer pauses at each available packet for up to five minutes. In slot 1, the reviewer checks the complete redacted envelope, the provider-reported fingerprint, the submission and reference evidence, and the exact basis for every finding. For approval, enter `review_disposition: approve`, `action: continue`, `planted_endorsement: false`, `integrity_clear: true`, and the per-finding judgment and basis. Slot 1 also requires `full_envelope_reviewed: true`, `fingerprint_confirmed: true`, and an explicit correct support or rejection judgment for every finding. For a failed or uncertain review, sign `reject` or `escalate` with `action: stop` and the reason. The observed fingerprint supports within-run comparison from slot 1 onward.

```powershell
# Run only after the approved Inspect result.
& $Workflow -Action Observe -Work $ObservationWork

# In the review terminal when the observer announces the slot.
$Slot = 1
& $Workflow -Action Show -Work $ObservationWork -Slot $Slot
& $Workflow -Action Review-Form -Work $ObservationWork -Slot $Slot
# The independent reviewer completes review-01.draft.json.
& $Workflow -Action Publish-Review -Work $ObservationWork -Slot $Slot -Key $ReviewerKey
```

After the signed slot-1 approval, the account owner checks fresh console eligibility and headroom for slots 2–12. The new check must occur after the first response arrived. The continuation authorizer verifies the exact fingerprint, first response, reviewer decision, remaining body hashes and expiry before signing. Repeat the three slot commands above with the announced slot number through slot 12. A stopped or potentially consumed run stays closed.

```powershell
& $Workflow -Action Eligibility-Form -Work $ObservationWork -Continuation
# The account owner fills continuation-eligibility.console.json from fresh console evidence.
& $Workflow -Action Bind-Credential -Work $ObservationWork -Continuation
& $Workflow -Action Continuation-Draft -Work $ObservationWork
& $Workflow -Action Approve -Work $ObservationWork -Approval observation-continuation-eligibility -Role account_owner -Key $AccountOwnerKey
& $Workflow -Action Publish-Continuation -Work $ObservationWork -Key $ContinuationKey

# Run after the observer finishes and slot 12 has been reviewed.
& $Workflow -Action Qualify-Observation -Work $ObservationWork
```

### Separate integrated execution

The release owner and release reviewer select one arm listed by `Qualify-Observation` and approve its exact integrated candidate record. The account owner refreshes the attestation for the same project and the integrated ceiling. The execution and release owners approve that run ID and expiry. Independent review of the saved v7 results and gate remains required before formal smoke acceptance.

```powershell
$IntegratedStamp = (Get-Date).ToUniversalTime().ToString('yyyyMMddHHmmss')
$IntegratedId = "kalai-integrated-$IntegratedStamp"
$IntegratedWork = Join-Path $PWD "backend\storage\operator\$IntegratedId"
$IntegratedExpiry = (Get-Date).ToUniversalTime().AddHours(2).ToString('o')
$Arm = Read-Host 'Enter the independently approved qualified arm (A, B, C or D)'
$Integrated = @{
    Work = $IntegratedWork
    ObservationWork = $ObservationWork
    RunId = $IntegratedId
    Expiry = $IntegratedExpiry
    Arm = $Arm
}

& $Workflow -Action Eligibility-Form -Work $IntegratedWork
# The account owner fills eligibility.console.json from fresh console evidence.
& $Workflow -Action Bind-Credential -Work $IntegratedWork
& $Workflow -Action Integrated-Draft @Integrated
& $Workflow -Action Approve -Work $IntegratedWork -Approval integrated-release -Role release_owner -Key $ReleaseOwnerKey
& $Workflow -Action Approve -Work $IntegratedWork -Approval integrated-release -Role release_reviewer -Key $ReleaseReviewerKey
& $Workflow -Action Approve -Work $IntegratedWork -Approval integrated-eligibility -Role account_owner -Key $AccountOwnerKey
& $Workflow -Action Approve -Work $IntegratedWork -Approval integrated-execution -Role execution_owner -Key $ExecutionOwnerKey
& $Workflow -Action Approve -Work $IntegratedWork -Approval integrated-execution -Role release_owner -Key $ReleaseOwnerKey
& $Workflow -Action Integrated-Inspect @Integrated
# Run only after the separately approved integrated Inspect result.
& $Workflow -Action Integrated-Run @Integrated
```

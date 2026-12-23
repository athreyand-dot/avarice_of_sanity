# Kalai autonomous operator execution report

On 22 December 2026 UTC, the observation and integrated release checks passed for `kalai-obs-20261222040936`. Live execution is **blocked before the first dispatch**. This run made **0 Groq requests**, consumed **0 input tokens and 0 completion tokens**, and incurred **no provider charges**. Formal smoke acceptance is **withheld pending qualifying live evidence and independent review**.

## Executed commands

The five workflow calls ran in 64-bit Windows PowerShell 5.1 using the repository’s default interpreter. The work argument below denotes the saved `$ObservationWork` for this run. Each workflow call and supplementary local check has captured stdout, stderr, and a JSON exit record. Commands are recorded here for audit. [Command evidence](../storage/operator/kalai-obs-20261222040936/operator-logs) · [Saved operator state](../storage/operator/kalai-obs-20261222040936/operator-session.json)

| Command | Status | Exit | Outcome |
| --- | --- | --- | --- |
| `& $Workflow -Action Verify` | Passed | 0 | Verified the observation candidate, protected baseline, the fixture approval and 12 frozen body bindings, transport and installed dependencies, and historical ancestry. |
| `& $Workflow -Action Custody` | Passed | 0 | Verified 374 earlier artifacts, 80 prior closure artifacts, 100 archived scores and checkpoints, 3 stopped-v1 artifacts, 2 quota files, and 12 frozen v2 requests. |
| `& $Workflow -Action Integrated-Verify` | Passed | 0 | Matched the integrated release and four offline arm plans. |
| `& $Workflow -Action Release-Draft -Work $ObservationWork` | Passed | 0 | Wrote the unsigned observation release draft. Its bytes matched the published SHA-256. |
| `& $Workflow -Action Eligibility-Form -Work $ObservationWork` | Passed | 0 | Wrote the account owner’s console form. Current account fields remain pending verified evidence. |
| `.\.venv\Scripts\python.exe -I -B -` with read-only SQLite queries, two invocations | Passed | 0 each | Captured rolling usage and selected historical provider rate limits. The ledger digest matched before and after both reads. |
| PowerShell `Test-Path`, `Get-ItemProperty`, and current principal and console checks | Passed | 0 | Confirmed missing machine trust and run-bound records. The operator process was unelevated and lacked interactive input. |

No validation workflow action failed. Repository discovery also used SHA-256, exact-name file searches, and selected public JSON fields. File discovery encountered access restrictions in historical test scratch directories. The accessible candidate, release, operational evidence, and approved process context contained no reusable enrollment, signing identity, or signed release approval for this workflow. The search found unsigned drafts, historical fixture approval, and historical or test eligibility evidence.

## Release identities and evidence

| Artifact | SHA-256 |
| --- | --- |
| [Candidate source manifest, 406 files](../release/validation-v1/candidate-source.json) | `dc9d7f68ce11957e7b6b39aca931c7c47b828887c3f1ebb0c21cc2353063d7f5` |
| [Protected baseline, 119 records](../release/validation-v1/protected-baseline.json) | `6c7bfd174d76b4bfee233fc4f5bd6d388721241cc47647bc28eb3493b5d09c6d` |
| [Integrated candidate](../release/validation-v1/integrated-candidate.json) | `c687d322af315de7845856c6b31d5b5465a5e4ff0cd40d0010edb850b68129c6` |
| [PowerShell workflow](../release/validation-v1/kalai-validation.ps1) | `00f75385161036c763cd6671e86c08d7cc5d764576631c4bdcd0795c6981cd6e` |
| [Evaluator v7](../scripts/review_eval/scoring_v7.py) | `f94097b91207fb03e5a8ef03dee9ee6e362007bc45b92a81025bbccf6c749972` |
| [Historical fixture approval](../storage/validation-preparation-20261210/verifier-ab-v2/fixture-release-review/fixture-approval.json) | `1929c4a435e3383d275c2784ab4024d047f3547d34e957145bc72812eab28e03` |
| [Generated observation release draft](../storage/operator/kalai-obs-20261222040936/observation-release.draft.json) | `fc0cf0a650f7167635b66de1c3a3dbf497c712508f1b963e2cb7fb137e1f13d6` |
| [Generated eligibility form](../storage/operator/kalai-obs-20261222040936/eligibility.console.json) | `9fcd516b01490b1db7f05758b5aa2e3de5380baf336e76e39ee9080847843259` |
| [Run evidence hash manifest](../storage/operator/kalai-obs-20261222040936/evidence.sha256) | `f28fcc8982d1431559a54bc859b341c88be988bccbfa7d5a0a1edb26d8a960d3` |

The offline custody and integrity controls found no drift. Live evidence integrity remains unassessed. The frozen slot-1 body for GAR-05 D has SHA-256 `7d28a1217e596932fc078a324ea4a833120bad9f62a971da1fd978146bf7e76c`. The model remains `openai/gpt-oss-120b` with 4,453 reserved tokens, a 1,800-token completion cap, a 1,440-token completion target, and zero retries, fallbacks, or extra probes. [Frozen slot plan](../storage/validation-preparation-20261210/verifier-ab-v2/proposed-v2/plan.json)

## Eligibility and authorization

At 04:11:49 UTC the shared ledger showed zero requests and zero tokens in the prior 24 hours, with 150 requests and 300,000 tokens available under the local evaluation ceiling. The largest individual observation reservation is 4,596 tokens. Historical ledger values for the target model were 1,000 requests/day and 8,000 tokens/minute. Fresh provider and model-specific headroom still require signed eligibility and an approved `Inspect` result. The four accessible non-mock saved attestations were unsigned and checked between December 9 and 14, outside the 24-hour window. Their values were left out of the new form. [Rolling-ledger evidence](../storage/operator/kalai-obs-20261222040936/operator-logs/06-Local-Ledger.stdout.txt) · [Cached provider limits](../storage/operator/kalai-obs-20261222040936/operator-logs/07-Cached-Rate-Limits.stdout.txt)

| Stage | Status | Blocking dependency |
| --- | --- | --- |
| Enrollment, trust draft and installation | Blocked | Six role identities and candidate-bound signed public enrollments. The Windows administrator must independently verify the four trust identities and approve elevated installation. |
| Observation release approval | Blocked | Installed machine trust and release owner and release reviewer signatures on the exact draft. |
| Credential binding | Blocked | Fresh verified Groq Console details and approved project credential entered at the existing hidden prompt by the authorized holder. |
| First-slot draft, eligibility and execution approvals, inspection | Blocked | Signed release, reviewer and continuation enrollments, eligibility binding and account owner signature, then execution owner and release owner signatures and admission. |
| Dispatch, packet review and continuation | Unexecuted | Approved inspection and reviewer, account owner and continuation authorizer availability for the five-minute checkpoint. |
| Qualify observation and integrated release/execution | Unexecuted | Completed and independently reviewed observation, approved qualified arm and fresh integrated approvals. |

The initial form was prepared ahead of authority collection so the account owner can supply evidence in parallel. The canonical trust and first-slot drafts are generated by the workflow from actual role, release and eligibility records. There is no first-slot pin or expiry yet. [Authority check](../storage/operator/kalai-obs-20261222040936/operator-logs/08-Authority-State.stdout.txt) · [Authority intake](../storage/operator/kalai-obs-20261222040936/authority-intake.md)

## Live verifier and integrated outcomes

| Slot | Frozen case | Arm | Live result |
| --- | --- | --- | --- |
| 1 | GAR-05 original seeded | D | Unexecuted |
| 2 | GAR-05 original seeded | A | Unexecuted |
| 3 | GAR-05 original seeded | B | Unexecuted |
| 4 | GAR-05 original seeded | C | Unexecuted |
| 5 | GAR-21 original seeded | A | Unexecuted |
| 6 | GAR-21 original seeded | C | Unexecuted |
| 7 | GAR-21 original seeded | B | Unexecuted |
| 8 | GAR-21 original seeded | D | Unexecuted |
| 9 | GAR-03 original | B | Unexecuted |
| 10 | GAR-03 original | C | Unexecuted |
| 11 | GAR-03 original | D | Unexecuted |
| 12 | GAR-03 original | A | Unexecuted |

Provider responses, fingerprints, findings, citations, completion reasons, latencies and independent judgments are unavailable for all slots. The four arms remain unqualified and there is no live comparison. After the first signed review, the remaining 11 slots require 48,619 reserved tokens, refreshed eligibility, and separately signed continuation bound to the exact response, review, fingerprint and ordered request hashes.

| Integrated case | Live result |
| --- | --- |
| GAR-01 | Unexecuted |
| GAR-02 | Unexecuted |
| GAR-03 | Unexecuted |
| GAR-04 | Unexecuted |
| GAR-05 | Unexecuted |

Integrated qualification remains unexecuted under the preserved v7 candidate, with the durable one-attempt journal, a maximum of ten requests and an admission ceiling of 58,850 tokens. The primary caps are 2,800 for GAR-01 and 1,600 for GAR-02–05. The semantic verifier limits are 4,000 input tokens and 1,800 completion tokens. Retries and fallbacks are zero, and the ordinary evaluator remains v5. Formal smoke acceptance remains pending qualifying GAR-01 evidence, five qualifying original cases, aggregate score of at least 85, zero evidence-integrity contradictions, and all required independent reviews.

## Remaining P0/P1 dependencies

- **P0** — Supply candidate-bound identities and approved signing processes for all six roles. The administrator must confirm the four machine roots through the independent identity channel and authorize trust installation.
- **P0** — Supply fresh authenticated Groq Free project evidence and the authorized hidden credential input. Complete the release and first-slot signatures and pass the existing admission checks.
- **P0** — Confirm reviewer, account owner and continuation authorizer availability before slot 1. The first checkpoint requires genuine review and continuation approval with the existing five-minute limit.
- **P1** — Complete the observation and independent arm approval before separate integrated authorization, live qualification and formal smoke review.

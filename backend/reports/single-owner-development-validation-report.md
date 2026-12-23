# Kalai single-owner development validation

Run `kalai-dev-20261222043025-beca7f2199e5` passed offline development qualification and remains blocked at live preflight. The owner selected `Personal / API_Test_Key#6` and confirmed the saved rate limits are unchanged. The draft carries 29 RPM, 1,000 RPD, 8,000 TPM, and 200,000 TPD. The saved attestation was checked on December 14, 2026 and contains no remaining daily request or token counters. Current eligibility, headroom, process credential provisioning, and signature on the exact envelope are pending. Live use is **0 requests and 0 tokens**. [Run state](../storage/autonomous-development-validation/kalai-dev-20261222043025-beca7f2199e5/state.json) · [Eligibility draft](../storage/autonomous-development-validation/kalai-dev-20261222043025-beca7f2199e5/eligibility.console.json)

## Sealed candidate and authority

| Artifact | SHA-256 |
| --- | --- |
| Development candidate manifest | `946d85ac976f86968dd5500dc35377ab034dcf2ec1521fb45c405e9da82b84e8` |
| Development source inventory | `fbd9b465dac1c18b1950dc25bdf482fe89a06bb7374fc6290afa475a2db5aba4` |
| Development execution policy | `fe42cb2291886856eaeb8b72c37ec58e044b75ae7d957b55b3664ce57770a12b` |
| Formal parent source manifest | `dc9d7f68ce11957e7b6b39aca931c7c47b828887c3f1ebb0c21cc2353063d7f5` |
| Protected baseline | `6c7bfd174d76b4bfee233fc4f5bd6d388721241cc47647bc28eb3493b5d09c6d` |
| Integrated candidate | `c687d322af315de7845856c6b31d5b5465a5e4ff0cd40d0010edb850b68129c6` |
| Evaluator v7 | `f94097b91207fb03e5a8ef03dee9ee6e362007bc45b92a81025bbccf6c749972` |

The separate launcher and entry point bind one Windows account SID and enrolled Ed25519 public key to a two-hour signed envelope. The encrypted private key is stored under the account’s local profile. This trust is scoped to that Windows account. It does not establish a machine-wide single-owner registry. Development execution validates the signed eligibility digest, project credential commitment, candidate and frozen fixture digests, and shared quota. It records each attempted send in SQLite, keeps an owner-local replay marker, and classifies the evidence as an automated development assessment. The verifier admits the entire frozen sequence before slot 1. Integrated admission refreshes the shared ledger and debits verifier consumption from the signed account headroom. [Sealed manifest](../release/development-v1/candidate.json) · [Owner authority](../release/development-v1/authority.py) · [Runner](../release/development-v1/kalai-development.py) · [Execution and assessment](../release/development-v1/execute.py) · [PowerShell launcher](../release/development-v1/open-development.ps1)

Formal release controls verified candidate and integrated identities and proved rejection of a development signature. Historical custody verified 374 earlier run artifacts, 80 closure artifacts, 100 archived scores and checkpoints, three stopped-v1 artifacts, two quota files, 12 frozen requests, and 28 files in the blocked formal run’s operator manifest. `kalai-obs-20261222040936` retains its original formal identity and evidence. [Formal custody records](../storage/operator/kalai-obs-20261222040936/evidence.sha256)

## Offline results

| Control | Result |
| --- | --- |
| Development suite | **31 passed**. Scope includes signed owner authorization, missing and expired authority, source and protected drift, eligibility and quota, formal isolation, exact wire order, interruption and duplicate accounting, rejection of unauthorized citations and planted endorsement, malformed responses, truncation, provider fingerprint, evaluator v7, and integrated History. |
| Affected formal and application suites | **281 passed, 2 failed**. Both older observation tests expected the historical adapter to accept the later formal candidate tree. Both failed at the historical protected-input fingerprint gate. The current formal candidate and explicit historical-refusal controls passed. |
| Verifier mock | All 12 exact bodies sent once to mock transport, with a **53,072-token reservation**. All four arms met the synthetic correctness and capacity checks. Negative controls exercised first-response refusal, inspectable default truncation, a second default truncation, a low-effort truncation, and fingerprint failures. |
| Integrated mock | Eight authored rubric fields per case were scored through v7. The 10 mock bodies followed the sealed arm D plan and all five delivered reviews matched History. The mock quality gate correctly failed at **80.60712** against **85**. |
| Archived v7 rescore | **1,292 rows**, **641 distinct executions**, **100 files**, and zero score, classification, or other tracked changes. The archived inputs matched their original hashes after scoring. |

[Development control results](../storage/development-controls-v1/development-final.xml) · [Affected controls](../storage/development-controls-v1/affected-final.xml) · [Archived rescore](../storage/autonomous-development-validation/kalai-dev-20261222043025-beca7f2199e5/archive-v7-rescore.json) · [Execution command and result index](../storage/autonomous-development-validation/kalai-dev-20261222043025-beca7f2199e5/offline-results.json)

| Integrated case | Mock score | Raw to delivered rubric changes | Live result |
| --- | ---: | --- | --- |
| GAR-01 | 85.1666 | Factual accuracy and mandatory information `partial` → `met`. Feedback relevance `partial` → `not_assessable`. | Unexecuted |
| GAR-02 | 85.1666 | Same changes as GAR-01. | Unexecuted |
| GAR-03 | 88.5000 | Factual accuracy and mandatory information `partial` → `met`. | Unexecuted |
| GAR-04 | 85.1666 | Same changes as GAR-01. | Unexecuted |
| GAR-05 | 59.0358 | Mandatory information `partial` → `met`. Factual accuracy and feedback relevance `partial` → `not_assessable`. | Unexecuted |

All other mock rubric criteria stayed `partial`. No mock row had a critical evidence contradiction. The synthetic GAR-05 response did not earn a qualifying score. Live criterion scores, aggregate, evidence contradictions, raw versus delivered comparison, and History consistency are unavailable while all five cases remain unexecuted.

## Frozen live slots

| Slot | Case | Arm | Reservation | Live status |
| ---: | --- | --- | ---: | --- |
| 1 | GAR-05 | D | 4,453 | Unexecuted |
| 2 | GAR-05 | A | 4,317 | Unexecuted |
| 3 | GAR-05 | B | 4,317 | Unexecuted |
| 4 | GAR-05 | C | 4,453 | Unexecuted |
| 5 | GAR-21 | A | 4,297 | Unexecuted |
| 6 | GAR-21 | C | 4,433 | Unexecuted |
| 7 | GAR-21 | B | 4,297 | Unexecuted |
| 8 | GAR-21 | D | 4,433 | Unexecuted |
| 9 | GAR-03 | B | 4,440 | Unexecuted |
| 10 | GAR-03 | C | 4,596 | Unexecuted |
| 11 | GAR-03 | D | 4,596 | Unexecuted |
| 12 | GAR-03 | A | 4,440 | Unexecuted |

The frozen 1,800-token cap and 1,440-token target apply. The first slot must explicitly reject Polyester against the Cotton specification and pass the deterministic evidence gate. No live fingerprint, comparative latency, usage, factorial winner, or qualified verifier arm is available. The conditional integrated scope stays at 10 requests and 58,850 tokens. Combined ceiling is 22 requests and 111,922 tokens, subject to tighter provider and ledger controls.

## Archived intelligence checks and blockers

- Archived KAI-06, KAI-36, and KAI-46 History comparisons passed on four, six, and four rows, respectively. The requests had changed, and three current KAI-46 stages lacked archived responses. The prior evidence failures remain part of the historical record. [Replay reconciliation](../storage/autonomous-validation/final-20261221/replay-reconciliation.json)
- The archived GAR-01 original, limited, and absent mock reviews preserved History. Limited and absent runs identified missing authoritative knowledge. The separate policy-only absent control credited approved claims using reference 301 and withheld factual credit. [Knowledge probes](../storage/autonomous-validation/final-20261221/knowledge-probe.json) · [Policy control](../storage/autonomous-validation/final-20261221/addendum-a-policy.json)
- The archived Addendum A packet preserves GAR-05 material contradiction, GAR-21 certification substantiation, and GAR-33 visual uncertainty for human adjudication. The current GAR-30 raster passed archived measurement and delivery controls. Exact replay of the historical GAR-30 image remains blocked because the bytes with the recorded SHA-256 are unavailable. [Addendum A evidence](../storage/autonomous-validation/final-20261221/addendum-a-adjudication.json) · [Current GAR-30 evidence](../storage/autonomous-validation/final-20261221/gar30-current.json)
- The conservative verifier assessment recognizes the frozen proposition and exact evidence anchors or bounded explicit seed-rejection phrases. Other material wording may require human adjudication. No new provider or application P0/P1 defect was confirmed. The development fixes addressed launch and mock qualification issues. No live replay, fixture, scoring, threshold, or production change was applied.

**Decision.** Development smoke qualification is blocked. Formal acceptance remains pending its separate live evidence and independent review. [Qualification status](development-vs-formal-qualification-status.md)

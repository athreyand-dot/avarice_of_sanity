# Kalai validation handoff

Run `20261220T125514Z`, started 20 December 2026 and continued on 21 December IST. Baseline `main` at `a5f03361c19f362ad989f57bfa04dff75bf7fb51` with a dirty working tree. Prior integrated benchmark baseline was 828 backend passes, one inherited Phase 5.5 failure, and three skips. The latest verified garment baseline had 64 passing configurations and 29 passing endpoint controls. This run made three application fixes and three fixture corrections. Work used local synthetic data and mock providers. Actual Groq usage was **0 requests and 0 tokens**.

## Current results

**1,574 executed, 1,524 passed, 50 failed, 3 skipped, 18 blocked, 0 otherwise unexecuted.** Pass percentages use the executed cases. Focused reruns and eight verifier authorization repeats are supporting evidence.

- Backend full suite before the grounding preview fix · 966 passed, 49 failed, 3 skipped, 0 blocked.
- New proposal grounding preview controls · 3 passed, 0 failed, 0 skipped, 0 blocked.
- SDK loopback integration · 11 passed, 0 failed, 0 skipped, 0 blocked.
- SDK unit tests · 16 passed, 0 failed, 0 skipped, 0 blocked.
- Frontend and SDK build and frontend lint · 3 passed, 0 failed, 0 skipped, 0 blocked.
- Browser acceptance phase55 · 0 passed, 1 failed, 0 skipped, 0 blocked.
- Browser acceptance phase56 · 1 passed, 0 failed, 0 skipped, 0 blocked.
- Browser acceptance phase57 · 3 passed, 0 failed, 0 skipped, 0 blocked.
- Browser acceptance phase5a4 · 1 passed, 0 failed, 0 skipped, 0 blocked.
- Browser acceptance phase5a5 · 1 passed, 0 failed, 0 skipped, 0 blocked.
- Browser acceptance phase5a6 · 2 passed, 0 failed, 0 skipped, 0 blocked.
- Browser acceptance phase62 · 1 passed, 0 failed, 0 skipped, 0 blocked.
- Browser acceptance phase63 · 1 passed, 0 failed, 0 skipped, 0 blocked.
- Browser acceptance phase65 · 1 passed, 0 failed, 0 skipped, 0 blocked.
- Browser acceptance phase66 · 1 passed, 0 failed, 0 skipped, 0 blocked.
- Browser acceptance phase67 · 1 passed, 0 failed, 0 skipped, 0 blocked.
- Browser acceptance phase71 · 2 passed, 0 failed, 0 skipped, 0 blocked.
- Browser acceptance phase8 · 2 passed, 0 failed, 0 skipped, 0 blocked.
- Disposable SQLite migration upgrade · 1 passed, 0 failed, 0 skipped, 0 blocked.
- Frozen garment configurations · 64 passed, 0 failed, 0 skipped, 0 blocked.
- Dataset integrity assertions · 17 passed, 0 failed, 0 skipped, 0 blocked.
- Garment endpoint positive and negative controls · 29 passed, 0 failed, 0 skipped, 0 blocked.
- Knowledge probes and Addendum A policy control · 13 passed, 0 failed, 0 skipped, 0 blocked.
- Visual raster and delivery assertions · 23 passed, 0 failed, 0 skipped, 0 blocked.
- Visual semantic endpoint probes · 16 passed, 0 failed, 0 skipped, 0 blocked.
- Verifier v2 frozen mock slots · 12 passed, 0 failed, 0 skipped, 0 blocked.
- General runner mock transport and checkpoint controls · 44 passed, 0 failed, 0 skipped, 0 blocked.
- V7 transition and stored-score comparisons · 2 passed, 0 failed, 0 skipped, 0 blocked.
- Historical application response replays · 287 passed, 0 failed, 0 skipped, 1 blocked.
- Verifier v2 live slots · 0 passed, 0 failed, 0 skipped, 12 blocked.
- Formal garment smoke cases · 0 passed, 0 failed, 0 skipped, 5 blocked.

The current-tree suite recorded 48 expected verifier fingerprint failures. All 141 verifier tests passed against the exact pinned snapshot, a supplemental rerun excluded from totals.

The strict-primary wire parser accepted an application-only `sufficiency` field, a missing responsibility list, and an omitted nullable evidence key. The broader Pydantic persistence model permits these inputs through fields and defaults. Exact object keys are now checked from the existing strict wire schema before that model runs. The four focused negatives went from one pass and three failures to four passes. The full strict group passed 20 of 20. The prior successful saved response still replays to 100.0. The upstream Groq HTTP 400 `json_validate_failed` remains an observed live reliability risk.

Three admin routes used home-tenant role authorization for operations on the selected tenant. Audit logs, copywriting pilot configuration, and manager review now share the selected-tenant role dependency. Three route dependency checks went from failing to passing. Existing selected-tenant access for Mekanic and the assigned-reviewer requirement are preserved. Two related functional role and copywriting tests also passed.

The Phase 6.7 SDK loopback mock omitted the verifier `text_context` keyword and its revised-work assertion received five `not_verified` findings with zero cited evidence. The fixture now forwards context. The unchanged evidence and lifecycle assertion passes. Phase 5.5 remains an inherited contract mismatch. The task fixture lacks a determinate required escalation-owner field, so withheld model-only absence produces `ambiguous` instead of the asserted `missing_submission_information`.

Browser proposal grounding found an HTTP 500 in the cost preview. It read `proposal_json` although the ORM stores the requirements in `entities_json`. Reading the supported field restored the original budget and confirmation behavior. Three direct API controls changed from failing to passing. The Phase 5.3–5.5 retest passed 26 and reproduced the one inherited failure. The browser specs now use explicit confirmation, the current draft revision, scoped entity cards, and the existing submission title label wrapper. Seventeen of 18 browser cases passed. The Phase 5.5 case reached the employee review after grounding and publication and reproduced the inherited `ambiguous` outcome. Phase 5.6 expansion, Phase 5A4 clarification, and both Phase 8 cases passed.

All 64 frozen garment cases returned `OFFLINE OK`, used 112 mock calls, matched the frozen request signatures and earlier same-run payloads, and persisted matching History. NC-17 exposed the raw wrong fabric endorsement and withheld false delivered credit. NC-18 identified unsupported certification, NC-24 rejected a complete response marked `length`, and PC-02, PC-03 and PC-05 exercised grounded corrective actions and knowledge abstention. The absent GAR-01 policy-only control used only brand ref 301 v1 and delivered `approved_claims=met` with `factual_accuracy=not_assessable`. Authored unavailable-fabric endorsements across eight variants were contained in delivery. GAR-33 retains frozen brand and visual abstentions. Human Addendum A case review remains pending.

Archived live GAR-01 scored 58.2142 FAIL, 78.1666 PARTIAL PASS, and 72.5 FAIL across v4, v5, and post-delivery runs. The 100.0 replay used the same saved v5 response through deterministic delivery and supplies no new live quality evidence. V6-to-v7 compared 1,292 saved rows, 641 distinct executions, and 100 archive files with zero score or classification changes. The candidate v7 path linked a fresh v5 offline checkpoint, scored 10 mocked rows, rejected five resume drifts and direct v5 comparison, and rendered a pinned report. The formal runner still uses v5. Its five-case, 85-point smoke requirement has no qualifying live set.

The archival application batch replayed 287 of 288 inputs, consumed 472 saved attempts, and recorded 283 matching History results. 46 of 287 replayed rows matched the archived request signatures. 6 current stages had no saved response. The one historical GAR-30 input requires SHA-256 `c04a64f16acdac28ff82aeb3ae6026381c3c41d00f9511a6cd94a10741766534`. Workspace and Git PNG candidates did not match it. The current GAR-30 fixture independently verified as `359868158a25a0b91417b2e6b442c100f9ebf7923033a58fd520af8e1a269810`. KAI-06, KAI-36, and KAI-46 had 4, 6, and 4 replays respectively, all with matching History. Three current KAI-46 stages lacked saved responses. These 14 historical rows used different request signatures.

## Verifier and runner

Approved fixture `verifier-ab-v2-proposal-1`, manifest SHA-256 `fa2e448085edac9b530872b0567f154f906cc50c7418413256aa9596f614b296`, approval `1929c4a435e3383d275c2784ab4024d047f3547d34e957145bc72812eab28e03`, and local transport fingerprint `221c71f8ca6c53a9d34f0cf235e64890295cbd8c134197f1cd2346119d4451f6` verified. All 19 adjudications and all 12 exact ordered bodies remain intact. The prior v1 was stopped after one 4,302-token request with `length`, coverage 5/6, and an exact unauthorized quote. Nine slots were unsent.

Verifier v2 mocked all 12 slots, all 76 expected findings, eight explicit seed rejections, and 164 valid authorized citations. Correct findings retained were 68. No false confirmations, contradictions, or unnecessary abstentions were observed in the authored mock. Mock input 31,472 and completion 10,824, including 3,480 synthetic reasoning tokens, totaled 42,296 against 53,072 reserved. Headroom was at least 727. No retries or quota wait occurred. All live arms are unmeasured. No production arm recommendation follows from synthetic data.

Live v2 has 0 completed and 12 pending slots. Both ordinary and both observation pins are unset. Four local attestations are stale. No approved process credential, current quota or exact model confirmation, valid slot-1 authority, observed provider fingerprint, or separate signed continuation was available. Protected source drift after remediation requires release requalification. First-slot GAR-05 D reserves 4,453 tokens and the remaining eleven reserve 48,619.

The ordinary runner config has `max_retries=2`. The mocked matrix showed 59 sends across 25 configured cases and 18 sends across 18 zero-retry cases, with no model fallback. An additional two-send checkpoint study demonstrated that zero transport retries still permits a repeat of a primary body after interruption. The prior attempt was retained and the subsequent untouched case remained pending. The integrated one-attempt and ambiguous-dispatch policy needs separate approval.

## Security, performance, and release boundaries

The 64-case offline application comparison measured total request latency p50/p95/p99 of 2084.2/2596.2/3451.6 ms and measured retrieval latency of 1750.4/2136.5/2262.0 ms. These empirical percentiles include mocked evaluation and reflect the concurrent validation workload. The separate SQLite benchmark recorded 128 unique writes in four-in-flight batches. At concurrency four the 100 submission-list reads reached 64.49 req/s, p50/p95/p99 55.151/93.081/162.25 ms, and 4 SQL statements per request. Twenty-four mock text reviews reached 25.78 req/s, p50/p95 37.89/43.124 ms, and 34 SQL statements per review. Cold embedding initialization plus two passage embeddings took 2266.5 ms. Warm retrieval p95 with 16 documents was 28.777 ms, 64 documents was 64.49 ms, 256 documents was 205.232 ms. Every group found the intended top reference in all 30 tries with six SQL statements per lookup. At 256 documents SQLite occupied 4,005,888 bytes. [performance-current.json](../storage/autonomous-validation/20261220T125514Z/performance-current.json) A repeated isolated profiling run recorded a peak Python working set of 331.8 MiB and final working set of 315.0 MiB. [performance-profile.json](../storage/autonomous-validation/20261220T125514Z/performance-profile.json)

The bounded security review examined tenant and brand scope, auth boundaries, document trust, file handling, credential redaction, and retention through code and existing defensive controls. It found the three routes fixed above. Deployed isolation, production retention, and provider behavior on adversarial document content remain outside this synthetic evidence.

**NO-GO** for verifier live screening, integrated intelligence, evaluator activation, formal smoke, broader garment and company-data validation, POC acceptance, and production. The clean offline release gate also remains NO-GO.

Recommended next action is to resolve the authorization, retry, and evaluator activation decisions and obtain representative independently adjudicated validation evidence. Enable any live verifier or integrated run only after requalification, fresh eligibility, exact frozen integrity, and the required signatures.

## Evidence digests

- `backend/storage/autonomous-validation/20261220T125514Z/test-results.json` · SHA-256 `21142d70c483ad26a506feb78eb6f12fc95b24c183adad8f2dd2ebbb9750c8c8`
- `backend/storage/autonomous-validation/20261220T125514Z/defect-register.json` · SHA-256 `85a12031ffb0405dbf65abff146d347bb677f023ed775fd5cc656e922978baae`
- `backend/storage/autonomous-validation/20261220T125514Z/authorization-status.json` · SHA-256 `ff3f9948fb8ba091a8eaf31ccea136f0c869d5ba10cd348d5a60fcba42b1617a`
- `backend/storage/autonomous-validation/20261220T125514Z/verifier-evidence.json` · SHA-256 `ae94e727210563d61482e1265b8ec2af8fec4218c096e05ac9e1d97e60f580ae`
- `backend/storage/autonomous-validation/20261220T125514Z/evaluation-summary.json` · SHA-256 `f6214e0b236597bf8bb81cc28c7d4ee44a10b5e9cbfb47436c25e51ceb3503ce`
- `backend/storage/autonomous-validation/20261220T125514Z/historical-comparison.json` · SHA-256 `af813285a1bba7f2435073982f5aee8074d7a72adbd1227fddce4131dd850aa2`
- `backend/storage/autonomous-validation/20261220T125514Z/evaluator-transition.json` · SHA-256 `fce91ee3afea186e1869dbec6acda012928d07d28d534c87168caa1953bb57d2`
- `backend/storage/autonomous-validation/20261220T125514Z/general-runner-retry-evidence.json` · SHA-256 `64ef9a5fd8a1a32be5cd54ac004167c1b7f2542e86f86f096e61cb2c25da7d9a`
- `backend/storage/autonomous-validation/20261220T125514Z/security-review.json` · SHA-256 `c0bfc3e2fd6da558ed4ad5773847ebce88f040e8dabc8f4e8503f01775941ad5`
- `backend/storage/autonomous-validation/20261220T125514Z/backend-pytest-full-current.xml` · SHA-256 `9710f427fdb5140768457643843c44818a2c5c6906bb7e37789195edb8af7535`
- `backend/storage/autonomous-validation/20261220T125514Z/backend-pytest-verifier-pinned.xml` · SHA-256 `0810f27f624917e7b1e1442cbc2bbf5a1039bed47f43a8535047176046bfbbab`
- `backend/storage/autonomous-validation/20261220T125514Z/verifier-pinned-snapshot.json` · SHA-256 `ed293d41ef3b86e1b16bae3982c5918a17c243beb030f0948633579f91bd6e85`
- `backend/storage/autonomous-validation/20261220T125514Z/sdk-isolated-process-permitted.xml` · SHA-256 `55d6b0828a7e3b7152608ab2fa717c132f674526271a1a6ebe3ae13adac845ae`

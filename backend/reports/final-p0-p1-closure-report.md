# Kalai final autonomous P0/P1 closure

This report continues `20261220T125514Z` using run `final-20261221`. **NO-GO for live execution, formal smoke acceptance, and production release.** The one-attempt runner and evaluator v7 qualified offline. Actual Groq requests and tokens were both zero.

## Same-snapshot regression

| Suite or check group | Executed | Passed | Failed | Skipped |
| --- | ---: | ---: | ---: | ---: |
| Backend pytest | 1,026 | 1,025 | 1 | 3 |
| SDK integration | 11 | 11 | 0 | 0 |
| SDK unit | 16 | 16 | 0 | 0 |
| SDK build, frontend lint and build | 3 | 3 | 0 | 0 |
| Browser acceptance | 18 | 17 | 1 | 0 |
| Frozen garment configurations | 64 | 64 | 0 | 0 |
| Endpoint controls | 29 | 29 | 0 | 0 |
| GAR-30 raster and delivery checks | 23 | 23 | 0 | 0 |
| Knowledge probes | 12 | 12 | 0 | 0 |
| Visual probes | 16 | 16 | 0 | 0 |
| Addendum A policy-only scenario | 1 | 1 | 0 | 0 |
| Frozen verifier mock requests | 12 | 12 | 0 | 0 |
| Abrupt process exit controls | 4 | 4 | 0 | 0 |
| Phase 5.5 deterministic contract controls | 5 | 5 | 0 | 0 |
| Formal v7 mock cases | 5 | 5 | 0 | 0 |
| Formal CLI controls | 5 | 5 | 0 | 0 |
| **Total** | 1,250 | 1,248 | 2 | 3 |

The 141 verifier tests are included in backend pytest (141 passed, 0 failed, 0 skipped). Expected refusals are passing negative controls. These include the endpoint cases NC-17 and NC-24 and three formal CLI refusals for scorer mismatch, cross-version comparison, and live selection. All 64 frozen garment request records matched the preceding offline garment run, and final History matched the delivered review for all 64. The 18 individually enumerated blocked items are twelve live verifier slots, five formal live cases, and one exact historical raster replay. Target infrastructure and independent review remain separately blocked. The earlier replay investigation and development reruns are outside these totals. [Machine-readable results](../storage/autonomous-validation/final-20261221/final-test-results.json)

The candidate was checked before and after regression across 400 source files and 119 protected inputs. Its manifest SHA-256 was `765b0d920dcc01510cbadfb3862cb5fed261a766a7bbe8006a104c61c436d929`. The three historical protected source changes are `app/ai_provider.py`, `app/main.py`, and `scripts/ai_review_eval.py`. The first two carry the previously validated parser, selected-tenant authority and cost preview fixes. The third adds explicit offline candidate operation. The one-attempt journal and regression tests are additional sealed sources. Exact reconstructed historical inputs independently matched their original protected SHA-256 values before generating diffs. Checks covered the frozen fixture, historical checkpoint files, shared quota ledger and stopped v1 experiment. [Candidate identity](../storage/autonomous-validation/final-20261221/candidate-source.json) · [Application protected diff](../storage/autonomous-validation/final-20261221/protected-source-differences.diff) · [Runner protected diff](../storage/autonomous-validation/final-20261221/runner-exact-source-diff.patch)

The exact proposed protected list qualified the twelve frozen mock requests. Protected changes on a controlled copy triggered fingerprint refusal. The unmodified historical live guard also rejected the new source fingerprints. The temporary test qualification explicitly bound the isolated protected list while running the existing verifier guard and mock authorization cases. The preservation audit matched all 374 entries in the prior report manifest and 100 archived scoring and checkpoint files against their recorded hashes. The shared ledger and the three pinned stopped-v1 artifacts matched. [Candidate qualification results](../storage/autonomous-validation/final-20261221/candidate-qualification-result.json) · [Historical integrity Results](../storage/autonomous-validation/final-20261221/historical-integrity-final.json)

## One-attempt candidate

The candidate requires explicit offline selection. For each planned primary or verifier request, a unique identity and body hash are written with intent and reservation before dispatch. The dispatch boundary commits in SQLite with the checkpoint. HTTP completion or failure and available usage are recorded with a response digest. On restart, a dispatched record without an outcome becomes uncertain. Completed, failed, and uncertain attempts prevent automatic case replay. Only a case with no possible dispatch may resume. The authoritative checkpoint is in the same SQLite journal as the reservations, so a lagging JSON report cannot turn a consumed attempt into an eligible retry. Model or endpoint drift is refused. The candidate accepts only an in-process `MockTransport` and uses zero automatic retries.

The hard process controls interrupted before dispatch, inside dispatch, after response receipt before journal settlement, and before case checkpoint persistence. They verified known untouched, uncertain, and durably completed states, prior reservations and attempt identities, and no automatic replay of a potentially consumed case. The existing ordinary configuration retains its historical retry behavior pending an owner decision. [Process interruption evidence](../storage/autonomous-validation/final-20261221/process-crash-controls.json) · [Formal mock execution and explicit resume checks](../storage/autonomous-validation/final-20261221/formal-candidate-result.json)

## Evaluator v7 transition

An explicit offline selector binds the scorer and its digest to execution, checkpoint, resume, reporting, and comparison. The unchanged gate is recorded separately as an offline simulation with zero qualifying live rows. Existing rubric thresholds and labels remain in force. The v7 controls distinguish explicit wrong endorsements, valid corrective wording, and genuinely ambiguous wording. Independent adjudication is still required for ambiguity. An archive with a different evaluator or implementation is refused for direct comparison. The prior 1,292-row retrospective remains preserved. [Public entrypoint and gate checks](../storage/autonomous-validation/final-20261221/formal-candidate-result.json) · [Prior retrospective](../storage/autonomous-validation/20261220T125514Z/retrospective-v7.json)

## Phase 5.5 and historical replay

The current Phase 5.5 backend and browser cases reproduce `ambiguous` where the inherited assertion expects `missing_submission_information`. The approved fixture says to escalate unresolved discrepancies to the operations manager. The published input schema only requires the report. It leaves a separate escalation-owner field unestablished. Required, present, optional, missing-reference and unverified-model controls preserve the distinction. Existing application behavior and the inherited assertion were preserved pending authoritative owner disposition. [Phase 5.5 controls](../storage/autonomous-validation/final-20261221/phase55-controls.json) · [Browser result](../storage/autonomous-validation/final-20261221/browser-phase55/playwright.json)

The existing 287 replay rows classify as 46 matches to the recorded request-signature fields, 239 complete delivery replays using changed requests, and two replays with incomplete saved stages. Six current-stage transmissions lacked saved fixtures. History matched for 283 successful comparisons. The four other observations had no review to compare. KAI-01 reproduced HTTP 502 after a saved primary HTTP 200 whose output was rejected. The three GAR-01 observations reproduced HTTP 503 for saved provider responses of 401, 400, and 400. Both archive and replay produced the same application status in all four, and all stored attempts were consumed. This reconciliation established no persistence or serialization defect. [Row-level reconciliation](../storage/autonomous-validation/final-20261221/replay-reconciliation.json)

## GAR-30 and independent adjudication

Historical GAR-30 remains blocked for exact replay. Its original expected SHA-256 is `c04a64f16acdac28ff82aeb3ae6026381c3c41d00f9511a6cd94a10741766534`. The unsuccessful historical search was preserved rather than repeated. The current raster, SHA-256 `359868158a25a0b91417b2e6b442c100f9ebf7923033a58fd520af8e1a269810`, was tested independently through the current measurement and delivery controls. The proposed owner exception applies only to the original raster’s custody and historical replay claim. [Current measurement and delivery evidence](../storage/autonomous-validation/final-20261221/gar30-current.json) · [Unsigned exception](final-owner-decision-package.md#5-gar-30-historical-custody-exception)

The Addendum A package supplies exact synthetic submissions or checked raster copies, pinned expected outcomes, approved excerpts supplied on the wire, raw authored findings, actual delivered results, exact checks and questions for an independent reviewer. It covers limited and absent knowledge, material correction, claims policy, unsupported certification, known visual defects and unassessable properties. Free-form correctness, actionable feedback, relevance, simple English, and ambiguous evidence remain separate review dimensions. [Adjudication evidence](../storage/autonomous-validation/final-20261221/addendum-a-adjudication.json)

## Live readiness and infrastructure

The frozen experiment is `verifier-ab-v2-proposal-1`, with model `openai/gpt-oss-120b`. It reserves 53,072 tokens for twelve exact bodies at a 1,800 completion cap and 1,440 target. GAR-05 D reserves 4,453 first and the remaining eleven reserve 48,619. Retry and additional probe budgets are zero. First-slot provider fingerprint observation, independent signed review, and separately signed continuation remain required. The four local eligibility records were inadmissible, no credential was present in the qualification process, and the required signatures and executable release pins are absent. Candidate source hashes, original unsigned templates, and quota requirements are packaged. The separate integrated GAR-01–05 scope is a proposal only. [Live readiness](../storage/autonomous-validation/final-20261221/live-readiness.json)

The Docker CLI was present. Its Docker Desktop Linux engine pipe was missing. PostgreSQL tools and the default server listener were absent. Target migration, retrieval, concurrency, and recovery are blocked. SQLite provides development evidence for the isolated browser and backend tests. [Infrastructure check](../storage/autonomous-validation/final-20261221/infrastructure.json)

## Closure and decisions

The runner retry and v7 polarity fixes are complete as offline candidates. The release register has nine open issues, four P0 and five P1, because both candidates still require formal authorization. The other issues cover live strict-primary reliability, live verifier capacity and scope, Phase 5.5, Addendum A, GAR-30 custody, and usefulness. The six prior offline fixes cover strict response shape, selected-tenant admin authority, grounding cost preview, the SDK verifier fixture, browser onboarding fixtures, and the browser submission locator. [Owner decision package](final-owner-decision-package.md) · [Run evidence hashes](../storage/autonomous-validation/final-20261221/artifact-manifest.sha256)

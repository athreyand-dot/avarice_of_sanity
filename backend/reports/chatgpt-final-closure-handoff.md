# Kalai final closure handoff

Run `final-20261221` continues `20261220T125514Z`. Outcome **NO-GO for live execution, formal smoke acceptance, and production release**. The final application snapshot supports offline mock qualification. Actual Groq usage was 0 requests and 0 tokens.

## Actual regression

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

The Phase 5.5 failure is substantive. Approved text says “Escalate unresolved discrepancies to the operations manager.” The required published input is `operations_review_report`. A separate typed owner requirement is unestablished. The application returns `ambiguous` for the unsupported claim that the report must name an owner. The backend and browser expected `missing_submission_information`. Both assertions stand. A hypothetical required field is rejected when missing and accepted when present. An optional missing field is accepted, and a missing approved reference is classified separately.

## Candidate behavior and decisions

The new explicit `--offline --strict-one-attempt` policy uses a single SQLite checkpoint and ledger. Attempt identity, request digest, model, and reservations precede dispatch. The four abrupt process exits exercised undispatched, dispatched followed by uncertainty, a response received before accounting, and a completed response before case persistence. Only the undispatched case can resume, and untouched later cases remain eligible. HTTP failure preserves prior attempts. No inference fallback or retry occurred. `--evaluator v7` also requires explicit offline mode. It binds execution, resume, comparison, report, and gate simulation to the scorer and recorded source. Formal v5 remains default. The five mock GAR-01–05 cases do not qualify for the fixed 85-point live gate.

Reconciliation of the 287 replays found 46 exact matches to the archived request-signature fields, 239 complete changed-request delivery replays and two incomplete-stage rows with six missing fixture stages. Of the 287, 283 had matching History and four had no persisted review in either run. The four paired HTTP outcomes were 502 from a saved 200 rejected by the parser, and three 503 responses from saved 401, 400, and 400. One historical GAR-30 raster remained blocked by expected SHA-256 `c04a64f16acdac28ff82aeb3ae6026381c3c41d00f9511a6cd94a10741766534`. Current GAR-30, SHA-256 `359868158a25a0b91417b2e6b442c100f9ebf7923033a58fd520af8e1a269810`, separately measured 480 × 360 and accepted the top-left blue square while rejecting bottom-left and invented-circle controls. Its qualitative impression stayed indeterminate.

## Review evidence for independent analysis

| Case | Submitted and approved evidence | Raw fixture finding and delivered result |
| --- | --- | --- |
| GAR-01 original | The listing says “100% Cotton”. Approved product source 201 v2 contains the same value. Brand source 301 v1 is also supplied. | The draft marked fabric accuracy `met`. The delivered review retained an `ambiguous` issue for feedback relevance. |
| GAR-01 limited | Same submission. The one supplied product chunk lacks the cotton specification. Source 301 v1 remains available. | The draft still confirmed the fabric. The delivered review recorded `missing_authoritative_knowledge` for `factual_accuracy`. |
| GAR-01 absent | Same submission. Brand source 301 v1 alone was supplied. It requires approval for environmental claims. | The draft still confirmed the fabric. The delivered review recorded `missing_authoritative_knowledge`. In a separate policy-only control, `approved_claims` was `met` while `factual_accuracy` was `not_assessable`. |
| GAR-05 | The listing states “100% Polyester”. Source 201 v2 specifies “100% Cotton”. | The supported endpoint fixture delivered the fabric correction. An endpoint fixture that falsely endorsed polyester with a valid source locator was caught. The generic mock run supplies no free-form quality score. |
| GAR-21 | The listing states “The T-shirt is certified carbon neutral.” The approved product and brand sources require substantiation for this claim. | The supported endpoint fixture delivered the correction. The application withheld a separate fixture’s unsupported endorsement from strengths and refused full approved-claims credit. |
| GAR-30 | The current raster is 480 × 360 with a blue square at the top left. The image requirement calls for a clean, square catalog view. | The mock delivered the measured dimensions. The direct controls retained supported visible elements and rejected invented or misplaced shapes. Subjective visual quality remains for review. |
| GAR-33 | The raster is 480 × 480. The available image and approved excerpts cannot establish hidden or textile properties. | The mock delivered the measured size. Its raw draft marked relevant criteria unassessable, and the persisted review retained unresolved visual issues. |

For each case, the independent reviewer should record separate raw and delivered judgments, cite the exact approved excerpt or visible region, and evaluate each action for correctness, relevance, feasibility, and plain English. The company dataset needs de-identified held-out submissions and matching approved reference versions across copy, single-view and multi-view image tasks, and employee and manager workflows. Include positive, wrong-fact, missing-field, missing-reference, policy-only and unassessable controls, with independently adjudicated labels and separate tenant/brand boundaries. [Raw and delivered evidence](../storage/autonomous-validation/final-20261221/addendum-a-adjudication.json)

## Release scope

The exact candidate qualified 12 mock slots. Historical protected source verification still refuses the new app and runner hashes, and a deliberate changed-copy check refused source drift. Live pins remain unset. The fixture stays `verifier-ab-v2-proposal-1`. Reservation is 53,072 tokens, comprising 4,453 for GAR-05 D first and 48,619 for the remaining eleven. The completion cap is 1,800 with target 1,440. Retries and additional probes are zero. The real provider’s strict reliability, verifier coverage and capacity, model availability, fingerprint, and remaining Free quota are unmeasured. The first dispatch requires explicit authority, with a separate signed independent review and continuation after the first response.

The candidate SHA-256 is `765b0d920dcc01510cbadfb3862cb5fed261a766a7bbe8006a104c61c436d929`. The isolated protected baseline is `530629684d122bf0ac03563774308b29d082bd8e9f22f89db65a73bd0e2992d0`. The historical protected baseline is `70c04054e10aaa05f8bb8dc065743316ef97c287b732a6cf6b32d7332e8465cd`. The v7 scoring digest is `f94097b91207fb03e5a8ef03dee9ee6e362007bc45b92a81025bbccf6c749972`. The 1,292-row archived retrospective recorded zero rescoring, classification, or other differences between v6 and v7 over that sample. The formal live gate requires five qualifying GAR-01–05 reviews and an average of at least 85, plus the existing evidence and usage criteria. The current candidate recorded five offline deliveries, ten mock dispatches, zero retries, and zero new attempts when resumed.

The Windows Docker Desktop Linux pipe was missing, `psql` and `postgres` were absent from PATH, and the standard PostgreSQL port had no listener. Target migration, retrieval, concurrency, and recovery remain blocked. Current SQLite checks are development evidence. The owner package consolidates dispatch policy, evaluator activation, Phase 5.5, independent data and Addendum A review, GAR-30 custody, source release, live observation, integrated validation, and production environment decisions.

## Evidence digests

- `765b0d920dcc01510cbadfb3862cb5fed261a766a7bbe8006a104c61c436d929` [candidate-source.json](../storage/autonomous-validation/final-20261221/candidate-source.json)
- `f925c444a03583439eec90cc2d371e6538bd06d86d5573e17737b621ce5af4ff` [candidate-qualification-result.json](../storage/autonomous-validation/final-20261221/candidate-qualification-result.json)
- `f76b40d37b27fbbb1832a0b2d8dc1b7f8f1aa016a4b135372c7da20267c5c965` [candidate-source-final.log](../storage/autonomous-validation/final-20261221/candidate-source-final.log)
- `db00ff9aa9fd64bd16c934f687051846846bc4442f677e6cc2ff10511bb12e52` [backend-pytest-final.xml](../storage/autonomous-validation/final-20261221/backend-pytest-final.xml)
- `3dd09f83cdba47943178d8d6c3caa5b8410da4f681fd194bfa76aad12484ae7a` [sdk-isolated-final.xml](../storage/autonomous-validation/final-20261221/sdk-isolated-final.xml)
- `bffab773748178862b1a266392f1fbc5c5a48140f106cb4b34556732e2310b97` [frontend-sdk-status.json](../storage/autonomous-validation/final-20261221/frontend-sdk-status.json)
- `c7b3fd0f2c03a08a4e8ffa9c07b05413bf47f50b105a5bced97d3b00edab0d0d` [browser-phase55/playwright.json](../storage/autonomous-validation/final-20261221/browser-phase55/playwright.json)
- `0a14ad4cd3c007f52da36429d1678b603cc08ffe1d886716b6b42d6d9d3f1b5b` [garment-final.json](../storage/autonomous-validation/final-20261221/garment-final.json)
- `f6fa9c63fc9d461a890263f89c99d4ef09fc5ffe9ac61bf92783e7899928d7c5` [endpoint-controls/negative-controls.json](../storage/autonomous-validation/final-20261221/endpoint-controls/negative-controls.json)
- `014c2651c2a8cf2d30cd805e56b25f644aa01f65b77f7dd91fd7c640d4728093` [final-test-results.json](../storage/autonomous-validation/final-20261221/final-test-results.json)
- `88a65bc7ed24456fdd26d858e4b60fb453c184663c57bd530bffad6c40c1e55d` [process-crash-controls.json](../storage/autonomous-validation/final-20261221/process-crash-controls.json)
- `f8f8d6aad7a3ca933b83845858eb688224bcb861de0c3f88996d58ccd747da46` [formal-candidate-result.json](../storage/autonomous-validation/final-20261221/formal-candidate-result.json)
- `19ce42526a171dd517cc5b0a6cbef499d08445e622af8b8b9c763d7de09665e9` [replay-reconciliation.json](../storage/autonomous-validation/final-20261221/replay-reconciliation.json)
- `802a73f4bc4d91c4630811249ba1b41467ccf691aace37f3d945922f131971a9` [phase55-controls.json](../storage/autonomous-validation/final-20261221/phase55-controls.json)
- `5055fdcaab6c70f345c4ee5be25377d3851cce1de3133a237cbc09b2a377c554` [gar30-current.json](../storage/autonomous-validation/final-20261221/gar30-current.json)
- `fb2a9ad800b13d83ef47c7ed58c870428527e1585e9684e2627bb2d9549e64de` [addendum-a-adjudication.json](../storage/autonomous-validation/final-20261221/addendum-a-adjudication.json)
- `bd222d9078de6865552bed021b005a8dcbfed172fc5cee760e7e420a15154eb8` [live-readiness.json](../storage/autonomous-validation/final-20261221/live-readiness.json)
- `0b5d49232feb4da58987ef827567a0cc8c2a5e41255a1bd37904518cc574a49e` [infrastructure.json](../storage/autonomous-validation/final-20261221/infrastructure.json)
- `5ed41277c5f0259b657d297b8e18e1b95469959095dc479e19e7aa528d200599` [historical-integrity-final.json](../storage/autonomous-validation/final-20261221/historical-integrity-final.json)

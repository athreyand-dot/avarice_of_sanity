# Kalai authorized validation progress

Run `authorized-20261221-v3` continues `final-20261221`. **GO for the scoped offline qualification. NO-GO for live verifier execution, integrated formal smoke, and production release.** Actual inference usage was **0 requests and 0 tokens**. All work used synthetic fixtures and isolated local services.

## Implemented decisions

- The explicit integrated mock adapter requires original GAR-01–05, the strict primary model and wire schema, the existing completion caps, evaluator v7, and the durable one-attempt journal. The adapter refuses endpoint, model, schema, cap, stage-order and reservation drift before dispatch. The journal records exact body hashes and reservations before dispatch, and retains consumption after errors and interruption. It refuses automatic replay after possible consumption. No automatic retry or fallback is authorized. Ordinary runs continue to default to v5.
- The version 2 Phase 5.5 contract treats escalation to the operations manager as the approved routing duty. The report is the required submission input. The synthetic model's separate owner assertion stays unresolved. Backend and browser checks cover published schema, review sufficiency, persisted responses, and History. The historical assertions and evidence remain available. The browser fixture now accepts the current verifier call signature and supplies an appropriate follow-up recommendation.
- The proposed GAR-30 exception is limited to the unavailable historical raster. Its expected hash, checkpoint, scores, and exact-replay limitation are retained. The independently checked current raster has its own fingerprint. Record-owner and release-owner approvals are pending.
- The Addendum A packet contains the exact synthetic references, raw and delivered evidence, a reviewer form, and a representative dataset specification. Independent verdicts and company-data scope are pending.

## Sealed candidate and regression

Candidate `0d2977bef7d2fb8ae155f8b5e4ffef043a483d408373f47bb97ea8bda76c7082` seals 402 source files. Protected baseline `9cf4944a5e954ede1ad6848eaacbb11ffc676848d7e1bf82fceb3a557ef0c3c8` seals 119 inputs. Evaluator v7 matches `f94097b91207fb03e5a8ef03dee9ee6e362007bc45b92a81025bbccf6c749972`. The previous offline candidate and both prior protected fingerprints were verified before modification. The exact source patch SHA-256 is `223ebb2e39b3610a24344073a2f3e59f8b57826656cdc36a381e8bf9e7581706`. [Candidate](../storage/autonomous-validation/authorized-20261221-v3/candidate-source.json) · [Exact source patch](../storage/autonomous-validation/authorized-20261221-v3/exact-source-differences.patch)

| Regression | Passed | Failed | Skipped | Blocked or unexecuted |
| --- | ---: | ---: | ---: | ---: |
| Targeted backend pytest | 335 | 0 | 1 | 0 |
| Phase 5.5 backend subset | 18 | 0 | 0 | 0 |
| Verifier regression subset | 141 | 0 | 0 | 0 |
| Phase 5.5 browser | 1 | 0 | 0 | 0 |
| Phase 5.5 deterministic contract controls | 5 | 0 | 0 | 0 |
| Frozen garment configurations and matching History | 64 | 0 | 0 | 0 |
| Frozen dataset validation checks | 18 | 0 | 0 | 0 |
| Endpoint controls | 29 | 0 | 0 | 0 |
| Frozen verifier mock requests | 12 | 0 | 0 | 0 |
| Abrupt process interruptions | 4 | 0 | 0 | 0 |
| Integrated mock cases | 5 | 0 | 0 | 0 |
| Integrated CLI and checkpoint controls | 7 | 0 | 0 | 0 |
| GAR-30 current raster and delivery | 23 | 0 | 0 | 0 |
| Addendum A policy-only control | 1 | 0 | 0 | 0 |
| Verifier live slots | 0 | 0 | 0 | 12 |
| Integrated live cases | 0 | 0 | 0 | 5 |
| Historical GAR-30 exact raster replay | 0 | 0 | 0 | 1 |

The backend run includes 33 evaluator v7 polarity tests, nine formal candidate controls, 49 earlier verifier harness tests, and evidence, strict primary, authorization, tenant-boundary and migration-safety tests. Windows lacked the symbolic-link privilege for one migration alias control. Backend subset rows are included in the targeted backend total. Expected refusals count as passing controls. The final figures cover the requested backend suites and Phase 5.5 browser scope. The two superseded full-backend starts and earlier browser assertion failures remain in the intermediate evidence directories. [Machine-readable counts, phases, and digests](../storage/autonomous-validation/authorized-20261221-v3/final-test-results.json)

Formal mock execution persisted ten unique successful attempt records with no new attempts on resume. Four abrupt exits verified pre-dispatch, inside dispatch, post-response before settlement, and post-settlement before checkpoint persistence. The fixed formal gate reports zero live qualifying rows and requires five eligible cases at a minimum aggregate score of 85. The frozen verifier mock sequence reserved 53,072 tokens. Exact body verification, shared ledger preservation, stopped v1 integrity and source-drift refusal passed. [Formal mock](../storage/autonomous-validation/authorized-20261221-v3/formal-candidate-result.json) · [Verifier mock](../storage/autonomous-validation/authorized-20261221-v3/candidate-qualification-result.json)

## Target infrastructure

Docker Desktop started and PostgreSQL 17.12 ran with a loopback port and disposable databases. Migration reached `0033_phase8_host_feedback`. Four PostgreSQL concurrency and tenant-isolation controls passed. Both migrated engines persisted 128 synthetic submissions and 24 evaluations. Backup and restore in a separate PostgreSQL database matched six table counts and digests including 256 reference chunks. The matched retrieval benchmark returned the intended document first 30/30 at each corpus size of 16, 64 and 256 on both engines. At 256 documents the p95 was 421.5 ms on PostgreSQL and 279.0 ms on SQLite. These measurements used a shared workstation. The isolated container was stopped after recovery verification and its synthetic evidence was retained. [Target tests](../storage/autonomous-validation/authorized-20261221-v1/backend-pytest-postgres-target.xml) · [Recovery evidence](../storage/autonomous-validation/authorized-20261221-v3/postgres-recovery.json)

## Remaining P0/P1 qualifications and approvals

| Item | Current state |
| --- | --- |
| Integrated one-attempt dispatch policy and v7 polarity | PASSED offline. Separate release and live integrated authority are pending. |
| Phase 5.5 | PASSED on the approved synthetic contract. |
| Strict live primary and GAR-01 | AWAITING_AUTHORIZATION. Qualifying strict live response and formal gate evidence are absent. |
| Verifier live capacity, coverage and scope | AWAITING_AUTHORIZATION. Process credential, eligible current Free quota, release pins, and slot 1 authority are missing. |
| Verifier comparison and recommendation | BLOCKED on qualifying live measurements and independent signed findings. |
| Addendum A and usefulness | AWAITING_AUTHORIZATION for independent verdicts, company-data scope, and generalization evidence. |
| GAR-30 historical custody | Exact replay is BLOCKED. The proposed narrow exception is AWAITING_AUTHORIZATION. |
| Formal smoke and production release | BLOCKED on the respective live, review, and release decisions. |

The verifier first-slot reservation is 4,453 tokens. Slot 2 requires separately signed continuation, whose remaining budget is 48,619 tokens. The integrated mock case mix reserved 49,840 tokens across ten exact mock bodies. Actual integrated live admission is pending the qualified verifier and separately approved runtime envelope. [Live readiness and integrated plan](chatgpt-live-readiness-handoff.md) · [Unsigned authorization records](remaining-authorization-records.md) · [Persistent execution state](../storage/autonomous-validation/authorized-20261221-v3/run-state.json)

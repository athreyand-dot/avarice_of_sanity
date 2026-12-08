# Phase 8 implementation and verification

The [operational readiness and capacity validation](POST_PHASE_8_RELEASE_PREPARATION.md#operational-readiness-and-capacity-validation-on-2026-12-07) records the subsequent local Git baseline, PostgreSQL acceptance, capacity measurements, and remaining release gates. The sections below retain the original Phase 8 closure record.

The [Docker acceptance closeout](POST_PHASE_8_RELEASE_PREPARATION.md#docker-acceptance-closeout-on-2026-12-08) records the authenticated HTTPS measurements for the synthetic deployment and its staging recovery gates.

## Baseline and dependency map

Phase 7 closure reported 363 backend passes and three skips. The closure rerun reported 372 backend passes and three skips after the Phase 8 audit fixes. Phase 8 builds on schema `0031_phase7_clarification`. Initial learning can use explicit, authorized sources independently of the gated Phase 7 host adapters, semantic discovery and inferred passive-host associations.

| Brief requirements | Existing foundation | Missing functionality and acceptance |
|---|---|---|
| 1–3, 13, 21 | Phase 6 work context, Phase 7 purpose controls, existing Input → Review → Output | Add a separate governed, tenant-scoped feedback lifecycle using existing identities, records and routes. Preserve existing consumer contracts. |
| 4, 15 | Immutable evaluation and manager reviews, versioned submissions, external receipts, reference access, delivered discovery notice | 8.1 resolves source and actor server-side, verifies the exact revision and purpose, and suppresses duplicate or unauthorized events. |
| 5, 11 | Existing canonical evidence checks and organizational conflict patterns | 8.2 separates actor authority from evidence quality, quarantines conflicts and blocks self-confirmation. |
| 6, 8 | Task/version/role and scoped reference records | 8.3 creates bounded candidates from independent eligible events. Each carries source lineage, contradiction status and expiry. |
| 9, 10, 17 | Adaptive retrieval, scoped reference access and passive orchestration | 8.4 compares a candidate with baseline on an independently labeled temporal holdout. 8.5 and 8.6 permit only an approved current scoped version to affect guidance or retrieval. |
| 7, 12, 14, 16 | Audit, publication approval patterns, revocation and Phase 7 restoration | 8.5–8.8 add activation and rollback, live revalidation, bounded processing, monitoring, administration and purge. Verify that deletion disables dependent knowledge. |
| 18–20, 22 | Disposable migration guard, SDK and browser regression harnesses, closure release runbook | Rehearse schema, immutability, recovery and application contracts. Publish fresh results and keep PostgreSQL and live release behind authorization. |

## Subphase results

| Subphase | Result | Implemented and verified scope |
|---|---|---|
| 8.1 Feedback ingestion | PASS for deterministic & synthetic host attribution | Explicit work correction, reference relevance, revision, evaluation, manager-review, human outcome, clarification reuse, workflow correction, guidance preference, and retrieval query improvement contracts link to current native records. Server-side host feedback attribution (`POST /api/integrations/v1/host-feedback`, `0033_phase8_host_feedback`, SDK `submitHostFeedback`) links installation, tenant, actor, work, exact revision, task, role, guidance event, and finding, rejecting ambiguous roles, stale timestamps, persisted out-of-order sequences, and conflicting guidance events. Live host collection remains gated. |
| 8.2 Validation | PASS within deterministic scope | Strict inputs, current authorization, independent administrator adjudication, stale/rejected/quarantined dispositions, and reference/policy contradictions. Conflicting eligible judgments suppress candidate promotion. Cross-source factual adjudication routes to source management. |
| 8.3 Candidates | PASS for all 5 policy families | Independently judged cases produce exact scoped candidates for `retrieval_ranking_policy`, `clarification_policy`, `workflow_variant_preference`, `guidance_priority_policy`, and `retrieval_query_template`, with source lineage, contradiction status, and expiry. Observational feedback (`employee_correction`, `manager_correction`, `evaluation_result`, `guidance_accepted`, `guidance_rejected`, `verified_outcome`) cannot promote to policy candidates. |
| 8.4 Shadow evaluation | PASS for synthetic temporal holdouts | Frozen, later disjoint work cases compare baseline vs candidate across all 5 policy families, computing `precision`, `recall`, `false_learning_rate`, `baseline_hits`, `candidate_hits`, and `regressions` with zero provider calls. Real-world company-reviewed datasets remain gated. |
| 8.5 Controlled activation | PASS | Distinct approval, exact shadow evidence, version checks, rollout cohort percentage, suspension, and rollback are implemented and serialized per `(tenant_id, scope_key)`. PostgreSQL concurrency remains operationally gated. |
| 8.6 Adaptation and privacy | PASS | Tenant, owner, task, modality, current role, work department, brand, product, and individual scopes constrain records and delivery with deterministic precedence (`individual > product > brand > task > role > department > tenant`). Authoritative departmental attribution is required; cross-department and cross-tenant propagation are blocked. |
| 8.7 Effectiveness monitoring | PARTIAL | Currentness, expiry, and contradictions suspend active versions. `POST /api/learning/monitor` distinguishes `missing_outcome_evidence` from degradation (`suspended`). Ongoing real-world outcome drift requires independent datasets and an authorized operating schedule. |
| 8.8 Administration and retention | PASS within deterministic scope | Employee submission/notice, administrator review, candidate, shadow, version, host-feedback, monitoring, and paged purge controls are implemented in `/api/learning` and `LearningPage.tsx`. A fresh isolated Playwright run passed employee feedback, independent review, candidate/shadow/approval/activation, suspension, rollback guard, source revocation, purge, unauthorized access and cross-tenant isolation. `reset_restored_learning` purges `HostFeedbackEvent`, `LearningCandidate`, and `FeedbackEvent` and disables policies on restore. Operational scheduling remains gated. |

## Requirement disposition

| Brief | Result | Evidence or remaining condition |
|---|---|---|
| 1. Repository assessment and order | PASS | Existing authorization, evidence, review and retrieval reused in the incremental implementation. See the baseline map and subphase results. |
| 2. Phase 7 baseline | PASS | Focused discovery regression and SDK/browser contracts exercised on disposable data. Original Phase 7 acceptance remains 19 PASS, 7 PARTIAL and 7 GATED. |
| 3. Improvement objective | PARTIAL | Controlled reference reuse, clarification reuse, workflow variant preference, guidance priority, and retrieval query template lifecycles demonstrated on synthetic data. Real revision and work-quality effects need real-world held-out outcomes. |
| 4. Feedback normalization | PASS for native & synthetic host | Typed source linkage, actor, exact revision and evaluation, optional brand/product, replay, provenance, and server-side host feedback attribution (`0033_phase8_host_feedback`, SDK `submitHostFeedback`). Live host collection remains gated. |
| 5. Reliability | PASS within deterministic scope | Current attribution, corroboration, independent review, quarantine, and bounded conflict handling. |
| 6. Learning candidates | PASS | Exact reviewed evidence, authority, scope, expiry, and limits across all 5 policy families; correction recurrence remains observational. |
| 7. Approval | PASS | Passing independent shadow, separate reviewer, and activation by tenant authority. |
| 8. Scoped adaptation | PASS | Exact work and reference scope across `individual`, `product`, `brand`, `task`, `role`, `department`, and `tenant` with deterministic precedence and strict department/tenant isolation. |
| 9. Retrieval | PASS within deterministic scope | Adaptive retrieval consumes active `retrieval_ranking_policy` and `/api/learning/reference-guidance` reports `query_template_applied` within existing retrieval filters with zero provider calls. |
| 10. Passive guidance | PASS within deterministic scope | Eligible references, validated clarification reuse, workflow variant preferences, and guidance preferences surface as `suggested_improvement` findings in v1 guidance, stay quiet on replay, and resolve on revocation. |
| 11. Loop safety | PASS | Observational kinds (`guidance_accepted`, `guidance_rejected`, `evaluation_result`, `employee_correction`, `manager_correction`, `verified_outcome`) cannot create candidates; distinct contributors and independent validators/operators/approvers are enforced. |
| 12. Revocation and retention | PARTIAL | Live validity checks, paged purge, dependent invalidation, immutable source preservation, and restore sanitization (including `HostFeedbackEvent`) verified on SQLite. Scheduled purge and target-engine restoration remain release conditions. |
| 13. Application independence | PASS | Generic task, work, tenant, and reference identities; additive v1 SDK `submitHostFeedback` contract verified. |
| 14. Processing and costs | PASS on SQLite / GATED on PostgreSQL | Request-scoped batching reduced active lookup from 178 SQL statements (156.6 ms) to 56 SQL statements (37.3 ms) at 2 sources + 4 holdout labels, and 56 SQL statements (p50=38.6ms, p95=40.7ms) at 10 sources + 4 holdout labels, with 4-worker thread concurrency verified and zero provider calls. Target-engine PostgreSQL profile remains gated. |
| 15. Security and privacy | PASS | Local tenant authorization, current role and roster, explicit notice, departmental reference grants, context matching, and no duplicated review text. |
| 16. Interfaces | PASS within deterministic scope | `LearningPage.tsx` and `/api/learning` expose policy, notice, feedback (including new adapter fields and adaptation scopes), host feedback, validation, candidate, shadow, version, monitoring, and purge controls. |
| 17. Effectiveness | PARTIAL | Synthetic disjoint temporal holdout benchmarks across all 5 policy families achieved precision=1.0, recall=1.0, false_learning_rate=0.0, regressions=0. Real-world work quality and employee productivity remain gated pending authorized datasets. |
| 18. Database and migrations | PARTIAL | Fresh and populated SQLite (`0032_phase8_learning` -> `0033_phase8_host_feedback`), drift, immutable history, DB-enforced SQLite feedback and host-feedback update guards, recovery downgrade guards, and restore verified. PostgreSQL remains an operational gate. |
| 19. Testing | PASS for deterministic scope | 372 backend passes (3 documented skips), 9 focused Phase 8 passes, 22 migration/recovery passes (1 documented symlink skip), 16 SDK unit passes, frontend lint/TypeScript/build passes, and 2 fresh isolated Phase 8 Playwright tests pass. Live providers, live MinIO and production pilots remain gated/not verified. |
| 20. Release gates | PASS | Separate release gates were preserved and are listed below. |
| 21. Architectural constraints | PASS within implemented scope | Existing evaluation, memory, retrieval, publication, SDK, discovery and provider contracts remain the authoritative paths. |
| 22. Documentation | PASS | Roadmaps and verification record describe implementation, measured evidence, limitations and separate readiness decisions. |

## Architecture, contracts and safety

1. A tenant administrator enables feedback with an explicit delivered notice, retention within the existing work-purpose limit, and minimum training and holdout sizes. Work remains subject to the Phase 7 roster and current source eligibility.
2. The selected tenant and authenticated actor come from existing session dependencies. For a native submission, the service resolves the current revision, acting role, task version and work scope. Explicit evaluation or review evidence must match the exact submission, worker, revision, rubric and task snapshot. Reference evidence must be current, approved and authorized.
3. Feedback records carry source identifiers and a dedupe fingerprint. Formal records stay in their source tables. The feedback source stores typed metadata without copying review text, work content or document bodies. Replay returns the existing immutable event. Source removal is explicit.
4. An independent administrator reviews the evidence. Approved reference relevance judgments can inform ranking. Other admitted sources remain observations. The system records why feedback was rejected or quarantined. Contradictory reference judgments block the relevant preference.
5. Candidate generation evaluates at most 100 recent events in the requested scope and retains at most 25 independent submissions. It fails closed when the coverage limit prevents a contradiction check. Training and later holdout work are disjoint, and holdout labels are independently validated. A shadow pass requires more correct tie-breaks with zero observed regressions for this policy class.
6. A different authorized administrator approves a passing run. A version carries the candidate/run checksum, revision and rollout cohort. Live lookups check current membership and source evidence before applying results. Decided versions target only the exact scope. A newly confirmed contradiction can suspend the active version. An authorized operator can check active versions and purge records in bounded pages.
7. Adaptation is a ranking tie-break inside the existing retrieval filters. The SDK guidance path can prioritize an already authorized, already configured reference for the exact resolved task. The normal passive event identity handles a changed context on rollout or revocation.

| Interface | Change |
|---|---|
| HTTP | Additive authenticated routes under `/api/learning` for policy, notice, feedback, validation, candidate, correction patterns, shadow, version transitions, monitoring, purge and reference guidance. No change to the v1 request shapes. |
| Frontend | **Feedback and learning** uses existing tenant navigation and authenticated API calls. Employees record feedback for current enrolled work. Tenant administrators configure notice, retention and thresholds and manage the lifecycle. |
| SDK | The existing v1 passive and guidance response fields carry the scoped suggestion and prioritized approved reference. Existing transport tests exercise the compatibility path. |
| Schema | `0032_phase8_learning` adds policy, feedback, validation, candidate and candidate-source, shadow run and shadow-source, and version tables. Composite tenant keys protect lineage. A unique active-scope index and an update guard enforce active-version uniqueness and feedback immutability. |

## Effectiveness, performance and inference

- The synthetic tie-break holdout used two later works with four independently reviewed judgments. Baseline chose the reviewer-labeled useful reference in 0 of 2, and the candidate chose it in 2 of 2, with zero baseline wins lost (precision=1.0, recall=1.0, false_learning_rate=0.0). Extended synthetic shadow evaluations for `clarification_policy`, `workflow_variant_preference`, `guidance_priority_policy`, and `retrieval_query_template` also achieved precision=1.0, recall=1.0, false_learning_rate=0.0, and zero regressions.
- Before optimization, a single live active-policy lookup with two training sources and four holdout labels used 178 SQL statements and took 156.6 ms on disposable SQLite. After request-scoped batching (`preload_validations`, `preload_users`, `preload_references`, `preload_source_contexts`, `preload_feedback_context`), the same lookup uses **56 SQL statements and 37.3 ms** (~68.5% fewer SQL statements, ~4.2x faster). At 10 training sources and four holdout labels, query count remained constant at **56 SQL statements** with **p50=38.6 ms** and **p95=40.7 ms**, and 4-worker concurrent lookups succeeded without errors.
- The deterministic learning fixtures make zero inference calls. No new provider, embeddings framework or training pipeline is used.
- These benchmarks establish deterministic behavior on synthetic fixtures only; real-world work quality, employee outcomes, and PostgreSQL production latency remain gated pending independent datasets and target-engine verification.

## Verification runs

| Run | Observed result |
|---|---|
| Complete backend | Final rerun: 372 passed, 3 skipped, and zero failures in 16m 45s on disposable SQLite (full suite). The skips were live MinIO (no credentials), live Groq vision (live inference excluded), and Windows symlink privilege. |
| Dedicated Phase 8 | 9 passed in 25.51s across `test_phase8_learning.py` (4) and `test_phase8_completion.py` (5), covering host feedback attribution and persisted sequences, all 5 policy families, scoped adaptation precedence, scaling/concurrency benchmarks, retention and zero provider calls. |
| Migration and recovery | 22 passed and 1 skipped in 70.44s across `test_migration_safety.py` and `test_integrity_recovery.py` at head `0033_phase8_host_feedback`. Windows denied the symlink fixture's required privilege. |
| SDK | 16 unit tests passed (including `submitHostFeedback` validation and replay), plus `export_integration_contract.py --check` passed and backend SDK transport tests (`test_phase65.py`, `test_phase66.py`) passed inside the full backend suite. |
| Frontend and compilation | `oxlint` (0 warnings, 0 errors), `tsc --noEmit`, `vite build`, and Python `compileall` passed. |
| Fresh Phase 8 browser | 2 Playwright tests passed in 18.6s on a fresh disposable SQLite migration through `0033_phase8_host_feedback`, covering employee feedback, independent review, candidate generation, shadow evaluation, approval, activation, suspension, rollback guard, source revocation, purge, unauthorized access and cross-tenant isolation. |
| PostgreSQL target-engine verification | PostgreSQL 17.5 loopback verification passed for a fresh migration and populated `0031 -> 0032 -> 0033` upgrade, constraints/triggers, 18 Phase 8/migration tests (1 skipped), 14 recovery tests, synthetic backup/restore and restore sanitization. Active lookup measured 56 SQL statements / 52.0 ms; scaled p50/p95 were 46.2/57.1 ms with 4-worker concurrency passing. |

During the closure audit, the recovery compatibility check initially rejected the new host-feedback trigger when comparing it with historical triggers. The recovery checker now explicitly allows only the exact additive feedback and host-feedback guards while continuing to compare all existing trigger SQL. The downgrade check also retains the established recovery refusal for a database with recovery history. The affected cases passed in the repeat migration group.

## Migration, backup and recovery

1. Rehearse the upgrade through `0031_phase7_clarification` to `0032_phase8_learning` on a disposable target-engine copy. Verify Alembic head and drift, foreign keys, one active version per exact scope, feedback update rejection and preservation of existing immutable evaluation and manager-review rows and triggers.
2. Keep restored applications and workers offline. Run the guarded restore sanitizer on an upgraded disposable SQLite copy with the matching absolute `DATABASE_URL` and `KALAI_DISPOSABLE_DATABASE_PATH`, `KALAI_ALLOW_DISPOSABLE_MIGRATION=1`, `ENVIRONMENT=test` and `PYTHON_DOTENV_DISABLED=1`. It disables restored work and learning purposes and purges derived work observations, feedback and learning records. Preserve immutable operational history. The CLI succeeded on a populated backup at the migrated head. In the dedicated active-version fixture, both safeguards ran before the learned policy lookup and no preference was returned. [Restore script](backend/scripts/sanitize_disposable_discovery_restore.py)
3. Restore and sanitize under the same quarantine procedure after a failed migration or rollout. Populated learning or recovery history blocks downgrade. For PostgreSQL, reproduce transaction, immutability, concurrency and backup media retention checks on an authorized isolated instance before any operational release.
4. After rehearsal and separate deployment authorization, run authenticated admin/user/foreign-tenant smoke checks using synthetic work. Verify default-disabled policy, review separation, active-scope rollback, reference and roster revocation, purge and existing Phase 6/7 behavior. Deploy or run a real employee pilot only with separate authorization.

## Operational boundaries and readiness

Additional Phase 7 host collection, unverified cross-functional discovery, semantic discovery providers, inferred passive task associations, live provider and MinIO testing, PostgreSQL release verification, active database migration, authenticated deployment, production rollout and a real employee pilot remain separately gated. A host feedback adapter needs an approved explicit outcome contract and a trusted subject/revision association. Clarification and workflow learning need approved source eligibility and independent evaluation before adoption.

| Readiness | Verdict |
|---|---|
| Deterministic Phase 8 functionality | PASS for native feedback, server-side host feedback attribution (`0033_phase8_host_feedback`), all 5 policy families, scoped adaptation precedence, retrieval/passive guidance integration, monitoring, the verified SQLite lifecycle and fresh Playwright lifecycle/access acceptance. |
| Full approved Phase 8 roadmap | PARTIAL / GATED. Live host collection, real-world independent datasets, and operational scheduling remain gated. |
| Operational deployment | GATED. Requires authorized isolated PostgreSQL verification, restore and authenticated deployment evidence. |
| Production rollout | GATED. Requires operational acceptance, broader independent outcome evidence and separate release authorization. |

## Closure audit findings

Fresh independent audit and remediation findings:

- **PASS — database host-feedback immutability:** `0033_phase8_host_feedback` now creates a SQLite or PostgreSQL database trigger that rejects updates to immutable host-feedback history. Recovery explicitly preserves that exact additive trigger and rejects unrelated trigger changes.
- **PASS — host guidance sequence state:** accepted host-feedback processing now advances the persisted passive-guidance stream sequence, so later feedback cannot be replayed backward across another finding.
- **PASS — lifecycle concurrency guard:** version activation, suspension and rollback now lock the target version and active scope row under PostgreSQL `FOR UPDATE` before state transitions.
- **PASS — fresh Phase 8 browser acceptance:** dedicated `phase8-lifecycle.spec.ts` and `test:phase8:browser` runner passed 2 tests on fresh migrated disposable SQLite. Employee feedback and independent reviewer/approver flows, candidate/shadow/activation lifecycle, suspension, rollback guard, revocation, purge, unauthorized access and cross-tenant isolation were exercised with zero provider calls.
- **NOT VERIFIABLE — coding-agent session continuity:** Git is available, but no Git repository or branch baseline exists at the workspace root or in parent discovery. Interrupted-session diffs cannot be reconstructed reliably. Only the observed Phase 8 files, fresh test results and the current verification document can be attributed. No repository initialization, commit or push was performed. If authorized, initialize a repository, add a secret/data-safe `.gitignore`, add a baseline commit, and verify exclusions before the first push.
- **GATED — PostgreSQL concurrency and operational migration:** SQLite migration, recovery and four-worker concurrency evidence pass. An authorized isolated PostgreSQL instance is still required for target-engine DDL, row-lock, partial-index and restore behavior.
- **GATED — real effectiveness and live host/employee rollout:** policy-specific benchmarks are synthetic temporal holdouts; independent real-world outcome data, live host collection, live Groq/MinIO, operational scheduling and employee pilots remain separately authorized gates.

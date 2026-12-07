# Phase 8 Implementation Plan - Controlled Feedback-Driven Improvement

**Status.** The deterministic reference-learning path has been implemented across 8.1–8.8. The requirement and subphase tables in the verification report identify the delivered scope and remaining acceptance work. [Verification](PHASE_8_VERIFICATION.md)

## 0. Completion gates

No subphase is complete from code alone. Completion requires focused tests, migration rehearsal, authorization and replay checks, independent evidence, and traceability updates.

Phase 7 closure establishes the deterministic engineering baseline for Phase 8. Initial Phase 8 work can use the existing explicit feedback, evaluation and authorization contracts once Phase 8 implementation is authorized. Any proposed Phase 8 use of additional discovery sources, discovery provider dispatch or passive-host inferred associations inherits the corresponding Phase 7 gates. Base the next Alembic revision on `0031_phase7_clarification`. [Phase 7 dependency assessment](PHASE_7_VERIFICATION.md#readiness-verdicts)

The implementation uses `0032_phase8_learning` and additive `/api/learning` routes. Current-work attribution uses the Phase 7 source allowlist and separately asserted learning notice. The controlled activation path targets only a tie-break between eligible references. Manager correction recurrence is inspectable without influencing formal scoring. The closure report documents exact API and schema behavior, retained Phase 6/7 gates, and backup sanitation. [Implemented architecture](PHASE_8_VERIFICATION.md#architecture-contracts-and-safety)

## 8.1 - Feedback ingestion contracts

**Objective:** Add explicit and implicitly observable feedback without treating inactivity or acceptance as truth.

**Prerequisites:** Phase 6 contracts, `EvaluationManagerReview`, immutable evaluation event, RBAC and tenant/delegation identities.

**Reuse:** existing evaluation event/review records, audit, strict Pydantic models, idempotency and external receipt identities.

**New/modified files:**

- `backend/app/feedback.py`
- `backend/app/schemas.py`
- `backend/app/models.py`
- `backend/app/main.py` or an additive route module
- `backend/tests/test_phase81_feedback.py`
- An additive feedback revision after the current Alembic head

**Database:**

- `feedback_events`
- `feedback_sources` or source-link table if source families require normalization
- indexes on tenant, subject, actor, timestamp and dedupe fingerprint
- tenant and source foreign-key constraints

**Implementation sequence:**

1. Define typed feedback kinds and strict payload validation.
2. Add immutable event storage and dedupe keys.
3. Add explicit manager, employee and application adapters.
4. Add independent implicit-signal adapters.
5. Exclude inactivity and ambiguous actions.
6. Add tenant-scoped list/detail APIs and sanitized audit.

**Tests:**

- cross-tenant and foreign subject denial;
- replay and duplicate idempotency;
- revoked actor/mapping denial;
- stale revision and unavailable evidence rejection;
- payload validation/redaction;
- explicit/implicit/ambiguous differentiation;
- manager review-to-feedback source mapping.

**Acceptance:** No unauthorized or cross-tenant feedback can be persisted. Each event has provenance, scope and fingerprint. Replays create no duplicate. AI acceptance/dismissal alone cannot produce a candidate.

**Exit criteria:** Contract export, migration rehearsal, 100% focused authorization outcomes and docs traceability complete.

## 8.2 - Validation and quarantine

**Objective:** Validate feedback for authority, duplication, contradiction, reliability and applicability.

**Prerequisites:** 8.1 event model and exact work/revision/evidence identities.

**Reuse:** evidence validation, organizational conflict/observation patterns, audit and source-authorization checks.

**New/modified files:**

- `backend/app/feedback_validation.py`
- `backend/app/models.py`
- route/admin service
- `backend/tests/test_phase82_validation.py`

**Database:** `feedback_validations`, conflict/duplicate link tables, quarantine disposition and validation actor fields.

**Implementation sequence:**

1. Deterministically validate authority and scope.
2. Build duplicate and contradiction groups.
3. Recheck source and evidence currentness.
4. Assign reliability state and quarantine.
5. Route conflicts to administrator adjudication.
6. Produce learning eligibility summary.

**Tests:** duplicate, stale, contradictory, malicious, cross-scope, low-authority, independent-corroboration and adjudication cases.

**Acceptance:** 100% of quarantined/rejected feedback has reason and audit. No feedback may bypass source or tenant authorization. Conflicting evidence remains visible.

**Exit criteria:** deterministic and review outcomes are replayable and authoritative precedence is tested.

## 8.3 - Learning candidates and evidence representation

**Objective:** Convert validated feedback into candidate structures for retrieval or guidance policy only.

**Prerequisites:** 8.2.

**Reuse:** adaptive retrieval plan types, workflow inference revisions, organizational observations and configuration proposal patterns.

**New/modified files:**

- `backend/app/learning.py`
- `backend/app/learning_contracts.py`
- models/schemas/routes
- `backend/tests/test_phase83_candidates.py`

**Database:** `learning_candidates`, `learning_candidate_sources`, indexes and constraints.

**Implementation sequence:**

1. Define candidate type and applicability schema.
2. Normalize supporting evidence and contradictions.
3. Freeze source versions and authority summary.
4. Prevent candidate creation for factual correction type; route to source management.
5. Set confidence envelope and expiry.
6. Support supersession and invalidation.

**Tests:** applicable scope, wrong tenant, expired source, source revocation, supersession and prohibited candidate types.

**Acceptance:** Candidate creation is tenant-safe, evidence-linked and incapable of granting authority or overriding approved truth.

**Exit criteria:** candidate inspection, source lineage and invalidation are complete.

## 8.4 - Shadow evaluation

**Objective:** Compare candidate policy against baseline on independent frozen datasets.

**Prerequisites:** 8.3, frozen temporal datasets and independent reviewer labels.

**Reuse:** adaptive retrieval, evidence validation, evaluation instrumentation and existing synthetic benchmark separation.

**New/modified files:**

- `backend/app/learning_evaluation.py`
- evaluation scripts
- `backend/tests/test_phase84_shadow.py`

**Database:** `learning_shadow_runs`, metric snapshots and dataset lineage.

**Implementation sequence:**

1. Define dataset and metric schemas.
2. Add temporal train/test split enforcement.
3. Add leakage and duplicate checks.
4. Run baseline and candidate in isolated tenant context.
5. Compute calibration and cost metrics.
6. Produce pass/fail and human-review report.

**Tests:** cross-tenant source, temporal future leakage, duplicate labels, candidate regression, provider failure and cost/call limits.

**Acceptance:** No run passes with future evidence or cross-tenant contamination. Every pass identifies baseline, dataset and metrics.

**Exit criteria:** independent metrics and deterministic minimum thresholds are approved.

## 8.5 - Approval and controlled activation

**Objective:** Support human approval, shadow rollout and rollback.

**Prerequisites:** 8.4.

**Reuse:** existing publication review pattern, role authorization, audit and app authorization revision patterns.

**New/modified files:**

- `backend/app/learning_lifecycle.py`
- admin routes and frontend management view
- `backend/tests/test_phase85_lifecycle.py`

**Database:** `learning_versions`, `learning_approvals`, `learning_rollbacks`, `learning_invalidations`; composite indexes.

**Implementation sequence:**

1. Implement state machine and transition guards.
2. Separate creator, validator and approver permissions.
3. Add versioned policy payload and checksum.
4. Add shadow, canary and targeted rollout.
5. Add rollback and cache invalidation.
6. Add monitoring and source invalidation hooks.

**Tests:** unauthorized transition, stale approval, concurrent activation, rollback, source invalidation and cache isolation.

**Acceptance:** An approval record references an independent passing run. Active policy always maps to tenant and exact scope. Rollback returns a prior known-good version.

**Exit criteria:** lifecycle replay and rollback complete on disposable SQLite/PostgreSQL.

## 8.6 - Tenant adaptation and privacy

**Objective:** Restrict adaptation to authorized tenant and department scope.

**Prerequisites:** 8.5.

**Reuse:** department authorization, external application principal, scope identity and resource grants.

**Implementation sequence:**

1. Attach applicability to learning versions.
2. Enforce tenant keys in policy lookup and caches.
3. Prevent private knowledge transfer.
4. Require explicit separate review for generic de-identification.
5. Verify permission revocation invalidates active policy.

**Tests:** cross-company, department, role, brand and task isolation; revocation; cache key; expiration.

**Acceptance:** Cross-company leakage attempts fail. No private text or identifier enters generic candidates.

**Exit criteria:** privacy threat model and admin controls pass.

## 8.7 - Effectiveness monitoring

**Objective:** Detect regressions, calibration errors and learning ineffectiveness.

**Prerequisites:** 8.5.

**Reuse:** evaluation instrumentation and performance/audit stores.

**Database:** aggregate metrics only; no raw work content.

**Implementation sequence:**

1. Record baseline, candidate and control cohorts.
2. Track recommendation and retrieval metrics.
3. Automate drift/regression alerts.
4. Suspend versions on hard safety thresholds.
5. Generate human review reports.

**Tests:** alert thresholds, cost budget, calibration, no-change baseline and rollback trigger.

**Acceptance:** Regression detection and suspension can be proved without provider calls or private data.

**Exit criteria:** one complete shadow-to-rollback drill and operator runbook.

## 8.8 - Administration and retention

**Objective:** Provide inspection, adjudication, deletion and retention operations.

**Prerequisites:** 8.1–8.7.

**Reuse:** Admin/Mekanic UI patterns, audit and recovery-safe delete semantics.

**Implementation sequence:**

1. Add feedback queue and conflict view.
2. Add candidate, shadow and version views.
3. Add approval and rollback actions.
4. Add correction/deletion and derived invalidation.
5. Implement retention jobs and deletion evidence.

**Tests:** role access, audit minimization, correction propagation and delete/invalidate completeness.

**Acceptance:** Deleting or correcting a source removes/suspends affected derived artifacts within the specified SLO.

**Exit criteria:** privacy, retention and rollback acceptance complete.

## 9. Cross-phase dependency and critical path

```text
8.1 Feedback
 -> 8.2 Validation
 -> 8.3 Candidates
 -> 8.4 Shadow
 -> 8.5 Approval/Activation
 -> 8.7 Monitoring
     8.6 Tenant adaptation (parallel after 8.1)
     8.8 Administration (parallel after 8.2)
```

Use existing HTTP, SDK and formal review sources as initial feedback adapters.

## 10. Migration and rollback strategy

- one additive migration for each subphase or one consolidated feedback revision if implementation data dependencies are stable;
- no destructive changes to existing evaluation or manager-review records;
- preserve existing behavior when no active learning version exists;
- migration rehearsal on disposable SQLite and PostgreSQL;
- downgrade only if no feedback/candidate/active/approval data would be lost;
- feature flag all feedback and learning activation surfaces;
- rollback policy disables active versions before deleting any artifacts.

## 11. Requirements traceability

| Requirement | Subphase | Test | Exit evidence |
|---|---|---|---|
| P8.1 feedback/provenance | 8.1 | feedback authorization/replay | contract and API tests |
| P8.2 validation/quarantine | 8.2 | conflict and authority tests | validation report |
| P8.3 learning separation | 8.3 | candidate/scope tests | candidate lineage |
| P8.4 adaptive reuse | 8.4–8.5 | shadow baseline tests | independent metrics |
| P8.5 lifecycle | 8.5 | transition/rollback tests | state-machine verification |
| P8.6 tenant isolation | 8.6 | isolation/cache tests | negative leakage suite |
| P8.7 effectiveness | 8.7 | holdout/drift tests | temporal benchmark |
| P8.8 observability/admin | 8.8 | admin/retention tests | operator acceptance |

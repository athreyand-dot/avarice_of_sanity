# Phase 8 Architecture Plan - Controlled Feedback-Driven Improvement

**Status.** The deterministic native-feedback and approved-reference ranking path is implemented. This plan records the broader architecture. [Implementation evidence and readiness](PHASE_8_VERIFICATION.md)

## 1. Scope and authoritative basis

Phase 8 adds a governed learning system without autonomous model retraining or unrestricted self-modification. It converts validated human and application feedback into tenant-scoped, versioned learning candidates that may affect retrieval configuration or evaluation strategy only after independent evaluation and approval.

Existing scope boundaries control the plan:

- Marketing agencies/departments, manufacturing companies/departments and accounting firms/departments are the active targets.
- [RBAC_POLICY.md](RBAC_POLICY.md) remains authoritative for tenant, department and role authorization.
- [backend/app/ai_provider.py](backend/app/ai_provider.py) remains the Groq provider boundary; this phase does not add another provider or model retraining.
- The existing submission and formal evaluation lifecycle remains intact.
- Manager corrections are evidence, not automatic truth or automatic rubric changes.
- Explicitly admitted feedback can influence advisory retrieval and evaluation policy through controlled activation only.

## 2. Repository assessment

| Capability | Classification | Evidence and architectural decision |
|---|---|---|
| Tenant and RBAC isolation | IMPLEMENTED | Tenant, membership, department and current resource-grant checks exist across [backend/app/models.py](backend/app/models.py), [backend/app/deps.py](backend/app/deps.py) and [backend/app/department_authorization.py](backend/app/department_authorization.py). Reuse all identity and purpose checks for feedback and learning. |
| Groq text/vision evaluation | IMPLEMENTED | [backend/app/ai_provider.py](backend/app/ai_provider.py) exposes provider adapters and structured outputs. Preserve the provider interface. |
| Adaptive retrieval | IMPLEMENTED | [backend/app/adaptive_retrieval.py](backend/app/adaptive_retrieval.py) plans category queries, bounded retries and evidence diagnostics. Phase 8 may tune policy parameters and ranking features, never raw tenant evidence. |
| Evidence validation | IMPLEMENTED | [backend/app/evidence_validation.py](backend/app/evidence_validation.py) validates evidence support and locators. Reuse as a learning-safety gate. |
| Manager score overrides/corrections | IMPLEMENTED, LEARNING NOT IMPLEMENTED | [backend/app/models.py](backend/app/models.py#L2050) stores immutable `EvaluationManagerReview`; [backend/app/main.py](backend/app/main.py) persists score overrides and feedback corrections separately. Convert these only through review/validation, not automatically. |
| Behavioral recurring-memory | IMPLEMENTED FOR EVALUATION | `BehavioralMemory` records recurring evaluation issues per tenant/user/subrole. It is not validated learning evidence and must not be copied automatically into policy. |
| Workflow discovery | PARTIAL ROADMAP ACCEPTANCE | Revision `0031_phase7_clarification` builds on purpose-bounded collection and observations. The verified administrator path supports approved-reference clarification and exact publication provenance. Reuse its provenance and invalidation patterns within the approved scope. [Phase 7 verification and gates](PHASE_7_VERIFICATION.md#phase-7-closure-remediation) |
| Organizational inference | IMPLEMENTED AS CANDIDATE LOGIC | Observation, conflict and relationship models exist. Learning candidates inherit the same candidate versus confirmed versus operational distinction. |
| Learning lifecycle and approval | NOT IMPLEMENTED | No learning candidate, validation, rollout, shadow, freeze or rollback entity exists. |
| Feedback ingestion beyond copywriting reviews | NOT IMPLEMENTED | Passive dismissals, delivery acknowledgement and work outcomes exist only as passive coordination state and must not be inferred as ground truth without a defined feedback contract. |
| Independent real-world benchmarks | NOT VERIFIED | Repository evidence is synthetic and development acceptance. Real outcomes, temporal holdouts and company-reviewed data remain prerequisites. |

## 3. Controlled learning lifecycle

```text
Observation
  -> Feedback
  -> Validation
  -> Learning Candidate
  -> Shadow Evaluation
  -> Human Approval
  -> Controlled Activation
  -> Monitoring
  -> Invalidation or Rollback
```

### 3.1 Lifecycle states

| State | Owner | Allowed transition | Required evidence |
|---|---|---|---|
| observed | collector | observed -> feedback_candidate or discarded | source, tenant, actor, timestamp, operation |
| feedback_recorded | submitter/review system | -> under_validation | exact feedback subject, provenance and scope |
| under_validation | validation service/reviewer | -> candidate, quarantined, rejected | authority, consistency, sufficiency and recency checks |
| quarantined | security/review administrator | -> under_validation or rejected | explicit conflict or reliability investigation |
| candidate | learning administrator | -> shadowing or rejected | normalized proposed change and independent test plan |
| shadowing | evaluation system | -> approved or rejected | shadow dataset, bounded holdout and regression metrics |
| approved | tenant administrator/Mekanic policy owner | -> active or rejected | named approver, evidence and rollout scope |
| active | release controller | -> monitoring, suspended or invalidated | version, rollout, expiry and rollback record |
| suspended | safety/operator | -> active or invalidated | incident or safety reason |
| invalidated | system/source-owner | terminal or -> candidate for replacement | source invalidation, supersession or policy prohibition |
| rejected | reviewer/system | terminal | reason and audit record |

### 3.2 Activation rules

1. An active learning version is tenant-scoped unless explicit global privacy approval exists.
2. A learning version applies only to exact companies, departments, brands, roles, task definitions, workflow variants and contextual conditions it declares.
3. Authoritative product truth, mandatory policy, active rubric and approved references remain higher priority than learned preferences.
4. Learning affects deterministic policy parameters or existing retrieval/evaluation inputs, not system prompts or model weights.
5. Activation requires shadow acceptance, human approval and a rollback point.
6. Source deletion, approval revocation, permission revocation or policy incompatibility invalidates derived artifacts immediately.

## 4. Data model

### 4.1 Core entities

| Entity | Required fields |
|---|---|
| `FeedbackEvent` | tenant, actor mapping, actor role/authority, source application/session, event kind, subject type/ID, revision, payload fingerprint, evidence locator, confidence, timestamp, scope, dedupe key, disposition |
| `FeedbackValidation` | feedback ID, validator, authority score, conflict set, duplicate set, provenance score, reliability state, rationale, quarantined reason, timestamp |
| `LearningCandidate` | tenant, candidate type, target component, applicability JSON, evidence IDs, observation count, conflict count, source authority summary, confidence envelope, status, version, expiry, supersedes, rejection/invalidation reason |
| `LearningApproval` | candidate ID, approver, authority scope, independent evaluation run ID, risk decision, expiry, audit timestamp |
| `LearningVersion` | tenant, component, policy payload, source candidate set, parent version, rollout mode, rollout percentage/cohort, status, activated/expired timestamps, checksum |
| `LearningShadowRun` | candidate/version, dataset lineage, temporal holdout range, baseline version, metrics JSON, pass/fail, leakage checks, operator |
| `LearningRollback` | tenant, active version, rollback version, trigger, actor/system owner, affected cache/routing keys, timestamp |
| `LearningInvalidation` | tenant, target, source ID/version, reason, affected candidate/version IDs, timestamp, completion status |

All tenant-owned entities include `tenant_id`, composite identity constraints and indexes beginning with tenant. Candidate provenance must never embed raw private document text or employee content in ordinary indexes or audit summaries.

### 4.2 Candidate types

- `retrieval_ranking_policy`: weighted category or reranking configuration using existing candidate evidence.
- `retrieval_query_template`: approved template fragment or reformulation policy.
- `evaluation_criterion_context`: additional evidence requirement or scoring diagnostic, never a replacement authority.
- `guidance_priority_policy`: trigger, severity, deduplication or cooldown policy.
- `clarification_policy`: question deduplication or material-gap thresholds.
- `workflow_variant_preference`: low-risk organizational interpretation that remains candidate until publication.
- `factual_correction`: mandatory source/reference correction, routed to reference, product or policy review rather than direct learning.

### 4.3 Source classification

Feedback is typed as observation, explicit preference, factual correction, policy, approval, outcome, conflict or ambiguous behavior. Store `ground_truth_quality` separately from actor authority:

```text
insufficient < weak < corroborated < independent_verified < authoritative
```

Acceptance alone, inactivity, dismissal and AI acceptance are explicitly not authoritative ground truth. Dismissal may influence suppressing repeated UI interruption only after debouncing and separate validation.

## 5. Feedback acquisition

### 5.1 Explicit sources

- employee accept/reject/revise/dispute;
- manager override/correction/final approval;
- authorized reviewer or application outcome;
- work completion/revision/acceptance;
- correction to product, brand or policy source;
- workflow discovery publication or conflict resolution.

Existing `EvaluationManagerReview` is the initial persistent evidence source. Add generic feedback APIs rather than overloading it.

### 5.2 Implicit sources

Implicit signals require independent corroboration and cannot immediately become learning candidates:

- repeated identical human revision;
- downstream work reuse;
- dismissal and recurrence;
- correction acceptance;
- ignored recommendation after a minimum number of contextual exposures;
- outcome measured by a later approved state.

Inactivity, rapid navigation, accidental action, unrelated host events and source access are excluded.

### 5.3 Provenance

Each event records:

- verifier-resolved actor and authority;
- application, session and host action identity;
- exact recommendation/finding and work/revision version;
- evidence/context fingerprints;
- tenant, department and task scope;
- feedback type and rationale;
- collection mode and timestamp;
- duplicate key and prior event IDs;
- whether accepted content has been independently corroborated.

## 6. Validation and conflict handling

Deterministic validation first:

- verify actor, scope, source and target freshness;
- deduplicate by subject/action/actor/context fingerprint;
- reject unknown or cross-tenant subjects;
- reject stale targets, revoked evidence and unauthorized overrides;
- detect same-actor contradictions and independent-actor conflicts;
- require minimum independent support and confidence envelope;
- quarantine unsupported generalized claims.

Conflict resolution precedence is:

1. applicable authoritative policy/product/reference;
2. independent human adjudication;
3. higher authority and evidence applicability;
4. recency only when the sources share authority and scope;
5. quarantine otherwise.

Confirmation bias is controlled by deduplicating repeated edits, requiring independent cases and temporal holdouts, and by preventing one tenant's private feedback from generating generic cross-company knowledge.

## 7. Learning mechanics

### 7.1 Allowed learning changes

- category/query weights inside existing adaptive retrieval;
- bounded query reformulation policy;
- evidence coverage thresholds;
- ranking tie-break configuration;
- guidance cooldown and deduplication policy;
- severity thresholds;
- candidate applicability and retrieval/evaluation scope.

### 7.2 Forbidden learning changes

- prompt text mutation;
- model weights or fine-tuning;
- unapproved model selection;
- autonomous rubric mutation;
- creation of approved reference truth;
- overwriting authoritative product/policy data;
- cross-company knowledge transfer;
- employee surveillance or employee-specific negative scoring;
- automatic workflow activation or permission changes.

### 7.3 Activation and isolation

Learning lookup is isolated by tenant and exact applicable scope. Redis or in-memory caches must include tenant, learning version, source revision and policy revision in the key. Cache entries are invalidated on source or permission revision. Cross-company sharing requires a separately authorized generic artifact, privacy review and no private identifiers or text.

## 8. Feedback loop APIs

Recommended additive contracts:

```text
POST /api/learning/feedback
GET  /api/learning/feedback/{feedback_id}
POST /api/learning/feedback/{feedback_id}/validate
GET  /api/learning/candidates
POST /api/learning/candidates/{id}/submit-shadow
POST /api/learning/candidates/{id}/approve
POST /api/learning/versions/{id}/activate
POST /api/learning/versions/{id}/suspend
POST /api/learning/versions/{id}/rollback
GET  /api/learning/versions
GET  /api/learning/audit
```

All route payloads use strict Pydantic models. Read routes require tenant Admin or Mekanic as defined by the policy. Candidate approval must preserve separation between creator, validator and approver; the first implementation may require at least two authorized actors.

## 9. Background jobs

Jobs must be tenant-bounded and idempotent:

- `feedback_validation_job`: validate new or corrected feedback.
- `learning_candidate_job`: aggregate sufficient independent evidence.
- `shadow_evaluation_job`: baseline versus candidate on frozen temporal data.
- `invalidation_job`: target candidates/versions affected by source or permission changes.
- `rollout_monitor_job`: measure regressions and suspensions.
- `retention_job`: execute legal/policy retention with deletion and derived-data invalidation.

The existing infrastructure can initially use FastAPI background tasks or database-backed lease jobs; a queue is unnecessary until measured multi-worker volume requires it.

## 10. Evaluation

Independent datasets must separate synthetic, offline real-reference, controlled acceptance and real-world pilot evidence.

| Metric | Definition |
|---|---|
| recommendation correctness | independent reviewed recommendations accepted as appropriate |
| retrieval precision/recall | approved evidence sources retrieved versus human-labeled eligible sources |
| evidence coverage | required/available evidence categories represented |
| unsupported recommendation rate | findings with unsupported or invalid evidence |
| false-positive/false-negative | erroneous guidance/inaccurate missing guidance rates |
| repeated-error reduction | repeated issue incidence in a temporal holdout |
| workflow revision/completion | verified downstream outcome versus baseline |
| feedback quality | adjudicated reliability of feedback sources |
| learning effectiveness | improvement attributable to a specific version |
| confidence calibration | observed correctness versus stated confidence bins |
| inference cost | provider calls, latency and cost per operation |
| human intervention | approvals, adjudications and rollbacks per activation |

Every shadow run requires:

- frozen source versions;
- temporal holdouts;
- leakage and duplicate checks;
- baseline and candidate assignments;
- tenant isolation;
- independent reviewer labels;
- minimum sample and confidence thresholds approved before the run.

## 11. Observability and administration

Provide a management view for:

- feedback queues and disputed entries;
- candidate provenance and conflict counts;
- shadow metrics and version comparison;
- approval history;
- active/inactive rollout scope;
- invalidation and rollback;
- tenant-specific cost and regression metrics.

Audit actor, candidate, source fingerprint, decision, target version and timestamp. Never log raw feedback content or model prompts in ordinary audit fields. Trace IDs join internal observability records without exposing evidence payloads.

## 12. Security, privacy and failure handling

- purpose-based authorization for collection and review;
- delete/correction handling and invalidation of derived candidates;
- cross-company isolation by tenant key and encryption/storage boundaries;
- secret and source credential non-disclosure;
- quarantine on conflicting or malicious feedback;
- source unavailable means shadow/candidate inactive, not fallback to private history;
- duplicate or replay feedback is idempotent;
- concurrent approvals require optimistic version checks;
- provider failure leaves learning unchanged and records failed validation/evaluation;
- rollback disables a version transactionally and invalidates caches.

## 13. Dependency map

1. Existing Phase 6 and 7 contract/versioning and RBAC.
2. Phase 8 feedback schema and immutable provenance.
3. Validation and quarantine.
4. Candidate and shadow evaluation.
5. Human approval and controlled activation.
6. Monitoring, invalidation and rollback.

Circular dependency: feedback quality depends on evaluation outcomes, while outcome measurement can depend on feedback. Resolve by defining independent observed outcomes and authoritative human adjudication, and keep either signal from becoming automatic ground truth alone.

## 14. Risks and unresolved decisions

| Decision | Consequence | Proposed resolution |
|---|---|---|
| When implicit feedback becomes eligible | Overlearning accidental behavior | minimum corroboration and independent cases |
| Whether generic learning can be shared | Privacy and isolation risk | prohibited unless separate de-identified artifact approval |
| Confidence representation | False precision | use evidence/authority state before calibrated numeric confidence |
| Real-time activation | Operational regression | canary after shadow and freeze rollback |
| Feedback retention | Privacy/compliance conflict | explicit retention policy and derived invalidation |
| Outcome truth | Circular learning | human-verified independent outcome required |

## 15. Implementation-readiness verdict

The implemented path uses revision `0032_phase8_learning`. It links native feedback through independent validation, bounded reference candidates, later holdout judgments, separate approval and exact scoped activation. Administrators select training and holdout minima under the tenant notice and retention policy. The reference tie-break revalidates both source and reader authority and uses the existing retrieval filters. The same policy can prioritize an already authorized reference in Phase 6 passive guidance. Broader source adapters, additional policy families and real-world effectiveness remain open. [Verification and release boundaries](PHASE_8_VERIFICATION.md)

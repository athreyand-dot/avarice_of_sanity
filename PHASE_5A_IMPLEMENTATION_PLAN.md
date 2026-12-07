# Phase 5A — Organizational Intelligence and Collaboration Implementation Plan

**Status:** Phase 5A.1–5A.8 implementation and established synthetic acceptance complete; controlled migration of the development database remains pending explicit approval.  
**Implementation status:** Evidence inventory, tenant-scoped entity inference, candidate relationships, adaptive clarification safeguards, explicit resource-scoped department authorization, departmental handoffs, and task-bound upstream context assembly are implemented. Migrations through `0026_phase5a6_department_handoffs` are verified only in disposable SQLite databases and have not been applied to the development database.

**Phase 5A.1 implementation status:** Implemented in read-only backend scope. This checkpoint added a tenant-scoped evidence inventory, deterministic observations, fingerprints, requirement sufficiency and evidence-aware clarification reconciliation. It did not add migrations, inference persistence, departments, workflow activation or provider calls.

**Phase 5A.2 implementation status:** Implemented in tenant-admin/Mekanic backend scope. It adds deterministic and bounded AI-assisted candidate inference, immutable revisions, observation links and conflict records. It does not create department memberships, permissions, approval authority or workflow dependencies.

**Phase 5A.3 implementation status:** Implemented in tenant-admin/Mekanic backend scope. It adds deterministic and bounded AI-assisted candidate relationship persistence, stable source-linked lineage, ambiguity/conflict states and candidate-only activation. It does not activate workflows, assign roles, grant permissions or send notifications.

**Phase 5A.4 implementation status:** Retrieval-before-clarification reconciliation is implemented in the existing onboarding clarification services. Current evidence inventory, organizational observations and stable previous answers are reused before question generation. Deterministically resolved requirements create no provider call. When provider credentials are unavailable, unresolved requirements use the existing clarification contract to generate minimum targeted fallback questions. Candidate organizational relationships remain contextual understanding only and do not establish approval authority or authorization.

**Phase 5A.4 completion status:** The production reconciliation path now also consumes persisted tenant-scoped current organizational entities and candidate relationships. It uses requirement-specific evidence fingerprints, bounded approved-reference retrieval for unresolved operational/knowledge requirements, and existing clarification answer revisions. Diagnostics expose resolution, reuse, retrieval and truncation counts. No migration or active authorization entity was added.

**Phase 5A.4 remediation status:** Reconciliation now excludes `unverified`, disputed, stale, revoked and unsupported organizational entities and relationships from established-fact resolution. Retrieval classification distinguishes full, partial, unrelated, ambiguous, conflicting and stale evidence. Bounded retrieval is attempted twice where justified. Legacy answers without a requirement fingerprint are not reused. Evidence and answer reuse are requirement-specific and tenant-scoped. Existing semantic verification is reused when a provider is configured; with no provider key, deterministic handling remains fail closed.

**Phase 5A.5 implementation status:** Added tenant-owned departments, explicit department memberships, department-owned reference documents, resource-specific grants with operation and professional-role restrictions, revocation/revision tracking, and authorization-decision audit records. Backend checks run before reference listing, retrieval, evidence/clarification context assembly, and stored evaluation serialization. Candidate relationships do not grant access. No department hierarchy inheritance, handoffs, notifications, or passive integrations were added.

**Phase 5A.7 implementation status:** Added stateless, task-version-bound operation-context assembly. It resolves exact approved task references and current, recipient-visible departmental handoffs after current tenant, task-role, resource-operation, and department authorization checks. It returns a structured readiness result and requirement-specific fingerprint. It adds no tables, migration, provider calls, inferred permissions, workflow execution, or external application monitoring.

## 1. Purpose and resolved product boundary

Phase 5A adds inference-first organizational understanding while preserving the existing Kalai evaluation and publication architecture.

The implementation is profession- and industry-independent. Marketing, Manufacturing, and Accounting names are synthetic acceptance fixtures only; they are not mandatory departments, active target demographics, or hardcoded production categories. Organizational functions are explicitly configured per tenant or represented as inference candidates until authorized.

Departments are dynamically named organizational functions owned by a tenant. They are not tenants. Professional roles, employee role assignments, task ownership and departmental access are separate concepts.

## 2. Consolidated architectural requirements

1. **Inference before clarification**
   - Inspect available tenant-authorized evidence before generating a requirement or question.
   - Resolve repeated, answered, stale or irrelevant uncertainties.
   - Ask only for a material gap that affects current work.
   - Do not generate a hidden or visible complete organizational questionnaire.

2. **Tenant identity is authoritative**
   - Tenant identity comes from trusted authentication and membership/Mekanic authorization.
   - Document contents and names must never establish tenant identity.
   - Every inference, observation and relationship is tenant-owned.
   - Cross-tenant inference and notification edges are forbidden.

3. **Separate understanding from authorization**
   - Inference does not grant membership, department access, role assignment, approval authority, visibility or external privileges.
   - Candidate relationships do not activate workflows or mandatory prerequisites.
   - Existing explicit RBAC remains authoritative.

4. **Preserve existing architecture**
   - Reuse onboarding claims and context versions.
   - Reuse clarification answers, sufficiency, rounds and requirements.
   - Reuse DRAFT proposals, grounding, review decisions, publications and expansion history.
   - Reuse professional roles, responsibilities, tasks, references, retrieval, evidence validation, evaluation history, audit logs and Groq configuration.
   - Preserve standalone tasks that do not require departments or workflow context.

5. **Preserve immutable versions**
   - Preserve source IDs, source types and exact source versions.
   - Preserve superseded, stale and historical interpretations.
   - Preserve exact work, reference and task versions.

## 3. Repository-grounded capability assessment

| Area | Status | Repository evidence | Phase 5A use |
|---|---|---|---|
| Tenant/membership/RBAC | Implemented | [models.py](/C:/Users/Percy_Venom/Downloads/POC%20-%20Mass%20Unemployment/backend/app/models.py), [deps.py](/C:/Users/Percy_Venom/Downloads/POC%20-%20Mass%20Unemployment/backend/app/deps.py), [RBAC_POLICY.md](/C:/Users/Percy_Venom/Downloads/POC%20-%20Mass%20Unemployment/RBAC_POLICY.md) | Tenant boundary and authorization checks |
| Dynamic professional roles | Implemented | `ProfessionalRole`, `Membership.subroles`, role APIs | Employee-role observations and role candidates |
| Versioned responsibilities | Implemented | `ProfessionalResponsibility`, `ProfessionalResponsibilityVersion`, exact reference links | Role responsibility observations |
| Versioned tasks | Implemented | `TaskDefinition`, `TaskDefinitionVersion`, role/responsibility/reference associations | Task/role/responsibility evidence |
| Task prerequisite validation | Implemented | [task_definitions.py](/C:/Users/Percy_Venom/Downloads/POC%20-%20Mass%20Unemployment/backend/app/task_definitions.py) | Keep separate from inferred inter-work dependencies |
| Submissions/revisions/evaluations | Implemented | `Submission`, `SubmissionRevision`, `EvaluationEvent` | Historical work evidence |
| Approved references | Implemented | `ReferenceDocument`, chunks and exact versions | Authorized evidence retrieval |
| Adaptive retrieval | Implemented | [adaptive_retrieval.py](/C:/Users/Percy_Venom/Downloads/POC%20-%20Mass%20Unemployment/backend/app/adaptive_retrieval.py) | Evidence retrieval and bounded retry |
| Onboarding context/claims/documents | Implemented | `OnboardingSession`, context versions, claims and extracted claims | Existing organizational evidence |
| Clarification | Partially implemented | [clarification.py](/C:/Users/Percy_Venom/Downloads/POC%20-%20Mass%20Unemployment/backend/app/clarification.py), clarification tables | Reuse sufficiency/answers; replace fixed baseline discovery |
| Configuration proposals | Implemented | `ConfigurationProposal`, dependencies, provenance and sufficiency | Candidate organization review bridge |
| Grounding/publication/expansion | Implemented | grounding, review decisions, publication and expansion models/services | Authorized review and incremental updates |
| Audit history | Implemented | `AuditLog` | Actor/action evidence and security history |
| Department and membership | Implemented in 5A.5 | Tenant-scoped `Department`, `DepartmentMembership`, resource grants and reference ownership fields | Explicit configuration only; inference remains non-authorizing |
| Work output/dependency | Missing | Submissions are evaluation-centric | Later dedicated workflow checkpoint |
| Handoff/notification | Missing | No entity or delivery lifecycle exists | Later dedicated workflow checkpoint |
| External application mapping | Missing | No application/identity mapping exists | Later integration checkpoint |

## 4. Evidence-source inventory

### 4.1 Exact repository inventory

| Source | Model/service | Available fields | Tenant ownership | Restrictions | Direct observations | Bounded inference | Missing/limitation |
|---|---|---|---|---|---|---|---|
| Tenant membership | `Tenant`, `Membership`, `Membership.subroles` | tenant, user, system role, subroles | Tenant FK | Membership and current RBAC checks | Employee identity in tenant, system role, role names | Candidate role and role coverage | No department or work participation |
| Professional role | `ProfessionalRole`, `TenantProfessionalRoleConfig` | tenant/null, name, description, active state, evaluator type | Tenant or global template | Tenant-owned copies remain independent | Role names, active status | Candidate function/role relationships | Role may be absent from department context |
| Responsibility | `ProfessionalResponsibility*` | title, description, classification, priority, requirement level, outcomes, conditions, exact references | Role plus tenant | Active/current versions only; exact refs | Role obligations and requirement level | Responsibility-to-role/task links | It does not imply department or authority |
| Task definition | `TaskDefinition*` | key, name, description, work types, prerequisites, deliverables, completion expectations | Tenant or global template | Published/current version required for execution | Role/responsibility/reference associations | Task-role-responsibility relationships | Prerequisites are not cross-work dependencies |
| Submission/revision | `Submission`, `SubmissionRevision` | tenant, owner, task, role, typed inputs, content, status, timestamps | Tenant/user | Membership and resource authorization | Actual work owner, task, role, timestamps | Repeated task ownership/delivery patterns | No department, generic work-item state or immutable output contract |
| Evaluation history | `EvaluationEvent`, manager reviews | tenant/user/submission/revision, role/task/responsibility/ref snapshots, result, provider/model | Tenant | Submission and tenant authorization | Completed work context and outcome | Candidate relevance/historical role usage | Not proof of organizational authority |
| Onboarding session/context | `OnboardingSession`, `OnboardingContextVersion` | scope, version, free-form context | Tenant | Tenant/session authorization | Explicit user or approved context | Candidate entities and relationships | Free-form fields are not normalized |
| Organizational claims | `OnboardingClaim`, `OnboardingExtractedClaim` | content, origin, verification, authority, source/version/excerpt, supersession | Tenant/session/document | Approved/effective evidence only for configuration | Exact claimed fact and provenance | Candidate organization interpretation | Claim model is onboarding-centric |
| Clarification records | requirements/questions/answers/sufficiency/rounds | gap, affected work, evidence, response, status, versions | Tenant/session | Session and tenant authorization | Previously answered/answered/disputed facts | Avoid repeating resolved uncertainty | Fixed baseline fields remain too coarse |
| Onboarding documents | `OnboardingDocument`, extracted claims | file, hash, filename, extraction, approval | Tenant/session | Existing upload and approval restrictions | Extracted text claims and source locators | Candidate facts from authorized documents | No general document-to-entity registry |
| Approved references | `ReferenceDocument`, chunks | category, brand, subrole, task, approval, version, product | Tenant | Approved/current scopes only | Authoritative tenant knowledge | Evidence for roles/tasks/knowledge | Does not establish employee, department or approval authority |
| Existing products | `Product`, `ReferenceProduct` | tenant, brand, name, attributes | Tenant | Tenant/resource authorization | Product/work context | Optional brand/product relevance | Not organizational structure evidence |
| Audit records | `AuditLog` | tenant, actor, action, resource, outcome, details | Tenant, nullable for platform actions | Audit visibility under existing authorization | Documented actions and actor | Repeated work-pattern candidates only | Audit is not sufficient to infer authority or intent |
| Publication history | publication, grounding and mapping records | proposal/version, exact mappings, grounding, status | Tenant/session | Authorized review/publication | Confirmed/blocked interpretation history | Reuse confirmed operational configuration | Candidate entities are not normalized identities |
| Incremental expansion | `ExpansionSession` | objective, change, inventory, impact, proposal | Tenant/session | Admin and tenant authorization | Prior and requested changes | Localized stale/change detection | No source fingerprint across all evidence |

### 4.2 Evidence not available

The following are outside scope unless separately authorized and implemented:

- email or employee private messages;
- external application databases;
- calendar or meeting metadata;
- employee activity surveillance;
- HR org charts;
- browser telemetry;
- covert monitoring;
- historical records not already stored or imported by an approved mechanism.

## 5. Minimum historical evidence requirements

| Tenant state | Minimum useful evidence | Expected behavior |
|---|---|---|
| New tenant, no history | Trusted tenant identity, at least one membership, and current task/purpose only if relevant | Organization remains mostly unresolved. Ask only genuinely material, security-neutral gaps. Do not invent a structure or chart. |
| Existing Kalai tenant | Roles, responsibilities, published tasks, approved references and/or submissions | Deterministically infer role-task-responsibility relationships and relevant context before clarification |
| Imported authorized history | Versioned source data plus source identity and import authorization | Inventory, normalize and preserve provenance/conflicts; no implicit RBAC changes |
| External integration | Explicit tenant/application/department/identity mapping and approved work scopes | Resolve only mapped context; otherwise return unresolved authorization/context |

Useful organizational inference can begin from a single coherent evidence family, such as a role plus responsibilities and an approved task. A complete chart is never required. A new tenant must not be assumed to inherit usable history.

No additional upload format is proposed. Existing Markdown/onboarding/document restrictions remain authoritative.

## 6. Smallest compatible inference model

The existing proposal and claim models can represent only some pieces:

- Onboarding claims can represent observations and source/exact-version clues.
- Clarification records can represent unresolved/conflicting evidence.
- Configuration proposals can carry DRAFT entities, dependencies, provenance and sufficiency.
- Grounding/publication records can preserve review and exact active mappings.

They cannot provide tenant-wide stable inference identities, generalized observation/relationship lineage or cross-source conflict records. Four entity families are therefore justified.

### 6.1 Proposed entities

#### `OrganizationalInference`

- stable inference ID;
- tenant ID;
- subject entity type and stable entity key;
- interpretation JSON;
- state: `observed`, `inferred`, `confirmed`, `unresolved`, `conflicting`, `stale`, `superseded`;
- applicability and source fingerprint;
- creation/update/stale/supersession timestamps;
- no confidence percentage unless later human-calibrated accuracy exists.

#### `OrganizationalObservation`

- tenant and optional onboarding session;
- source type;
- stable source ID;
- exact source version;
- evidence locator/excerpt;
- observed timestamp;
- actor/import provenance;
- content fingerprint.

#### `OrganizationalInferenceSource`

- inference ID;
- observation ID;
- support or contradiction role;
- rationale;
- evidence extraction method.

#### `OrganizationalRelationship`

- tenant ID;
- source and target inference/entity IDs;
- relationship type;
- state;
- source versions;
- applicability/currentness;
- activation state, default `candidate`;
- no permission or workflow activation implied.

Relationship types should be generic and capability-oriented:

- `employee_role`;
- `employee_function`;
- `role_responsibility`;
- `responsibility_task`;
- `task_deliverable`;
- `deliverable_consumer`;
- `reviewer`;
- `approver`;
- `department_supply`;
- `candidate_work_dependency`;
- `candidate_handoff`.

Department entities may be represented by the relationship model in 5A.1/5A.2, but active department authorization entities are not added in the inference phase.

### 6.2 Why a graph database is unnecessary

SQLAlchemy relational tables and existing indexes are sufficient for bounded tenant inference. Candidate relationships can be traversed within the tenant with indexed source/target fields. Graph tooling is not justified unless measurements demonstrate that bounded relational traversal is insufficient.

## 7. Department and relationship representation

Departments remain tenant-owned names or stable IDs. Candidate departments must not infer:

- employee membership;
- role assignment;
- document access;
- approval authority;
- cross-department visibility;
- active workflow dependency.

An employee may have multiple role and candidate function associations. Department names are never shared across tenants by identity. The future authorized department model should add:

- `Department`;
- `DepartmentMembership`;
- `DepartmentRoleAssignment`;
- collaboration/document grants;
- work output/dependency/handoff/notification entities.

Those entities are outside the exact 5A.1 scope and must not be inferred automatically.

## 8. Mandatory questionnaire assumptions

The following locations are known mandatory or fixed assumptions:

| Location | Current requirement | Why it exists | Evidence that may resolve it | Inference-first replacement | When clarification remains |
|---|---|---|---|---|---|
| [clarification.py](/C:/Users/Percy_Venom/Downloads/POC%20-%20Mass%20Unemployment/backend/app/clarification.py): `deterministic_requirements` | Requires `company_identity`, `business_description`, `intended_use` | Fixed baseline onboarding assumptions | Tenant name/slug, existing context/claims, approved onboarding documents | Treat identity as trusted tenant setup plus purpose as task context, not an organization chart | A genuinely missing purpose that changes current work |
| Same function | Requires `existing_professional_functions` if empty | Fixed operational context assumption | Membership subroles, role configs, responsibilities, tasks | Derive candidates and mark only material gaps | The current task requires a function not represented by evidence |
| Same function | Requires `common_work_types` if empty | Fixed work-type assumption | Published tasks, task snapshots, submissions | Infer from active tenant tasks/history | A task is ambiguous or no safe candidate exists |
| Same function | Requires `expected_deliverables` if empty | Fixed outcome assumption | Task deliverables/completion expectations, revisions | Read exact task versions | A relevant deliverable is unknown and affects acceptance |
| Same function | Requires `approval_structure` if empty | Fixed approval assumption | Approved claims/documents and published responsibilities/tasks | Retrieve and infer only advisory candidates; never infer authority | Actual approval authority or security-sensitive completion remains unestablished |
| Same function | Requires `available_knowledge_sources` if empty | Fixed knowledge assumption | Approved references, onboarding documents and exact versions | Inventory approved sources | A material claim lacks authorized authoritative evidence |
| Same function | Creates disputed-claim requirements | Conflicting facts remain unresolved | Competing claims and exact source versions | Preserve conflicts and ask a localized resolution | Human authority is required to choose between active interpretations |
| Same function | Creates revoked-evidence requirements | Revoked evidence cannot support config | Replacement approved/current source | Suppress stale evidence and resolve replacement availability | No replacement source exists and the gap is material |

Genuinely necessary requirements remain:

- authenticated tenant identity;
- caller authorization;
- context needed for the specific work type;
- source approval and exact versions;
- explicit approval/permission evidence for security-sensitive action.

The phrase “not applicable” is not permission to hide a blocking requirement.

## 9. Retrieval-before-clarification pipeline

For every proposed requirement:

1. Identify the material information gap and affected work.
2. Inspect the session context and context versions.
3. Inspect established claims and clarification answer revisions.
4. Inventory role, responsibility, task and submission evidence.
5. Retrieve approved tenant references and exact current versions.
6. Retrieve relevant bounded historical evidence.
7. Determine sufficient, partial, ambiguous, conflicting, stale or unavailable evidence.
8. Ask only if uncertainty remains material.
9. Reuse the answer as a confirmed/approved claim only through existing authorized controls.

The pipeline must not broaden retrieval across tenants or call the provider for unchanged evidence.

## 10. Authorization boundaries

Inference may be used for low-risk contextual understanding, but must never:

- change membership or system role;
- assign professional roles;
- add department membership;
- grant department document access;
- grant approval authority;
- activate a workflow;
- create a notification recipient;
- broaden Mekanic or external privileges.

Before an active workflow or notification can use organizational context, every operation must revalidate:

- tenant;
- membership;
- department membership, if applicable;
- role assignment;
- work/item participation;
- document/collaboration grant;
- exact output version.

Receipt of a handoff is not permanent access.

## 11. Cross-departmental access and workflow boundaries

Phase 5A.5 delivers explicit resource-specific knowledge sharing only. Cross-department work execution and handoffs remain later dedicated workflow checkpoints. Keep separate:

- task prerequisites;
- candidate organizational relationships;
- authorized resource-sharing grants;
- authorized active workflow dependencies;
- actual work items;
- completed work outputs;
- work output approvals;
- work handoffs;
- notification delivery.

A candidate Accounting-to-Marketing relationship must not become a mandatory workflow dependency. It may become a reviewable DRAFT only. No Accounting/Marketing ordering is hardcoded.

The named functions in that example are synthetic. Phase 5A.5 does not define a mandatory department taxonomy.

The future active mechanism should preserve:

- exact upstream and downstream output versions;
- source and destination department IDs;
- authorized recipient IDs;
- approval state;
- immutable handoff event;
- idempotent event/recipient delivery;
- duplicate and supersession handling.

Only authorized recipients may receive notifications or access the output link. A notification payload must not include unauthorized document content.

## 12. Cost and performance controls

- Structured database lookups precede semantic retrieval.
- Existing adaptive retrieval remains bounded to at most one reformulated retry.
- Reuse exact tenant, approval, current, brand, subrole, task and product filters.
- Cache only tenant-safe context/fingerprints; never cache cross-tenant retrieval results.
- Use context, requirement and evidence fingerprints to avoid reprocessing unchanged sources.
- Process evidence changes incrementally.
- Deduplicate observations and supersede stale candidates.
- Never send complete tenant history for a localized gap.
- Provider calls require the existing provider gate and instrumentation.
- Phase 5A.1 has no paid provider call requirement.

## 13. Proposed schema changes

No migration is included in this planning document.

### Phase 5A inference migration

Create:

- `organizational_inferences`;
- `organizational_observations`;
- `organizational_inference_sources`;
- `organizational_relationships`;
- `organizational_conflicts`.

Every table requires `tenant_id`, tenant-safe indexes and tenant-safe unique constraints. Stable IDs must be independent across tenants.

Recommended status constraints should preserve:

- `observed`;
- `inferred`;
- `confirmed`;
- `unresolved`;
- `conflicting`;
- `stale`;
- `superseded`.

Relationships must include activation state and must default to `candidate`, not `active`.

Future workflow migrations remain separate:

- department/member/role;
- collaboration/document grants;
- work item/output/approval;
- workflow definition/step/dependency;
- handoff/notification.

## 14. Proposed API changes

Inference APIs should remain additive and tenant-scoped:

- `GET /api/organizational/evidence-inventory`;
- `POST /api/organizational/inference/refresh`;
- `GET /api/organizational/inferences`;
- `GET /api/organizational/relationships`;
- `POST /api/organizational/inferences/{id}/review`;
- `POST /api/organizational/inferences/{id}/confirm`;
- `POST /api/organizational/inferences/{id}/reject`;
- `POST /api/onboarding/sessions/{session_id}/clarification/reconcile` or an evolution of existing analyze endpoints.

Exact route names are provisional; the implementation should preserve existing onboarding and proposal endpoints rather than fork them.

Existing APIs should gain only optional context fields. Standalone submissions must remain valid without department or inference fields.

## 15. Proposed frontend changes

Phase 5A.1 is backend-only and needs no frontend behavior change. Later checkpoints may add:

- an inferred organizational understanding review view;
- evidence and conflict details;
- candidate/confirmed relationship badges;
- localized clarification prompts;
- department configuration and assignment views;
- notification and handoff views.

No mandatory onboarding wizard, hidden mandatory AI questionnaire or hardcoded active-industry workflow is allowed.

## 16. Implementation checkpoints

### 5A.1 — Authorized evidence inventory and extraction contracts

**Objective:** Inventory tenant-authorized evidence and expose deterministic observations and sufficiency.

**Reuse:** memberships, roles, responsibilities, tasks, submissions, revisions, evaluations, onboarding context/claims, clarification answers, references and audit models.

**Required implementation:** evidence inventory service, source fingerprints, read-only deterministic relationship extraction, candidate DTOs and no provider calls.

**Schema:** no migration required for the exact first scope.

**API:** read-only inventory and sufficiency endpoints; existing session routes remain.

**Frontend:** none.

**Security:** tenant/session/resource authorization at every query.

**Test:** tenant isolation, source provenance, exact versions, missing evidence, conflicting evidence, and no permission/workflow activation.

**Acceptance:** known evidence yields observations and sufficiency without clarification; no evidence yields unresolved rather than fabricated structure.

**Dependency:** none.

### 5A.2 — Automatic organizational entity inference

**Objective:** Produce tenant-local DRAFT organizational entities and role/function relationships.

**Reuse:** 5A.1 inventory, proposal/entity review, grounding, publication mappings.

**Schema:** organizational inference/observation/source/conflict tables.

**API:** inference refresh/list/review/confirm/reject.

**Frontend:** optional evidence review panel.

**Dependency:** 5A.1.

### 5A.3 — Organizational relationship and dependency inference

**Objective:** Produce candidate relationships, preserving distinction from active dependencies.

**Reuse:** task, responsibility, submission, evaluation and existing proposal dependency JSON.

**Schema:** organizational relationship table; no workflow activation table.

**Dependency:** 5A.2.

### 5A.4 — Retrieval-before-clarification

**Objective:** Replace fixed baseline requirements with evidence-first reconciliation.

**Reuse:** clarification models, adaptive retrieval, approved references, sufficiency, proposal grounding.

**Schema:** no mandatory new table beyond 5A.2/5A.3.

**Frontend:** remove fixed questionnaire assumptions and show only material gaps.

**Dependency:** 5A.1–5A.3.

### 5A.5 — Departmental authorization and collaboration

**Status:** Implemented and functionally accepted; see Phase 5A.5 verification and traceability supplements.

**Objective:** Add configurable same-company department collaboration while preserving company isolation.

**Reuse:** `Tenant`, `Membership`, professional-role assignments, `ReferenceDocument`, existing retrieval/evidence services and `AuditLog`.

**Authorization model:**

- `Department` and `DepartmentMembership` are tenant-scoped; employees may belong to multiple departments.
- Department ancestry is metadata only; permissions do not inherit.
- Department-owned references are default-deny outside their owning department unless an administrator explicitly grants access to the receiving department.
- Grants are resource-specific and operation-specific (`read`, `retrieve`, `evaluate`), optionally restricted to existing professional-role identifiers; revocation changes the permission revision and takes effect on subsequent requests.
- Company membership, department membership and assigned professional role are all checked. System Admin and Mekanic roles do not implicitly bypass department restrictions.
- Legacy references without department ownership retain existing tenant/RBAC behavior.
- Candidate/inferred organizational relationships, confidence and evidence do not create or alter grants.
- Current authorization is rechecked for retrieval, evidence, clarification and stored evaluation output. Inaccessible stored evaluation content fails closed without changing historical records.

**Administration API:** tenant-admin operations create/list departments, assign/revoke department memberships, and create/list/revoke reference grants. No new department-configuration UI was added in this checkpoint.

**Audit:** each resource decision records actor, company, operation, resource ID, permission, allow/deny reason, permission revision and timestamp; restricted contents are not included.

**Migration:** additive migration `0025_phase5a5_department_authorization`. Populated upgrade, downgrade by one revision, and re-upgrade preserve existing `reference_chunks` on disposable SQLite. The nullable reference department column has no SQL foreign key: SQLite cannot add that constraint without rebuilding the reference table, and the rebuild deleted dependent chunks. Tenant ownership is validated in the backend authorization/service layer. Downgrade is guarded against partially removing the recovery-preservation revision after a recovery run. The development database remains at `0024_integrity_recovery_preservation` and was not migrated.

**Acceptance:** backend synthetic fixtures and isolated browser acceptance passed. This does not establish production readiness or real-world organizational accuracy.

### 5A.6 — Internal handoffs and notifications

**Status:** Implemented and functionally accepted on isolated disposable databases.

**Objective:** Add secure, evidence-grounded departmental handoffs and authorized tenant notifications.

**Reuse:** tenant and department membership, professional-role assignments, reference grants, approved-reference versions, organizational evidence/relationship candidates, clarification state and audit logging.

**Schema:** tenant-scoped `DepartmentHandoff` and `HandoffNotification` entities. Handoffs preserve event identity, source/destination department, resource and operation, source version, evidence provenance, verification/currentness, clarification and supersession state. Notifications use a unique tenant/event/recipient identity and preserve read/acknowledgement status.

**Authorization:** explicit active department resource grants are the activation mechanism. Inferred or candidate relationships do not grant access or create notifications. Current tenant membership, department membership, professional-role constraints and resource operation grants are rechecked during generation and every notification read/acknowledgement. Revocation and membership removal stale or revoke stored notification access without rewriting handoff history.

**Decision boundary:** approved/current/supported evidence plus an explicit grant may generate a handoff. Ambiguous, conflicting, stale, revoked or unavailable evidence and inferred-only relationships do not generate operational guidance. Missing material information produces a targeted clarification handoff.

**Migration:** additive `0026_phase5a6_department_handoffs`, with a recovery downgrade guard. Disposable populated migration testing preserved existing reference chunks; the development database was not migrated.

**Dependency:** 5A.5.

### 5A.7 — Upstream work context integration

**Status:** Implemented and functionally accepted against disposable SQLite fixtures.

**Objective:** Resolve exact approved upstream reference context for a published task operation before task work proceeds, preserving Input → Review → Output.

**Implementation:** `POST /api/task-definitions/{definition_id}/context` accepts a published task version, an assigned professional role and a permitted reference operation. The service assembles only task-associated requirements and relevant handoffs already visible to the requesting employee. It returns the task/version, role-specific responsibilities, approved evidence identifiers/versions, current departmental changes, constraints, authorization decisions, targeted unresolved requirements, readiness, and a content-addressed context revision.

**Scope reconciliation:** The original 5A.7 roadmap names exact approved upstream output context and reuse of evaluation context, task prerequisites, evidence validation and retrieval. The broader request describes additional categories and generalized automatic discovery that the existing task/handoff schema cannot reliably bind to an operation. This implementation follows the established roadmap: it does not invent department-to-task dependencies, infer mandatory requirements, add an intelligence engine, use AI confidence as evidence, or represent absent approval/product/brand configuration as verified context. Relevant company context is limited to the authenticated tenant; task and role context comes from the exact published version and active role association.

**Evidence and authorization:** A reference is returned as resolved evidence only when tenant ownership, current permission for the requested operation, approval status and the exact task-associated version all match. A handoff is included only when its current recipient notification is visible, the source is approved/current at the exact handoff version, the handoff is current and supported/confirmed, the operation is covered, the source and destination departments are active, and current authorization still allows access. Notifications alone, stale/superseded handoffs and inferred relationships do not resolve requirements. Denied evidence contributes no source content. Authorization decisions are audited without copying restricted source content.

**Invalidation and cost:** Context is assembled on each request; no derived answer/context cache is introduced. Fingerprints include only task-bound requirements, relevant evidence/handoffs, selected role, operation and their permission revisions. Unrelated handoffs do not affect a task fingerprint. Permission revocation removes evidence and handoff context on the next request. No provider or paid call occurs.

**Schema and compatibility:** No migration is needed. The API accepts task/version/role/operation context without coupling to an external application. No external application monitoring, browser extension, plugin integration, autonomous business execution or automatic work modification is included.

**Final verification (2026-12-04):** Focused Phase 5A.4–5A.7 regressions and migration-safety tests passed (**26 passed, 1 skipped**); the complete backend suite passed (**271 passed, 3 skipped**). The isolated Phase 5A.6–5A.7 browser acceptance passed (**2 passed**), frontend lint/build passed, and 62 Python files compiled in memory. The development database was checked read-only at `0024_integrity_recovery_preservation`; integrity was `ok`, there were zero foreign-key violations, and its physical SHA-256 was unchanged during verification. No development migration or write was performed. Development implementation readiness is **GO for this roadmap scope**; production remains **NO-GO** pending real-world evidence and deployment review.

**Dependency:** 5A.6.

### 5A.8 — Multi-company functional acceptance

**Status:** Integrated acceptance completed against isolated synthetic SQLite fixtures.

**Objective:** Verify that evidence inventory, organizational inference, clarification, departmental authorization, handoffs, notifications, task-bound context, submission readiness and existing evaluation workflows operate consistently across independent companies and diverse organizational structures.

**Acceptance fixtures:** Company A has conventional Marketing, Accounting and Manufacturing departments; Company B uses duplicate department, role and reference names but remains independently tenant-owned; Company C uses differently named functions and multiple responsibilities with incomplete evidence.

**Verified integrated behavior:** The new Phase 5A.8 suite exercised real REST paths for evidence inventory, inference and relationship analysis, Accounting-to-Marketing and Manufacturing-to-Marketing handoffs, exact task-reference readiness, unrelated-update stability, revocation, cross-company direct-ID isolation, notification access, conflicting/stale evidence, submission blocking, bounded duplicate/concurrent handoff creation, context fingerprint stability, and deterministic mocked AI evaluation context.

**Manufacturing gap closure:** A dedicated Manufacturing-owned product-specification fixture now exercises the generic handoff and task-context mechanism without production hardcoding.

**Concurrency finding and fix:** Concurrent duplicate handoff creation could race between the pre-insert lookup and unique `(tenant_id, event_id, destination_department_id)` constraint. The service now isolates handoff-plus-notification insertion in a nested transaction, reuses the winning handoff on a unique collision, and leaves commit ownership to the route. Focused regressions verify one handoff per event/destination, one notification per event/recipient, and preservation of unrelated caller work.

**AI/context boundary:** Provider-disabled and deterministic mock tests confirmed that authorized tenant references can reach the evaluation context and provider payload. No paid provider call was made.

**Limitations:** Synthetic fixtures establish functional behavior only. Production-scale concurrency, live Groq behavior and real organization accuracy remain unmeasured. The configured local embedding model has since passed an offline authorized retrieval smoke test; this does not establish real-corpus retrieval accuracy.

**Development/migration boundary:** Disposable databases were used for all writes and migrations. The development database was not migrated or modified.

**Initial 5A.8 verification (2026-12-04):** Focused 5A.8 tests passed (**7 passed**). The complete backend suite passed (**278 passed, 3 skipped**) with one existing Starlette/AnyIO deprecation warning. Migration-safety tests passed (**8 passed, 1 skipped**). Python compilation passed. Frontend lint and production build passed. Isolated browser acceptance passed (**2 passed**); the embedding-model download was blocked by the runner network guard and keyword fallback remained effective. No paid or live provider call occurred. The later closure verification below adds the transaction-specific regression and offline vector retrieval smoke.

### 5A.8 — Multi-company functional acceptance

**Objective:** Verify configurable, industry-agnostic department collaboration and isolated multi-company tenants. Marketing, Manufacturing and Accounting are optional synthetic fixtures only.

**Reuse:** existing isolated browser/API acceptance patterns.

**Dependency:** 5A.1–5A.7.

This sequence is safer than the provisional plan because 5A.1 contains read-only inventory and no migration. Departments, active workflows and notifications begin only after inference is stable.

## 17. Exact recommended 5A.1 implementation scope

The only implementation scope approved for the first checkpoint is:

1. Add a tenant-scoped evidence inventory service.
2. Inventory:
   - tenant membership and subroles;
   - active tenant professional roles;
   - current responsibility versions;
   - published/current tenant task versions;
   - task-role/responsibility/reference associations;
   - tenant submissions/revisions and evaluation task/role snapshots;
   - onboarding context, claims and answered clarification records;
   - approved, current tenant references and onboarding documents.
3. Add deterministic candidate observations for:
   - employee-role;
   - role-responsibility;
   - responsibility-task;
   - task-deliverable;
   - existing work-role usage.
4. Add a sufficiency classification:
   - sufficient;
   - partial;
   - missing;
   - ambiguous;
   - conflicting;
   - stale;
   - unavailable.
5. Extend reconciliation so fixed baseline fields are suppressed when an existing evidence source resolves them.
6. Add read-only DTO/API responses containing evidence source IDs and exact versions.
7. Add unit/API tests proving tenant isolation and no authorization side effects.
8. Add provider-call instrumentation guards proving no inference provider call occurs in 5A.1.

Explicitly excluded from 5A.1:

- database migration;
- `Department` or department-membership models;
- work-item/output/dependency models;
- handoff or notification persistence;
- external application identity mapping;
- automatic role or department assignment;
- permission grants;
- workflow activation;
- automatic candidate workflow discovery;
- paid inference calls;
- frontend modifications.

## 18. Acceptance matrix

| Requirement | Deterministic verification | Mocked inference | Live AI boundary |
|---|---|---|---|
| Sufficient historical evidence, zero organizational questions | Existing evidence inventory resolves context and clarification reconciliation creates no open requirements | Not required | Live AI accuracy not inferred |
| Partial evidence, only targeted questions | Missing item affects current work and no alternate evidence exists; exactly one localized requirement is created | Provider question text may be mocked | Accuracy of question wording remains unmeasured |
| Conflicting evidence | Conflicts preserved with source IDs and no publication | Resolution may be mocked | Human authority/accuracy required |
| No historical evidence | Inventory returns empty/unresolved; no fabricated organization | No provider call required | New tenant behavior is deterministic |
| Multiple departments | Candidate labels remain tenant-local and independent; no access is granted | Optional mock names | Human validation required |
| Multiple roles per employee | Membership subroles are returned without department assumptions | Not required | Role accuracy may require human review |
| Incremental organizational change | Changed source fingerprints create stale/superseding candidate only | Optional mock | Actual change accuracy unmeasured |
| Previously answered questions | Existing answer revision suppresses re-generation | Not required | Answer semantics unmeasured |
| Irrelevant uncertainty | Advisory gap does not block current standalone work | Not required | Not applicable to deterministic acceptance |
| Candidate dependency not mandatory | Relationship state remains `candidate`/advisory and no blocking dependency exists | Optional mock | Human workflow authority required |
| Accounting-to-Marketing handoff | Deferred to Phase 5A.6; no handoff API exists in this phase | Not run | Not applicable |
| Manufacturing-to-Marketing handoff | Deferred to Phase 5A.6; no handoff API exists in this phase | Not run | Not applicable |
| Identical names in two companies | Tenant-bound IDs and tenant filters prevent mixing | Optional mock | No identity inference |
| Cross-tenant denial | Foreign tenant/session/resource queries deny access | Not applicable | Not applicable |
| Unauthorized internal document denial | Tenant/RBAC/document checks deny before retrieval/output | Not applicable | Not applicable |

## 19. Cost, provider and performance acceptance

- No provider call in 5A.1.
- Any later inference call is tenant-scoped and source-fingerprinted.
- Adaptive retry remains at most once.
- Provider call counts, input/output tokens and stage duration remain instrumented.
- Synthetic benchmark and live accuracy remain separately reported.
- Live Groq, real organizational corpus, and external integrations require explicit approvals and credentials.

## 20. Risks

1. **False department inference:** repeated timestamps or shared work do not establish organizational structure or authority.
2. **Authorization leakage:** inference may accidentally influence RBAC or notification recipients.
3. **Stale evidence:** source updates can leave confirmed or candidate interpretations inconsistent.
4. **Tenant leakage:** a name, embedding or cache key could bridge tenants.
5. **Over-clarification:** fixed baseline reconciliation could remain too aggressive.
6. **Under-clarification:** material security-sensitive uncertainty could be suppressed by irrelevant evidence.
7. **Provider cost:** broad tenant history may lead to unnecessary or repeated calls.
8. **Historical bias:** existing work patterns may be poor evidence of formal authority.
9. **External mapping ambiguity:** employee/application identities must not be inferred from names.
10. **Migration compatibility:** adding tenant-safe indexes and constraints must not alter existing rows.

## 21. Contradictions and resolved decisions

### Contradiction: company identity

- `ORGANIZATIONAL_INFERENCE_PLAN.md` and the collaboration plan say identity comes from trusted tenant auth.
- `clarification.py` still includes `company_identity` as a fixed baseline requirement.
- `OnboardingContext.company_identity` is also present.

**Resolution:** tenant identity is always authoritative through tenant authentication. Company-name context is optional descriptive evidence and must not establish or change tenant identity.

### Contradiction: department and onboarding scope

- Existing onboarding has a free-form `departments` list and `department` expansion scope.
- No Department entity or membership exists.

**Resolution:** free-form values remain candidate context until a dedicated authorized department model exists. They cannot grant department membership or access.

### Contradiction: task prerequisites and work dependencies

- Existing JSON task prerequisites are deterministic task-input/readiness checks.
- Some architectural documents call for `WorkDependency`, `WorkflowStep` and work outputs.

**Resolution:** never reinterpret task prerequisites as cross-work dependencies. The latter remain a separate workflow checkpoint.

### Contradiction: baseline clarification and inference-first behavior

- Architecture documents require evidence-first clarification.
- `deterministic_requirements` currently requires baseline company/function/work fields unconditionally.

**Resolution:** replace fixed requirement generation with evidence inventory and localized material-gap reconciliation before any question is created.

### Contradiction: organization as DRAFT vs active configuration

- Existing proposals support DRAFT review/publication.
- New organizational relationships could be mistakenly activated during publication.

**Resolution:** inference publication may publish low-risk organizational understanding only when explicitly decided. Authorization, membership, role assignment and workflow activation remain separate.

### Contradiction: future workflow scope

- Collaboration and inference plans both describe department/handoff/notification work.
- Phase 6.1 must remain application-independent and must not begin organizational workflow discovery.

**Resolution:** Phase 5A.1–5A.4 are inference-only. Department authorization and workflow execution begin only at 5A.5+ and remain separate from Phase 6.1.

## 22. Unresolved product decisions

These decisions remain open for any future organizational product expansion:

- whether confirmed organizational entities remain tenant-only stable identities;
- department parent/team representation;
- multiple-department and multiple-role semantics;
- who may confirm organizational facts;
- whether DRAFT inference can publish low-risk contextual understanding;
- stale and retention thresholds;
- relationship review authority;
- notification recipient confirmation and acknowledgement semantics;
- document-output visibility policy;
- external application identity and credential ownership.

The exact 5A.1 scope above does not depend on these decisions.

## 23. Phase 5A closure and deployment boundary

Phase 5A.1–5A.8 implementation and established synthetic acceptance are complete. The final closure verification added a transaction-scope regression for concurrent handoff creation, rehearsed populated migrations from `0024_integrity_recovery_preservation` through `0026_phase5a6_department_handoffs` on an isolated copy, and verified application startup and offline authorized vector retrieval using separate disposable copies.

### Closure evidence

- **Handoff correction:** nested savepoint keeps handoff creation and notifications atomic; uniqueness conflicts reuse the committed logical handoff; the service leaves transaction commit/rollback to its caller. Exact-once concurrent recipient assertions and injected notification-flush failure pass. Focused Phase 5A.8: **9 passed**.
- **Backend regression:** **279 passed, 3 skipped** in the full run before the final added notification-flush test; that additional test passed in the focused 9-test run.
- **Read-only development preflight:** active path `backend\kalai.db`, revision `0024_integrity_recovery_preservation`, integrity `ok`, zero FK violations, 58 tables, four evaluation immutability triggers, and recovery provenance preserved. Full counts and point-in-time hash limitations are recorded in the recovery plan.
- **Populated migration rehearsal:** migrations 0025 and 0026 ran only on a disposable recovered-database clone; actual engine targets were checked before each migration; row-level preservation, clean Alembic drift, integrity and foreign-key checks passed. The staged candidate remained separate from the application smoke copy.
- **Application compatibility:** separate migrated copy passed backend startup/health, OpenAPI and browser-origin frontend connectivity. Authenticated account, tenant, rubric/history and migrated-copy cross-tenant/revocation flows remain unverified because no authorized credentials were supplied. No account was created.
- **Embedding readiness:** configured `BAAI/bge-small-en-v1.5` model is locally cached; offline vector retrieval from an approved reference passed without keyword fallback, download or paid inference. Real-corpus accuracy is unmeasured.
- **Deployment boundary:** exact source/target, fresh-backup, disposable validation, service shutdown, exclusive maintenance, atomic replacement, restart, readiness, audit and rollback procedure is section 17.4 of [DATABASE_INTEGRITY_RECOVERY_PLAN.md](./DATABASE_INTEGRITY_RECOVERY_PLAN.md). It requires fresh explicit administrator approval; no live migration or replacement occurred.

Production-scale concurrency, real-organization accuracy, live provider behavior and authenticated account access during this rehearsal remain unverified. Phase 6.1 remains a separate, unstarted checkpoint; its targeted architectural readiness updates are in [PHASE_6_ARCHITECTURE_PLAN.md](./PHASE_6_ARCHITECTURE_PLAN.md).

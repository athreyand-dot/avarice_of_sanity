# Phase 6 Architecture Assessment — External Integration and Passive AI Guidance

**Status:** Architecture readiness assessment only. No application logic, migrations, external integrations, provider calls, or Phase 6 implementation have been added.

## 1. Executive Assessment

Kalai already contains reusable evaluation intelligence, but its public review flow is presently coupled to submission/revision persistence and HTTP orchestration. The best Phase 6 starting point is therefore not a rewrite or an application-specific integration engine. It is a thin decoupling of the existing evaluation pipeline into an application-neutral service contract, while retaining FastAPI routes and the React UI as current adapters.

## 1A. Revised target scope and organizational boundary

The active product target is limited to marketing agencies/departments, manufacturing companies/departments, and accounting firms/departments. Software-company scenarios are retained only as historical generic-engine evidence and must not appear in future active acceptance plans.

Tenant, department, professional role, responsibility, task definition and work item remain separate concepts. Departments are dynamically configurable functions inside tenants, not tenants themselves. A future organizational workflow checkpoint must add department membership, collaboration grants, work dependencies, handoffs and notifications. It must not silently expand Phase 6.1.

The authoritative detailed plan is [ORGANIZATIONAL_COLLABORATION_PLAN.md](/C:/Users/Percy_Venom/Downloads/POC%20-%20Mass%20Unemployment/ORGANIZATIONAL_COLLABORATION_PLAN.md).

Evidence-first organizational inference is detailed separately in [ORGANIZATIONAL_INFERENCE_PLAN.md](/C:/Users/Percy_Venom/Downloads/POC%20-%20Mass%20Unemployment/ORGANIZATIONAL_INFERENCE_PLAN.md). Phase 6.1 consumes only resolved, authorized organizational context. It does not begin inference extraction, automatic workflow discovery or feedback learning.

**Readiness conclusion:**

- **Reusable:** dynamic task validation, `EvaluationContext`, adaptive retrieval, responsibility assessment, evidence validation, sufficiency classification, Groq provider adapters, immutable `EvaluationEvent` records, audit logging, tenant isolation, and versioned rubric/reference/task configuration.
- **Requires decoupling:** review orchestration in `_run_review`, submission/revision lookup, current membership/subrole routing, file loading and HTTP exception translation.
- **Requires an explicit integration boundary:** external application identity, identity mapping, work-item identity, event normalization, idempotency, replay protection, delivery lifecycle, and passive-guidance triggering.
- **Not yet established:** live PostgreSQL multi-worker behavior, live Groq accuracy, real cross-industry model generalization, and real-world external multi-app operation.

The working frontend should remain one consumer of the core engine. Phase 6.1 should add a callable engine seam around current services and typed contracts, not move the frontend's behavior or add a new engine for each external application.

---

## 2. Repository-Grounded Current Architecture

### 2.1 Entry points and major services

| Area | Main repository location | Current role |
|---|---|---|
| FastAPI application and routes | [`backend/app/main.py`](/C:/Users/Percy_Venom/Downloads/POC%20-%20Mass%20Unemployment/backend/app/main.py) | Authentication, tenant selection, submission/revision HTTP orchestration, review dispatch, copywriting routes, file/reference management |
| Submission and evaluation schemas | [`backend/app/schemas.py`](/C:/Users/Percy_Venom/Downloads/POC%20-%20Mass%20Unemployment/backend/app/schemas.py) | Pydantic API and provider schemas; `SubmissionCreate`, `RevisionCreate`, `EvaluationDraft` |
| Evaluation context | [`backend/app/evaluation_context.py`](/C:/Users/Percy_Venom/Downloads/POC%20-%20Mass%20Unemployment/backend/app/evaluation_context.py) | Typed task, role, artifact, rubric, reference, sufficiency and provider context |
| Text and image evaluation | [`backend/app/evaluations.py`](/C:/Users/Percy_Venom/Downloads/POC%20-%20Mass%20Unemployment/backend/app/evaluations.py) | Retrieval, provider invocation, evidence validation, guidance assembly and event creation |
| Adaptive retrieval | [`backend/app/adaptive_retrieval.py`](/C:/Users/Percy_Venom/Downloads/POC%20-%20Mass%20Unemployment/backend/app/adaptive_retrieval.py) | Tenant/task/responsibility/reference scoped evidence planning and bounded retry |
| Evidence validation | [`backend/app/evidence_validation.py`](/C:/Users/Percy_Venom/Downloads/POC%20-%20Mass%20Unemployment/backend/app/evidence_validation.py) | Quote, locator, semantic-support and guidance validation |
| Responsibility evaluation | [`backend/app/responsibility_evaluation.py`](/C:/Users/Percy_Venom/Downloads/POC%20-%20Mass%20Unemployment/backend/app/responsibility_evaluation.py) | Responsibility/provider-context conversion and assessment validation |
| Provider instrumentation | [`backend/app/evaluation_instrumentation.py`](/C:/Users/Percy_Venom/Downloads/POC%20-%20Mass%20Unemployment/backend/app/evaluation_instrumentation.py) | Timings, stage status and provider usage |
| Groq provider | [`backend/app/ai_provider.py`](/C:/Users/Percy_Venom/Downloads/POC%20-%20Mass%20Unemployment/backend/app/ai_provider.py) | Groq text and vision providers |
| Persistence models | [`backend/app/models.py`](/C:/Users/Percy_Venom/Downloads/POC%20-%20Mass%20Unemployment/backend/app/models.py) | Tenant, membership, submission, revision, file, rubric, reference, task, role and immutable event models |
| Dynamic tasks | [`backend/app/task_definitions.py`](/C:/Users/Percy_Venom/Downloads/POC%20-%20Mass%20Unemployment/backend/app/task_definitions.py) | Published task schemas, prerequisite validation and task/reference/responsibility associations |
| Departmental authorization | [`backend/app/department_authorization.py`](/C:/Users/Percy_Venom/Downloads/POC%20-%20Mass%20Unemployment/backend/app/department_authorization.py) | Tenant-, department-, operation- and role-scoped reference access; permission revision and audit decisions |
| Handoffs and operation context | [`backend/app/department_handoffs.py`](/C:/Users/Percy_Venom/Downloads/POC%20-%20Mass%20Unemployment/backend/app/department_handoffs.py), [`backend/app/operation_context.py`](/C:/Users/Percy_Venom/Downloads/POC%20-%20Mass%20Unemployment/backend/app/operation_context.py) | Explicit-grant handoff creation, recipient notifications, current authorization and task-bound upstream readiness |
| Authentication and tenant resolution | [`backend/app/deps.py`](/C:/Users/Percy_Venom/Downloads/POC%20-%20Mass%20Unemployment/backend/app/deps.py) | Session-backed identity, membership-based tenant selection and Mekanic scope |
| Professional configuration | [`backend/app/professional_roles.py`](/C:/Users/Percy_Venom/Downloads/POC%20-%20Mass%20Unemployment/backend/app/professional_roles.py) and [`backend/app/professional_responsibilities.py`](/C:/Users/Percy_Venom/Downloads/POC%20-%20Mass%20Unemployment/backend/app/professional_responsibilities.py) | Role lookup and versioned responsibilities |
| Organizational knowledge | [`backend/app/organizational_knowledge.py`](/C:/Users/Percy_Venom/Downloads/POC%20-%20Mass%20Unemployment/backend/app/organizational_knowledge.py) | Claim/proposal grounding and semantic support |
| Existing frontend | [`kalai-frontend/src/App.tsx`](/C:/Users/Percy_Venom/Downloads/POC%20-%20Mass%20Unemployment/kalai-frontend/src/App.tsx) | Existing `Input -> Review -> Output` product UI |

### 2.2 Existing persistence

The central evaluation history is [`EvaluationEvent`](/C:/Users/Percy_Venom/Downloads/POC%20-%20Mass%20Unemployment/backend/app/models.py:1303), with:

- tenant and submitter,
- submission and optional revision,
- rubric version,
- subrole and responsibility/task/reference snapshots,
- evaluation context and sufficiency snapshots,
- provider/model and SHA-256 content fingerprint,
- full result JSON,
- instrumentation snapshot.

[`Submission`](/C:/Users/Percy_Venom/Downloads/POC%20-%20Mass%20Unemployment/backend/app/models.py:1004) has tenant, owner, title, work type, draft/final status, primary content/file, pinned task/version/role, typed task inputs and extensible `metadata_json`. [`SubmissionRevision`](/C:/Users/Percy_Venom/Downloads/POC%20-%20Mass%20Unemployment/backend/app/models.py:1035) stores revision content/file and metadata. [`UploadedFile`](/C:/Users/Percy_Venom/Downloads/POC%20-%20Mass%20Unemployment/backend/app/models.py:1052) stores tenant/user ownership, SHA-256, storage key and supported format.

Evaluation and manager-review SQLAlchemy update/delete listeners make evaluation records immutable: [`models.py:1381`](/C:/Users/Percy_Venom/Downloads/POC%20-%20Mass%20Unemployment/backend/app/models.py:1381).

---

## 3. Current Coupling Assessment

### 3.1 HTTP and API dependencies

`create_submission` in [`backend/app/main.py:6408`](/C:/Users/Percy_Venom/Downloads/POC%20-%20Mass%20Unemployment/backend/app/main.py:6408) validates membership, task IDs, product ownership, file ownership, attachments and role-context fields. `_run_review` in [`backend/app/main.py:7166`](/C:/Users/Percy_Venom/Downloads/POC%20-%20Mass%20Unemployment/backend/app/main.py:7166) combines:

- submission lookup and revision lookup,
- HTTP status and HTTP exception translation,
- current membership and role-assignment checks,
- Mekanic override behavior,
- rubric selection,
- file loading,
- task-prerequisite validation,
- context construction,
- evaluation dispatch,
- persistence,
- API response conversion.

The HTTP route wrappers for regular, Mekanic and revision review are application/API adapters, not core intelligence; they dispatch to `_run_review` at the current review route implementations in `main.py`.

**Classification:** `_run_review` is an application orchestration service with replaceable HTTP/FastAPI boundaries. It should be split, not wrapped directly for external applications.

### 3.2 SQLAlchemy and persistence dependencies

`evaluate_text` at [`backend/app/evaluations.py:1640`](/C:/Users/Percy_Venom/Downloads/POC%20-%20Mass%20Unemployment/backend/app/evaluations.py:1640) accepts `db: Session` and uses it for:

- rubric/reference retrieval,
- behavioral-memory lookup,
- `EvaluationEvent` creation,
- recurring-memory updates.

This is **replaceable infrastructure coupling** for core evaluation, but it is not FastAPI coupling. `evaluate_image` has the same general retrieval/provider/persistence pattern.

The smallest decoupling step is to separate:

1. Pure/prepared evaluation inputs,
2. engine execution,
3. persistence and auditing.

A service can initially retain SQLAlchemy repositories behind internal interfaces, provided external adapters never use SQLAlchemy sessions or submission records as the universal contract.

### 3.3 Domain dependencies that are necessary

- Tenant identity and tenant-scoped authorized context.
- Employee or service identity.
- Professional role.
- Task definition and task version.
- Responsibilities.
- Rubric version.
- Approved/reference knowledge.
- Primary artifact and permitted supporting artifacts.
- Sufficiency/evidence rules.
- Work and artifact content fingerprints.

These are domain dependencies, not application-specific coupling.

### 3.4 Application-specific or replaceable dependencies

| Dependency | Classification | Evidence / required action |
|---|---|---|
| FastAPI `Request`, `Depends`, route handlers | Replaceable infrastructure | HTTP is already separate at route wrappers; remove from core engine signatures |
| HTTP exceptions | Replaceable infrastructure | Preserve in adapters and map to typed engine errors |
| SQLAlchemy `Session` | Replaceable infrastructure | Add repository interfaces or a session-free prepared evaluation seam first |
| `Submission` and `SubmissionRevision` | Application-specific persistence | Map external work into normalized work/revision records or provenance metadata |
| User membership/subrole assignments | Necessary authorization data, but not universal work context | Adapter/identity mapper resolves them; engine receives resolved role authorization |
| UploadedFile storage | Replaceable infrastructure | Engine needs content and locators, not storage implementation |
| Existing frontend state | Application-specific | Frontend remains an adapter |
| Brand context | Existing Copywriting domain context, not product-independent requirement | Keep optional and never require it outside copywriting |
| Existing rubric models | Necessary domain dependency | Preserve versioned rubric snapshots, but normalize external input around task/rubric selectors |
| Groq configuration | Replaceable provider dependency | Preserve [`GROQ_MODEL`](/C:/Users/Percy_Venom/Downloads/POC%20-%20Mass%20Unemployment/backend/app/config.py:46), vision model, keys and timeout settings behind provider interface |
| Copywriting special workflow | Legacy application behavior | Preserve existing behavior; do not redesign it in Phase 6.1 |

No coupling is inferred solely from names: the actual `_run_review` and `evaluate_*` implementations above establish these findings.

---

## 4. Existing Evaluation Flow

### 4.1 End-to-end trace

1. **Submission creation:** `POST /api/submissions` validates tenant membership, task, product, file and attachment ownership, and task prerequisites in [`main.py:6408`](/C:/Users/Percy_Venom/Downloads/POC%20-%20Mass%20Unemployment/backend/app/main.py:6408).
2. **Revision creation:** `POST /api/submissions/{id}/revisions` persists a new immutable-numbered revision at [`main.py:7933`](/C:/Users/Percy_Venom/Downloads/POC%20-%20Mass%20Unemployment/backend/app/main.py:7933).
3. **Review dispatch:** regular, Mekanic and revision routes resolve tenant-submission scope and call `_run_review` at [`main.py:7879`](/C:/Users/Percy_Venom/Downloads/POC%20-%20Mass%20Unemployment/backend/app/main.py:7879), [`main.py:7893`](/C:/Users/Percy_Venom/Downloads/POC%20-%20Mass%20Unemployment/backend/app/main.py:7893) and [`main.py:7993`](/C:/Users/Percy_Venom/Downloads/POC%20-%20Mass%20Unemployment/backend/app/main.py:7993).
4. **Dynamic task selection:** `_run_review` pins the published task version and validates assigned performing role.
5. **Task prerequisite validation:** [`validate_task_inputs`](/C:/Users/Percy_Venom/Downloads/POC%20-%20Mass%20Unemployment/backend/app/task_definitions.py:431) runs deterministically before provider calls.
6. **Role and rubric resolution:** tenant role configuration, structured responsibilities and active/pinned rubric are resolved.
7. **Artifact and context construction:** `_run_review` loads permitted artifacts and calls [`resolve_evaluation_context`](/C:/Users/Percy_Venom/Downloads/POC%20-%20Mass%20Unemployment/backend/app/evaluation_context.py:255).
8. **Adaptive retrieval:** [`retrieve_adaptively`](/C:/Users/Percy_Venom/Downloads/POC%20-%20Mass%20Unemployment/backend/app/adaptive_retrieval.py:891) plans category queries and retrieves tenant/approval/current/reference scoped evidence.
9. **Responsibility assessment:** [`build_provider_responsibilities`](/C:/Users/Percy_Venom/Downloads/POC%20-%20Mass%20Unemployment/backend/app/responsibility_evaluation.py:6) and evidence coverage rules structure provider context.
10. **AI invocation:** [`GroqProvider.review`](/C:/Users/Percy_Venom/Downloads/POC%20-%20Mass%20Unemployment/backend/app/ai_provider.py:190) or the vision provider performs the primary evaluation.
11. **Evidence validation:** [`evidence_validation.py`](/C:/Users/Percy_Venom/Downloads/POC%20-%20Mass%20Unemployment/backend/app/evidence_validation.py) validates exact quotes, locators and semantic support.
12. **Sufficiency classification:** `_apply_context_coverage_downgrades`, `_phase4_outputs` and corrected sufficiency logic preserve insufficient/conflicting evidence outcomes rather than fabricating conclusions.
13. **Guidance assembly:** `EvaluationDraft`, `guidance`, retrieved references, sufficiency and instrumentation are assembled.
14. **Persistence:** `EvaluationEvent` is added with immutable snapshots and content SHA-256.

`create_submission` separately assembles current task-operation context and stores its fingerprint. `_run_review` revalidates task inputs and current authorization for task-associated references, but it does not call `assemble_task_operation_context` or add handoff notifications to the evaluation context. The Phase 6.1 extraction must preserve this boundary explicitly: do not treat a stored creation-time fingerprint as proof of current upstream readiness, and do not silently make handoffs evaluation evidence. Any change to that behavior needs a defined product contract and focused revalidation tests.

### 4.2 Smallest reusable engine entry point

The smallest practical entry point is a session-free or repository-backed orchestration method conceptually shaped as:

```python
evaluate_work(
    context: EvaluationContext,
    primary_content: PrimaryWorkArtifact,
    supporting_artifacts: tuple[WorkArtifact, ...],
    requested_mode: GuidanceMode,
    authorization: EvaluationAuthorization,
    idempotency_key: str,
) -> EvaluationResult
```

This should internally reuse:

- `validate_task_inputs`,
- `resolve_evaluation_context`,
- `retrieve_adaptively`,
- `evaluate_text` / `evaluate_image`,
- evidence validation,
- sufficiency and instrumentation assembly.

For Phase 6.1, `evaluate_work` can initially use SQLAlchemy repositories but must remove `Request`, HTTP exceptions, `Submission`, `SubmissionRevision` as required inputs, and must support external work identities through provenance fields.

The existing `evaluate_text` and `evaluate_image` functions are reusable provider/evaluation kernels, but they should not be called directly by external adapters: they do not own authorization, task prerequisite validation or idempotency. `_run_review` is too coupled to own the external contract.

---

## 5. Universal Work-Context Contract

The contract below is a proposal. Versioned Pydantic models should reuse `EvaluationContext`, `ArtifactLocator`, `ReferenceLocator`, `SufficiencyResult`, task schemas and guidance items wherever possible.

### 5.1 Contract outline

```yaml
contract:
  name: kalai.external_work_context
  version: "1.0"

  principal:
    tenant_id: 123
    employee_id: "kalai-user-or-delegated-user-id" # optional
    service_identity_id: "integration-service-id" # service, employee, or delegated principal
    identity_type: "employee" | "delegated_employee" | "service"

  source:
    application_id: "external-app-id"
    application_instance_id: "external-tenant-or-installation-id"
    provenance: "rest" | "webhook" | "sdk" | "browser_extension"

  work:
    external_workspace_id: "..."
    external_work_item_id: "..."
    external_event_id: "..."
    external_revision_id: "..."
    content_version: "..."
    work_state: "started" | "draft" | "requested" | "validation_requested" | "submitted" | "completed"
    event_timestamp: "ISO-8601 UTC"
    title: "..."
    work_type: "text" | "image" # no new modalities in Phase 6

  role_task:
    professional_role_id: "..."
    professional_role_name: "..."
    task_definition_id: "..."
    task_version_id: 1
    performing_role_id: "..."
    task_inputs: {}

  artifacts:
    primary:
      artifact_id: "external-artifact-id"
      modality: "text" | "image"
      content_type: "text/plain" | "text/markdown" | "image/jpeg" | "image/png"
      content_sha256: "..."
      content: "optional inline text" # subject to size limits
      storage_reference: "optional adapter-resolved artifact reference"
    supporting_artifacts: [] # existing markdown/JPEG/PNG only

  context:
    structured_fields: {}
    relevant_external_metadata: {}
    brand_context: {} # optional
    product_id: "external-or-Kalai-product-ref" # optional

  guidance:
    requested_mode: "passive" | "validation" | "explicit_review"
    lifecycle_action: "evaluate" | "reuse" | "suppress"

  orchestration:
    correlation_id: "..."
    idempotency_key: "..."
```

`tenant_id`, service identity, external workspace/work item/event/revision identities, timestamp and idempotency/correlation identifiers are first-class fields. Product and brand context remain optional. External metadata must be allowlisted and may not replace structured task inputs.

The contract should not accept arbitrary file formats, arbitrary evaluation modalities or free-form instructions that override a configured rubric.

### 5.2 Mapping to existing structures

- `tenant_id`, role, task, rubric and responsibilities map to `EvaluationContext`.
- `primary` and `supporting_artifacts` map to `ArtifactLocator`.
- `task_inputs` and `structured_fields` map to `typed_inputs` and task schema validation.
- `brand_context` and product fields map to existing `brand_context`.
- `external_revision_id/content_version/content_sha256` map to external provenance plus the existing `content_sha256`.
- External employee identity must be resolved to a Kalai user/membership or a constrained delegated principal.

---

## 6. Adapter Interface

### 6.1 Generic interface

```python
class ExternalApplicationAdapter(Protocol):
    def get_registration(self) -> AdapterRegistration: ...
    def authenticate(self, request: ExternalRequest) -> AuthenticatedPrincipal: ...
    def authorize(self, principal: AuthenticatedPrincipal, context: RawWorkContext) -> AuthorizedScope: ...
    def normalize(self, raw_event: bytes | object) -> ExternalEventEnvelope: ...
    def extract_work_context(self, event: ExternalEventEnvelope) -> RawWorkContext: ...
    def validate(self, context: RawWorkContext) -> UniversalWorkContext: ...
    def resolve_identity(self, context: UniversalWorkContext) -> WorkIdentityMapping: ...
    def associate_artifacts(self, context: UniversalWorkContext) -> tuple[WorkArtifact, ...]: ...
    def deliver_guidance(self, guidance: GuidanceResult) -> DeliveryResult: ...
    def acknowledge(self, event_id: str, result: GuidanceResult) -> None: ...
```

No adapter should invoke profession-specific evaluation logic or create a separate evaluation engine.

### 6.2 Registration and capabilities

Each application registration declares:

- application and instance IDs,
- tenant ownership and approved tenant mappings,
- supported event types,
- supported work types from the existing text/image modalities,
- supported artifact types,
- identity mapping mode,
- guidance delivery modes,
- field allowlist and mappings,
- allowed role/task selectors,
- maximum payload and artifact sizes,
- webhook or polling transport,
- rotation/revocation state,
- idempotency and delivery semantics.

### 6.3 Adapter responsibilities

**Application-specific configuration or code:**

- webhook/API payload parsing,
- external workspace/work-item identifiers,
- external user identity mapping,
- optional field mapping to Kalai task inputs,
- artifact download/association,
- host UI or notification delivery,
- host event signature verification if webhook transport is used.

**Central Kalai responsibilities:**

- tenant authorization,
- professional role/task/rubric resolution,
- deterministic prerequisite validation,
- retrieval,
- provider invocation,
- evidence validation,
- sufficiency,
- immutable evaluation history,
- audit and cost instrumentation.

### 6.4 Error and retry behavior

Adapters must return typed outcomes:

- `accepted`,
- `duplicate_event`,
- `superseded_revision`,
- `incomplete_context`,
- `prerequisite_failed`,
- `authorization_denied`,
- `artifact_unavailable`,
- `provider_unavailable`,
- `retryable_transient_error`,
- `permanent_configuration_error`.

Idempotency keys must combine integration instance, external event/work/revision and evaluation/request mode. Retry behavior must be bounded and persisted. Provider retries must remain separate from event retries. Do not automatically retry a paid provider call blindly.

---

## 7. Universal Guidance Output Contract

Preserve `EvaluationDraft`, rubric criteria, responsibility assessments, `GuidanceItem`, sufficiency and retrieval metadata. The external envelope should wrap rather than replace them.

```yaml
guidance:
  contract_version: "1.0"
  guidance_id: "..."
  external_work_item_id: "..."
  external_revision_id: "..."
  external_event_id: "..."
  tenant_id: 123
  professional_role:
    role_id: "..."
    role_name: "..."
  task:
    task_definition_id: "..."
    task_version_id: 1
  lifecycle_state: "pending" | "delivered" | "accepted" | "dismissed" | "superseded" | "expired"
  findings:
    - classification: "authoritative_finding" | "suggestion" | "unresolved" | "conflicting"
      severity: "blocking" | "high" | "medium" | "low" | "informational"
      requirement: "..."
      finding: "..."
      actionable_suggestion: "..."
      submission_evidence: []
      supporting_reference_evidence: []
      missing_information: []
      unsupported_or_conflicting_claims: []
      semantic_support_status: "supported" | "unsupported" | "conflicting" | "unverified" | "not_applicable"
  evidence:
    retrieved_references: []
    responsible_version_snapshots: []
  sufficiency:
    status: "sufficient" | "insufficient" | "conflicting"
    issues: []
  versions:
    evaluation_contract_version: "phase4-evaluation-context-v2"
    guidance_contract_version: "1.0"
    context_version: "..."
    rubric_version_id: 1
    task_version: 1
  instrumentation:
    provider: "groq"
    model: "..."
    inference_calls: 0
    timings_ms: {}
  provenance:
    evaluation_event_id: 1
    content_sha256: "..."
    event_timestamp: "..."
    correlation_id: "..."
    idempotency_key: "..."
```

Authoritative findings must remain distinct from AI suggestions. Existing `GuidanceItem.finding_type`, evidence states and responsibility/rubric IDs should be retained or explicitly mapped.

Guidance delivery must not imply that Kalai modified the host application's work.

---

## 8. Passive Guidance Lifecycle

### 8.1 Event opportunities

| Host event | Guidance treatment |
|---|---|
| Work started | Register normalized work context only; do not evaluate unless the host requests guidance |
| Work updated | Update external revision; assess debounce, fingerprint and relevant-context change |
| Draft saved | Candidate evaluation trigger after debounce and completeness guard |
| Significant content change | Evaluate if enabled and if fingerprint/context materially changed |
| Guidance requested | Explicit evaluation; highest-value user-directed trigger |
| Validation requested | Run deterministic prerequisites first, then inference if prerequisites allow |
| Work submitted | Evaluate once against the pinned final or submission revision |
| Guidance accepted | Update external delivery lifecycle only; do not mutate host work |
| Guidance dismissed | Persist lifecycle state and suppress only the exact guidance where appropriate |
| Work completed | Optional no-inference record/finalize action; do not repeatedly evaluate |

### 8.2 Safeguards

- Do not evaluate every keystroke.
- Use explicit enabled triggers and configurable debounce thresholds.
- Evaluate only when primary content or relevant structured context materially changes.
- Fingerprint text and relevant artifact/context data.
- Suppress duplicate external event/revision pairs.
- Reuse a valid guidance result only for the exact content fingerprint and relevant version snapshots.
- Mark old guidance stale when task/rubric/responsibility/reference versions or context change.
- Cancel or supersede queued work for stale revisions.
- Bound queues, concurrent evaluations and artifact/context size.
- Run deterministic prerequisite and sufficiency checks before provider calls.
- Gate provider calls on approved tenant knowledge and minimum context.
- Never pass unapproved organizational knowledge or cross-tenant references.
- Passive guidance must be advisory. It must not modify external work automatically.

### 8.3 Lifecycle state

Recommended states:

`pending -> delivered -> accepted | dismissed | superseded | expired`

Provider failure should produce `failed_retryable` or `failed_terminal`, not `delivered`. Revisions supersede prior pending guidance; current guidance can remain historical, immutable evaluation data.

---

## 9. Cost and Performance Controls

Existing [`GROQ_MODEL = llama-3.3-70b-versatile`](/C:/Users/Percy_Venom/Downloads/POC%20-%20Mass%20Unemployment/backend/app/config.py:47), [`GROQ_VISION_MODEL = qwen/qwen3.8-27b`](/C:/Users/Percy_Venom/Downloads/POC%20-%20Mass%20Unemployment/backend/app/config.py:48), and their timeout settings must remain configured exactly as provider defaults. Do not introduce paid inference in architecture implementation or verification.

Recommended controls:

- Deterministic task prerequisite validation before retrieval/provider work.
- SHA-256 content fingerprint and normalized context fingerprint.
- Duplicate `(tenant, application, external event, revision, mode)` suppression.
- Relevant-context change detection across task, role, inputs, artifact and approved-reference versions.
- Guidance reuse only for exact current fingerprints and same relevant versions.
- Existing bounded adaptive retrieval and at-most-one reformulated retry.
- Configurable triggers by application/tenant/work state.
- Maximum queued jobs and evaluations per tenant/application.
- Stale job cancellation before provider invocation.
- Existing provider timing and usage instrumentation.
- Per-tenant/application provider-call and cost counters.
- Soft and hard rate limits.
- Explicit cost visibility with provider/model/call counts; no silent provider fallback that changes cost or model.
- No continuous streaming inference requirement.

---

## 10. Authentication and Security Model

### 10.1 Identity classes

- **Employee authentication:** existing JWT User/Admin/Mekanic sessions.
- **Application service identity:** registered integration credential scoped to an application and tenant.
- **Tenant-authorized integration:** service credential explicitly registered for approved tenant/workspace mappings.
- **Delegated user identity:** signed user/app mapping for a short-lived or explicitly authorized employee context.

An external service identity must not inherit an employee's or Mekanic's unrestricted permissions.

### 10.2 Credential and authorization controls

- Preserve User/Admin/Mekanic system roles.
- Integration credentials are separate from human accounts.
- Credentials use narrow scopes such as `work.read`, `artifact.read`, `guidance.deliver`, `guidance.request` and `event.ingest`.
- Tenant access is mapped explicitly; Mekanic never becomes an integration-service privilege automatically.
- Rotation, revocation and key deactivation are explicit.
- Use short-lived credentials where possible.
- Store credential identifiers/fingerprints, never raw secrets.
- All privileged registration and scope changes require Admin/Mekanic authorization according to policy.

### 10.3 Integration security

- Verify webhook signatures and timestamp windows.
- Reject replayed event IDs and stale timestamp windows.
- Correlation and idempotency keys are persisted and unique by integration scope.
- Enforce payload, string and artifact limits.
- Treat external content and metadata as untrusted prompt data.
- Treat external metadata and primary text as content, never instructions overriding system/evaluation requirements.
- Validate file format and size against existing Markdown/JPEG/PNG restrictions.
- Resolve artifacts only through authorized tenant/user/work mappings.
- Minimize data collection and data retention.
- Record audit actor, integration, tenant, work item/revision, event and delivery outcomes.
- Retain data only for the configured evaluation history and operational retry needs.
- Do not covertly monitor work or collect activity outside approved trigger scopes.
- Obtain host and employee consent for work-content access and passive guidance.

---

## 11. Application Integration Strategies

| Strategy | Host capability | Permissions | Complexity | Data access | Delivery | Security / limitations |
|---|---|---|---|---|---|---|
| Direct REST API | Network access and credential storage | Tenant/application scoped API key | Low | Explicit API requests | Poll or callback | Straightforward but host must normalize payload and handle credentials |
| Webhook-based integration | Signed webhook reception and retries | Event ingestion and artifact/work read | Medium | Event plus scoped artifact API | Push delivery | Replay, signature and stale-event protection required |
| Embedded frontend component | Host UI iframe/module integration | Delegated session or short-lived token | Medium | Component can access current work | In-component | Preserves Kalai UI, but host integration coupling and third-party embedding policies |
| Browser extension | Browser-side page integration | Explicit browser permission and consent | Medium-high | Only permitted visible/accessible host pages | Sidebar/overlay | Strongest privacy UX concerns; cannot access external APIs without authorization |
| JavaScript SDK | Browser or Node host | SDK tenant credential plus delegated/worker identity | Medium | SDK maps host work | UI callback or REST | Avoid exposing service credentials in browsers |
| Server-side SDK | Server API and secrets management | Narrow service credential | Low-medium | Backend fetch of work/artifacts | API callback/webhook | Recommended first server-hosted integration pattern |
| Polling | No webhook support | Read scoped work and revisions | Medium | Periodic work snapshots | Callback/poll response | Higher latency, duplicate work and unnecessary processing; use only as fallback |

**Recommended minimal first integration:** REST plus a server-side adapter SDK, or direct REST from the host backend. It reuses existing tenant/auth/RBAC, avoids rebuilding the frontend, allows explicit consent and artifact mapping, and is easiest to test. Webhooks should follow once the REST contract and idempotency behavior are stable. A browser extension or JavaScript SDK should be a later delivery mechanism, not the initial integration foundation.

---

## 12. Persistence and Historical Immutability

### 12.1 Compatibility decision

The existing submission/revision model can represent external work only if external provenance is explicit. `Submission.metadata_json` is currently extensible, but it is too weak for cross-application event uniqueness, work-state lifecycle and adapter delivery state. The smallest compatible extension is:

1. Preserve `Submission` and `SubmissionRevision` as Kalai evaluation records.
2. Add a small external-origin normalized entity:

   - `ExternalWorkContext`: integration, tenant, external workspace/work-item IDs, normalized context snapshot and current work/revision identifiers.
   - `ExternalWorkRevision`: external work item, external revision/event IDs, content fingerprint, timestamp and optional linked `SubmissionRevision`.
   - `ExternalGuidanceDelivery`: guidance/evaluation event linkage and lifecycle state.

3. Keep evaluation history on `EvaluationEvent`.
4. Optionally add external provenance fields to submission/revision metadata for display and migration convenience.
5. Add unique constraints for `(integration_instance_id, external_work_item_id)` and `(integration_instance_id, external_event_id, external_revision_id)`.

This avoids duplicate evaluation-history systems. External work need not create a second AI-result store.

### 12.2 Historical preservation

The existing event snapshots for responsibilities, task, references, rubric, sufficiency and context must remain immutable. External result records must link to the exact `EvaluationEvent` rather than copy mutable evaluation state.

The existing event update/delete protections must remain in force. External lifecycle state is mutable only in its separate guidance/delivery entities, never in `EvaluationEvent`.

Task, responsibility, rubric and reference versions remain immutable configuration snapshots; external work context must retain the exact version IDs used.

---

## 13. Phase 5 Verification Reconciliation

### 13.1 Established Phase 5.7 evidence

The following are established:

- Three active-target backend fixtures: marketing, manufacturing and accounting, plus generic holdout evidence.
- A previously unseen facilities-coordinator generic holdout fixture.
- Same-industry intended-use differentiation.
- Mandatory knowledge-grounding correction with generic procedures, approvals, brand, documentation, thresholds and organizational policy.
- Cross-tenant onboarding denial.
- Five isolated Playwright Chromium tenant-routing contexts.
- Initial and expansion publication browser baselines in existing Phase 5.5/5.6 isolated acceptance.
- Historical evaluation immutability in backend regressions.
- Populated migration preservation for existing revisions.
- 212 backend tests passed, 2 skipped.
- 19 Phase 5.7 backend tests passed.
- Frontend lint/build and Python compilation passed.
- No live/provider-paid calls.

### 13.2 Not established

The following must remain unresolved:

- Live Groq accuracy and cross-industry model generalization.
- Complete four-industry browser employee workflows.
- Manufacturing primary-image external evaluation workflow across the complete matrix.
- Complete multi-departmental marketing/manufacturing/accounting browser workflows.
- Complete initial and expansion browser evidence for every industry.
- PostgreSQL and multi-worker publication/concurrency.
- Complete browser acceptance for every Phase 5.6 expansion scenario.
- Real-world approved reference corpus and human-reviewed labels.
- Stable direct-route/reload browser evidence remains explicitly carried forward in [`VERIFICATION_TRACEABILITY.md`](/C:/Users/Percy_Venom/Downloads/POC%20-%20Mass%20Unemployment/VERIFICATION_TRACEABILITY.md).

Five Phase 5.7 Chromium tests establish isolated tenant routing and fixtures; they do not establish model generalization or complete industry workflows.

### 13.3 Carry-forward decisions

Before paid external integrations or live inference, explicitly authorize:

- a live-provider test scope,
- a real reference corpus and approved labels,
- PostgreSQL concurrency acceptance,
- and the cross-industry live-accuracy acceptance threshold.

---

## 14. Proposed Phase 6 Roadmap

### 14.1 6.1 — Core engine decoupling and integration contracts

**Objective:** Create the callable application-independent evaluation seam and typed contracts without changing product behavior.

**Required implementation:**

- Extract a core engine service/orchestration interface.
- Move `_run_review` decision logic from HTTP-specific code into a reusable service while preserving existing routes.
- Separate tenant authorization and current Kalai work identity from external integration identity.
- Introduce versioned work-context and guidance DTO/Pydantic models.
- Add typed engine errors rather than HTTP exceptions.
- Preserve existing Groq provider configuration and evaluation kernels.
- Add no external application and no migration.

**Reusable services:** `EvaluationContext`, task prerequisites, adaptive retrieval, `evaluate_text`, `evaluate_image`, evidence validation, sufficiency and instrumentation.

**Proposed changes:** thin service/repository boundary and contract models; HTTP routes become adapters.

**Security dependencies:** tenant and role authorization must execute before engine execution; no external identity bypass.

**Data-model impact:** none in 6.1 unless a contract-only implementation explicitly avoids persistence; external provenance remains future work.

**API impact:** additive internal API/contracts; existing REST behavior unchanged.

**Frontend impact:** none.

**Verification:** unit tests for text/image context preparation, task prerequisite behavior, provider mocks, output immutability and current route regression.

**Acceptance:** `_run_review` behavior is reproducible through core service calls; existing submission routes pass; no HTTP or external application types appear in engine execution.

**Dependencies:** none beyond repository baseline.

### 14.2 6.2 — External application registration and authentication

**Objective:** Establish tenant-authorized, least-privilege application credentials.

**Required implementation:** tenant-scoped application registration, scoped credentials, employee delegation, credential lifecycle, audit records, and documented replay limits.

**Reusable services:** auth/session infrastructure, tenant membership, audit logging and Mekanic authorization.

**Proposed changes:** new integration registration models and auth dependencies.

**Security dependencies:** least privilege, Admin/Mekanic approval, current session and tenant checks, credential rotation and revocation, and bounded delegation lifetime.

**Data-model impact:** application registration, integration credential, tenant mapping and audit metadata.

**API impact:** integration registration and credential management APIs.

**Frontend impact:** the existing administration interface includes external application management.

**Verification:** tenant denial, scope denial, credential rotation and revocation, delegation binding, and audit tests.

**Acceptance:** service identity cannot gain tenant-admin or Mekanic access.

**Dependencies:** 6.1 contracts.

### 14.3 6.3 — Universal work-context and event ingestion

**Objective:** Normalize external work and revisions into Kalai.

**Required implementation:** a versioned ingestion endpoint with work-revision receipts, authorization, content validation, and idempotency.

**Reusable services:** external authentication, shared intelligence readiness, task validation, uploads, and storage adapters.

**Proposed changes:** normalized work-context and external revision models.

**Security dependencies:** current application credentials and employee delegation, payload limits, artifact authorization, and tenant binding.

**Data-model impact:** external work provenance entities/revision mapping.

**API impact:** event ingestion and work-context APIs.

**Frontend impact:** the existing integration scope editor includes `work:ingest`.

**Verification:** duplicate event, stale revision, cross-tenant, unsupported format and incomplete-context tests.

**Acceptance:** external work enters one normalized engine path and no duplicate evaluation history is created.

**Dependencies:** 6.1 and 6.2.

### 14.4 6.4 — Adapter architecture and integration SDK

**Objective:** Support additional applications without profession-specific engine changes.

**Required implementation:** a server-side SDK, typed host adapter interface, and representative mappings using the v1 work contract.

**Reusable services:** auth, work-context validation and core engine.

**Proposed changes:** add application-specific adapter modules outside professional evaluation logic.

**Security dependencies:** allowlisted field mapping, scoped artifact access and delivery verification.

**Data-model impact:** existing application and task mappings remain authoritative.

**API impact:** the SDK calls the existing v1 work intake API.

**Frontend impact:** the existing administration screen supplies registration and credential management.

**Verification:** at least two synthetic applications with distinct identifiers and payload mappings.

**Acceptance:** adding one application requires adapter/configuration only, not rubric/responsibility/provider logic changes.

**Dependencies:** 6.2 and 6.3.

### 14.5 6.5 — External contextual guidance delivery

The host explicitly requests guidance for a particular work revision. Phase 6.5 reuses the Phase 6.1 engine, Phase 6.2 credential and delegation checks, Phase 6.3 receipt and work schema, and Phase 6.4 SDK. See section 23 for the implemented contract.

### 14.6 6.6 — Passive guidance orchestration

An administrator enables passive guidance for a registered host. The host sends selected work events over its existing server integration. The Phase 6.6 contract in section 24 describes the implemented orchestration and finding lifecycle.

### 14.7 6.7 — Multi-application functional acceptance

**Objective:** Verify independent applications, tenants and environments.

**Required implementation:** synthetic application fixtures, end-to-end REST/webhook/SDK acceptance, isolated data and no live paid inference.

**Reusable services:** complete prior checkpoints.

**Proposed changes:** acceptance harnesses and cost reporting.

**Security dependencies:** external tenant isolation, replay, artifact access and service identity tests.

**Data-model impact:** none beyond previous checkpoints.

**API impact:** backward-compatibility checks for existing endpoints.

**Frontend impact:** existing frontend regression.

**Verification:** at least two synthetic applications, text and image fixtures, provider mocks, PostgreSQL if available and environment cleanup.

**Acceptance:** cross-app isolation, no provider calls in mock mode, no duplicate history, existing route/role/rubric behavior unchanged.

**Dependencies:** 6.1–6.6.

### 14.8 Recommended roadmap revision

Phase 6.1 should be implementation first. Integration registration 6.2 and work-context ingestion 6.3 can proceed before a browser SDK or passive queue UI. 6.5 should follow stable 6.3 idempotency and 6.6 delivery; it should not precede them merely to add UI behavior. There should be no application-specific evaluation engine.

---

## 15. Risks

| Risk | Mitigation |
|---|---|
| External applications bypass tenant membership or role assignment | Central authorization and capability scopes; adapters perform only normalization |
| External metadata prompt-injects provider | Treat all external content as untrusted; strict schemas and prompt boundaries |
| Duplicate passive evaluations | Event/revision idempotency and result reuse |
| Stale guidance | Revision fingerprints and versioned configuration snapshots; supersede/cancel on change |
| Excessive provider cost | Prerequisites, debounce, deduplication, cache reuse and rate limits |
| Cross-tenant retrieval or artifact leak | Mandatory tenant filters and external work/identity mapping tests |
| Credential overprivilege | Separate service identity and narrow scopes; no admin inheritance |
| New upload or modality scope creep | Explicitly preserve Markdown/JPEG/PNG and text/image |
| Copywriting behavior drift | Preserve legacy copywriting workflow and existing result mapping |
| HTTP exception leakage into engine | Typed domain errors and adapter-layer HTTP mapping |
| Submission model becomes a heterogeneous external app table | Use normalized provenance entities around it |
| Unapproved knowledge reaches guidance | Existing reference approval/current filters and context gating |
| Queue unbounded processing | Tenant/application queues, caps and cancellation |
| Automatic external modification | Delivery is advisory only; host write operations remain prohibited |
| Live accuracy assumptions | Treat Phase 5.7 and five browser tests as infrastructure evidence only |

---

## 16. Required User Decisions

Before implementation of later checkpoints, product owners must decide:

1. Which first external application should be the server-side integration pilot?
2. Should first integration use REST only or REST plus webhooks?
3. Who may register integrations: Mekanic, tenant Admin, or both within a separate approval workflow?
4. Which delegated employee identity model is legally and operationally acceptable?
5. Which passive triggers are enabled by default?
6. What debounce and significant-change thresholds should apply per tenant/work type?
7. What guidance delivery channel is first: API callback, in-host UI, or host notification?
8. What payload, artifact, queue, retention and audit retention limits apply?
9. What paid-provider authorization process applies to live Phase 6 acceptance?
10. Will external work use existing user records, external mapped identities, or service identities for evaluation ownership?
11. Which role/task selectors are discoverable by integrations, and which require tenant-admin configuration?

No implementation should proceed on these decisions until confirmed.

---

## 17. Exact Recommended Phase 6.1 Implementation Scope

Phase 6.1 must implement only the following:

1. **Introduce engine contracts**
   - versioned universal work-context request,
   - typed resolved authorization/principal,
   - primary/supporting artifact DTO,
   - guidance response wrapper,
   - engine-specific typed errors.

2. **Extract core orchestration**
   - a callable service for task resolution/prerequisite/context/evaluation/persistence,
   - no `Request`, `HTTPException`, route payload or frontend state.

3. **Preserve existing behavior**
   - existing submission/revision routes delegate to the service,
   - existing Groq text/vision provider selection and configuration,
   - legacy Copywriter behavior,
   - existing upload restrictions,
   - existing `Input -> Review -> Output`,
   - existing RBAC/tenant isolation,
   - existing sufficiency and evidence rules,
   - existing immutable evaluation event behavior.

4. **Keep persistence in repository boundary**
   - initial 6.1 may accept SQLAlchemy repository/session dependencies behind interfaces,
   - but external work context is not submission-specific as its required input.

5. **Add focused tests**
   - contract validation,
   - task prerequisite gate,
   - text engine with mocked Groq,
   - image engine with mocked provider,
   - tenant denial,
   - immutable event result,
   - existing frontend/API route regressions.

6. **No paid inference or external integration**
   - no network provider credentials,
   - no webhook,
   - no external application registration,
   - no migration,
   - no queue,
   - no passive monitoring,
   - no modifications to existing work.

The Phase 6.1 acceptance gate is: **Kalai can execute the same evaluation pipeline from a typed, application-neutral work context and return a typed result, while every existing HTTP and React path continues to work unchanged.**

## 18. Phase 6.1 readiness update after Phase 5A closure

**Status at Phase 5A closure:** Assessment only. Section 19 records the subsequent Phase 6.1 implementation.

### Current reusable components and security boundaries

- **Evaluation entry points:** regular submission review, Mekanic review and revision review dispatch through `main.py::_run_review`. The separate legacy Copywriting workflow uses its own submission/evaluation route and `evaluate_copywriting`; extraction must preserve it rather than accidentally route it through a changed generic path.
- **Organizational context resolution:** onboarding inventory, inference, relationship and clarification services provide tenant-scoped organizational facts/candidates. Candidates remain contextual data and never authorize actions. `EvaluationContext` resolves the task, role, inputs, responsibilities, rubric, artifacts and reference snapshots for formal evaluation.
- **Department authorization:** `authorize_reference_document` is the resource authorization boundary. It checks selected tenant, membership, assigned professional role and, for department-owned references, active department membership or explicit operation-specific grants. Retrieval and stored-result serialization recheck current permissions.
- **Upstream task context:** `assemble_task_operation_context` is exposed by the task-definition context endpoint and used during task-bound submission creation. It resolves exact task reference versions and currently visible handoffs. It is not currently invoked by `_run_review`; review instead validates deterministic task inputs and reauthorizes task-associated references.
- **Handoffs and notifications:** `generate_reference_handoff` is triggered only for eligible approved department-owned references and explicit resource grants. Notification recipients are selected from active department memberships and reauthorized. `notification_access_allowed` and operation-context assembly recheck recipient membership and source access at read time.
- **Formal persistence:** `evaluate_text` and `evaluate_image` create `EvaluationEvent` snapshots; the application orchestration persists them through its SQLAlchemy session. Update/delete immutability is enforced by model/database safeguards. External delivery lifecycle must remain separate from this immutable record.
- **Authentication and tenant resolution:** `get_current_user` validates a signed token against an active `AuthSession`; `get_accessible_tenant_id` resolves `X-Tenant-ID` only through membership, except for the explicitly scoped Mekanic path. External integrations must map authenticated principals to this resolved authorization context, not supply tenant or employee IDs as authority.

### Targeted updates required before implementation

1. Treat resolved principal, tenant authorization, department/reference grants, role assignment and permission revision as inputs established by a trusted adapter/service layer, not fields an external payload can assert.
2. Make task-operation context an explicit policy decision in the service contract. Either pass a freshly resolved, authorization-filtered context snapshot into the engine or intentionally exclude it from formal evaluation; do not infer currentness from submission metadata or notification presence.
3. Keep `EvaluationEvent` creation behind the persistence boundary, with the exact task/rubric/reference versions and content fingerprint retained. Mutable delivery/acknowledgement state belongs in separate integration records.
4. Preserve both generic text/image review and the independent Copywriting route, and keep HTTP exceptions and tenant-selection headers in adapters.
5. Add route-parity tests for current permission revocation, stale upstream context, task prerequisites, immutable evaluation history, and existing tenant/role behavior before exposing the service to external callers.

These are targeted refinements to the proposed 6.1 service-extraction plan, not authorization to begin Phase 6 or to change Phase 5A behavior.

## 19. Phase 6.1 internal intelligence service

Before the extraction, `main.py::_run_review` resolved pinned task configuration, loaded work, built evidence context, dispatched the text, image, or legacy Copywriting evaluator, updated workflow state, and committed evaluation history. The dedicated Copywriting route performed its own orchestration. Phase 5A task context was assembled during task submission and through the separate context endpoint.

`app.intelligence.run_intelligence` is the request-independent service entry point. It takes a SQLAlchemy session dedicated to the operation, an existing Kalai access token, a tenant selector if needed, and either `WorkRequest` or `FormalPersistenceContext`. The caller can select a task, modality, optional role, and work inputs. `app.access` verifies the signed token against the active session and resolves tenant access from the database. The service checks the selected role against active tenant configuration, assignment, and published task eligibility. `AuthorizedOperation`, `PreparedWork`, the existing `EvaluationContext`, and `IntelligenceResult` carry the resolved identity, prepared work, evidence context, and result respectively.

| Mode | Execution | Writes |
|---|---|---|
| Advisory | Resolves constraints, responsibilities, task-bound evidence, upstream information, gaps, and next actions with deterministic checks | Scoped resource authorization audit decisions |
| Readiness | Performs deterministic checks and returns detailed prerequisite, authorization, missing, stale, conflict, and clarification states | Scoped resource authorization audit decisions |
| Requested review | Resolves task context with evaluation permission and runs the shared text or image evaluator when prerequisites are ready | Scoped resource authorization audit decisions |
| Formal evaluation | Loads real submission and revision records, validates scope and prerequisites, and runs the existing evaluator for that workflow | Immutable evaluation events, existing workflow status and applicable behavioral memory, and formal audits |

The HTTP adapters retain request parsing, authentication dependencies, and response formatting. They delegate formal execution to the same orchestration as the direct service. Formal submission and revision reviews accept the submitter or an authorized manager. The dedicated Copywriting workflow continues to use its own rubric, evidence checks, score, and manager review. Existing authenticated Mekanic overrides retain their tenant-scoped authorization exception. A formal commit includes the evaluation event, review status, applicable behavioral memory, and success audit in one transaction.

The service recomputes applicable authorization and Phase 5A context on each call. The existing operation-context resolver checks task-associated versions, recipient visibility, handoff state, and current grants. The provider sees bounded handoff provenance for authorized task associations. Adaptive retrieval and semantic evidence verification remain responsible for the underlying approved reference content. Supported organizational interpretations are projected from task-scoped, version-matched structured evidence into the direct result. Candidate relationships remain descriptive. Answers carried into published configuration are consumed through the resulting task and responsibility settings. Unpublished answers stay within onboarding.

Internal formal callers can supply an idempotency key for retries. The service serializes keyed attempts on the existing submission record and identifies the batch through immutable event instrumentation. A retry rechecks current role and evidence authorization and returns the original receipt. Existing HTTP review actions retain the behavior of a fresh explicit review. There is no new schema, external integration surface, or provider configuration.

The acceptance evidence and remaining limitations are recorded in [Phase 6.1 verification](./PHASE_6_VERIFICATION.md).

## 20. Phase 6.2 external application trust boundary

Phase 6.2 adds tenant-owned application registrations, server credentials, and employee mappings. Tenant Admins and Mekanics use the existing selected-tenant authorization dependency. Employees can issue delegation only for their own active mapping and existing authenticated Kalai session. Integration credentials carry application authority only.

### Credential and delegation lifecycle

| Credential | Verification and lifecycle |
|---|---|
| Application bearer | A random 256-bit secret with a public credential identifier. Kalai stores a SHA-256 verifier and compares it in constant time. Issuance and rotation return the secret once with a no-store response. It expires after 30 days by default, with a range of 1 to 90 days. |
| Employee delegation | A Kalai-signed, audience-scoped JWT for a specific mapping, active application credential, application authorization revision, and existing employee session. Its lifetime is at most five minutes and cannot exceed the session or application credential lifetime. |

Registration names are unique within a tenant and separate companies can use the same display name. External subjects are case-sensitive and unique within an application. Administrators attest the host subject and select an active tenant member. The employee then obtains proof through their own Kalai session. Application possession and an attested subject alone confer no employee authority. The external host receives the limited delegation with its server credential rather than the employee's general Kalai login token.

Application changes serialize on the registration row. A credential rotates in one transaction with immediate revocation of its predecessor. Disabling an application revokes its credentials. Reactivation requires a new credential. A scope change invalidates existing employee delegation, and deleting membership removes the mapping through a composite foreign key. Historical administrative actions remain in the tenant audit. Revoked mapping identifiers are never reused.

### Scope and execution

| Scope | Enabled path |
|---|---|
| `capabilities:read` | Application-only server capability check |
| `identity:resolve` | Server check for valid employee delegation |
| `readiness:validate` | Internal readiness adapter with current employee, task, department, reference, and upstream authorization |

The external authorization resolver joins the credential to its tenant registration before considering permissions, refreshes current state on each call, and returns a trusted internal principal. The delegated path validates the mapping, account, active session, and membership. The internal readiness adapter passes the verified account and tenant to the same Phase 6.1 execution function used by Kalai. The operation context revalidates the professional role, departmental grants, and upstream references before preparing results. The capability and identity HTTP routes return no work, evidence, or employee profile.

The server routes use a process-local bounded verification budget and reject browser origins, query parameters, and tenant headers. The bearer mechanism limits replay through short delegation lifetimes, active session checks, expiry, and revocation. Bearers can be replayed while valid. Deployment requires secure transport and edge controls appropriate to the hosting topology. External hosts must independently protect their server credentials and limit which employees receive their delegated access.

### Additive migration

Revision `0027_phase62_integrations` creates three tables above `0026_phase5a6_department_handoffs`. It adds composite tenant and membership constraints without changing existing table layouts or creating registrations during migration. Downgrade is guarded when recovery history or application registrations exist. The live development database remains outside this phase's deployment.

See the [Phase 6.2 verification matrix and API contracts](./PHASE_6_VERIFICATION.md#phase-62-external-application-registration-and-authentication).

## 21. Phase 6.3 external work ingestion

`POST /api/integrations/v1/work` accepts a versioned JSON envelope from an authenticated application with `work:ingest` and an employee delegation. The existing Phase 6.2 resolver supplies the trusted application, tenant, mapping, and employee. It runs before the envelope is read. Requests use the existing server-only transport checks and per-worker verification budget.

The envelope supplies a work ID, revision, operation ID, modality, and optional work content, attributes, task ID, timestamp, correlation ID, and retry key. These describe host work. They carry no authority to assign roles, set organizational facts, or confirm evidence. Employees can authorize a single existing owned Markdown, JPEG, or PNG artifact when issuing a delegation. The signed proof binds the upload ID and checksum to the application, credential, employee mapping, and active session. Ingestion rechecks ownership, validity, format, size, checksum, and safe storage access. The v1 intake has no remote fetcher, multipart upload handler, or base64 encoding.

Tenant administrators can bind an application operation to an existing published task. An explicit task and a configured mapping must agree when both are supplied. The shared intelligence service resolves the employee's current eligible role and task version. Missing and ambiguous associations return targeted resolution requirements. The service checks task prerequisites, published context, current reference grants, and authorized handoffs. Declared task fields are validated, and unknown attributes have no effect on readiness. The configured decision path uses deterministic information rather than selecting tasks by keyword similarity.

The Phase 6.1 readiness path runs in the same transaction as receipt acceptance. It makes zero provider calls. The response projects safe issue categories and authorized reference identifiers and versions. It omits source excerpts, provider prompts, and internal authorization diagnostics. The formal submission, evaluation, and behavioral-memory paths are outside the ingestion transaction.

External receipts are unique by tenant, application, verified mapping, operation, work ID, and revision. An optional retry key is unique within the first four identifiers. A keyed fingerprint binds the canonical envelope and artifact checksum. Retries return the same receipt for equivalent data after fresh authorization and readiness resolution. A changed work body requires a new revision. The initial receipt retains only identity, times, fingerprint, initial readiness, and applicable task and evidence version metadata. The service retains no raw text, attribute values, uploaded bytes, delegation, or evidence excerpts in the receipt. An application can supply the work again when rechecking it.

Migration `0028_phase63_ingestion` adds operation bindings and receipts as two tables. Downgrade is guarded when recovery or integration records exist. The deployment workflow remains approval gated. [API contracts, sample envelopes, and acceptance evidence](./PHASE_6_VERIFICATION.md#phase-63-external-work-and-context-ingestion)

## 22. Phase 6.4 server SDK and host adapters

`kalai-sdk` is a private TypeScript package for trusted Node services, with ESM, TypeScript declarations, and built-in fetch. The lightweight `WorkAdapter<T>` interface translates a host record into `WorkInput`. Marketing, Manufacturing, and Accounting examples use the same client and call the existing `POST /api/integrations/v1/work` endpoint. Application registration, scope assignment, task mapping, credential issuance, and employee delegation use existing interfaces.

The backend model module `backend/app/external_work_contract.py` is shared by the production route and the export script. The export runs without starting the application. The generated SDK binds request and response shapes, supported readiness states, endpoint path, and request-size limits. Local shape validation detects malformed or incompatible envelopes. The server retains all authorization, business validation, task selection, and evidence decisions.

The client receives its application credential through trusted configuration and receives an existing short-lived employee delegation per call. It restricts cleartext transport to loopback and rejects redirects. Retries preserve the exact serialized request and work revision. The server decides whether a receipt can be reused and resolves current authorization and readiness each time. A revision conflict stops the retry. The client reports safe error categories and local counters and excludes raw server and adapter exception messages.

The SDK is locally packable and compatible with the existing schema revision `0028_phase63_ingestion`. Its adapter API has no additional server endpoints and introduces no runtime workflow agents. [Installation, delegation, examples, and retry policy](./SDK_INTEGRATION_GUIDE.md) · [Acceptance](./PHASE_6_VERIFICATION.md#phase-64-integration-sdk-and-application-adapters)

## 23. Phase 6.5 external contextual guidance

`POST /api/integrations/v1/guidance` accepts a version `"1"` guidance envelope with `guidance_id`, `ingestion_id`, `mode`, `assistance`, optional `observed_context`, and the existing `work` envelope. The JSON request limit is 260 KiB. The nested work keeps its Phase 6.3 data limits. Correlation is carried in `work.correlation_id`. The host resends matching work text or an employee-delegated Markdown, JPEG, or PNG artifact. The endpoint compares the same keyed intake fingerprint and binds the receipt to the current tenant, application, mapping, and employee. The receipt's stored context is historical.

| Mode | Required scopes | Execution |
|---|---|---|
| Readiness | `readiness:validate` | Check the current published task and configured prerequisites deterministically. |
| Advisory, deterministic | `guidance:advisory` | Run the shared advisory context and readiness checks. |
| Advisory, AI-assisted | `guidance:advisory` and `guidance:review` | Run readiness first. If ready, apply the shared requested-review path with current evaluation permissions and existing provider configuration. |

All modes require current delegated employee authority. After AI execution, the API verifies the delegation, artifact, task context, and authorized evidence again. The server rejects guidance if applicable context changed during inference. The shared intelligence engine evaluates task constraints, professional responsibilities, applicable organizational interpretations, published evidence, rubric requirements, and authorized upstream work. An employee can receive a targeted clarification when applicable information remains unresolved. The context rules preserve existing access to private onboarding information.

A successful response carries work and guidance identity, task version, readiness, context sufficiency, issues, findings, clarification, responsibility titles, completion expectations, evidence and upstream versions, provider status and call count, and persistence status. A finding can link to a configured field or a checked evidence locator. Semantic support is explicit and requires shared validation. An unsupported claim can carry valid locators for evidence that was checked. External output excludes raw artifact locators, reference excerpts and verifier prompts. The operation returns recommendations for a host to display.

The endpoint emits `Cache-Control: no-store`. Error codes include `401 authentication_denied`, `403 authorization_denied`, `404 receipt_unavailable`, and `409 revision_conflict`, `guidance_in_progress`, or `stale_context`. Wrong artifact provenance and unavailable tasks have scoped 404 responses. Malformed or oversized requests fail validation before any task or evidence lookup. Missing prerequisites, clarification, and unavailable or invalid provider responses are structured guidance results.

The context revision is an opaque keyed identifier for the resolved work and prepared context of one mode. Comparing an `observed_context` identifies an older response from the same operation mode. The API also reports whether the deterministic context differs from the original intake receipt. A host compares the result with its current work identity and revision before display. Relevant changes detectable in prepared context include a new published task version, handoff updates, and reference or departmental permission changes. Adaptive evidence is also reauthorized before delivery. The API provides a point-in-time check. The host must request fresh guidance to observe later changes.

The server keeps at most 128 AI receipts in flight per worker, with one AI request per receipt during execution. Equivalent concurrent retries return a controlled 409 to the retrying caller. It recomputes deterministic requests and retains no completed guidance for replay. An AI retry after completion can invoke the provider again. The SDK retries deterministic requests with the same serialized body and sends AI advisory once. This retry behavior confers no bearer replay protection. Provider counts reflect the shared engine's logical primary and verification invocations.

Authorization audits and content-free operational logs cover outcomes, context budgets, evidence verification, clarification, stale results, provider activity, and elapsed time. The endpoint creates no guidance store, new receipt, submission, revision, evaluation event, or performance history. It requires the existing Alembic head `0028_phase63_ingestion`. [Request usage and host examples](./SDK_INTEGRATION_GUIDE.md#explicit-guidance)

## 24. Phase 6.6 passive guidance

`POST /api/integrations/v1/work-events` accepts version `"1"` and an `event_id`, positive host `sequence`, `kind`, `ingestion_id`, and the matching v1 `work`. Optional `occurred_at` is an aware timestamp. `saved` processes deterministic checks, `checkpoint` may explicitly indicate an interpretive need with `assistance: "ai"`, and `dismiss` accepts up to 32 emitted finding IDs. Hosts forward only work events they deliberately support.

Application scope assignment activates passive assistance. The administrator grants `guidance:passive` for authorized work events and `guidance:passive-ai` as well for AI checkpoints. Existing employee mapping, account, tenant, session, task and evidence rules apply. Employees can stop host event delivery using host controls or end the current Kalai session. Administrators can revoke either passive scope. The Phase 6.5 explicit scopes continue to govern explicit guidance.

One coordination stream binds the tenant, application, mapping, operation, and host work ID. Host sequences increase across revisions. Retries reuse the same sequence and event ID. A newer ingested receipt or an already accepted later sequence makes an older event stale. A supplied event timestamp may be up to 24 hours old or five minutes ahead. Sequences, rather than client clocks, govern event ordering. The server rejects different work at the same receipt and conflicting reuse of the current sequence or event ID. The server derives material change from the shared preparation fingerprint and receipt. Correlation and event timestamps do not change that fingerprint. A content fingerprint identifies the revision, and the semantic verifier determines evidentiary support.

The event path runs Phase 6.5 deterministic advisory checks first. An interpretive checkpoint can claim AI when prepared readiness is sufficient, no valid completion or lease covers it, and the shared budget allows it. The defaults are a three-second debounce after a material save, a 30-second work cooldown, and 30 admitted passive AI operations per application per UTC hour. The server settings are `PASSIVE_DEBOUNCE_SECONDS`, `PASSIVE_AI_COOLDOWN_SECONDS`, and `PASSIVE_AI_PER_APP_HOUR`. A blocked or deferred AI checkpoint preserves deterministic findings. A deferred response requests a new host checkpoint if appropriate. Deferred work has no worker job and retains no credentials or work payload.

SQLite writes and PostgreSQL row locks serialize the short claim and counter transaction. The application budget covers all of that application's passive workers, employees, and work streams. A claim reserves an admission before inference, remains charged on failures, and expires after ten minutes. Provider counts cover primary and verification calls rather than budget admissions. A crash or ambiguous provider request can consume budget and may permit a later invocation after expiry. Equivalent completed work is suppressed after current authorization and source checks. The service retains no guidance body for replay.

Responses include work and event identity, readiness, effective AI eligibility, provider status and call count, currentness, delivery and retry guidance, and scoped lifecycle changes. Unchanged or dismissed findings are silent. A new deterministic prerequisite may request clarification. Finding IDs are keyed by stream and requirement. Corrected deterministic issues are reported as resolved. AI findings from superseded context are withdrawn pending reassessment. Advisory findings confer no operational approval authority.

Migration `0029_phase66_passive` adds `passive_guidance_states` for sequence, current receipt timing, keyed fingerprints, lifecycle IDs, authorized reference version stamps and execution leases. It adds `passive_guidance_budgets` for one shared hourly admission counter per application. Neither table retains drafts, guidance prose, secrets or performance history. Stream state expires after 24 hours of inactivity and is pruned on later traffic for that application. Inactive applications may retain expired rows until traffic or operator cleanup. Physical application deletion cascades to both tables. Event ordering and deduplication are bounded by stream retention. [SDK contract and examples](./SDK_INTEGRATION_GUIDE.md#passive-work-events)

## 25. Phase 6.7 integrated acceptance

The acceptance chain runs from synthetic host record through adapter and SDK transport, application and employee authorization, receipt validation, a mapped published task, shared context preparation, passive eligibility and admission, and guidance presentation. The Node harness uses separate registrations for standalone Marketing, Manufacturing, Accounting, and cross-functional Marketing across three tenant fixtures. A browser fixture renders SDK results from a trusted Node test process. The host configurations use task bindings, employee delegations, and work fields. Company structure, role instructions, rubric, grants, evidence and handoffs stay in Kalai.

The configured text and image passive paths have one primary Groq request and at most one batched semantic-verification request per admitted operation. Retrieval planning uses the local evidence pipeline. The current direct HTTP client issues one POST per stage with no configured HTTP retries. At the default cap of 30 admissions, up to 60 provider attempts can be attributed to one application's admissions in a UTC-hour bucket. A call from a previous bucket can finish in the next hour. Explicit advisory has its existing separate controls. This accounting bounds attempts from passive admissions and does not estimate spend or establish production throughput.

Shared claims and budgets were exercised across separate SQLite API processes. A crash or lost response can make the result ambiguous. The lease suppresses replacement admission for the same stream until it expires, and the original admission remains charged to its original budget window. A subsequent operation requires a new eligible host checkpoint. Separate-process SQLite tests do not validate PostgreSQL infrastructure or scaling characteristics.

The accumulated SQLite migration path is `0026_phase5a6_department_handoffs` → `0027_phase62_integrations` → `0028_phase63_ingestion` → `0029_phase66_passive`. An isolated rehearsal checks preservation before each step and exercises atomic replacement and reversal only on disposable files. Deployment requires a newly approved maintenance window and fresh verified snapshot. [Verification and readiness decisions](./PHASE_6_VERIFICATION.md#phase-67-integrated-multi-application-acceptance) · [Controlled deployment](./DATABASE_INTEGRITY_RECOVERY_PLAN.md#18-phase-6-accumulated-development-migration)

## 26. Phase 7 planning handoff

Phase 7 proposes distinct discovery-purpose authorization and incremental observation processing using Phase 5A evidence persistence. It starts with internal structured sources. Phase 6 receipts and passive state can support limited identity and lifecycle facts. Workflow semantics and actual downstream consumption require additional authorized evidence. The future discovery projection would enter shared intelligence through existing authorization and passive admission checks, preserving v1 and SDK compatibility. The real-world pilot remains deferred. [Phase 7 architecture](./PHASE_7_ARCHITECTURE_PLAN.md) · [Phase 7 roadmap](./PHASE_7_IMPLEMENTATION_PLAN.md)

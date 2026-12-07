# Organizational Collaboration Plan

**Status:** Architecture and product-requirements revision for review. No database migration, application logic, onboarding activation, workflow implementation, external integration, or provider call is included.

## 1. Revised target demographic

Active Kalai targeting is restricted to:

- marketing agencies and marketing departments;
- manufacturing companies and manufacturing departments;
- accounting firms and accounting departments.

Software companies are not an active target demographic. Existing software-company fixtures and verification evidence are historical regression evidence only. They must not be presented as future acceptance requirements or active onboarding examples. Generic professional-role, task, retrieval, evaluation, upload, and API infrastructure remains profession-independent and reusable.

## 2. Repository-grounded current architecture assessment

| Capability | Assessment | Repository evidence |
|---|---|---|
| Tenant isolation | Implemented | Tenant-scoped references, submissions, files, rubrics, audit logs, and memberships; resource queries require selected tenant authorization. |
| Tenant membership | Implemented | `Tenant`, `Membership`, and `TenantInvitation` preserve tenant and system-role separation. |
| Multiple system-tenant memberships | Implemented | A user can hold membership in authorized tenants; Mekanic may select tenant scope explicitly. |
| Multiple professional roles per employee | Implemented | `Membership.subroles` is a list of professional role IDs. |
| Dynamic professional roles | Implemented | Tenant and global role definitions, tenant enablement, versioned responsibilities, role assignment APIs and UI. |
| Tenant departments | Missing | No department entity or tenant/department association is persisted. |
| Multiple departments per employee | Missing | Memberships do not associate an employee with departments. |
| Professional roles associated with departments | Missing | Roles are tenant-owned or global; no department FK or assignment. |
| Tasks associated with departments | Missing | Task definitions do not contain a department association. |
| Work item distinct from submission | Partially implemented | `Submission` and `SubmissionRevision` are work records, but they are evaluation-centric and lack generic work ownership, department, participation, and state contracts. |
| Task prerequisites | Implemented for task-input/readiness checks | JSON prerequisites validate fields, allowed values, required artifacts and associated references. They are not cross-employee or cross-department work dependencies. |
| Cross-department work dependencies | Missing | No work-item dependency entity, output version, approval state or upstream/downstream authorization model exists. |
| Circular workflow dependency prevention | Requires architectural clarification / partially elsewhere | Proposal publishing has graph cycle checks for proposed entities, but no persisted configurable execution workflow graph exists. |
| Work handoffs | Missing | No handoff contract or immutable handoff record exists. |
| In-application notifications | Missing | Audit logs exist, but no tenant/recipient/event/read/acknowledgement notification entity or delivery lifecycle exists. |
| Department-scoped knowledge | Missing | Retrieval is tenant/role/task/reference scoped; it has no department authorization boundary. |
| Cross-department permissions | Missing | No department membership, collaboration grant, document scope or recipient eligibility model exists. |
| External application mapping | Missing | Existing REST and tenant context are not a registered application/tenant/department identity model. |
| Onboarding departments | Partially implemented | `OnboardingContext.departments` is free-form JSON, and onboarding has `department` scope, but no department records or incremental department memberships exist. |
| Cross-department approval structure | Partially implemented | Free-form onboarding context may describe approval structure; it is not a configured execution authorization model. |
| Organizational inference | Partially implemented | Claims, context versions, clarification sufficiency, proposal provenance and retrieval support evidence accumulation, but no general observation/inference/relationship model exists. |
| Automatic inference before clarification | Missing as a complete workflow | The existing clarifier has fixed baseline requirements and no evidence inventory pass that suppresses already established questions. |
| Targeted retrieval-before-clarification | Partially implemented | Adaptive retrieval and clarification are separate; there is no shared gap-to-evidence-to-question resolution loop. |

## 3. Tenant and department hierarchy

- **Tenant:** the company or organization and the primary security boundary.
- **Department:** a dynamically named organizational function owned by exactly one tenant.
- **Professional role:** tenant-specific or reusable work identity; stable role IDs remain preserved.
- **Responsibility:** structured, versioned expected obligation associated with a role.
- **Task definition:** configurable tenant or template work type with versioned prerequisites.
- **Work item:** a specific configurable instance of work, separate from an evaluation event.
- **Employee:** an authorized tenant `User`; ordinary membership remains distinct from department authorization.

Departments must not be tenants. The department model requires tenant, stable identifier, display name, optional parent, status and timestamps. Department names may repeat across tenants; only tenant-scoped IDs identify a department.

An employee may have associations with multiple departments and roles. Such associations must remain explicit and authorized. Membership in one department must not imply access to every department in the tenant.

## 4. Department membership and authorization

Add the following concepts rather than overloading `Membership.subroles`:

- `DepartmentMembership`: employee, tenant, department, status and authorization version.
- `DepartmentRoleAssignment`: employee/role/department association when role scope differs by department.
- `TaskOwnership`: responsible employee or role for a work item.
- `TaskParticipation`: permitted employee/role access for a work item.
- `DocumentAccessGrant`: tenant-owned document, department, work item or collaboration scope with action and optional expiry.
- `CollaborationPermission`: source department, destination department, allowed output types, work item types and approval state.
- `NotificationRecipientRule`: event, recipient employee/role/department, and authorization source.

The proposed authorization order is:

1. Verify tenant.
2. Verify employee membership in the tenant.
3. Verify department membership if department context exists.
4. Verify role assignment for the requested role/work action.
5. Verify work-item, document or collaboration grant.
6. Revalidate on every notification-link, retrieval and work-item access.

Tenant Admin and Mekanic remain system-level roles. They do not automatically receive department document access or departmental workflow authority. Mekanic cross-tenant tenant operations preserve existing behavior but are not inherited by department grants.

## 5. Work-dependency model

The model must distinguish task prerequisites from inter-work dependencies.

Task prerequisites remain deterministic fields, allowed values, supporting artifacts and required authoritative references on `TaskDefinitionVersion`.

Add a generic work graph:

- `WorkflowDefinition`: tenant-owned, configurable start/end and version.
- `WorkflowStep`: task definition, upstream/downstream department, responsible role/person and required deliverable.
- `WorkDependency`: tenant, upstream work item/output, downstream work item, upstream department, downstream department, required deliverable or information, required completion state, required approval state, exact approved output version, dependency status and blocking/advisory classification.
- `WorkOutput`: immutable versioned work output owned by a tenant/work item and optionally by a department and employee.
- `WorkOutputApproval`: approval status and approving authorized role/person.

Required dependency fields:

- upstream task/work item;
- downstream task/work item;
- upstream/downstream departments;
- required deliverable or information;
- expected completion state;
- approval state when required;
- responsible employee or authorized role;
- exact output version;
- dependency status;
- blocking or advisory classification.

Same-tenant-only foreign keys and application-layer checks enforce tenant isolation. Cross-tenant graph edges are rejected. Workflow configuration checks reject circular graphs. Runtime dependency status must allow arbitrary ordering and must not assume Accounting precedes Marketing.

## 6. Internal handoff contract

A handoff is an immutable event that can refer to multiple authorized recipients but must not duplicate or replace prior output versions.

```yaml
handoff:
  tenant_id: integer
  workflow_instance_id: string
  dependency_id: string
  source_work_item_id: string
  source_department_id: string
  source_employee_id: string | null
  source_role_id: string | null
  output_id: string
  output_version: integer
  completed_state: string
  approval_state: string | null
  handoff_timestamp: ISO8601
  authorized_recipients:
    - employee_id: string
  required_next_action: string
  authorized_output_link: string
  event_id: string
```

Subsequent Accounting updates create a new output version and handoff; they must not silently mutate a previously consumed version. Notifications contain no unauthorized financial or document payload fields.

## 7. Notification architecture

Notifications are tenant-scoped in-app events. A notification references:

- tenant;
- event identifier;
- event type;
- source work item;
- source department;
- authorized recipient;
- workflow dependency;
- output version;
- timestamp;
- read/acknowledgement status;
- authorized action link.

Events include assignment, completion, approval, rejection, deliverable update, dependency satisfied/blocked, information request, revision request, handoff, output supersession and guidance.

Use one unique event/recipient constraint. Revalidate permissions before opening a work item or output. Receipt never grants permanent access. No cross-tenant recipients or third-party integrations are included in the initial design.

## 8. Intelligence-engine integration

Before review, the engine must classify upstream context as:

- missing employee submission information;
- missing authoritative organizational knowledge;
- unfulfilled upstream work dependency;
- existing but unauthorized information;
- outdated upstream information;
- available and authorized applicable output.

The engine receives only approved, authorized output references and exact versions. Operational work output is not automatically organizational policy or authoritative reference knowledge.

The engine must not fabricate values or mark downstream work incorrect solely because an upstream work item is incomplete. The deterministic prerequisite and workflow dependency results must remain separate from sufficiency/evaluation findings.

## 9. External application mappings

Application identity, application instance, tenant identity and department identity are separate entities.

Add explicit mapping records:

- `ExternalApplication`: application identity and capabilities.
- `ApplicationTenantMapping`: application instance to tenant.
- `ApplicationDepartmentMapping`: application function/workspace to department.
- `ExternalIdentityMapping`: external employee/service identity to authorized employee or service principal.
- `ExternalWorkMapping`: external work item/revision to Kalai work item/output.

One application may serve multiple departments and a department may use multiple applications. Cross-application handoffs remain tenant-scoped and explicitly authorized.

## 10. Existing reusable services

Reuse:

- FastAPI auth and membership authorization;
- X-Tenant-ID and Mekanic tenant selection behavior;
- dynamic professional roles and role assignments;
- versioned responsibilities;
- task definitions and task prerequisites;
- approved reference authority;
- adaptive retrieval and evidence validation;
- sufficiency and immutable evaluation events;
- audit logging;
- onboarding clarification, proposal, review, publication and incremental expansion;
- existing Groq, upload and copywriting functionality.

Reuse does not mean exposing `Submission` or `Membership` directly to external applications. Add normalized work/dependency contracts behind adapters.

## 11. Required database changes

Dedicated organizational workflow checkpoint entities:

- Department and department membership.
- Department role assignment.
- Collaboration permission and document access grant.
- Work item and work output/version.
- Work ownership/participation.
- Workflow definition/step.
- Work dependency.
- Output approval.
- Handoff.
- In-app notification and acknowledgement.
- External application and identity mapping.
- Idempotent event/recipient delivery constraints.

Every tenant-owned table needs a `tenant_id` and tenant-safe indexes. Unique constraints must include tenant and relevant identity scope. Preserve `Submission`, `SubmissionRevision`, `EvaluationEvent` and existing immutable history.

No destructive migration may rewrite or delete existing tenants, users, memberships, references, submissions or evaluations.

## 12. Required API changes

Administrative APIs:

- create/update/archive departments;
- department membership and role assignment;
- collaboration permission grants;
- workflow/step/dependency configuration;
- work ownership and participation.

Operational APIs:

- create/update work items and work outputs;
- approve/reject/complete outputs;
- create handoffs;
- list/read tenant-authorized notifications;
- acknowledge/read notifications;
- revalidate work and document access.

External integration APIs should remain additive and resolve employee/application/department mappings through approved tenant registration.

Existing REST and `X-Tenant-ID` behavior remains compatible.

## 13. Required frontend changes

- Department configuration within tenant settings.
- Department assignment and employee multi-role assignment.
- Department-aware task/work configuration.
- Configured workflow/dependency view.
- Work-item owner/participant and handoff view.
- In-app notification list and acknowledgement.
- Authorized budget/output links and exact versions.
- Department and collaboration controls separated from system Admin/Mekanic controls.
- No hardcoded Marketing, Manufacturing or Accounting workflow logic.

## 14. Backward compatibility

- Keep User, Admin and Mekanic roles and existing tenant membership semantics.
- Keep dynamic professional role IDs and existing subrole assignments.
- Keep legacy Copywriter behavior and the Input → Review → Output workflow.
- Standalone tasks remain valid without department/workflow fields.
- Existing submissions remain evaluation records and gain optional organizational provenance.
- Existing task prerequisites remain supported and are not reinterpreted as work dependencies.
- No existing tenant is converted into a department.
- No existing software-company historical record is deleted or rewritten.

## 15. Security risks

- Department names or role names colliding across tenants must not create shared access.
- Notification queries must always filter tenant and recipient authorization.
- Output version IDs must be tenant-bound.
- Cross-department grants must be deny-by-default and narrowly scoped.
- Mekanic privileges must not leak into ordinary department notifications or document access.
- Retrieval and cache keys must include department authorization context where department restrictions apply.
- External application credentials must not inherit employee or Mekanic privileges.
- Handoff and notification payloads must not expose unauthorized data.
- Replay, duplicate events and stale or superseded versions require explicit handling.
- Circular dependencies and cross-tenant edges must be rejected at configuration and mutation boundaries.

## 16. Migration considerations

Create departments incrementally and keep department fields nullable for legacy standalone work.

For existing memberships:

- do not infer department membership automatically;
- do not infer department-role associations;
- do not infer workflow dependencies;
- preserve role assignments and tenant memberships;
- require authorized review before activating AI-generated departmental structures.

Each migration should be reversible, tenant-safe and tested against populated historical data. No destructive or paid-inference verification is required.

## 17. Acceptance scenarios

Active scenarios:

- A: standalone marketing agency.
- B: standalone manufacturing company.
- C: standalone accounting firm.
- D: multi-departmental Company A.
- E: multi-departmental Company B.

For D and E, configure comparable department and role names independently.

For each multi-departmental company:

1. Accounting prepares a budget.
2. Accounting completes approval.
3. Marketing receives one authorized notification.
4. Marketing accesses the applicable approved version.
5. Marketing uses it as a configurable work dependency.
6. Marketing completes its task.
7. Historical output and dependency versions remain unchanged.

Additional required checks:

- Company A cannot receive or access Company B events or budgets.
- Same department names and role names remain isolated.
- Cross-tenant dependencies are rejected.
- Unauthorized employees receive no budget details.
- Authorized recipients receive the handoff.
- Incomplete upstream work is not classified as incorrect downstream work.
- Duplicate event/recipient pairs create no duplicate notification.
- Superseding an output creates an explicit new version/handoff.
- At least one Manufacturing-to-Marketing or Marketing-to-Manufacturing handoff uses the same generic mechanism.

## 18. Required product decisions

Before implementation, approve:

- department ownership and parent-department representation;
- whether one role assignment may span multiple departments;
- collaboration grant granularity;
- output approval model;
- workflow-instance versus reusable workflow-definition scope;
- notification acknowledgement semantics;
- external application identity and credential ownership;
- document output visibility policy;
- retention and audit policy for handoffs and notifications.

## 19. Proposed implementation sequence

### Phase 6 scope — integration seam only

- optional organizational associations in the work-context contract;
- external application and department mapping types;
- tenant and employee/role resolution;
- authorized upstream output-version references;
- no workflow execution engine;
- no notification UI or persistence;
- no department model implementation.

### Dedicated organizational workflow checkpoint

- department and membership models;
- department/role/task associations;
- work-item/output/dependency models;
- authorization grants;
- acyclic workflow validation;
- handoff and notification persistence;
- upstream-context resolution;
- department-aware APIs/UI;
- acceptance scenarios.

## 20. Organizational inference extension

Inference is a prerequisite understanding capability, not authorization or workflow discovery.

The application must inventory and compare existing tenant evidence before asking localized questions. It must reuse:

- `OnboardingClaim`;
- `OnboardingContextVersion`;
- clarification answers and sufficiency;
- configuration proposals and review decisions;
- approved references;
- adaptive retrieval;
- professional roles and responsibilities;
- task definitions and submissions;
- evaluation history;
- audit and future authorized work/handoff records.

Observed facts, inferred relationships, confirmed facts, unresolved relationships, conflicts and authorized operational configuration must remain separate. Inferential entities and candidate relationships remain DRAFT until authorized review/publication.

Chronological sequence alone is not a workflow dependency. Repeated work relationships are candidates for investigation, not confirmed causation or access grants.

See [ORGANIZATIONAL_INFERENCE_PLAN.md](ORGANIZATIONAL_INFERENCE_PLAN.md) for the evidence inventory, sufficiency, retrieval-before-clarification, relationship representation and staged implementation sequence.

This checkpoint must remain separate from Phase 6.1 to avoid expanding it into a complete workflow-management implementation.


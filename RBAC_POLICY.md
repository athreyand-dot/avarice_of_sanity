# Kalai Authoritative RBAC Policy

## Permission matrix

| Capability | User | Admin | Mekanic |
|---|---|---|---|
| View authorized tenant references | Yes | Yes | Yes |
| Read a department-owned reference | Owning department or explicit `read` grant, with assigned professional role | Same resource check; Admin status alone does not bypass it | Same resource check; Mekanic status alone does not bypass it |
| Retrieve or evaluate a department-owned reference | Owning department or explicit operation grant, with assigned professional role | Same resource check; Admin status alone does not bypass it | Same resource check; Mekanic status alone does not bypass it |
| Create or edit tenant references | No | Yes | Yes |
| Approve or archive references | No | Yes | Yes |
| Create, edit, or delete references in global scope | No | No | No |
| Request a pending tenant reference upload | No | Yes | Yes |
| Manage tenant rubrics | No | Yes | Yes |
| View active responsibilities for assigned professional roles | Yes | Yes | Yes |
| Create, edit, or archive tenant responsibilities | No | Yes | Yes |
| View tenant responsibility version history | No | Yes | Yes |
| Manage global responsibility templates | No | No | Yes |
| Switch authorized tenants | Membership-based | Membership-based | Yes |
| Access another tenant without membership | No | No | Yes, only for authorized Mekanic tenant/global operations |
| List references across all tenants | No | No | Only with `scope=global` |
| Manage platform configuration | No | No | Yes |
| Run AI review as Mekanic | No | No | Yes |
| Configure departments, department memberships, and reference grants | No | Yes, within selected tenant | Yes, within explicitly accessible tenant |

## Dashboard navigation

The dashboard groups pages by the minimum system role required for access. User pages, including History, are available to all three roles. Admin pages, including Workflow evidence and Rubric settings, are available to Admin and Mekanic. Company provisioning and system role assignment appear under Mekanic.

When adding a protected page, declare it under its minimum role in the frontend route groups. The sidebar and direct URL checks use that declaration. Keep the route group and any page-level controls aligned with the backend's tenant, role, and resource permissions.

## Tenant membership

An ordinary User or Admin must have a `Membership` in the selected tenant. Admin actions are limited to that membership. A Mekanic may select another existing tenant for tenant-scoped operations, but is not promoted to a global scope merely by holding the Mekanic role.

## Organizational scope clarification

- A department is an organizational function within a tenant. It is not a separate tenant.
- Department membership, professional-role assignment, task ownership, task participation and document access are separate authorization concepts.
- Departments, memberships and resource grants are tenant-owned. A parent department is descriptive metadata; department membership and access do not inherit through the hierarchy.
- A matching department name or professional-role name in another tenant creates no shared authorization.
- Department-owned references are default-deny outside their owning department. Cross-department access requires an explicit resource-specific grant for the requested operation (`read`, `retrieve`, or `evaluate`) and, where configured, a matching assigned professional role.
- Membership in multiple departments grants access only to resources owned by those departments, subject to professional-role restrictions.
- Tenant membership alone does not authorize cross-department access. Permission revocation is effective on subsequent requests and advances the permission revision.
- User, Admin and Mekanic remain system roles. Department membership and departmental roles must not replace or implicitly extend them.
- Existing Mekanic global listing remains available for legacy unscoped references; it does not bypass department authorization for department-owned references.

## Organizational inference

- Organizational inference uses tenant-scoped authorized evidence only.
- Observed facts, inferred relationships, confirmed facts and conflicts must not be interpreted as permission grants.
- Inferred department membership, role assignment, approval authority or document access does not change RBAC.
- Candidate inferences may be used for low-risk contextual understanding only.
- Active role assignments, access, notifications and workflows require existing authorization or an authorized review/publication step.
- Tenant identity and resource authorization come from server-side authentication and membership/permission checks, never from inferred document or employee content.

## Operational scopes

- `tenant` is the default scope. Tenant-specific reference and rubric listings are filtered by the selected tenant.
- `global` is Mekanic-only and requires `scope=global` on reference listing. It never applies to AI review: reviews use the submission tenant.
- Global reference listing is read-only. Department-owned references remain protected by current resource authorization even in global listing. Create, upload-request, update, and delete operations reject `scope=global` at the API boundary and require tenant scope.
- Responsibility reads for Users require assignment to the professional role in the selected tenant; archived records and version history are manager-only.
- Admin and Mekanic tenant responsibility changes are scoped to the selected tenant. Mekanic alone may mutate global responsibility templates.
- Tenant responsibility records copied from global templates are independent. Template edits do not silently overwrite tenant versions.
- Supporting responsibility references must be approved, current, and owned by the same tenant; global templates cannot attach tenant documents.
- Missing or invalid tenant context must fail safely. The API must not infer global scope as a fallback.

## Audit and recovery provenance

- Audit-log reads require Admin or Mekanic authorization and are filtered to the selected accessible tenant. Mekanic must select an existing tenant; Mekanic tenant access is not a global all-tenants audit listing capability.
- Audit rows whose live tenant FK is unresolved (`tenant_id IS NULL`) are not returned by tenant-scoped audit APIs. Historical actor/tenant ID snapshots are provenance only; they are not authorization inputs, are not exposed by the audit response, and must never be resolved through live tenant/user lookup because numeric IDs may later be reused.
- Archived orphan rubric versions and criteria, recovery-run metadata, and recovery-item provenance are internal preservation records. They are not active rubric configuration and must not be exposed through tenant rubric APIs or used to select a tenant, restore a parent, or grant access.

## External application authority

| Capability | User | Admin | Mekanic |
|---|---|---|---|
| List, register, edit, enable, or disable external applications | No | Selected member tenant | Explicitly accessible selected tenant |
| Grant integration scopes and issue, rotate, or revoke credentials | No | Selected member tenant | Explicitly accessible selected tenant |
| Create or revoke employee mappings | No | Selected member tenant | Explicitly accessible selected tenant |
| Bind an external operation to a published tenant task | No | Selected member tenant | Explicitly accessible selected tenant |
| Issue employee delegation | Own active mapping, membership, and session | Same own-identity rule | Same own-identity rule |
| Authenticate as an application | Application credential and current scope | Application credential and current scope | Application credential and current scope |

- Application authentication grants the registered application's explicit capabilities. It carries no tenant-administration or employee authority.
- A current, administrator-attested mapping and an employee-issued session-bound delegation are required for employee access. The chosen tenant comes from the registration. Mapping never assigns membership, professional roles, departmental permissions, or approval authority.
- The internal readiness adapter checks current task and departmental permissions through the same service as existing Kalai callers. Application scope cannot override those decisions.
- Integration lifecycle audits are tenant scoped. Authentication denials without verified registration identity carry no tenant or credential identifier. Audit metadata excludes raw credentials, delegations, and external subject values.
- External work ingestion requires `work:ingest` and a current employee delegation. The app's bound tenant comes from credential verification. Task eligibility, role, departments, references, and upstream permissions remain decisions of the shared Kalai service.
- The employee can authorize a specific owned upload through an application-bound delegation. Ingestion rechecks the signed file identity and checksum and current storage access. Supplied work attributes are data and confer no permission.
- Receipt retries authorize the request and recompute readiness. Historical receipt metadata cannot establish present access.
- The SDK runs in a trusted server environment with the application credential. Each call supplies a current employee delegation. A host adapter translates work data and carries no authority to select a tenant, grant a role, approve evidence, or override Kalai authorization.
- External guidance requires `readiness:validate` for readiness or `guidance:advisory` for advisory. AI-assisted advisory requires both `guidance:advisory` and `guidance:review`. Intake scope alone does not authorize guidance.
- Guidance checks that the receipt belongs to the authenticated application, employee mapping, and tenant, and verifies the resupplied work fingerprint. Signed artifact identity, storage integrity, current task eligibility, and department grants are checked again. AI responses also recheck the delegation and authorized evidence after provider work.
- Guidance carries recommendations, clarification, and authorized source locators. Scope grants confer no approval authority. Guidance produces no formal evaluation, behavioural-memory entry, or employee performance record.
- Passive host events require `guidance:passive`, a current application credential and active employee delegation, plus an owned matching work receipt. `guidance:passive-ai` additionally enables AI at an interpretive checkpoint. Existing grants do not activate these scopes.
- Removing a passive scope disables the corresponding operation and invalidates previous delegations through the application authorization revision. A new delegation with independently granted explicit scopes can still request explicit guidance. Employees can stop host event submission or end their Kalai session.
- Passive AI rechecks current scope, work revision, task permissions and evidence before delivering findings. Shared execution and lifecycle metadata is limited to the verified application and employee mapping. Dismissal has no effect on approval, evaluation or learning.
- Integrated host credentials stay in the trusted server. Hosts forward current employee delegations and scoped receipt identifiers. Company and employee authority come from the verified registration, mapping, session and permissions. Host attributes describe work and cannot supply approval or membership.
- Valid bearer material can be replayed within its lifetime and scope. Event deduplication and admission leases limit duplicate processing and spending. They do not establish proof of possession or replace credential rotation and revocation.

## Resource and AI rules

- Reference, rubric, brand, product, submission, revision, evaluation, chunk, embedding, file, and memory operations must filter by the actual resource tenant.
- Users may see only approved references applicable to their tenant and assigned subroles.
- Department authorization is enforced in API responses and before retrieval/evidence/context assembly. Historical evaluation outputs are rechecked against current reference permissions; revoked or unavailable dependencies cause the stored evaluation response to fail closed without rewriting its historical record.
- Authorization audit decisions record actor, company, requested operation, resource identifier, applicable permission, decision/reason, permission revision and timestamp. Restricted source contents must not be copied into diagnostic details.
- Admin and Mekanic reference mutations require the selected tenant.
- AI evaluation context derives from the submission, including submission tenant, brand, product, subrole, task type, active rubric/version, and approved reference documents/versions.
- Adaptive retries preserve the tenant and are not allowed to broaden scope or substitute documents from another tenant.
- When required context is unavailable, evaluate as insufficient evidence rather than fabricate context or retrieve cross-tenant information.

## Security invariants

- Backend authorization is authoritative; frontend controls are not an authorization boundary.
- Resource IDs cannot bypass tenant checks.
- Cross-tenant file access is denied.
- Cached or vector retrieval results are not shared across tenants.
- Privileged global operations record actor, operation, selected tenant context, and affected tenant IDs in audit logs.

## Phase 7.1 discovery authorization

Phase 7.1 is implemented in the repository and requires migration `0030_phase71_discovery`. Current Phase 5A and Phase 6 authorization continues to govern existing operations.

- Discovery administration requires a current Kalai session and selected-tenant administrative authority. Running discovery and reading current observations also require an enabled purpose policy, permitted audience and allowed source family. An authorized Mekanic without tenant administrative membership may operate configuration discovery only where the selected policy allows it.
- Submitted-work metadata requires tenant administrative membership, an active tenant employee on the explicit roster, an attested delivered notice version and approved retention. The employee notice endpoint returns only the caller's enrollment status in their selected member tenant. Routine guidance and evaluation participation confer no discovery enrollment.
- Discovery services recheck current policy and source eligibility before committing bounded observations and when projecting results. Disabling eligibility takes effect immediately on discovery reads. Work metadata expiry and removal are enforced by source eligibility and bounded physical cleanup. Configuration observations may retain historical provenance with currentness status.
- Application credentials retain Phase 6 scope. Discovery facts carry no permission, approval, execution or publication authority. Private onboarding information, external work and reference contents remain outside the Phase 7.1 allowlist. [Phase 7.1 architecture](./PHASE_7_ARCHITECTURE_PLAN.md#17-phase-71-implementation-reconciliation)

## Phase 7.2 pattern access

Recurring work assessments and reads require a current tenant administrator, an active discovery policy for both tasks and submitted work, and currently eligible linked sources. Pattern revisions stay in the discovery administration surface. Existing organizational inference and clarification routes do not project them. Retention removal strips protected pattern summaries, conflict links and associated work provenance. [Phase 7.2 architecture](./PHASE_7_ARCHITECTURE_PLAN.md#18-phase-72-implementation-reconciliation)

## Phase 7 workflow context, advisory and publication

- Context inspection and claim verification require a current selected-tenant administrator, task and submitted-work discovery permission, and eligible source observations. Configured responsibility links also require their discovery families.
- Inspecting internal file-input links requires explicit opt-in and a newly attested employee notice. Eligible links use one valid same-owner file explicitly recorded in a single-file task input and a current enrolled producer and consumer in the tenant. Discovery does not open file contents.
- Advisory and publication preview each require a separate opt-in. Advisory also requires the requesting administrator's existing task and performing-role eligibility. Preview requires an accessible existing proposal and a selected task that expressly reuses the verified published task. The existing proposal readiness checks remain authoritative. Host credentials acquire no discovery privileges. [Architecture](./PHASE_7_ARCHITECTURE_PLAN.md#19-remaining-phase-7-implementation)

## Proposed Phase 8 feedback and learning authorization

- Feedback ingestion and validation require a tenant, a verified actor or application mapping, and purpose-compatible subject scope.
- Employee acceptance, inactivity, dismissal and AI acceptance are not independently authoritative ground truth.
- Manager overrides, corrections and outcomes remain immutable provenance evidence until explicitly validated.
- Learning candidates are advisory, tenant-scoped records and may not grant permissions, activate workflows or replace mandatory policy.
- Approval, activation and rollback require existing tenant administrative authority plus separate learning lifecycle permissions.
- Cross-company learning is prohibited unless a separately authorized, privacy-reviewed and de-identified generic artifact exists.
- Source deletion, reference revocation, membership loss or permission revision invalidates affected candidates and active tenant policy.
- Learning versions cannot mutate Groq prompts, model weights, rubrics or approved knowledge without a separate authorized implementation and review gate.
- Feedback, candidate and learning caches must include tenant and source/permission revision boundaries.


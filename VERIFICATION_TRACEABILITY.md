# RBAC, Tenant Isolation, and Specification Verification

## Phase 5A.1 traceability supplement

| Requirement | Implementation | Verification | Status |
|---|---|---|---|
| Tenant evidence inventory | `backend/app/organizational_evidence.py`; `GET /api/organizational/evidence-inventory` | Focused tenant/session/employee API tests | PASS |
| Deterministic observations | Membership, role, responsibility, task, submission and evaluation structured extraction | Phase 5A.1 focused tests | PASS |
| Provenance and fingerprints | Source identity, locator, version, authority, currentness and SHA-256 fingerprint DTO fields | Inventory response assertions and suite regression | PASS |
| Requirement sufficiency | Deterministic assessment by missing evidence requirement | Sufficient/no-history/conflict/revoke tests | PASS |
| Evidence-first clarification | `deterministic_requirements` reconciles inventory sufficiency before creating requirements | Legacy Phase 5.2 and Phase 5A.1 tests | PASS |
| Tenant isolation | Existing `X-Tenant-ID`, membership and Mekanic authorization dependencies plus session tenant filtering | Cross-tenant and employee authorization tests | PASS |
| Zero provider calls | Inventory and reconciliation paths have no provider call; zero-requirement response reports call count `0` | Phase 5A.1 provider instrumentation test | PASS |
| No schema or workflow side effects | No migration or mutation endpoint added | Source inspection and backend suite | PASS |

Detailed Phase 5A.1 results are recorded in [PHASE_5A_VERIFICATION.md](PHASE_5A_VERIFICATION.md).

**Verification date:** 2026-11-30  
**Scope:** Verify RBAC, tenant isolation, retrieval, documentation, browser session behavior, and Dynamic Professional Role Responsibilities. No dynamic task schemas, GraphRAG, feedback-learning, or workflow-discovery feature was implemented.

## Verification environment and results

- Backend: `89 passed, 2 skipped` (`pytest tests -q`).
- Skips are conditional external integrations: MinIO requires a configured endpoint; live Groq image inference requires an explicit flag and provider credentials. Neither was run. No paid inference calls were made.
- Frontend: `npm run lint` passed; `npm run build` passed, including TypeScript compilation and Vite production bundling.
- Tests ran with a unique disposable SQLite database and the test suite's temporary upload-storage path. `PYTHON_DOTENV_DISABLED=1` prevented dotenv loading. The existing development database and storage were not used or modified.
- Responsibility UI acceptance ran against an isolated temporary backend/frontend on ports 8001/5174 and a session-local SQLite database; the existing development servers and database were not used.
- Through the UI, created a tenant role named Quality Inspector and an approved supporting reference; created two responsibilities, linked the reference, edited one (version 2), archived the other, and inspected the version history. Created a separate Workflow Auditor role and responsibility without source changes.
- Reloaded the Professional Roles page and verified both roles' records persisted. Switching between the two roles displayed only each selected role's records. The later Phase 2 browser run also verified tenant switching/refresh, User read-only responsibility access, Mekanic global-template creation, and Admin absence of global mutation controls; details are in `PHASE_2_VERIFICATION.md`.

## Requirement traceability matrix

| Requirement | Implementation location | Verification method | Test evidence | Status | Remaining work |
|---|---|---|---|---|---|
| Run the complete backend suite and report counts | `backend/tests/` | Full suite against isolated SQLite | `89 passed, 2 skipped`; no failures | PASS | None |
| Resolve the original tenant-listing failure | `backend/app/main.py` reference listing | Full suite; tenant-scoped listing checked against cross-tenant references | `test_mekanic_reference_library_lists_references_across_tenants`; `test_reference_api_role_tenant_and_global_scope_enforcement` | PASS | Implementation now filters tenant-mode results to the selected tenant. |
| Resolve the original Admin permission failure without weakening authorization | `backend/app/deps.py`; `RBAC_POLICY.md`; `backend/tests/test_phase1.py` | Direct API tests for authorized and unauthorized tenants | `test_reference_management_is_available_to_admin`; `test_reference_api_role_tenant_and_global_scope_enforcement` | PASS | The earlier `403` expectation was stale: the documented policy allows Admin management within a tenant where the Admin has membership. The test now expects success there and denial outside that tenant. |
| Admin reference management in an authorized tenant; deny outside it | `backend/app/deps.py`; `backend/app/main.py` | Direct API create/list requests with and without selected-tenant membership | `test_reference_api_role_tenant_and_global_scope_enforcement` | PASS | None |
| User reads only permitted approved references; deny reference management | `backend/app/main.py` reference listing and mutation routes | Direct API GET, POST, PUT, DELETE, and upload-request calls; includes pending reference decoy | `test_reference_api_role_tenant_and_global_scope_enforcement`; `test_rubric_and_reference_access_are_tenant_scoped_and_mekanic_only` | PASS | None |
| Mekanic tenant listing and explicit global listing | `backend/app/main.py` `list_reference_documents`; `RBAC_POLICY.md` | Direct API calls with default tenant scope and `scope=global` | `test_mekanic_reference_library_lists_references_across_tenants`; `test_reference_api_role_tenant_and_global_scope_enforcement` | PASS | Global listing is explicitly audited. |
| Reject global-scope reference mutations at the backend | `backend/app/main.py` `_validate_reference_mutation_scope` and reference routes | Direct POST, upload-request, PUT, and DELETE calls with `scope=global` | `test_reference_api_role_tenant_and_global_scope_enforcement` | PASS | Mutations require tenant scope; invalid scope values return 422. |
| Invalid tenant selection fails safely; resource IDs cannot cross tenant boundaries | `backend/app/deps.py`; `backend/app/main.py` resource queries | Direct requests with malformed/nonexistent tenant IDs and foreign reference IDs | `test_reference_api_role_tenant_and_global_scope_enforcement`; `test_cross_tenant_submission_and_file_access_are_denied` | PASS | Malformed tenant ID returns 400; inaccessible/nonexistent tenant and foreign resource are denied (403/404 as appropriate). |
| Retrieval applies tenant, approval, current-version, brand, subrole, task, and product scope before semantic ranking | `backend/app/reference_retrieval.py`; `backend/app/adaptive_retrieval.py` | Code-path inspection plus similar cross-tenant documents and scoped retrieval tests | `test_retrieval_is_company_brand_subrole_and_approval_scoped`; `test_product_scoped_retrieval_preserves_shared_guidance_and_excludes_other_products` | PASS | Candidate filters are applied before semantic ranking; keyword fallback uses the same eligible document set. |
| Retrieval output and adaptive retries stay within the authorized submission tenant | `backend/app/adaptive_retrieval.py`; `backend/app/main.py` review paths | Cross-tenant same-content fixture; assert every retry receives the plan tenant; Mekanic review with home-tenant decoy | `test_adaptive_retry_is_bounded_and_reports_missing_evidence`; `test_mekanic_review_handles_legacy_submission_without_owner_membership` | PASS | None |
| Cache keys do not share retrieval results across tenants or contexts | `backend/app/reference_embeddings.py`; `backend/app/models.py` | Inspect cache use and tenant/version keys | No retrieval-result cache exists. `lru_cache` retains only the local embedding model; chunks are tenant/reference/version scoped. | PASS | Reassess if a retrieval-result cache is added. |
| Authoritative RBAC policy document | `RBAC_POLICY.md` | Reviewed against endpoint dependencies and direct API tests | Policy now explicitly states Admin membership scope, Mekanic tenant/global modes, and global read-only reference behavior. | PASS | None |
| Store structured, versioned professional responsibilities and approved-reference associations | `backend/app/models.py`; `backend/app/professional_responsibilities.py`; migration `0012_professional_responsibilities.py` | Full backend suite plus isolated migration/backfill check | `89 passed, 2 skipped`; synthetic legacy rows verified for global, tenant-override, archived-empty, and tenant-role cases. | PASS | None |
| Enforce tenant and role assignment boundaries for responsibility APIs; reserve global-template management for Mekanic | `backend/app/main.py`; `backend/app/professional_responsibilities.py`; `RBAC_POLICY.md` | Backend authorization, version, archive, reference, and template-copy regression tests; isolated Mekanic browser acceptance | Full backend suite passed; Mekanic created a global responsibility template in the browser. | PASS | None |
| Manage responsibilities in the Professional Roles UI without hardcoded professions | `kalai-frontend/src/App.tsx` | Manual browser acceptance using two tenant-created roles | Created Quality Inspector and Workflow Auditor; created responsibilities for both; linked an approved reference, edited to version 2, archived a second item, and inspected history. | PASS | None |
| Avoid stale responsibility records across role changes and preserve data on refresh | `kalai-frontend/src/App.tsx` | Manual browser role-switch, tenant-switch, and reload checks | Role and tenant changes showed only the selected records; selected tenant and its records persisted after refresh. | PASS | None |
| Show assignment-limited read-only responsibilities to Users | `kalai-frontend/src/App.tsx`; `backend/app/main.py` | Backend assignment authorization tests and isolated User browser session | Assigned Media Buying responsibility and approved reference were visible in Submit Work; User had no Professional Roles navigation or mutation controls. | PASS | None |
| Document Mekanic global versus tenant behavior | `RBAC_POLICY.md`; `README.md`; Professional Roles UI | Cross-check tenant/global scope and authorization controls | Mekanic created a global responsibility; Admin had no global-template mutation controls; backend rejects unauthorized global mutations. | PASS | None |
| Consolidate README and evaluation documentation | `README.md`; `backend/REAL_REFERENCE_EVALUATION.md`; `backend/reports/real-reference-evaluation.md` | Documentation review | README links to the detailed evaluation guide and report, but those remain separate documents. | PARTIAL | A single consolidated evaluation source has not been produced. |
| Keep synthetic benchmarks separate from real-world accuracy | `README.md`; `backend/REAL_REFERENCE_EVALUATION.md`; `backend/reports/real-reference-evaluation.md` | Review labels, commands, and status wording | Synthetic tests are identified as regression checks; real-document accuracy remains blocked/unmeasured without approved sources and reviewed labels. | PASS | Real-world accuracy still requires an authorized corpus and human-reviewed labels. |
| Remove contradictory permission statements | `README.md`; `RBAC_POLICY.md` | Search permission language and compare with route dependencies | Corrected the README claim that any authenticated tenant member could request an upload; the API requires Admin or Mekanic authorization. | PASS | No other direct contradiction was found in the reviewed RBAC/evaluation documentation. |
| Preserve authentication on reload and direct URL navigation | `kalai-frontend/src/App.tsx` `ProtectedRoute` and `/api/me` restoration effect | Source-level verification; attempted browser reload | Protected routes now show “Restoring session...” while a stored token is validated instead of redirecting before `/api/me` returns. No-token and invalid/expired-token behavior still leads to login. Browser assertion could not complete because the attached browser session/page was unstable and the API was initially unavailable. | PARTIAL | Re-run an end-to-end direct-route/reload check in a stable browser with the frontend and backend available. |
| Isolate test database/storage and avoid paid inference | `backend/tests/test_phase1.py`; test environment | Environment inspection and full isolated test run | Unique temporary SQLite URL and storage path; dotenv disabled; live MinIO/Groq tests skipped by their existing opt-in guards; Groq key unset. | PASS | None |

## Organizational collaboration requirements revision

Active target demographics are marketing agencies/departments, manufacturing companies/departments, and accounting firms/departments. Software-company examples in historical verification records remain evidence of a generic profession-independent engine, not active product-specific requirements.

| Capability | Classification | Evidence or gap |
|---|---|---|
| Tenant isolation | Implemented | Tenant-scoped memberships, references, submissions, files, audit records and retrieval checks. |
| Multiple professional roles per employee | Implemented | `Membership.subroles` stores role assignments. |
| Dynamic professional roles | Implemented | Tenant/global role and versioned responsibility models. |
| Departments within tenants | Missing | No Department entity or department-membership persistence. |
| Department-aware role/task associations | Missing | Role and task models do not carry department membership or department authorization. |
| Cross-department work dependency | Missing | Task prerequisites are not work-item dependencies. |
| Handoff contract | Missing | No immutable handoff or output-version record. |
| In-app notifications | Missing | Audit logs exist, but notification delivery/acknowledgement does not. |
| Department-scoped document authorization | Missing | Retrieval is tenant/role/reference scoped; department document grants do not exist. |
| External application mapping | Missing | Application/tenant/department identity and work provenance mappings remain future work. |
| Adaptive onboarding expansion | Partially implemented | Free-form departments and department scope exist; no persisted department structure or workflow activation. |
| Organizational inference | Missing as a complete capability | Claims, clarification, sufficiency, proposal and retrieval services exist, but there is no general inference entity/relationship model or evidence-inventory pass. |
| Inference-before-clarification | Missing | Existing clarification has fixed baseline requirements and does not first inventory whether established evidence already resolves them. |
| Inference authorization separation | Architectural requirement | Existing active configuration remains review/publication controlled; new inference records must not grant permissions or activate workflows. |

The dedicated organizational workflow checkpoint is separate from Phase 6.1. See [ORGANIZATIONAL_COLLABORATION_PLAN.md](ORGANIZATIONAL_COLLABORATION_PLAN.md).
The evidence-first organizational inference architecture is detailed in [ORGANIZATIONAL_INFERENCE_PLAN.md](ORGANIZATIONAL_INFERENCE_PLAN.md).

## Database integrity recovery architecture

| Requirement | Implementation | Verification evidence | Status |
|---|---|---|---|
| Enforce SQLite FKs on every application connection | `backend/app/database.py` connection hook enables and asserts `PRAGMA foreign_keys=ON` | Runtime engine test rejects an orphan insert and a referenced-parent delete | PASS |
| Prevent accidental Alembic writes to development/production databases | `backend/alembic/env.py`; `backend/app/migration_safety.py` | Missing safety variables, relative/mismatched URL paths, non-disposable paths, protected aliases and hard links are rejected; symlink paths are rejected by the guard, but their test was skipped because Windows denied symlink creation | PARTIAL |
| Safe destructive test cleanup | `backend/tests/conftest.py` | Configured/actual engine URL and disposable path are checked before cleanup fixtures | PASS |
| Verify backup and isolated target identity | `backend/app/integrity_recovery.py`; `backend/scripts/recover_database_integrity.py` | SQLite backup API, read-only source, manifest/hash validation, URL/path equality, `PRAGMA database_list`, protected-path checks, and no-overwrite checks | PASS |
| Preserve unresolved audit accountability without fabricating identities | Migration `0024_integrity_recovery_preservation`; recovery service | Nine audit rows retained, invalid IDs stored only as non-FK historical snapshots, live invalid FKs nulled, original audit content compared | PASS on disposable clone |
| Preserve orphaned rubric history and criteria | Recovery archive tables and provenance records | Four versions and twelve criteria preserved; source hashes and reconstructed contents validated; no live parent fabricated | PASS on disposable clone |
| Block recovery when unreviewed changes/dependencies exist | Read-only `inspect` and transactional `apply` | Changed fingerprints, unexpected/missing FK violations, dependencies, wrong target/revision, and missing authorization fail closed | PASS |
| Make recovery atomic, reversible and idempotent | Transactional service with verified rollback copy and recovery run/item provenance | Injected failure at each transaction phase rolls back; repeated apply reports `already_recovered`; rollback copy matches pre-recovery fingerprint | PASS |
| Preserve evaluations, tenant associations and immutability | Recovery comparison and immutable evaluation triggers | Evaluation rows/snapshots unchanged; trigger count and definitions preserved; update/delete attempts rejected | PASS on disposable clone |
| Keep recovery data private and tenant-scoped | Audit endpoint, active-rubric API, RBAC policy | Admin audit query filtered by selected tenant; snapshot columns not exposed; archive not API-visible; cross-tenant API checks | PASS |
| Represent preservation schema without migration drift | ORM models and migration `0024_integrity_recovery_preservation` | Fresh upgrade to head, populated migration, `alembic check`, allowed empty downgrade, and guarded downgrade after recovery | PASS on disposable SQLite |
| Keep real data unchanged during historical Phase 5A.4 gate | Protected development DB and backup | Development file SHA-256 matches original manifest; development remained at `0022` with 21 known violations at that checkpoint; no real migration/repair run | PASS (historical gate; Phase 5A.4 was later remediated) |

Final validation: the complete backend suite passed (**252 passed, 3 skipped**); the focused recovery/migration suite passed (**21 passed, 1 skipped**); `compileall` passed. The Windows symlink-creation test was skipped because the environment lacks the required privilege. The recovery workflow is strictly disposable-only. Its passing tests do not authorize a development-database repair; the operator decisions and proposed rollback procedure remain in [DATABASE_INTEGRITY_RECOVERY_PLAN.md](DATABASE_INTEGRITY_RECOVERY_PLAN.md). See the database investigation section of [PHASE_5A_VERIFICATION.md](PHASE_5A_VERIFICATION.md) for the status gate and recorded test scope.

## Phase 5.7 traceability supplement

| Requirement | Implementation location | Verification method | Status |
|---|---|---|---|
| Generic cross-industry proposal context | `backend/app/proposal_generation.py`; `backend/tests/test_phase57.py` | Data-driven active-target marketing/manufacturing/accounting fixtures plus preserved historical software and facilities holdout fixtures | PASS |
| Mandatory knowledge not bypassed by wording | `backend/app/evidence_validation.py`; `backend/app/organizational_knowledge.py`; `backend/tests/test_phase57.py` | Generic ordinary-procedure, approval, brand, documentation, threshold and policy regressions | PASS |
| Cross-industry browser isolation | `kalai-frontend/tests/acceptance/phase57-cross-industry.spec.ts`; `run-phase57-cross-industry.mjs` | Five isolated Playwright Chromium Admin contexts | PASS |
| Same-industry intended-use differentiation | `backend/tests/test_phase57.py`; `build_proposal_context` | Two apparel tenants with marketing versus inspection intended use | PASS |
| Cross-tenant denial | `backend/tests/test_phase57.py` | Second tenant request for first tenant onboarding session returns 404 | PASS |
| Deterministic versus live AI boundaries | Phase 5.7 browser and backend fixtures | No live credentials; process-local deterministic/provider mocks | PASS with mocked-AI limitation |
| PostgreSQL multi-worker concurrency | Existing publication and expansion services | No PostgreSQL infrastructure or authorization | NOT TESTED |

## Original backend failures

1. **Tenant reference leakage:** Resolved by enforcing tenant filtering in tenant mode. The test that previously received IDs from another tenant now passes.
2. **Admin reference creation expected `403`:** The implementation's Admin authorization was consistent with the RBAC policy. The test expectation was stale; it now verifies Admin success within the authorized tenant and denial outside it. No security test was skipped or weakened.

## Changes made in this verification pass

- Added backend validation that rejects `scope=global` for reference create, upload-request, update, and delete operations.
- Added direct API coverage for User, Admin, and Mekanic permissions, tenant selection, foreign reference IDs, and global read-only enforcement.
- Strengthened RAG regression fixtures with same-content references in different tenants and asserted retry tenant preservation.
- Prevented protected routes from redirecting before persisted authentication is restored.
- Aligned the README and authoritative RBAC policy with actual upload-request authorization.

No deployment, push, paid inference, or development-database mutation was performed.

## Phase 5A.2 traceability supplement

| Requirement | Implementation | Verification | Status |
|---|---|---|---|
| Tenant-admin inference API authorization | `require_tenant_admin`, `get_accessible_tenant_id`, tenant/session filtering | API tests for Admin, Mekanic and ordinary User | PASS |
| Deterministic structured inference | Membership, role, responsibility and published-task observations | Phase 5A.1 and Phase 5A.2 focused tests | PASS |
| Stable entity identity | Tenant-local canonical key and source fingerprint | Repeated API analysis asserts stable IDs and no duplicate current rows | PASS |
| AI-assisted fallback | Groq provider method plus process-local mock | Mocked historical-work candidate test asserts input, tenant and call count | PASS |
| Source and tenant validation | Tenant-filtered inventory; source ID and exact locator validation | Missing/foreign/authority mock output test | PASS |
| Revision and supersession | Immutable inference revisions, existing-row supersession and staleness | Database assertions and migration tests | PARTIAL |
| Contextual-only authority | `operational_authority=contextual_understanding_only` | API and database assertions | PASS |
| Employee work versus formal assignment | Existing membership role IDs remain separate from historical work observations | Repeated role and historical-work tests | PASS |
| Conflict preservation | `OrganizationalConflict` and inference conflict state | Source inspection and focused conflict inventory | PARTIAL |
| Provider safety | Existing model/timeout configuration, bounded prompt/output, zero live credentials | Process-local mocked provider tests | PASS |
| Migration | Migration `0022_phase5a2_organizational_inference` | Fresh upgrade and Alembic drift | PASS |
| Full backend regression | Existing and dedicated tests | `228 passed, 2 skipped` | PASS |
| Frontend regression | Lint and Vite build | Passed | PASS |
| Browser regression | Existing isolated runners | Phase 5.5 PASS (1), Phase 5.6 PASS (1), Phase 5.7 PASS (5 contexts) | PASS |
| Live AI inference accuracy | None | No paid/live provider calls | NOT TESTED |

Mocked provider behavior establishes execution and validation correctness, not live organizational accuracy.

## Phase 5A.4 traceability supplement

| Requirement | Implementation | Verification | Status |
|---|---|---|---|
| Retrieval before clarification | Existing evidence inventory, reconciliation and previous-answer review run before question generation | Phase 5A.4 focused tests | PASS |
| Zero-question sufficient evidence | Deterministic requirements suppress evidence-supported gaps | Sufficient evidence test with provider disabled | PASS |
| Targeted unresolved authority | Approval-sensitive operations generate one material authority requirement | Approval question test | PASS |
| Previous-answer reuse | Stable requirement identity plus unchanged evidence fingerprint resolves equivalent requirements | Answer reload test | PASS |
| Provider-free fallback | `plan_clarification_questions` creates existing-contract questions with zero provider calls | Phase 5A.4 focused tests | PASS |
| Tenant isolation and authorization | Existing tenant/session/RBAC and evidence filtering are unchanged | Phase 5A.1–5A.3 regressions | PASS |
| Candidate authority boundary | Candidate relationships do not establish approvers or activate workflow | Existing 5A.3 relationship tests | PASS |
| Persisted entity reuse | Production reconciliation consumes current tenant-scoped organizational inferences | Phase 5A.4 entity fixture test | PASS |
| Persisted relationship reuse | Production reconciliation consumes current tenant-scoped candidate relationships | Phase 5A.4 relationship fixture test | PASS |
| Bounded approved-reference retrieval | Unresolved operational requirements perform bounded tenant-approved retrieval before questions | Phase 5A.4 retrieval fixture test | PASS |
| Requirement-specific fingerprint | Previous answers use requirement-scoped source/entity/relationship fingerprints | Phase 5A.4 answer-reuse tests | PASS |
| Independent materiality | One unresolved approval requirement does not invalidate unrelated operations | Phase 5A.4 one-question test | PASS |
| Browser answer persistence | Isolated UI accepts the target answer and reload does not repeat it | Phase 5A.4 Playwright acceptance | PASS |
| Provider isolation | Complete and dedicated suites control provider credentials and paid inference | Final suite and browser runners | PASS |
| Unverified entity rejection | Only supported/confirmed current entities suppress requirements; unverified candidates remain unresolved | Remediation fixture test | PASS |
| Semantic retrieval validation | Retrieval records exact requirement support states and bounded retry instead of relevance-only resolution | Remediation retrieval fixtures | PASS |
| Legacy answer rejection | Answers without requirement fingerprints do not suppress clarification | Remediation legacy-answer fixture | PASS |
| Requirement diagnostics | Evidence JSON and sufficiency diagnostics record invocations, retries, provider calls and semantic states | API sufficiency assertions | PASS |
| Remediated Phase 5A.4 regression count | 32 focused tests; 259 complete backend tests; 7 dedicated remediation tests | Final isolated pytest runs | PASS |
| Remediated Phase 5A.5 development decision | Functional gaps are closed without paid inference or real-data claims | Readiness matrix and disposable verification | GO |
| Production accuracy decision | No approved real organization corpus or human-reviewed labels exist | Existing real-reference evaluation report | NO-GO |

## Phase 5A.3 traceability supplement

| Requirement | Implementation | Verification | Status |
|---|---|---|---|
| Candidate relationship persistence | `OrganizationalRelationship`, migration `0023_phase5a3_organizational_relationships` | Isolated database model and migration tests | PASS |
| Stable relationship identity and revision | Tenant-scoped source/target/type/direction identity with revisions and supersession | Repeat-analysis duplicate-free test | PASS |
| Deterministic relationship extraction | Membership, role-task, responsibility-task, task-deliverable and completed-work observations | Dedicated 5A.3 test | PASS |
| Chronology not dependency | Sequence/prerequisite observations remain ambiguous or work sequence only | Sequence regression test | PASS |
| Direction and ambiguity | Explicit `direction` and alternative/missing evidence fields | Candidate and API assertions | PASS |
| Bounded AI relationship fallback | Existing Groq architecture with a relationship-specific method and source validation | Mock-safe provider guard; live calls disabled | PARTIAL |
| Tenant isolation | Tenant/session filtering and foreign relationship detail denial | 5A.3 cross-tenant test | PASS |
| Authorization preservation | Candidate activation and contextual-only authority only | Database/API assertions | PASS |
| Review/correction | Reject/archive relationship review endpoint | 5A.3 review test | PASS |
| Incremental staleness | Changed source fingerprints create revisions; unchanged candidates reuse rows | Repeat and source-fingerprint logic | PARTIAL |
| Populated migration | 0022 -> 0023 synthetic tenant, user and membership records | Isolated SQLite script | PASS |
| Alembic drift | Fresh upgrade to 0023 | `alembic check`: no new upgrade operations | PASS |
| Live accuracy/PostgreSQL | Not executed | No live provider or PostgreSQL infrastructure | NOT TESTED |

## Dynamic Professional Role Responsibilities

- Added tenant-scoped, versioned responsibility records and exact approved-reference associations. Global template responsibilities are copied into tenant-owned configurations and do not overwrite tenant edits.
- Structured responsibilities now influence adaptive retrieval and generic text/image assessments. Exact IDs, versions, evidence, and reference citations are validated; missing/stale evidence is reported. New evaluation records retain immutable snapshots.
- Copywriter behavior without configured structured responsibilities remains unchanged. Responsibility findings are rendered within the existing evaluation output.
- The Professional Roles interface supports tenant configuration and Mekanic global-template management. Users can read assigned responsibilities only. Backend authorization remains authoritative.
- Phase 2 verification: `96 passed, 2 skipped`; `npm run lint` and `npm run build` passed. Isolated browser checks verified multi-tenant switching/refresh, User read-only access, Mekanic global-template creation, and Admin absence of global mutation controls. Live AI accuracy was not measured.
- See `PHASE_2_VERIFICATION.md` for detailed requirement traceability, test results, limitations, and manual acceptance instructions.

## Final browser regression and isolated recovery rehearsal — 2026-12-03

| Requirement | Verification evidence | Status |
|---|---|---|
| Browser acceptance remains compatible with fail-closed migration guards | Frontend lint/build passed; Phase 5.5 and 5.6 each passed 1 Playwright acceptance; Phase 5.7 passed 5 tenant-routing checks. Test databases, Vite caches, storage, embedding caches, and ports were isolated per runner. | PASS |
| Development preflight remains read-only | Resolved URL and `PRAGMA database_list` both identify `backend/kalai.db`; SHA-256, logical fingerprint, revision `0022`, integrity, 21 exact violations, table counts, and immutability triggers match the verified known-violations state. | PASS; no mutation |
| Recovery and migration order is validated | Disposable rehearsal cloned a fresh consistent backup, upgraded through `0023` and `0024`, checked Alembic drift, inspected the migrated target, then applied the reviewed recovery only to that disposable target. | PASS |
| Historical and tenant data remain preserved | All affected audit records, four orphan rubric versions and twelve criteria, evaluation events, submissions, tenants/memberships, and immutability triggers were retained; foreign-key violations became zero on the disposable recovered copy. | PASS on disposable copy |
| Deployment and rollback procedure is exercised | Same-volume atomic replacement and rollback were tested on disposable Windows files; rollback restored revision `0022` and the known 21-violation state. | PASS on disposable files |
| Approved live recovery and rollback protection | Recovery and staged replacement reached revision 0024 with integrity `ok` and zero FKs. All 178 original audit records are unchanged. Rows 179 and 180 are documented expected unauthenticated `/api/me` denials; no actor/tenant, permission or cross-tenant access was created. The changed live state was preserved; original and recovered rollback artifacts remain available. Backend PID 21164 remains running and the frontend serves successfully. | PASS; live auth check pending |

The authenticated account flow was not exercised against development because no credentials were supplied and existing sessions were expired. Authenticated tenant/rubric/history and isolation checks passed on a separate disposable smoke copy. The live backend is PID 21164 on port 8000; `/health` and `/ready` pass, frontend root and browser-origin backend health pass, and an unauthenticated `/api/me` request is correctly denied. Phase 5A.4 was paused at that earlier checkpoint and has since been remediated; see the Phase 5A.4 and 5A.5 supplements below. Full recovery and closure evidence is in sections 14–16 of [DATABASE_INTEGRITY_RECOVERY_PLAN.md](./DATABASE_INTEGRITY_RECOVERY_PLAN.md).

## Phase 5A.5 departmental authorization traceability

| Requirement | Implementation | Verification evidence | Status |
|---|---|---|---|
| Company-level isolation | Existing tenant identity/membership plus tenant-local departments, memberships, grants, and resource queries | Two-tenant backend fixtures; isolated browser users; cross-company ID/name collision cases | PASS |
| Multiple departments and roles | Tenant-configured departments; multiple active department memberships; existing professional-role assignments | Multi-function employee and same-name role/department tests | PASS |
| Explicit cross-department sharing | Resource-specific operation grants; ownership department remains default-deny | Authorized and restricted same-company reference tests | PASS |
| Inference does not authorize | Candidate relationships and confidence are excluded from grant decisions | Candidate-relationship authorization boundary test | PASS |
| Operation and role restrictions | `read`, `retrieve`, and `evaluate` decisions plus allowed professional-role identifiers | Operation/role restriction API tests | PASS |
| Revocation and permission revisions | Active grant/membership checks at request time; revision-aware fingerprints and audit | Revocation, affected answer invalidation, unrelated permission stability tests | PASS |
| Retrieval/context/evidence/clarification enforcement | Authorization before retrieval and evidence/context assembly | Unauthorized evidence cannot resolve requirements or enter clarification context | PASS |
| Stored evaluation and answer protection | Current access rechecked before serialization/reuse | Stored evaluation response and previously answered clarification tests | PASS |
| Audit decision shape and privacy | Actor/company/operation/resource/permission/decision/reason/revision/time; no restricted content | Audit assertions and denial diagnostics tests | PASS |
| Direct API bypass prevention | Backend route/service checks; frontend visibility is not authoritative | Direct unauthorized API listing/mutation/access attempts | PASS |
| Existing evaluation regression | Existing evaluation path retained | Complete backend suite: 260 passed, 3 skipped | PASS |
| Browser acceptance | Isolated authorized and unauthorized users; API denial checked | Phase 5A.5: 1 passed; Phase 5A.4 clarification: 1 passed | PASS |
| Migration preserves reference history | Additive `0025` avoids parent-table rebuild; downgrade guard prevents partial recovery-schema removal | Populated disposable upgrade/downgrade/re-upgrade preserved exact `reference_chunks`; focused suites: 22 passed | PASS |
| Python/frontend regression | Backend compilation, frontend lint, TypeScript/Vite build | `compileall`, `npm run lint`, `npm run build` | PASS |
| Development database safety | Read-only integrity/revision/hash check; no migration or writes | Revision 0024, `integrity_check=ok`, 0 FK violations, unchanged SHA-256 | PASS |
| Development deployment readiness | Migration explicitly unapproved at the historical Phase 5A.5 checkpoint | Live DB remained at 0024 at that historical checkpoint | HISTORICAL NOT APPLIED |
| Real-world organizational accuracy | Requires approved real corpus and reviewed labels | Synthetic fixtures only; no live inference calls | NOT TESTED — production NO-GO |

The final Phase 5A.5 implementation and readiness record is in [PHASE_5A_VERIFICATION.md](./PHASE_5A_VERIFICATION.md).

## Phase 5A.6 handoff and notification traceability

| Requirement | Implementation | Verification evidence | Status |
|---|---|---|---|
| Tenant-scoped handoff records | `DepartmentHandoff.tenant_id`, tenant-safe department foreign keys and tenant/resource indexes | Focused two-company fixtures and disposable migration | PASS |
| Source/destination functions | Explicit source/destination department IDs; no hierarchy or inference grant | Accounting-to-Marketing and manufacturing-style backend scenarios | PASS |
| Originating events and affected operations | Event ID/type, resource ID/version and operation JSON | Duplicate event and operation coverage | PASS |
| Evidence and source versions | Approval status, grant/permission revision and exact reference version in provenance JSON | Generated handoff assertions | PASS |
| Authorized recipients | Active tenant membership, destination department membership, role constraints and current reference read authorization | Marketing authorized, unauthorized and Company B browser/API checks | PASS |
| Notification status/acknowledgement | Pending/delivered/read/acknowledged plus acknowledgement timestamps | Backend acknowledgement API and notification list | PASS |
| Historical and supersession handling | Immutable handoff rows, supersession/stale/revoke status and preserved notification history | Version/revoke tests | PASS |
| Duplicate prevention | Unique tenant/event/destination handoff and tenant/event/recipient notification constraints | Repeated generate call test | PASS |
| Revocation | Grant and department-membership revocation immediately stale/revoke subsequent notification access | Revoke-and-list backend tests | PASS |
| Inference boundary | Only active explicit grants activate; candidate relationships cannot grant or notify | Unverified/ambiguous relationship test | PASS |
| Stale/conflict boundary | Handoff generation rejects stale and conflicting/unverified evidence | Stale/conflicting clarification test | PASS |
| Clarification | Missing information creates targeted blocking/advisory clarification metadata | Missing effective-date test | PASS |
| Cross-company isolation | Tenant filters on every handoff/notification/reference query and delivery check | Company A/B fixtures and browser acceptance | PASS |
| Direct API protection | Backend tenant/current-authorization rechecks for list and acknowledgement | Direct API test/route behavior | PASS |
| Existing workflows | Phase 5A.4 clarification and 5A.5 department authorization retained | 5A.4/5A.5 browser and backend suites | PASS |

The complete Phase 5A.6 implementation and readiness record is in [PHASE_5A_VERIFICATION.md](./PHASE_5A_VERIFICATION.md).

## Phase 5A.7 upstream task-context traceability

| Requirement | Implementation | Verification evidence | Status |
|---|---|---|---|
| Operation-specific task context | `POST /api/task-definitions/{definition_id}/context` binds a published task version, assigned professional role and `read`/`retrieve`/`evaluate` operation | `test_phase5a7.py` ready-context and direct API cases | PASS |
| Verified prerequisites | Only approved, exact-version task references with current requested-operation authorization resolve | Missing approval, stale version and ready-context cases | PASS |
| Current departmental handoffs | Current recipient notification, approved exact source version, supported/confirmed state, active departments and operation grant all rechecked | Authorized handoff, stale handoff, conflict and revocation cases | PASS |
| Authorization before context return | Tenant membership checked before task lookup; task role and current role configuration checked; resource authorization audited | Cross-company duplicate-name and wrong-role API cases | PASS |
| No inference-based permission or mandatory requirement | Candidate relationship remains non-authoritative; explicit grant required | Candidate dependency without grant case | PASS |
| Localized context and fingerprinting | Only task-associated evidence and recipient-visible matching handoffs enter the response/fingerprint | Unrelated handoff leaves fingerprint unchanged | PASS |
| Readiness and clarification | Ready, partially ready, clarification-required and conflicting-evidence states include prerequisite status | Ready, missing reference, revoked access, stale source and conflict cases | PASS |
| Multiple memberships | Task role remains explicit while employee may have multiple active function memberships | Employee with Marketing and Research memberships | PASS |
| Provider and workflow boundaries | No provider call, work mutation, external app monitoring, or workflow execution | Focused endpoint tests and source-path inspection | PASS |
| Schema/development DB safety | Stateless assembly; no migration | No migration invoked; test DB is an isolated temporary SQLite file | PASS |
| Real-world accuracy | Requires approved corpus and human-reviewed ground truth | Synthetic test data only | NOT TESTED — production NO-GO |

The context endpoint exposes authorized metadata only; existing retrieval remains responsible for source text. Broader department-to-task dependency inference and external application integration are not represented by the current schema and remain out of Phase 5A.7.

### Final verification record — 2026-12-04

| Verification | Expected | Actual |
|---|---|---|
| Focused Phase 5A.4–5A.7 and migration-safety regressions | Pass on isolated databases | **26 passed, 1 skipped**, 1 existing deprecation warning |
| Full backend suite | No regressions | **271 passed, 3 skipped**, 1 existing deprecation warning |
| Disposable migration preservation | Preserve reference chunks through round trip | **1 passed** |
| Python compilation | No syntax errors | **62 files compiled in memory** |
| Frontend lint and production build | Clean lint and successful build | **PASS** |
| Isolated Phase 5A.6–5A.7 browser acceptance | Handoff and current-context/revocation flows pass | **2 passed**; model download blocked by browser network guard, keyword fallback used |
| Development database, read-only | Remains at prior revision with no integrity/FK errors or file changes | `0024_integrity_recovery_preservation`; `integrity_check=ok`; foreign keys enabled on verifier connection; zero FK violations; physical SHA-256 unchanged at `9a489866e22c0894dff2528d09bc65347724b4533e7d0ab1f436893700bfbfbb`; logical fingerprint `da0843a67315541ae91b153277473ac3f2cbf6d2807d913bf98c5baefa87a153` |
| Development readiness | Functional acceptance complete without unauthorized migration | **GO** for the Phase 5A.7 roadmap scope; no development write or migration |
| Production readiness | Real-organization accuracy and deployment evidence required | **NO-GO**; synthetic acceptance is not evidence of real-world intelligence accuracy |

The full-suite skips were MinIO integration (endpoint/credentials not configured), live Groq image inference (opt-in disabled/no key), and Windows symlink protection (required privilege unavailable). No live provider or paid inference call was made.

## Phase 5A.8 integrated acceptance traceability

| Requirement | Verification | Status |
|---|---|---|
| Evidence inventory and inference across companies | Tenant-isolated inventory plus inference/relationship API checks | PASS |
| Accounting-to-Marketing collaboration | Budget reference, explicit grant, handoff, notification and task context | PASS |
| Manufacturing-to-Marketing collaboration | Dedicated product reference and exact task-version context | PASS |
| Permission revocation | Context, fingerprint, notification and submission checks | PASS |
| Cross-company isolation | Direct task/resource IDs and lookalike company names | PASS |
| Conflicting, stale and incomplete evidence | Blocked/unresolved readiness and unaffected unrelated work | PASS |
| AI-bound context | Deterministic mock provider received only tenant-authorized retrieved references | PASS |
| Duplicate/concurrent handoff behavior | Unique duplicate race fixed and bounded concurrency test passed | PASS |
| Browser and visible UI | Existing 5A.6–5A.7 isolated browser API/UI acceptance remains representative; no production UI expansion | PARTIAL |
| Production-scale readiness | Not inferred from synthetic or SQLite tests | NOT TESTED |

Initial Phase 5A.8 backend acceptance, before transaction-test strengthening: **7 passed, 0 failed, 1 existing deprecation warning** in the focused suite. See the closure supplement below for the corrected assertions and final focused count.

### Initial verification snapshot — superseded by the closure supplement below

- Complete backend suite: **278 passed, 3 skipped**, 1 existing warning.
- Migration-safety suite: **8 passed, 1 skipped**.
- Python compilation: passed.
- Frontend lint/build: passed.
- Browser acceptance: **2 passed** on disposable services; visible UI and API behavior were exercised.
- Read-only development DB: revision `0024_integrity_recovery_preservation`, integrity `ok`, 0 FK violations, physical unchanged, logical fingerprint `59e103fa8a4830f9567ba031763d00135b27a000f991874b8b66843e0b2c1981`.

Readiness:
- Phase 5A: GO for roadmap scope.
- Further development: GO only for separately authorized work.
- Development migration: NO-GO.
- Controlled real-world pilot: CONDITIONAL.
- Production deployment: NO-GO.

## Phase 5A closure and deployment-readiness traceability — 2026-12-04

| Requirement / assertion | Evidence | Status |
|---|---|---|
| Established synthetic Phase 5A scope complete | Phase 5A.8 scenario matrix and backend/browser acceptance; no completed requirement reopened | PASS |
| Acceptance-document/test alignment | Initial prose claimed exact duplicate-race behavior, while old assertions only allowed at-most-one handoff and counted notifications broadly. Assertions now require exactly one logical handoff and exactly one notification for each of four authorized event/recipient pairs. | Discrepancy corrected |
| Concurrent handoff atomicity | Nested savepoint covers handoff and notifications; uniqueness collision reuses winner; no service-level commit/whole-session rollback | PASS |
| Notification partial-failure handling | Injected notification flush failure leaves no handoff or notifications; unrelated pending audit work remains uncommitted and can be committed by caller | PASS |
| Focused Phase 5A.8 | `backend/tests/test_phase5a8.py`: **9 passed**, 1 existing deprecation warning | PASS |
| Complete backend regression | **280 passed, 3 skipped** after the final notification-flush failure test addition | PASS |
| Active development database migration | Preflight revision 0024; fresh backup, disposable 0025/0026 candidate, atomic replacement and restart; live revision 0026 | PASS |
| Resumed checkpoint verification | Live 0026 revision, integrity and FK recheck, persistent backend/frontend processes and health/readiness/frontend connectivity | PASS |
| Historical preservation | Every current row in all 58 tables and all trigger definitions matched the independently verified preflight backup; no unexpected row difference | PASS |
| Populated migration rehearsal | Guarded 0025 then 0026 only on disposable copy; actual SQLAlchemy `PRAGMA database_list` target checked before each migration; `alembic check` clean; integrity `ok`; zero FK violations | PASS |
| Row-level migration preservation | All existing data rows/columns, identities/memberships, roles, tasks/responsibilities, references, submissions/evaluations, audits, recovery provenance and trigger definitions compared | PASS |
| Inferred activation safety | Migrated department/grant/handoff tables empty; no assigned reference department, inferred membership, grant, permission, task dependency or handoff | PASS |
| Migrated application startup/connectivity | Separate copy: backend health/OpenAPI and browser-origin frontend connectivity passed; unauthenticated protected routes returned expected 401 | PASS, unauthenticated only |
| Authenticated migrated-app behavior | No authorized account credentials were supplied; tenant selection, rubric/history access, cross-tenant denial and revocation were not run against that copy; synthetic policy tests remain passing | NOT TESTED on migrated app |
| Embedding retrieval | Local BAAI model cache; offline vector-ranked retrieval from approved tenant-scoped reference; no keyword fallback/download/provider call | PASS; accuracy still unmeasured |
| Phase 6.1 readiness | Targeted architectural boundary updates documented; implementation not started | ASSESSED |
| Development deployment | Approved copy/validate/replace procedure executed; live DB replaced, rollback preserved, backend/frontend restarted | APPLIED; revision 0026 |

The active database's previously reported physical hash and older logical fingerprints are historical point-in-time values, not immutable guarantees. A later direct hash read was blocked while the active backend held the file; rather than stop it, the read-only row-level comparison to the verified fresh backup was used and passed. Earlier `da084…` and `59e103…` logical digests are not comparable because their canonicalization was not recorded identically; the newly recorded schema/row/trigger fingerprint is a separate method.

The exact table counts, backup/candidate paths and hashes, fresh 0024→0026 rehearsal record, isolated compatibility limitations, embedding result, current process configuration, and full approval-gated replacement/rollback sequence are in section 17 of [DATABASE_INTEGRITY_RECOVERY_PLAN.md](./DATABASE_INTEGRITY_RECOVERY_PLAN.md). Phase 6.1 component mapping and required refinements are in section 18 of [PHASE_6_ARCHITECTURE_PLAN.md](./PHASE_6_ARCHITECTURE_PLAN.md).

## Phase 5A deployment acceptance closure — 2026-12-04

| Outstanding requirement | Actual result | Status |
|---|---|---|
| Active database revision `0026_phase5a6_department_handoffs` | Direct live `alembic_version` read | PASS |
| SQLite integrity | `integrity_check=ok` | PASS |
| Foreign-key violations | Zero rows from `foreign_key_check` | PASS |
| Final complete backend regression | `280 passed, 3 skipped, 1 existing warning` | PASS |
| Recovery and rollback backup preservation | Recovery and rollback database files remain available in `backend\recovery_backups` | PASS |
| Backend health and readiness | `/health` 200 `{"status":"ok"}`; `/ready` 200 `{"status":"ready","database":"ok"}` | PASS |
| Existing account access | Shared browser control context remained unauthenticated at `/login`; no live account state was exposed | NOT TESTED |
| Tenant selection | Not observed in an authenticated live browser session | NOT TESTED |
| Professional roles | Not observed in an authenticated live browser session | NOT TESTED |
| Responsibilities and task definitions | Not observed in an authenticated live browser session | NOT TESTED |
| Active rubrics | Not observed in an authenticated live browser session | NOT TESTED |
| Historical submissions | Not observed in an authenticated live browser session | NOT TESTED |
| Historical evaluations | Not observed in an authenticated live browser session | NOT TESTED |
| Departmental collaboration interface | Not observed in an authenticated live browser session | NOT TESTED |
| Handoffs and notifications UI | Isolated fixtures prove behavior; live browser UI was not observed | PARTIAL |
| Authorized upstream task context UI | Not observed in an authenticated live browser session | NOT TESTED |
| Cross-tenant denial fixture | `test_phase5a5.py`, `test_phase5a6.py`, and isolated Phase 5A.8 tenant isolation passed | PASS |
| Permission revocation fixture | Phase 5A.5, Phase 5A.7, and Phase 5A.8 revocation tests passed | PASS |
| Development database mutation prohibition | No artificial records or genuine-permission changes were made | PASS |
| Paid inference prohibition | No provider or paid inference call was made | PASS |
| Phase 6.1 boundary | No Phase 6.1 work began | PASS |

## Phase 6.1 reusable intelligence service

The direct service and existing HTTP review adapters share the authorized evaluation orchestration. Dedicated tests cover all four modes, tenant and role denial, Accounting and Manufacturing upstream evidence, revocation, database-level persistence boundaries, and keyed retry behavior. The existing regression suite supplies compatibility evidence for universal text and image review, legacy Copywriting, adaptive onboarding, departmental authorization, handoffs, reporting, and immutability. [Phase 6.1 acceptance matrix and exact run results](./PHASE_6_VERIFICATION.md)

## Phase 6.2 external application registration and authentication

Dedicated tests exercise the actual tenant administration APIs, application bearer verification, session-bound employee delegation, credential lifecycle, current authorization, audit redaction, and concurrent mutations. The internal readiness integration is verified against role removal and revocation of an approved upstream reference. The migration checks empty and populated disposable databases and inspects historic records, triggers, foreign keys, and Alembic drift. [Phase 6.2 requirements and run results](./PHASE_6_VERIFICATION.md#phase-62-external-application-registration-and-authentication)

## Phase 6.3 external work and context ingestion

Production-path tests cover versioned intake, generic industry attributes, scoped artifact authorization and storage validation, current task eligibility, departmental revocation, receipt isolation, concurrent retries, and formal persistence boundaries. Migration verification checks a populated revision 0027 database with application, credential, mapping, and recovery records. [Phase 6.3 requirements and run results](./PHASE_6_VERIFICATION.md#phase-63-external-work-and-context-ingestion)

## Phase 6.4 integration SDK and application adapters

SDK unit tests cover the generated request and receipt schemas, timeout, response loss, retry limits, conflict behavior, and credential redaction with mocked transport. Separate SDK host scenarios use actual loopback HTTP against Kalai to exercise industry adapters, artifact restrictions, employee session and grant revocation, concurrent receipts, and formal persistence boundaries. [Phase 6.4 acceptance matrix and exact results](./PHASE_6_VERIFICATION.md#phase-64-integration-sdk-and-application-adapters)

## Phase 6.5 external contextual guidance

| Requirement | Verification |
|---|---|
| Scoped request, active employee proof and receipt ownership | `backend/tests/test_phase65.py` and the isolated browser guidance case in `phase63-ingestion.spec.ts`. |
| Published task rules, clarification and upstream evidence | Dedicated guidance suite using real task, reference and handoff fixtures. |
| Shared AI advisory, semantic support and non-formal persistence | Dedicated production-route cases with a deterministic provider and the existing semantic citation validator. Database snapshots and reports verify persistence effects. |
| Context change and retry behavior | Changed work, task, reference, handoff, role and grant cases, with concurrent retry and revocation during inference. |
| Host integration and package delivery | SDK units, independent install and type check, and `guidance.integration.test.mjs` over authenticated loopback HTTP using the runnable host examples. |

The requirement-level matrix records evidence, limits and exact counts independently for backend, SDK, real transport and browser tests. [Phase 6.5 verification](./PHASE_6_VERIFICATION.md#phase-65-external-contextual-guidance)

## Phase 6.6 passive guidance

| Requirement | Verification |
|---|---|
| Current application activation, employee proof and receipt ownership | `backend/tests/test_phase66.py` and the passive browser case. |
| Deterministic checks, material changes and lifecycle | Dedicated backend cases and the real Node Marketing, Manufacturing and Accounting host actions. |
| In-flight deduplication and invocation budgets | Concurrent requests against normal API handlers and the separate-worker acceptance case. |
| Revocation, upstream evidence and formal persistence | Shared authorization and intelligence regressions, plus passive provider capture and database/report comparisons. |
| Additive migration and recovery compatibility | Fresh and populated SQLite migrations, drift check, immutable historical snapshot and receipt preservation. |
| SDK versioned contract and safe host presentation | Generated schema check, SDK units and production API over loopback. |

[Phase 6.6 results, requirement matrix, and limits](./PHASE_6_VERIFICATION.md#phase-66-passive-guidance-orchestration)

## Phase 6.7 integrated execution paths

| Phase | Production path | Evidence |
|---|---|---|
| 6.1 | `backend/app/intelligence.py` and `operation_context.py` resolve published tasks, roles, evidence and current departmental context. | Existing internal intelligence suite and provider context captured from the integrated host. |
| 6.2 | `external_applications.py` provisions applications, credentials and mapping. `external_authorization.py` checks registered scope and session-bound delegation. | Auth regressions, browser scope setup, and actual SDK requests with approved and revoked proof. |
| 6.3 | `external_ingestion.py` validates the v1 work envelope, resolves a mapped task and binds the immutable receipt to tenant, subject and revision. | Existing work suite and three integrated industry adapters. |
| 6.4 | `kalai-sdk/src/index.ts` sends typed work, guidance and event payloads from the host. | SDK contract export, unit tests, SDK-to-HTTP acceptance and browser-host SDK use. |
| 6.5 | `external_guidance.py` projects the shared deterministic and evidence-verified requested-review outputs. | Explicit guidance regression, continued explicit access from a passive host, and evidence-supported and unsupported checkpoint findings. |
| 6.6 | `passive_guidance.py` rechecks current authorization, manages worker claims and budgets, and returns finding lifecycle status. | Third-party-free Node and browser fixtures, two-process failure cases, provider-time revocation, expiry and renewal. |
| 6.7 | Existing public routes remain the entry points. The accumulated SQLite rehearsal validates the release schema and rollback path. | `backend/scripts/phase67_sdk_acceptance.py`, `kalai-sdk/tests/phase67.integration.test.mjs`, the isolated browser host, and `backend/scripts/phase67_migration_rehearsal.py`. |

[Acceptance matrix, measured results and readiness](./PHASE_6_VERIFICATION.md#phase-67-integrated-multi-application-acceptance)

## Approved Phase 6 development deployment

| Requirement | Actual deployment evidence |
|---|---|
| Exact development database and authorization | Approved path resolved to `backend/kalai.db`. Preflight confirmed 0026 and an available SQLite exclusive lock. |
| Backup, migration and rollback | Independent verified 0026 backup, guarded sequential migrations on a clone, unchanged candidate after smoke testing, and one atomic Windows replacement preserving the exact pre-swap live file. |
| Historical preservation and runtime integrity | Row comparisons, preserved schema and triggers, recovery archive counts, integrity `ok`, zero FK violations and runtime FK enforcement on 0029. One legitimate unauthenticated audit append was identified. |
| Operational backend and frontend | Health, readiness, OpenAPI routes, browser-to-backend connectivity, and matching listener PIDs across separate checks. |
| Live authenticated acceptance | Unverified in this session. No live user, mapping, registration or credential was created for the operational checks. |

[Deployment execution record and retained artifacts](./DATABASE_INTEGRITY_RECOVERY_PLAN.md#181-executed-development-deployment)

## Phase 7 planned traceability

| Scope | Status | Planned coverage |
|---|---|---|
| Authorized collection, tenant isolation, deduplication and currentness | PLANNED | A, F, P–T, AB–AD, with direct service, revocation and bounded replay checks |
| Recurrence, task recognition, workflow variants and dependencies | PLANNED | B–O, U–V, with positive case linkage and negative chronology controls |
| Retrieval, clarification and semantic support | PLANNED | W–Z, with mocked semantic verification and protected-source checks |
| Advisory, publication and compatibility | PLANNED | AA–AC, AF–AG, with SDK v1, passive cadence, existing publication and historical immutability checks |
| Provider and concurrent processing limits | PLANNED | AE, with shared attempt accounting and failure recovery |
| Authenticated production readiness and live PostgreSQL | NOT VERIFIED | Pilot remains deferred. Existing synthetic acceptance and development deployment evidence are recorded above. |

See the [Phase 7 synthetic scenario matrix](./PHASE_7_IMPLEMENTATION_PLAN.md#synthetic-acceptance-matrix).

## Phase 7.1 implementation traceability

The first slice implements purpose policy, source normalization, currentness checks and bounded administrative checkpoints. Its dedicated A–AE matrix covers policy and tenant isolation, configuration provenance, metadata opt-in, bounded replay, rollback and compatibility. Final backend regression passed **348 tests with 3 skipped**, including the six Phase 7.1 tests. Fresh and populated SQLite migration, Alembic drift, two isolated browser scenarios and the Phase 6 SDK integration regressions passed. The previously documented Phase 7 A–AG matrix remains the planned integrated workflow discovery gate. [Phase 7.1 verification](./PHASE_7_VERIFICATION.md)

## Phase 7.2 recurring pattern traceability

The scoped recurrence tests exercise A–AG cases E, F, S, T, U and Y at the work-pattern layer. They cover distinct submissions, duplicate revisions and concurrent replay, linked revisions after evidence changes, configuration discrepancies and independent unaffected scopes. The tests also cover policy gating, tenant isolation, legacy inference isolation and retention cleanup. [Phase 7.2 verification](./PHASE_7_VERIFICATION.md#phase-72-recurring-work-patterns)

## Integrated Phase 7 traceability

The end-to-end deterministic path covers authorized recognition, exact task and responsibility versions, workflow variants, declared inputs, notice-gated file links, claim verification, scoped clarification, revocation and gated advisory and publication preview. The repeat full backend run passed **355 tests with 3 skipped**, with 13 passing discovery tests in the focused run. Three isolated browser cases passed. SDK units and isolated transport checks passed, including the Phase 6.7 retry in a fresh process. The integrated record distinguishes structural inference from live provider, production, additional host and deployment gates. [Integrated Phase 7 verification](./PHASE_7_VERIFICATION.md#integrated-phase-7-verification)

## Phase 7 closure remediation traceability

The closure run covers checkpoint erasure, policy and retention changes, restoration, independent reviewed objective or output evidence, durable clarification, exact-version publication and compatibility with manual publication. The original integrated A–AG criteria remain in the roadmap. The closure record lists the updated disposition for each and distinguishes deterministic verification from release and source authorization gates. [Phase 7 closure remediation](./PHASE_7_VERIFICATION.md#phase-7-closure-remediation)

## Phase 8 implementation traceability

The deterministic path covers current native feedback attribution, review separation, recurring manager-correction inspection, exact reference-ranking candidates, held-out tie comparison, scoped activation and rollback, and revocation across retrieval and passive guidance. The verification report lists scope limits, the schema revision, recovery rehearsal, measured cost, remaining acceptance work and operational gates. [Phase 8 verification](./PHASE_8_VERIFICATION.md)

| Scope | Repository evidence | Status |
|---|---|---|
| Feedback provenance and explicit manager corrections | `EvaluationManagerReview`, immutable evaluation events and copywriting review payloads | PARTIAL; generic feedback lifecycle not implemented |
| Feedback validation and quarantine | Evidence, conflict and organizational validation primitives | PLANNED |
| Learning candidates and versioning | No controlled learning-candidate lifecycle entity exists | NOT IMPLEMENTED |
| Shadow evaluation and approval | Adaptive retrieval and evaluation instrumentation exist | PLANNED; independent real-world datasets and holdouts missing |
| Tenant adaptation and privacy | Tenant/RBAC/department isolation exists | PLANNED; cross-tenant learning mechanisms absent |
| Monitoring, retention and rollback | Audit and passive/configuration lifecycle patterns exist | PLANNED |

See [Phase 8 architecture](./PHASE_8_ARCHITECTURE_PLAN.md) and [Phase 8 implementation roadmap](./PHASE_8_IMPLEMENTATION_PLAN.md).

## Cross-phase unresolved decisions

- The minimum independent evidence threshold for feedback is not yet approved.
- Numeric confidence is not calibrated and must not be presented as ground truth.
- Generic cross-company learning requires separate privacy and de-identification authorization.
- Live PostgreSQL, HA, queue, latency, cost and real-world effectiveness targets are not established.

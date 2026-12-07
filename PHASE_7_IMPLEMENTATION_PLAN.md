# Phase 7 implementation plan — Continuous workflow discovery

**Status.** The deterministic administrator path has been implemented and remediated. Live provider processing, additional host sources, production enablement and the deferred pilot remain gated. [Architecture](PHASE_7_ARCHITECTURE_PLAN.md) · [Closure verification](PHASE_7_VERIFICATION.md#phase-7-closure-remediation)

## Sequence and approval gates

| Step | Objective and dependency |
|---|---|
| 7.1 | Implemented purpose authorization, deterministic source normalization and resumable bounded runs. Development deployment remains separate. |
| 7.2 | Implemented scoped recurrence and targeted reassessment using authorized Phase 7.1 task and submitted-work observations. |
| 7.3 | Contextual task and responsibility recognition in inspection. Requires 7.2 case and verification contracts. |
| 7.4 | Candidate workflow variants and explicit dependency evidence. Requires stable observation, pattern and association identities. |
| 7.5 | Advanced semantic verification and targeted clarification. Builds on deterministic verification in 7.1–7.4. Provider use needs budget and data-handling approval. |
| 7.6 | Lifecycle and concurrency hardening across all projections. Extend revocation and invalidation in place since 7.1. |
| 7.7 | Read-only contextual reuse and existing publication integration. Requires 7.5 verification and 7.6 revocation guarantees. |
| 7.8 | Integrated synthetic acceptance, compatibility and disposable migration rehearsal. Requires prior completion gates. |

Each phase includes direct service-level authorization, tenant and audience isolation, typed provenance, bounded data access and revocation tests for the capabilities it introduces. Later phases increase coverage and complexity. Record outcomes in traceability only after execution.

## 7.1 — Exact starting scope

**Implemented result.** Policy, checkpoint and current observation endpoints are under `/api/organizational/discovery`. The two administrative tables, observation lookup index and recovery preflight registration are included in revision `0030_phase71_discovery`. The source allowlist and separate roster-based work metadata policy are described in the [implementation reconciliation](PHASE_7_ARCHITECTURE_PLAN.md#17-phase-71-implementation-reconciliation). The roadmap below records the approved development intent, while [verification](PHASE_7_VERIFICATION.md) records observed results and the remaining limits.

**Objective and reuse.** Provide one explicit tenant-admin discovery operation that assesses authorized internal structured sources deterministically and resumes from a durable cursor. Reuse existing selected-tenant/Admin/Mekanic dependencies and their underlying service checks, published role/task and responsibility version reads, eligible submission records, observation persistence, source fingerprints, currentness fields and sanitized audit.

**Source allowlist.** Build adapters for tenant-local active professional-role configuration, current published task versions and their structured associations and constraints, applicable active responsibility versions and their explicit associations, and eligible submitted Kalai work metadata. The submitted-work adapter is separately disabled by default and requires an explicit source-family enablement. It accepts internal work ID, exact revision ID/number where available, status, pinned task/version, performing function and version/time metadata. Exclude drafts, cancelled work, text, arbitrary inputs/metadata, files, private onboarding answers, evaluation results, behavioural memory, manager opinions, historic host receipts and passive events. For a source lacking purpose authorization or a safe stable identity, defer ingestion and report only permitted aggregate status. Use synthetic fixtures exclusively for acceptance.

**Services and ordered work.**

1. Define a trusted selected-tenant discovery principal and policy evaluator with explicit opt-in, source families/audience, retention and authorized runner. Verify source record access at fetch and again before persisting and returning data. Model empty, disabled and revoked policy outcomes. Expose one scoped admin start/continue action plus sanitized progress through the organizational administration surface. Keep stable scope keys and version stamps out of host-facing contracts.
2. Add bounded keyset adapters for the allowlist. Normalize fixed factual fields to the Phase 5A observation model using a non-null source version, source type, stable identifier, canonical fact fingerprint and provenance. Serve progress with changed/reused/unavailable/partial counts visible to the current actor. Demonstrate exact task-to-role/prerequisite associations without inference.
3. Persist proposed tenant policy and source partition checkpoint, or reuse compatible tenant settings if inspection during implementation establishes equivalence. Handle cursor/high-water persistence, rollback, duplicate replay and in-run policy changes in short transactions. Use existing observation fields and targeted source indexes. For the initial slice, resolve known-source deletion/revocation by live access and bounded reconciliation of known records. Include expiry and purge through bounded administrator execution. Unknown or incomplete sources fail closed.
4. Add a minimal inspection view or extend the existing authorized organizational views to show last completed scope, current progress and permitted observation provenance. Finish service-level, HTTP, retention and regression tests before broadening coverage.

**Migration.** Revision `0030_phase71_discovery` adds policy and checkpoint storage and a tenant/source/ID observation index above `0029_phase66_passive`. Existing observations remain in place with scoped types. Isolated populated SQLite and drift checks are recorded in verification. Live PostgreSQL remains unverified. Development migration requires separate authorization and no backfill is required.

**Acceptance, risks and completion.** Use A, F, P, T, AB, AC, AD and AF. Prove the source authorization mechanisms underlying Q and R by revoking access to an in-scope record. Exercise the specific reference and department-grant cases when those sources enter discovery. Add admin versus host and wrong-tenant direct service checks, total page bounds, unchanged replay, changed-revision supersession, source deletion, policy disabled between fetch and commit, crash/restart with cursor preservation and zero outbound inference. Risk centers on mixed tenant joins, null legacy versions, unstable pagination and legitimate input fields leaking into payloads. Completion requires an explicit administrator run that replays idempotently, proves bounded progress and source-safe visibility, and produces only allowlisted versioned facts. Exclude recurrence, semantic/provider processing, external changes, arbitrary backfill, automatic schedules, workflow construction, advisory behavior and publication.

## 7.2 — Recurring work patterns

**Implemented result.** An authorized tenant administrator can assess the scope of a current submitted-work observation from **Workflow evidence**. The assessment counts distinct submissions with the same recorded task, professional role and modality. Only exact current task-version evidence is eligible. One submission remains unverified, and two or more distinct submissions can support a contextual candidate. Recorded modalities outside published review configuration are displayed as a separate discrepancy. Work review, handoff and output pattern adapters need further source authorization and remain deferred. [Phase 7.2 verification](PHASE_7_VERIFICATION.md#phase-72-recurring-work-patterns)

**Objective and reuse.** Count independent cases and maintain versioned candidates for recurring work, review/revision/handoff signals as eligible adapters become available, and common outputs. Build on 7.1 with existing inference, source links and conflict representation.

**New work and boundaries.** Implement internal case normalization, recurring-pattern grouping and scoped candidate reconciliation. Add family-specific source adapters only after separate purpose and applicability checks. Compute support and opposition using tenant/app work family rather than retry/revision/event count. Invalidate only affected candidate and unresolved requirement keys. Treat uncertain linkage and synthetic provenance explicitly.

**Data and migration.** Use inference revisions, observation links and conflict records. Add typed keys and indexes only if the existing reverse path cannot meet the bounded query requirement. No mandatory migration beyond 7.1.

**Acceptance and completion.** E, F, S, T, U and Y. Require independent support, conservative deduplication and stable history under replays, changed input, contradictory cases and simultaneous runs. Main risks are duplicate support and stale history. Exclude AI, automatic role or task changes and execution.

## 7.3 — Contextual task and responsibility recognition

**Implemented.** An administrator can inspect a current submitted-work observation. An exact recorded pin is resolved before bounded role and modality matching against current published tasks. A unique candidate with two validated historical work cases can enter the administrator shortlist. A supported unbound association requires an independently reviewed, eligible, exact objective or output reference. Multiple eligible candidates remain ambiguous until distinguishing evidence is reviewed. Configured responsibility links retain exact task, role and responsibility provenance.

**Objective and reuse.** Resolve explicit tasks and mappings through current Phase 6 resolution and eligibility. Add inspectable evidence-backed association candidates when a unique deterministic mapping is unavailable. Reuse roles, published task context, structured prerequisites and responsibility links from 7.1–7.2.

**New work and boundaries.** Implement an internal bounded shortlist and verification result with explicit/mapped, supported, ambiguous, insufficient, conflicting, potential undefined type and unauthorized outcomes. Preserve role ambiguity and opaque denial behavior. Verify work objectives and output characteristics through approved structured evidence, independent authorized history and exact task versions. Scope repeated contributions to observed functions and cases. Expose internal inspection results. Existing external behavior continues pending 7.7.

**Data and migration.** Reuse typed inference revisions with supporting and contradictory observation links. Add a scoped candidate index only if needed. No new association table expected.

**Acceptance and completion.** A–D, I–K and P. Require a unique supported case, safe ambiguous and missing cases, and direct denial where authorization fails. Names and keywords are retrieval hints. False matches, misleading host assertions and conflation of participation with permanent role are primary risks. Exclude task publication, assignment and formal evaluation changes.

## 7.4 — Candidate workflow and dependency construction

**Implemented.** Inspection returns a variant for the task version, role and modality, with declared required or optional inputs and the exact recorded revision. File-input links are separately enabled and require an updated employee notice. A link requires a currently valid file, one unambiguous enrolled producer and an explicit single-file input on an enrolled consumer's recorded task. Review and handoff transitions stay unresolved in this source scope.

**Objective and reuse.** Construct bounded evidence-linked workflow descriptions and variants using 7.2 work patterns and 7.3 associations. Reuse Phase 5A relationship candidates, exact task/handoff provenance and first-party reference authorization.

**New work and boundaries.** Implement topology construction and variant comparison, including optional and conditional paths, repetition, parallel stages and missing stages. Model exact links from work output to consumer, reviews to revisions and supported handoff events. Escalate requirement strength only when supported by explicit applicable evidence. Show candidates in scoped administration.

**Data and migration.** Use typed versioned workflow inference payload and existing relational candidate edges. Retain variant-aware stable endpoints and support/opposition. Consider bounded reverse-link indexing where needed. No graph infrastructure or mandatory new workflow tables.

**Acceptance and completion.** G, H, K, L–P, U, V and AB. Require traceable distinct variants, a preserved loop/optional stage and an explicit positive consumption link with a temporal-only negative control. Risk is merging cases into a mandatory rule. Exclude workflow execution, permissions and notifications triggered by inferred edges.

## 7.5 — Semantic verification, contradiction and clarification

**Implemented.** Deterministic claim verification rebuilds the caller's authorized evidence and checks edge type, endpoints and exact observation IDs. A complete bounded search can route one durable question per unresolved work scope to tenant administrators. A separate administrator reviews the typed, approved-reference answer. Reads reuse the reviewed answer after checking evidence and authority. The deterministic path uses zero provider invocations.

**Objective and reuse.** Extend verification in the prior checkpoints to unresolved semantic claims and use retrieval before targeted questions. Reuse evidence-need/citation validators, bounded adaptive retrieval and existing clarification requirement and answer revision paths.

**New work and boundaries.** Add claim-specific locator, support, applicability, authority, freshness and conflict checks. Retrieve additional authorized evidence within hard cost limits. Introduce optional AI only with approval of data handling and provider limits. Reserve calls before dispatch, record distinct attempt and token counters, and reject cross-scope source citations or ungrounded assertions. Add targeted question routing and deduplication for material unresolved requirements in an authorized context. Use deterministic/mocked paths for synthetic acceptance.

**Data and migration.** Reuse source-linked revisions and clarification where session scope fits. Add a durable budget reservation record only if approved AI assistance requires cross-process enforcement. Avoid broadening private answers or adding a questionnaire store.

**Acceptance and completion.** U, W–Z and AE. Require content-valid citations, provider refusal/error handling, competing claims, irrelevant uncertainty isolation and durable concurrent attempt ceilings. Risks include false semantic confirmation, protected question leakage and retries bypassing limits. Exclude live calls without authorization and feedback learning.

## 7.6 — Currentness, invalidation and recovery hardening

**Implemented.** Graph, recognition, readiness and publication pin validation use live selected-tenant sources. Reads recheck current observations and file links before delivery. Work purge erases checkpoints and cascades to clarification proof. Restored copies require an offline cleanup step before serving traffic. Recovery and migration coverage uses disposable SQLite.

**Objective and reuse.** Prove read-time authorization and bounded targeted reassessment across all added source adapters and projections. Build on the per-slice version fingerprints/checkpoints and existing grant and application revisions.

**New work and boundaries.** Exercise source/app/mapping revocation, historical variants and deletion, source-version pin changes, impact-key fanout, lease fencing, partial retries and purge/rebuild. Introduce a change pointer or bounded scheduler only if measured latency or source semantics justify it. When raw host evidence becomes useful, return for approval of the minimal contract, purpose and employee notice before accepting it. Keep host compatibility and preserve protected-source deletion constraints.

**Data and migration.** Add relational reverse dependencies or durable pending changes only where current links and checkpoints cannot enumerate affected keys reliably within budgets. Data stays tenant-scoped, rebuildable and subject to source-purpose retention. Validate any migrations on disposable populated data.

**Acceptance and completion.** Q–U, AD–AF and in-flight denial variants. Require grants/releases and source deletions to suppress data before recomputation completes, stable unaffected fingerprints, and safe replay after failures. Risks include stale cached findings, non-atomic cursors and reappearance after restore. Exclude always-on collection and distributed services.

## 7.7 — Advisory reuse and authorized publication

**Implemented.** Separate default-off tenant settings enable administrator advisory and publication handoff. Advisory uses the shared deterministic intelligence path and current requester task-role permissions. Preview accepts expressly selected existing-task reuse and returns a discovery pin. The existing onboarding publication route revalidates that pin and records the exact adopted version after applying readiness, grounding and review.

**Objective and reuse.** Apply verified discovery context through shared intelligence and offer a scoped existing proposal path for selected operational changes. Requires 7.5 evidence gates and 7.6 currentness guarantees. Reuse task preparation, readiness, passive orchestration and onboarding/expansion review/publication.

**New work and boundaries.** Add an internal read-only projection for advisory context with exact current provenance and audience. Keep explicit bindings authoritative, preserve formal task/access checks and fall back when a contextual association is unavailable. Keep passive AI admissions at existing checkpoints and preserve v1 request/response shapes. Allow an authorized administrator to select eligible candidate facts for a proposal. Use existing preview/review/grounding/publication gates and recheck source versions. Display adopted publication mappings with lineage.

**Data and migration.** Use existing inference revisions and publication mappings. Add a minimal provenance link only if the proposal schema cannot preserve an exact adopted revision. No separate approval system.

**Acceptance and completion.** AA–AC, AF and AG. Require advisory usefulness without repeated confirmation, quiet passive checkpoint behavior, safe unconfigured fallback, denied escalation through host/service, immutable evaluation history and existing group publication compatibility. Risks include advisory context becoming compulsory, stale approval and credential authority expansion. Exclude automatic publication, assignment, approvals, active workflow execution and Phase 8.

## 7.8 — Integrated synthetic acceptance

**Scope.** Integrated verification exercises policy and source authorization, distinct recurrence cases, exact and provisional recognition, reviewed clarification, variants, negative claims, file-link revocation, restore, deterministic advisory and authorized publication. The backend, browser and SDK suites cover the shared operational paths.

**Objective and reuse.** Validate the integrated design on independent lookalike tenants, standalone and cross-functional organizations, several authorized hosts and realistic synthetic source volumes. Use existing Python, SDK and Playwright patterns.

**New work and boundaries.** Parameterize cases with distinct role/task/tenant identities and separate purpose grants. Exercise API, services, UI/admin, SDK and database-process concurrency. Record bounds, query counts, call attempts, retention, existing response behavior and populated upgrade/drift integrity. Use disposable SQLite and isolated PostgreSQL if available under separate approval. Report unavailable environments explicitly and retain production verification gates.

**Data and migration.** No additional production model expected. Validate applicable additive migrations, allowed downgrade behavior, restoration from copies and preservation of trigger-protected and recovery rows. Never target the active development DB during fixture work.

**Acceptance and completion.** A–AG with regression and migration coverage. Publish recorded synthetic results and unresolved verification items once executed. Do not infer production accuracy or start the pilot. Exclude paid inference, live host changes, deployment and Phase 8.

## Synthetic acceptance matrix

| Case | First applicable checkpoint | Fixture and expected observable result |
|---|---|---|
| A | 7.1 / 7.3 | Exact published ID and authorized explicit/mapped path resolve with zero discovery inference. |
| B | 7.3 | Unique authorized task fits objective, function and output evidence with a cited association. |
| C | 7.3 | Two applicable supported candidates preserve ambiguity. |
| D | 7.3 | Lookalike terminology with different outputs/objective stays unrelated. |
| E | 7.2 | Independent primary work families support a scoped pattern. |
| F | 7.1 / 7.2 | Retry, duplicate event or revision within case yields no additional independent support. |
| G | 7.4 | Adjacent timestamps yield chronology only. |
| H | 7.4 | Exact authorized downstream input links to the producer's output version as a candidate dependency. |
| I | 7.3 | One person contributes through different eligible functions, kept scoped to work cases. |
| J | 7.3 | Observed contribution leaves formal role and responsibility records unchanged. |
| K | 7.3 / 7.4 | Recurring review leaves approval authority unchanged. |
| L | 7.4 | Synthetic Marketing work yields a reference-grounded variant with revisions. |
| M | 7.4 | Synthetic Manufacturing work yields output/version and review-stage evidence. |
| N | 7.4 | Synthetic Accounting work yields scoped optional review and documented output. |
| O | 7.4 | Authorized Accounting budget and Manufacturing availability may inform Marketing in the same company. |
| P | 7.1 onward | Lookalike companies and host IDs, cross-tenant dereferences and guessed IDs never mix evidence or hints. |
| Q | Once departmental sources enter / 7.6 hardening | Revoke a department grant during collection and after persistence. Expect immediate read/commit suppression and targeted reassessment. |
| R | Once reference sources enter / 7.6 hardening | Unapprove, supersede or delete a reference. Impacted context remains unavailable pending re-verification. |
| S | 7.2 / 7.6 | Material source change creates a linked new interpretation revision and preserves history. |
| T | 7.1 onward | Replay and unrelated changes preserve identity and skip recompute/provider work. |
| U | 7.2 / 7.5 | Contradiction retains both sides and material uncertainty. |
| V | 7.4 | Two valid scoped or time-bounded variants remain distinct, including optional or repeated stages. |
| W | 7.5 | Current scoped published context or authorized answer resolves a requirement without a question. |
| X | 7.5 | Bounded retrieval leaves a material gap. One deduplicated, appropriately addressed question results. |
| Y | 7.2 / 7.5 | Unrelated uncertainty leaves supported workflow context usable. |
| Z | 7.5 | Mock result with false semantic support or invalid locator is rejected or downgraded. |
| AA | 7.7 | Supported low-risk context reused within current scope without redundant confirmation. |
| AB | 7.1 onward | Candidate cannot grant access, approve work or activate requirements/workflow. |
| AC | 7.1 onward | Discovery creates no formal evaluation, status change or behavioural memory entry. |
| AD | 7.1 onward | Work context can be derived with no indefinite raw host-work retention. Fields, TTL and deletion are inspected. |
| AE | 7.5 / 7.6 | Concurrent processes cannot exceed reserved attempt ceilings. Crash/fencing prevents late completion. |
| AF | 7.1 onward | Phase 6 SDK/v1 event and advisory contracts, scope, deduplication and quiet behavior remain compatible, including when discovery is disabled. |
| AG | 7.7 | Existing separate review/preview/publication and expansion retain compatibility and authority. |

Regression entry points include [Phase 5A evidence and inference tests](backend/tests/test_phase5a1.py), [integrated collaboration](backend/tests/test_phase5a8.py), [external ingestion](backend/tests/test_phase63.py), [external guidance](backend/tests/test_phase65.py), [passive concurrency](backend/tests/test_phase66.py), [SDK integrated fixtures](kalai-sdk/tests/phase67.integration.test.mjs) and [migration safety](backend/tests/test_migration_safety.py). Reuse [Phase 6 disposable integration orchestration](backend/scripts/phase67_sdk_acceptance.py) and [browser fixture patterns](kalai-frontend/tests/acceptance) where applicable. Test service contracts directly as well as authenticated routes.

## Migration and rollout decision

Plan additive migrations and indexes. Verify Alembic heads, foreign-key integrity, immutability trigger survival, version/history counts and recovery provenance on disposable populated copies. Guard downgrade or roll back by approved backup/restore after discovery state exists. Avoid destructive rebuilds of legacy SQLite tables and test preservation when a rebuild is unavoidable. Validate concurrency, uniqueness and transaction behavior on both database engines before enabling provider processing on PostgreSQL. Deployment, production approval and the [deferred pilot](REAL_WORLD_PILOT_PLAN.md) remain distinct gates.

Phase 7.1 implements the approved internal allowlist, opt-in and audience, retention and notice, and additive policy/checkpoint design. Closure remediation adds `0031_phase7_clarification` above `0030_phase71_discovery`. The work-scoped clarification table reuses current observation, task-version and approved-reference records. Obsolete work checkpoints are erased. Authorized publication supports an optional exact discovery pin and retains existing readiness and review.

Exact role, modality and recurrence keep a work item on the administrator shortlist until an independent review establishes objective or output fit. Administrators can reuse a reviewed answer within its evidence scope and current reference authority. Equivalent replay preserves observation and interpretation identities. Currentness checks remain part of each request.

Additional host observations, generalized dependencies, live semantic providers and passive-host adoption remain gated. The live migration, target-engine restoration, operational deployment, rollout and pilot each require separate evidence and authorization. [Closure acceptance, prerequisites and restoration](PHASE_7_VERIFICATION.md#phase-7-closure-remediation)

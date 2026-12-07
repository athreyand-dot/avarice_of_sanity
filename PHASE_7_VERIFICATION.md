# Phase 7.1 verification — Authorized workflow evidence

## Implemented scope

Phase 7.1 provides a default-off discovery policy, deterministic source adapters, current observation inspection and short resumable administrator-run batches. It reuses `organizational_observations` and separates Phase 7 records through `workflow71_*` source types and the `workflow_discovery_v1` extraction method. Phase 5A's namespaces, inference links and analysis routes keep their existing semantics.

| Source | Retained facts and eligibility |
|---|---|
| Professional roles | Active tenant-owned role ID and name, or active global role with enabled tenant configuration and a recorded configuration edit or use by a current published tenant task. Discovery skips auto-seeded templates without adoption evidence. |
| Professional responsibilities | Current active tenant-owned responsibility ID and exact version, role ID, title and requirement level. The role must be eligible in the tenant. |
| Published tasks | Current published active tenant task ID, key, version, name, supported modalities and recognized prerequisite kinds with field keys. |
| Explicit relationships | Task-role and task-responsibility associations with exact versions and matching active tenant role eligibility. A responsibility version retains its owning role. A template-only or outdated responsibility pin does not qualify as a current edge. |
| Separately enabled submitted work | Work ID, recognized lifecycle status and modality, exact eligible revision ID/number/status when present, an existing tenant-authorized task/version and role where resolvable, and source creation timestamp. Only authorized active tenant employee roster entries and submitted/reviewed/final work are eligible. |

Source identity uses tenant scope, typed source family and stable source key. Version comes from actual version IDs or a canonical projected fingerprint for mutable rows. Canonical fingerprints include the fact, identity, version and source authority and are independent of current permission. The existing unique key prevents another observation of the same fact. New material facts get a distinct version or fingerprint. Current superseded, withdrawn or inaccessible facts stop appearing immediately on reads. A later reconciliation page records their changed lifecycle. Configuration may retain version lineage. Employee metadata can be physically deleted without affecting the submission, evaluation or unrelated observations.

## Access, notice and retention

The effective grant is a current authenticated Kalai session, existing selected-tenant administration, an active discovery-purpose policy, the permitted audience and family, and the live authority of the source. Ordinary users and actual application credentials cannot manage or run discovery. A Mekanic operating outside tenant administrative membership may process configuration only under the selected policy and cannot read or administer submitted-work data. All direct services apply the same access checks.

Submitted-work processing additionally requires a tenant-member administrator, an explicit roster of active employee memberships, a delivered notice version attested by the administrator and an explicit retention period of 1–365 days chosen under the organization's policy. The service never selects a default retention duration. Notice delivery is an organizational attestation. Kalai also exposes the employee's own notice, enrollment and applicable retention inside the app. The notice distinguishes workflow discovery from ordinary guidance, evaluation and employee performance assessment.

The retention cutoff is calculated from submission creation, including for its retained revision metadata. A new capture does not extend that window. Disablement, missing source, unenrollment and expiry suppress the employee observation on the next authorized read. Normal enabled work passes perform a bounded reconciliation. Administrators can also run retention cleanup while the work family or whole policy is disabled. This slice uses explicit cleanup with no background scheduler. A tenant operating work discovery needs a retention cleanup routine. It should also honor revocations and expiry after restoring a backup before making discovery available.

Submitted-work observations store no employee names or user IDs, titles, content, files, arbitrary inputs, evaluation results, performance judgments or behavioural memory. The roster itself contains internal employee IDs and remains restricted policy data. Security audit records contain policy revision, allowlist/notice and retention changes, scope-safe run state and sanitized outcome. They exclude roster contents, source payloads and credentials. Source and employee audit policies continue to govern historical records.

## Batches and API

- `GET/PUT /api/organizational/discovery/policy` inspects or explicitly changes purpose policy using an expected version. A policy change makes prior-version checkpoints ineligible for resume.
- `POST /api/organizational/discovery/run` begins or resumes a bounded pass. `GET /api/organizational/discovery/status` shows current-scope checkpoints. The result reports the operation, permitted families and their stage, processed eligible/created/reused/changed/invalidated counts, incomplete or limit status and zero provider invocations. Counts describe committed observations for the current batch.
- `GET /api/organizational/discovery/observations` returns current facts and source provenance through bounded keyset pages. It rechecks sources before returning them. `GET /api/organizational/discovery/employee-notice` is self-only. `POST /api/organizational/discovery/purge-work` processes a bounded retention cleanup page.
- **Workflow evidence** provides the admin controls, progress and provenance view. **Discovery notice** exposes the employee's own enrollment. The existing external v1 routes and SDK contracts were kept compatible.

A checkpoint is keyed by tenant, source family and audience partition. Its policy version and operation ID associate the rows of a single pass. It records source key order, upper fence, last committed position, processing stage and update time. Failures are classified in outcome and audit metadata. Policy and batch transactions serialize through the tenant policy row. Observation changes and checkpoints commit together. A failed batch leaves the prior position intact, and retries may resume the same current operation. A later explicit run revisits mutable source families, so a change behind the cursor is eligible on a later pass. There is no unbounded snapshot or global scan in a single request.

## Migration and preservation

Migration `0030_phase71_discovery` follows `0029_phase66_passive`. It adds `workflow_discovery_policies`, `workflow_discovery_checkpoints` and a tenant/source/ID lookup index on the existing observation table. It seeds no tenant policies and does not rebuild any existing table. Recovery preflight recognizes the new head and retains support for the earlier revision. Downgrade guards preserve recovery history and refuse to discard existing discovery authorization or observations.

The populated migration test compares existing rows across the exact `0029 → 0030` boundary, including integration registrations, credentials and mappings, receipts, seeded passive state/budget, organizational observation and inference lineage, evaluation history and recovery archive rows. It compares the four evaluation immutability trigger definitions and verifies SQLite integrity and foreign keys. The fresh migration and Alembic drift check run separately. The migration test runs only against a disposable database. The active development database and running services were outside these checks.

## Bounds and provider evidence

The default page is 25 processed items per family. The request is capped at 100 items across source and reconciliation pages, up to 100 per family, with one lookahead row per processed page. The service checks a five-second processing budget between units of work. A query, lock acquisition or commit already in progress can add elapsed time. Inspection and cleanup pages are capped at 100 rows. No scheduled discovery work runs.

A synthetic 120-role inventory exercised a 10-item first batch, rollback after observation flush, resume from the same operation and two concurrent equivalent continuations. A 10-item continuation used 61 SQL statements and reported 140 ms in the targeted verification run. Statement counts include authorization, source checks, persistence and checkpoint activity. The service duration precedes the final commit and includes no network transport time. These numbers describe the synthetic run, with no inference about production latency. The phase test guards block outbound HTTP, evaluation provider creation and embedding calls. Each discovery response checked in synthetic execution reports zero provider invocations. Existing Phase 6 provider integration tests continue to use local mocks.

## Requirement-level acceptance

| Case | Result | Verification evidence |
|---|---|---|
| A. Administrative opt-in | PASS | Authenticated policy activation followed by a bounded configuration run in API and browser fixtures. |
| B. Disabled execution | PASS | Fresh tenant has version zero and the run endpoint denies access. |
| C. Employee administration | PASS | Authenticated ordinary employee receives denial on read and write. |
| D. Application credentials | PASS | A genuine disposable application credential works on its scoped capability route and is denied by discovery administration. |
| E. Tenant-adopted roles | PASS | Tenant role and explicitly adopted template produce records. |
| F. Published task versions | PASS | Current published version and recognized prerequisite metadata are normalized. |
| G. Applicable responsibilities | PASS | Active tenant responsibility with exact version appears under the authorized role. |
| H. Structured association provenance | PASS | Task-role and pinned task-responsibility associations carry exact identifiers. |
| I. Unadopted templates | PASS | An automatically seeded global configuration is excluded. |
| J. Drafts and revoked configuration | PASS | Draft is excluded and an archived task drops out of the current view. |
| K. Work metadata default | PASS | A finalized work fixture yields no work observation under configuration-only policy. |
| L. Separately authorized work metadata | PASS | The opted-in submission and revision produce metadata only. A neighboring unenrolled source is excluded. |
| M. Notice and retention | PASS | Submitted-work policy without required delivered notice and retention is rejected. Employee sees only their own enrollment. |
| N. Duplicate suppression | PASS | An unchanged pass reuses observation IDs and creates zero new observations. |
| O. Changed source version | PASS | New task publication creates versioned provenance and retires the prior current version. |
| P. Revoked source | PASS | Current query suppresses inactive task evidence and a reconciliation pass handles the earlier record. |
| Q. Unrelated observations | PASS | Task changes leave role observation IDs unchanged. |
| R. Tenant isolation | PASS | Lookalike role and task terminology in a second tenant provide no evidence in the first tenant. |
| S. Direct access denial | PASS | Service calls reject ordinary employee and invalid session contexts. |
| T. In-flight authorization and source checks | PASS | A source changed after staging triggers rollback. Policy versions gate continuation, and policy/batch writes serialize in the SQLite fixture. |
| U. Bounded durable progress | PASS | The first ten-item request reports incomplete and a resumable operation ID. |
| V. Interrupted resume | PASS | A staged failure is followed by successful continuation of the same operation without lost or duplicate observations. |
| W. Atomic cursor | PASS | An injected exception after flushing a fact leaves both observation count and cursor at the previous commit. |
| X. Concurrent equivalent execution | PASS | Two sessions resume one operation and commit 20 distinct observations in total. |
| Y. Policy change and checkpoint invalidation | PASS | Resume under the prior policy version is rejected. |
| Z. Incomplete results | PASS | A truncated page identifies the processing limit and unresolved coverage. |
| AA. Evaluation and memory boundaries | PASS | Formal evaluation and behavioural-memory counts are unchanged after discovery. |
| AB. Operational configuration boundaries | PASS | Source roles, responsibilities, tasks, memberships and grants are unchanged. |
| AC. Zero inference | PASS | Provider/embedding guards and response counters verify deterministic execution. |
| AD. Phase 5A compatibility | PASS | Existing evidence, candidate relationship, clarification and publication regression paths and populated lineage preservation. |
| AE. Phase 6 compatibility | PASS | Existing backend integration tests and the real SDK-backed Phase 6.7 browser scenario, with separate SDK transport results reported below. |

## Verification runs

Counts for dedicated tests and targeted migration checks are subsets of the full backend run. Browser and SDK transport harnesses are separate.

| Run | Result |
|---|---|
| Complete backend suite after final code changes | 348 passed, 3 skipped in 16m 19s. The skips were live MinIO, live Groq vision and Windows symlink privileges. One existing Starlette/AnyIO deprecation warning. |
| Dedicated Phase 7.1 | 6 passed in the focused run. |
| Targeted Phase 7.1, recovery and migration safety | 28 passed, 1 skipped. The Windows symlink test lacked the required privilege. |
| Browser acceptance | 2 passed on separate disposable services. One was Phase 7.1 administrator discovery and one was Phase 6.7 SDK-backed inspection. |
| SDK units | 15 passed. |
| Phase 6 SDK transport harness | 14 Node HTTP scenarios, 4 separate-process coordination scenarios and 3 in-flight authorization/currentness scenarios passed. The 11 enclosing Python cases include four Node-launch wrappers. |
| Python compilation | 129 production, migration, test and script source files compiled in memory. |
| Frontend and source compilation | Lint, TypeScript and production Vite build passed. All 138 Python sources in the application, migrations, tests and scripts compiled in memory. |

## Remaining limits

The work policy relies on the tenant administrator's documented notice-delivery attestation and uses bounded administrator cleanup. Each manual pass operates over a key fence and live source eligibility. Changes behind a cursor are discovered in a subsequent pass. Published task or role candidates, inferred workflows and workflow discovery for external hosts are outside this release. PostgreSQL runtime, genuine tenant enrollments, authenticated production reference inventory, production host compatibility, security and guidance accuracy remain unverified. The real-world pilot remains deferred. No migration was applied to the active development database.

## Phase 7.2 recurring work patterns

From **Workflow evidence**, a tenant administrator can select a submitted-work observation and assess recurrence for its recorded task, professional role and modality. The assessment requires authorized submitted-work and task source families and a current published task observation with the exact pinned version. It counts one case per distinct internal submission ID and retains supporting work-observation links. Repeated capture, concurrent assessment and multiple revisions of the same submission cannot increase case count. Two or more distinct cases support a contextual candidate. A single case remains unverified. If the observed modality differs from explicit published review configuration, the service retains both kinds of evidence and reports a review compatibility discrepancy. That discrepancy establishes no operational judgment about the work.

`POST /api/organizational/discovery/patterns/{observation_id}` assesses one scope. `GET /api/organizational/discovery/patterns` lists current revalidated candidates in pages of at most ten. Assessment limits the authorized work sample to 25 observations and reads one lookahead to flag coverage limits. Work observations are filtered through live tenant, roster and retention checks. Linked facts are verified again during assessment and reads. Stable fingerprints preserve revisions on unchanged replay. Phase 7.1 normalization invalidates affected scopes and dependent task/work observations. Other scopes keep their existing versions.

The service reuses the Phase 5A inference, source link and conflict records under a discovery-only entity type. Scope and evidence are excluded from legacy inference lists, clarification and guidance context. Work retention cleanup removes the affected work link, conflict and derived summary and leaves an unavailable revision marker. No migration, provider calls or additional source adapters are needed. A retained submission ID can establish a distinct record. The metadata cannot detect duplicate business work submitted under separate IDs or identify synthetic records mixed into real tenant data. No review, handoff or output patterns are inferred in this slice.

| Scoped acceptance | Result | Observed behavior |
|---|---|---|
| E. Independent source records | PASS | A second distinct submission supports a scoped candidate. |
| F. Duplicate support | PASS | Multiple revisions count as one submission and concurrent equivalent assessments return the same revision. |
| S. Material change | PASS | A new revision invalidates the old view and creates a distinct inference revision with lineage. |
| T. Unchanged evidence | PASS | Reassessment retains the existing supported revision when the fingerprint agrees. |
| U. Contradictory evidence | PASS | A published review-modality mismatch retains the task and submitted-work evidence as a scoped discrepancy. |
| Y. Unrelated scope | PASS | The discrepancy and later work invalidation leave the supported text scope usable. |
| Authorization and deletion | PASS | Ordinary and foreign callers cannot assess the protected scope. Revocation hides the pattern and purge removes links without altering original submissions. |
| Bounded coverage | PASS | A 28-submission fixture returns a capped sample of 25 and flags limited coverage. |

Targeted backend regression passed **29 tests**, including three dedicated Phase 7.2 tests plus Phase 7.1, Phase 5A inference and clarification, and Phase 6.6 passive guidance. The existing Phase 7.1 disposable browser regression passed. Frontend lint, TypeScript, production build and Python compilation passed. The Phase 7.2 assessment endpoint was exercised directly in the backend suite. Live PostgreSQL and the deferred real-world pilot remain unverified.

## Integrated Phase 7 verification

The final deterministic slice adds administrator context inspection and claim verification to **Workflow evidence**. A valid recorded task pin takes precedence. Unbound work gets a bounded shortlist across published tasks using recorded role and modality, with two independently validated historical submissions required to support a unique candidate. Ambiguity and contradictory pins block selection. The same view shows current configured responsibility links and distinguishes them from observed contributions.

Workflow variants use task version, role and modality. The graph describes optional and required inputs, the recorded work and an exact revision where present. File-input links require a separate purpose switch and an updated attested notice. The check reads a single identifier from an explicitly declared file field and requires a valid same-owner file and one eligible producer observation. Neither timestamps nor shared wording can establish a cross-work edge. Claim verification rechecks the graph and exact observation references. A bounded unresolved recognition can return one deterministic clarification key for an administrator.

The administrative advisory endpoint requires an explicit switch and current task-role access checked by shared intelligence. It uses the deterministic mode with provider invocation disabled. The discovery publication preview requires its own switch and an authorized existing proposal explicitly reusing the matched task. It applies the normal readiness gate and reports matching existing publication lineage. It creates no publication operation. Legacy SDK v1 and ordinary publish entry points remain separate and compatible.

### Acceptance by scope

| Roadmap cases | Result for delivered scope |
|---|---|
| A–D | Exact task pins, unique corroborated recognition, ambiguity, insufficient support and cross-tenant denial exercised. Phase 6 explicit/mapped resolution covered by existing regressions. |
| E–F | Phase 7.2 distinct-case support, revision deduplication and equivalent replay covered. |
| G–H | A synthetic recorded file-input link verifies. An asserted link without matching record evidence fails even with a valid observation ID. |
| I–K | Configured responsibility links require the actual recorded role and published version. No responsibility or review authority is inferred. |
| L–O | Existing multi-organization passive SDK fixtures exercise Marketing, Manufacturing, Accounting and cross-functional Marketing. The new workflow acceptance exercises authorized internal records. Cross-department review and handoff graph extraction remains outside the current source scope. |
| P | Synthetic lookalike tenants and foreign seed reads checked through authenticated routes. |
| Q–T | Existing departmental and reference authorization regressions, discovery expiry and retention, superseded task suppression and immediate file-link revocation checked. |
| U–V | Conflicting or ambiguous task evidence and distinct task/role/modality variants remain separate. |
| W–Z | Verified structured evidence suppresses clarification. Insufficient evidence yields a stable question key. Fabricated relation or source IDs fail deterministic verification. |
| AA–AD | Admin advisory runs through normal task authorization without provider calls. Unauthorized roles fail. Publication preview retains grounding blockers and creates no operational modification. Submissions and evidence remain under the existing retention policy. |
| AE | The new deterministic routes make zero provider calls. Live provider budgets for discovery remain gated. Phase 6 retains its existing request and invocation controls. |
| AF–AG | Existing passive SDK/browser behavior and normal proposal review and publication are exercised. Discovery preview uses the same readiness gate. |

The deterministic graphs are rebuilt on inspection instead of maintaining a separate workflow store. They do not resolve undocumented handoffs, cross-owner file transfers, review sequences or arbitrary loops. Task input descriptors and the opaque unavailable-pin marker change observation fingerprints. The next bounded discovery pass refreshes older task and work observations before the new context is available. Existing historical evaluations require no rewrite. No migration follows `0030_phase71_discovery` for these changes. Validation uses isolated fixtures, with the production enablement and PostgreSQL gates still open.

### API and measured verification

The administrator actions sit under `/api/organizational/discovery/context/{observation_id}`. The read operation inspects work context. `POST /verify` checks one typed assertion and `POST /advisory` runs deterministic readiness. `POST /publication-preview/{session_id}/{proposal_id}` validates the expressly selected proposal task and returns the existing readiness result and matching publication mapping history. The preview supplies no publication authority. An unavailable pin is represented as a conflict even if historical evidence could suggest another task.

A measured context inspection for an explicit synthetic task with two authorized supporting submissions used 39 SQL statements and zero provider attempts. The sample includes authentication, live source validation and evidence projection. It is a fixture measurement.

| Verification | Result |
|---|---|
| Full backend regression | 355 passed and 3 skipped in the repeat run on disposable SQLite. The skips were live MinIO, live Groq vision and Windows symlink privileges. The full suite includes recovery, populated migration preservation, Alembic drift and evaluation immutability tests. |
| Dedicated discovery regression | 13 passed across Phases 7.1, 7.2 and the new context tests. This focused run includes the final prerequisite normalization and exact publication-lineage assertions. The discovery test count is a subset of the full backend count. |
| Browser acceptance | 3 passed. The two discovery scenarios covered configuration opt-in and recurrence through deterministic workflow advisory. The third was the Phase 6.7 SDK host display and dismissal scenario. |
| SDK units | 15 passed. |
| SDK transport | 14 Node HTTP scenarios, 4 separate-process checks and 3 in-flight currentness checks passed across the isolated runs. Accumulated loopback traffic hit an existing test-process request limit in the combined run. Phase 6.7 passed in a fresh isolated process with the same production limiter. |
| Frontend and Python | Lint, production build and source compilation passed. |

## Phase 7 closure audit

**Disposition.** Accept the tested deterministic administrator path on isolated SQLite. Hold full roadmap closeout and production rollout. One retention gap was reproduced. Several original acceptance cases remain partial or apply to separately gated sources and capabilities.

**Audit evidence.** Reviewed the roadmap, policy, API, source projection, pattern lifecycle, preview and migration code. Reran the three dedicated discovery modules in a disposable environment. **13 passed** in 52.95 seconds. The recorded 355 passed and 3 skipped backend run, browser runs and SDK checks are prior regression evidence. The audit did not rerun those suites, query the active development database, enable live provider processing or apply a migration.

### Findings and closure criteria

| Priority | Finding and evidence | Closure criterion |
|---|---|---|
| Medium | Work purge leaves prior-policy checkpoint identifiers. In a disposable tenant, processed one of two enrolled submissions, disabled discovery and completed work purge. The submitted-work observation count became zero, while the previous checkpoint still contained its submission-ID cursor and fence. The prior policy cannot resume through the API. The identifiers still persist in storage. [Checkpoint creation and progress](backend/app/workflow_discovery.py#L346) · [Work purge](backend/app/workflow_discovery.py#L562) | Invalidate and erase or redact obsolete work checkpoint positions when the purpose is revoked or the work is purged. Cover partial processing, policy change, completion and restoration in regression checks. |
| Medium | Unbound recognition can return `supported` when the role and modality leave one published task and two matching historical submissions. Its decision has no independent objective or work-output signal from the unbound record. That supports a bounded administrator suggestion. Roadmap cases B and D require stronger evidence for general recognition. [Recognition decision](backend/app/workflow_context.py#L68) | Require independent approved structured fit evidence before treating an unbound association as verified beyond the administrator shortlist, or explicitly accept the delivered narrower recognition criterion. |
| Scope gap | Verification confirms exact deterministically rebuilt edges and returns a fingerprint for an unresolved administrator question. There is no durable question routing, reviewed-answer reuse in this path, or approved provider attempt and fencing budget. [Clarification](backend/app/workflow_context.py#L216) · [Claim verification](backend/app/workflow_context.py#L296) | Record these as separate gated work or verify their evidence and lifecycle before claiming the broader 7.5 and AE acceptance. |
| Scope gap | Publication preview checks an expressly selected reused task and displays existing matching version lineage. The returned discovery fingerprint is a preview result. The ordinary publication request has no discovery fingerprint pin. Existing proposal readiness and publication authority are preserved. [Discovery preview](backend/app/main.py#L5523) · [Publication request](backend/app/schemas.py#L307) | Accept a preview-only handoff, or add an explicit provenance pin and stale-discovery rejection to the authorized publication workflow before claiming adoption of exact discovery revisions. |
| Release gate | The code requires schema `0030_phase71_discovery`. Prior verification covers fresh and populated disposable SQLite, Alembic drift and historical preservation. The supplied development baseline is `0029_phase66_passive`. This audit made no live revision query. PostgreSQL, the current release artifact, authenticated deployment and restoration after purpose revocation lack fresh release evidence. [Migration](backend/alembic/versions/0030_phase71_discovery.py) · [Rollout decision](PHASE_7_IMPLEMENTATION_PLAN.md#migration-and-rollout-decision) | Verify the chosen release on its target engine, rehearse backup and recovery with current retention policy, perform an authorized migration and authenticated smoke checks, and keep the deferred pilot separate. |

### A–AG closure classification

**Pass** refers to the delivered deterministic scope. **Partial** means that evidence supports a narrower behavior than the original criterion. **Gated** means the source, provider or workflow authority remains outside the approved live scope.

| Cases | Disposition | Basis |
|---|---|---|
| A, C | Pass | Explicit current recorded pins take precedence and ambiguity stays unresolved. Existing SDK tests cover explicit and mapped routes. |
| B, D | Partial | Role, modality and prior pins are checked. Objective and output discrimination for otherwise similar work remain unverified. |
| E, F | Pass | Distinct enrolled submission IDs support recurrence. Revisions and retries of one submission count once. Separate submission IDs do not prove separate business activity. |
| G, H | Pass within file-link scope | Timestamp-only evidence cannot produce a graph link. An exact, valid, same-owner configured file input links a unique eligible producer. Cross-owner and general output-version dependencies stay gated. |
| I | Partial | Task and responsibility results are role-scoped. Integrated recurring contributions across multiple eligible functions were not independently verified for the new path. |
| J, AB, AC | Pass | Discovery and previews leave operational authority, formal evaluations and behavioural memory in existing flows. |
| K, L–O | Gated for new discovery | Existing Phase 6 domain and collaboration tests demonstrate compatibility. The new graph lacks review and handoff data for the specified cross-functional variants. |
| P | Pass | Foreign seeds and tenant crossings are denied in the dedicated tests. |
| Q, R | Gated for new source adapters | Existing department and reference revocation checks remain in the regression record. The new discovery path has not acquired those sources. |
| S, U, Y | Pass | Changed observations replace affected recurrence revisions, discrepancy evidence remains traceable, and unrelated scopes remain usable. |
| T | Partial | Equivalent replay preserves revision identity and adds no provider work. Context is rebuilt to revalidate live sources. |
| V | Partial | Task, role and modality variants and optional inputs are exercised. Time-bounded variants, generalized loops and review/handoff stages are not established. |
| W, X | Partial | A verified pin suppresses the question and unresolved work gets a deterministic key. Question delivery and approved answer reuse are outside this path. |
| Z | Pass for structural claims | Invalid relation or observation claims fail against the live graph. Provider-assisted semantic claims remain gated. |
| AA | Pass for administrator advisory | Separate opt-in and current task-role authorization precede deterministic advisory. Passive-host reuse of inferred associations remains gated. |
| AD | Partial | Work contents are excluded and work observations are purged. The reproduced obsolete checkpoint metadata remains. |
| AE | Gated | No discovery provider dispatch occurs. Optional provider reservation ceilings and crash fencing are unverified. |
| AF, AG | Pass for compatibility | SDK and browser regression and existing proposal publication gates are evidenced. Discovery publication remains a preview with existing mapping lineage. |


## Phase 7 closure remediation

Remediation applies to the authorized, deterministic administrator path. The original A–AG criteria remain in the implementation roadmap. The classifications below supersede those in the closure audit.

### Findings and changes

| Finding | Result | Implementation and evidence |
|---|---|---|
| Work checkpoint retention | PASS on disposable SQLite | Policy changes erase submitted-work checkpoint positions. Purge removes the positions before reconciliation. Resume revalidates cursor and fence eligibility and erases obsolete work state before rejecting a stale continuation. Configuration progress is preserved where eligible and old operation IDs cannot resume after a policy change. Tests cover partial and completed passes, roster changes, disablement, expiry, concurrent cleanup and preservation of unrelated configuration and work. |
| B and D. Unbound task recognition | PASS for independently reviewed evidence | Exact live recorded bindings remain explicit. Role, modality, a unique published task and recurrence can shortlist an unbound item. Promotion requires a current task-version attachment to an approved objective or output reference and an independent administrator's confirmation that it applies to that work. Wrong-purpose references fail and ambiguity remains visible until authorized evidence distinguishes a candidate. Automated semantic discrimination remains gated. |
| W and X. Deterministic clarification | PASS for administrator routing | Staff with tenant administration authority open one durable question per evidence scope. One administrator submits the typed reference answer. A different authorized administrator reviews it. The lifecycle records pending, answered, reviewed, rejected, resolved and invalidated states. Current reviewed evidence resolves the question on reuse. Changed scope, revoked evidence or lost authority prevents reuse. Work purge removes the associated question and typed proof. |
| Publication provenance | PASS for exact task reuse | Preview returns an optional observation and evidence fingerprint pin. Publication revalidates with current tenant authority and runs the existing readiness, grounding and review checks. The selected mapping must reuse the exact task and version. The existing publication history stores the fingerprint and exact task/version with the proposal entity. The pin test exercises blocked, unauthorized, successful, equivalent replay and stale requests. Existing Phase 5.5/5.6 tests cover manual and expansion publication. |
| Migration and restore | PASS on disposable SQLite. Target-engine release is GATED. | New revision `0031_phase7_clarification` adds one work-scoped table and removes prior-policy work positions. The populated rehearsal preserves the 0029 records and immutability triggers. The 0030 checkpoint fixture preserves eligible and configuration state. The offline sanitizer resets employee discovery on a backup taken before revocation and erases restored work positions and observations. |

The existing onboarding clarification rows require an onboarding session. A separate work-scoped row avoids creating a synthetic onboarding session and uses the existing observation and task-reference records. The row retains the scope fingerprint, exact proof, status and administrator identities. Audit events record the question ID and, where applicable, the proof fingerprint. Reference document bodies are outside discovery reads. No external notifications or new raw work fields are used.

- [Checkpoint, purge and restore service](backend/app/workflow_discovery.py), [migration](backend/alembic/versions/0031_phase7_clarification.py) and [recovery schema checks](backend/app/integrity_recovery.py).
- [Context and clarification lifecycle](backend/app/workflow_context.py), [approved-reference checks](backend/app/workflow_clarification.py), [API routes](backend/app/workflow_discovery_routes.py) and [Workflow evidence administration](kalai-frontend/src/WorkflowDiscoveryPage.tsx).
- [Publication workflow](backend/app/main.py), [request schema](backend/app/schemas.py), [focused remediation tests](backend/tests/test_phase7_remediation.py), [context and publication tests](backend/tests/test_phase7_context.py) and [populated recovery tests](backend/tests/test_integrity_recovery.py).

### Updated A–AG acceptance matrix

| Case | Result | Evidence and limits |
|---|---|---|
| A | PASS | Current explicit task/version and role bind exactly. Existing SDK regressions exercise configured mappings. |
| B | PARTIAL | The deterministic criterion passes. An independently reviewed approved objective or output reference distinguishes a candidate in the unbound fixture, alongside current function and task configuration. The original combined objective and output criterion has no separate verification. |
| C | PASS | Two eligible current candidates remain ambiguous without distinguishing evidence. |
| D | PARTIAL | Lookalike recurrence stays provisional and wrong-purpose structured evidence is rejected. Separate reviewed fixtures cover objective and output. Recognition of different objectives or outputs within the same eligible reference category still depends on the independent administrator's review. |
| E | PASS | Two distinct eligible submissions support a scoped recurrence. |
| F | PASS | Revisions and retries of one submission count as one case. |
| G | PASS | Adjacency supplies chronology only. |
| H | PARTIAL | An exact, notice-authorized same-owner file link establishes a candidate dependency. Cross-owner and generalized output-version links require authorized producer and consumer records. |
| I | PASS | One enrolled employee contributed in two eligible functions. Each case retained its own role and task-version scope. |
| J | PASS | Recorded contributions leave formal role and responsibility records intact. |
| K | GATED | Discovery needs an authorized recurring review source. Existing review authority stays in the operational workflow. |
| L–O | GATED | Phase 6 fixtures cover Marketing, Manufacturing, Accounting and cross-functional context. Discovery requires separately approved review, handoff, output and cross-department sources for these cases. |
| P | PASS | Tenant isolation, guessed foreign observations and lookalike configuration are exercised. |
| Q | GATED | Department reference access is rechecked before an approved answer is reused. General collection from departmental sources needs a separate adapter and revocation race tests. |
| R | PASS | Revoking the exact approved reference invalidates the reviewed result before reuse. Exact version, current permission revision and present authorization are checked. |
| S | PASS | Material observation changes retire prior context. Pattern reassessment creates a linked revision in the existing inference store. |
| T | PARTIAL | Equivalent replay preserves observation and recurrence revision identity, skips observation writes and incurs zero provider calls. Context still rebuilds bounded candidate and graph results from live data. Full equivalent-context compute avoidance has no verified result. |
| U | PASS | Configured modality contradiction preserves the discrepancy and its supporting work and task observations. |
| V | PARTIAL | Live variants preserve exact task, role and modality, optional inputs and recorded repeated revision metadata. Time-bounded variants, generalized loops and review/handoff transitions need additional eligible records. |
| W | PASS | An exact live binding or an eligible reviewed answer resolves the question. Repeat reads reuse the reviewed answer while authority is current. |
| X | PASS | A complete bounded search with a material gap can open one deduplicated question for the tenant's administrators. Incomplete coverage suppresses the request. |
| Y | PASS | Unrelated uncertainty and changed evidence stay within their own inference and work scopes. |
| Z | PARTIAL | Invalid structural claims and locators fail against the rebuilt live graph. Semantic provider claims remain gated. |
| AA | PARTIAL | Scoped administrator advisory reuses verified current context. Passive-host adoption of an inferred association remains gated. |
| AB | PASS | Candidate context leaves access, approvals and operational activation in existing workflows. |
| AC | PASS | Discovery preserves formal evaluations and behavioural memory. |
| AD | PASS | Approved work metadata and typed proof are bounded by work eligibility and retention. Revocation erases obsolete positions and purge removes derived work evidence. Restores use the offline quarantine step below. Additional host evidence is gated. |
| AE | GATED | Deterministic discovery has zero provider calls. Isolated tests for provider reservation ceilings and crash fencing require an approved provider design and execution authorization. |
| AF | PASS | Existing v1 SDK transport, deduplication, scope and passive browser behavior pass in disposable fixtures. |
| AG | PASS | Existing proposal review, readiness, publication and expansion retain their authority. Optional discovery provenance is pinned to exact task reuse. |

### Performance and provider evidence

A disposable SQLite fixture with two submitted work cases recorded one explicit context read at 41 SQL statements and 95.8 ms and an unchanged discovery pass at 59 statements and 140.3 ms. The pass inspected eight facts, reused all eight, created or changed zero observations and advanced six checkpoints. Both requests reported zero provider invocations. The focused backend fixtures fail on outgoing HTTP, inference construction or embedding calls. These are single local samples taken while the regression suite was running. SDK fixtures separately use a synthetic provider to exercise existing Phase 6 controls.

### Fresh verification results

| Run | Observed result |
|---|---|
| Complete backend regression | 363 passed, 3 skipped, and no failures in 15m 07s on the final code. The skips were live MinIO because no endpoint and credentials were configured, live Groq vision because the run excluded live inference, and protected-path symlink coverage because Windows denied symlink creation. One Starlette/AnyIO deprecation warning remains. |
| Focused discovery | 21 passed on the final discovery code. A separate run with the populated recovery case included passed 22 tests. |
| Restore rehearsal | Fresh head and the sanitizer's path guard passed. On a populated backup taken before revocation, the CLI removed one work observation and erased the work checkpoint. The restored API reported work discovery disabled and returned HTTP 409 to the old continuation. The configuration observation remained available. |
| Browser acceptance | 3 passed across separate disposable services. Two covered administrator configuration and workflow evidence. One covered real SDK transport to the Phase 6.7 host display, dismissal and resolution flow. |
| SDK unit and transport | 15 unit tests, 14 Node HTTP scenarios, 4 separate-process coordination checks and 3 in-flight authorization/currentness checks passed. The 11 Python harness cases include the four Node-launch wrappers. |
| Frontend | Lint, TypeScript and production Vite build passed. |

### Migration, restore and authenticated smoke procedure

1. Record the approved release artifact, target engine, revision, application version and current tenant-purpose controls. Take an engine-native consistent backup. Record its checksum, row and version counts, immutable evaluation and audit history and the backup's access and retention controls.
2. Restore into an isolated target-engine environment before enabling the API or workers. Rehearse the upgrade from the deployed revision through `0030_phase71_discovery` and `0031_phase7_clarification`. Check the sole Alembic head, drift, foreign keys, row preservation, immutability, transactional rollback and concurrency. In particular, race policy revocation and purge against a resume, and try a stale publication pin.
3. Sanitize the restored copy before serving traffic. A pre-revocation snapshot can contain a previously valid roster and has no way to infer the later revocation. In disposable SQLite use [the guarded sanitizer](backend/scripts/sanitize_disposable_discovery_restore.py) after upgrade. Set `ENVIRONMENT=test`, `PYTHON_DOTENV_DISABLED=1`, `KALAI_ALLOW_DISPOSABLE_MIGRATION=1`, and point both `DATABASE_URL` and `KALAI_DISPOSABLE_DATABASE_PATH` to the same absolute disposable SQLite copy. From `backend` run `python scripts/sanitize_disposable_discovery_restore.py`. Verify work purpose and roster are inactive, work positions, observations, dependent patterns and clarification proof are absent, and eligible configuration and protected history are preserved. For PostgreSQL, rehearse the equivalent application cleanup transaction and backup media retention on an authorized isolated instance before permitting a live restore. Authorize a fresh work policy and delivered notice before re-enrollment.
4. Only after the target-engine rehearsal and deployment authorization, run the release migration during the approved window. Confirm revision and API health. Use tenant-admin, employee and foreign tenant or app sessions to test expected access decisions. On an approved synthetic tenant, verify default-off behavior, configuration-only collection, work enrollment and purge, exact recognition, clarification reuse, stale pin rejection, manual readiness and passive SDK compatibility. Verify zero discovery provider calls and intact formal evaluation history.
5. If a migration or authenticated smoke check fails, isolate the application, preserve the failed copy for review and recover the approved backup under the same quarantine steps. Existing history can block downgrade. Treat live enablement as a separate release decision.

### Remaining gates

| Capability | Evidence or authorization required |
|---|---|
| Additional host sources and generalized dependencies | Approve source and field allowlists, notice, purpose, TTL and deletion. Verify exact producer/consumer evidence and version lineage, cross-owner and departmental grants, contradictions and revocation races. |
| Cross-functional review and handoff discovery | Approve the source scope first. Verify the L–O scenarios with explicit role, review and transition records and replay the same cases after revoking relevant authority. |
| Semantic inference and crash fencing | Approve provider, data boundary and budget. Test bounded retrieval, false claims, concurrent reservation ceilings, crash recovery, stale completion and zero-call deterministic fallback. |
| Passive-host adoption | Approve the host surface and authority boundary. Verify inferred-scope opt-in, live revalidation, quiet replay and current explicit guidance precedence across SDK host fixtures. |
| Target engine, deployment and production | An authorized isolated PostgreSQL instance and release rehearsal are required. Obtain live migration and deployment approval after recovery and authenticated smoke checks. Obtain separate authorization for production enablement and a real employee pilot. |

### Readiness verdicts

| Decision | Verdict |
|---|---|
| Deterministic Phase 7 implementation | PASS in the verified administrator scope. |
| Full original Phase 7 roadmap | PARTIAL. See the remaining scope, source and provider gates in the matrix. |
| Phase 8 implementation readiness | PASS for separately authorized engineering on the existing feedback, evaluation and tenant authorization contracts. Any later dependency on gated Phase 7 capabilities inherits their gates. Phase 8 remains planning-only in this delivery. The repository review found Phase 8 plans and no standalone Phase 9 implementation plan. |
| Operational deployment | GATED. PostgreSQL migration, constraints, concurrency, recovery and authenticated deployment remain unverified. The last documented active development revision is `0029_phase66_passive`, and this work did not access or migrate it. |
| Production rollout | GATED. Target-engine release evidence and explicit rollout approval are pending. The real employee pilot remains deferred. |


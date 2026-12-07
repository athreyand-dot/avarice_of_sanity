# Phase 6.1 verification

Phase 6.1 extracts the review orchestration that previously lived in the submission, revision, and dedicated Copywriting routes. Those routes still format the existing HTTP responses. The internal service accepts a verified Kalai identity and typed work or formal-review input without requiring an HTTP request. [Architecture and mode contracts](./PHASE_6_ARCHITECTURE_PLAN.md#19-phase-61-internal-intelligence-service)

## Execution and data boundaries

| Mode | Authorization and persistence |
|---|---|
| Advisory | An active tenant member and eligible assigned role are required. Returns deterministic work guidance. The only persisted records are applicable resource authorization audits. |
| Readiness | Uses the same authorization and verifies structured, task-scoped prerequisites and exact upstream versions. The deterministic path has zero provider calls. |
| Requested review | Checks current evaluation grants before invoking the existing text or vision evaluator. The review has no submission lifecycle, formal history, manager review, reporting entry, or behavioral-memory write. |
| Formal evaluation | Loads a real tenant-bound submission and optional revision for the submitter or an authorized manager. Successful execution commits immutable events, applicable memory, workflow status, and success audit together. A keyed retry rechecks authorization and returns the original receipt. |

Approved references, handoff visibility, and permission revisions come from the existing Phase 5A services. The provider receives authorized provenance and evidence from the current task scope. Supported organizational interpretations have version-matched provenance and candidate relationships retain contextual status. Published configuration carries decisions from earlier onboarding and clarification. The current schema has no direct task binding for unrestricted onboarding answers, so the service uses the published decisions and task-specific handoff clarification.

## Verification environment

Backend and browser tests use independent disposable SQLite databases, local disposable storage and embedding caches, disabled dotenv, blank paid provider credentials, and loopback-only backend network guards. The backend runner validates the actual SQLAlchemy URL before importing the application. The browser runners verify each database target before a fresh isolated startup and allocate separate service ports. The active development database and existing services were outside the verification runs.

| Check | Result |
|---|---|
| Complete backend suite | 288 passed, 3 skipped, 1 existing Starlette deprecation warning in 8m 24s. The 8 dedicated Phase 6.1 tests are included in the total. |
| Focused backend | 10 passed, including all 8 dedicated Phase 6.1 tests and 2 existing evaluator-routing regressions |
| Python compilation | 106 source files compiled |
| Frontend lint | Passed |
| Frontend production build | Passed |
| Isolated browser acceptance | 11 unique scenarios passed across Phase 5.5, 5.6, 5.7, and 5A.4 through 5A.7 |
| Paid inference | 0 calls |

Browser coverage included one Phase 5.5 publication and evaluation case, one Phase 5.6 expansion case, five Phase 5.7 cases, and one case each for clarification, departmental access, handoffs, and upstream context. The disposable browser caches exercised keyword fallback. The backend suite uses deterministic vector fixtures.

The dedicated mock counted zero provider calls for advisory, readiness, and blocked reviews. It counted one invocation for an authorized requested review, one across two concurrent keyed formal requests, and one attempted invocation in the formal failure case. Only the keyed formal success wrote evaluation history. The failure case wrote a failure audit and left the tracked formal records unchanged.

The complete backend run included legacy Copywriting, universal and dynamic-role text and image evaluations, Phase 5 adaptive onboarding, Phase 5A.1 through 5A.8, resource authorization and revocation, upstream context, concurrent handoffs and notifications, transaction failures, evaluation immutability, and recovery and migration-safety regressions. The three skips were the Windows symlink privilege check, the real MinIO integration, and live Groq vision.

## Requirement traceability

| Requirement | Status | Evidence |
|---|---|---|
| A. Legacy Copywriting evaluation | PASS | Existing Copywriting score, evidence, manager review, and role-routing regressions |
| B. Dynamic professional roles | PASS | Published role/task assignments and the Phase 4 dynamic Copywriter regression |
| C. Image evaluation | PASS | Existing image upload, review, revision, corruption, and provider-failure regressions |
| D. Text evaluation | PASS | Existing text evaluation and revision regressions |
| E. Advisory without a submission or revision | PASS | Direct advisory against a published task |
| F. Advisory and requested-review persistence | PASS | Before-and-after database row comparisons, report equality, and scoped security audit assertions |
| G. Deterministic readiness provider calls | PASS | Mock counter stays at zero |
| H. Immutable formal event | PASS | Real submission state, event history, memory, and rejected event mutation |
| I. Accounting-to-Marketing upstream context | PASS | Both direct output and the captured review-provider context contain the authorized source version |
| J. Manufacturing-to-Marketing upstream context | PASS | Both direct output and the captured review-provider context contain the authorized source version |
| K. Permission revocation | PASS | Revoked evidence disappears, the fingerprint changes, and the blocked review makes zero provider calls |
| L. Company isolation on direct calls | PASS | A second company is denied by tenant and by foreign task identifier |
| M. Unauthorized execution stops before inference | PASS | Wrong tenant, unsupported role, same-tenant non-owner, and revoked upstream grants |
| N. Unsupported authority claims | PASS | Unknown fields are rejected and requested roles are verified against the database |
| O. Targeted clarification | PASS | Missing content requests the exact missing input and stale evidence retains its own state |
| P. Sufficient context avoids clarification | PASS | Complete and current prerequisites yield an empty clarification list |
| Q. Provider failure creates no successful history | PASS | One deterministic failed provider attempt, unchanged formal state, and a failure audit |
| R. Request-independent service | PASS | Dedicated tests call the service with a session, token, and typed input |
| S. HTTP compatibility | PASS | Existing submission, revision, Mekanic, workflow, and dedicated Copywriting routes |
| T. Concurrent and repeated persisted operations | PASS | Two concurrent calls with one key produce one event and one memory update. A later retry returns the same receipt. |
| Task-scoped organizational interpretations | PASS | Existing entity and relationship inference outputs projected through exact authorized versions |
| Direct reuse of private onboarding answers | PARTIAL | Existing answers apply through published configuration. Task-scoped handoff clarification is resolved separately. |
| Context reuse and invalidation | PASS | Fresh authorization on each call, bounded intra-operation reuse, and relevant-evidence fingerprints |
| Development database isolation | PASS | Explicit disposable database checks and guarded application startup |
| Live authenticated development browser acceptance | NOT TESTED | Browser acceptance uses isolated authenticated synthetic fixtures |
| Real-world evaluation accuracy | NOT TESTED | Provider mocks establish functional behavior and evidence handling |

Each operation resolves permissions and provider context afresh. An idempotency key identifies a formal retry. Existing HTTP review actions preserve explicit repeat-review behavior. Upstream verification covers reference-backed handoff records and published task associations.

## Phase 6.2 external application registration and authentication

### API contracts

Management uses the existing Kalai login bearer and authorized tenant selection. Application and credential list responses omit the secret and its verifier. The administration page keeps the issued value in memory until it is hidden, the selected application changes, or the page is left.

| Route | Contract |
|---|---|
| `GET /api/external-applications` | List registrations in the selected tenant. Supports `limit` and `offset`. |
| `POST /api/external-applications` | Register with `name`, optional `description`, and explicit `scopes`. |
| `GET, PATCH /api/external-applications/{app_id}` | Inspect registration or update `name`, `description`, `scopes`, and `enabled`. |
| `GET, POST /api/external-applications/{app_id}/credentials` | List history or issue a credential with optional `valid_days`. Default 30 days. |
| `POST /api/external-applications/{app_id}/credentials/{credential_id}/rotate` | Issue a new credential and revoke the current credential atomically. |
| `DELETE /api/external-applications/{app_id}/credentials/{credential_id}` | Revoke the selected credential. |
| `GET, POST /api/external-applications/{app_id}/mappings` | List mappings or attest a mapping with `subject` and the selected eligible `user_id`. |
| `DELETE /api/external-applications/{app_id}/mappings/{mapping_id}` | Revoke a mapping. |
| `POST /api/integrations/delegations` | Employee using their own Kalai login submits `application_id` and `mapping_id`. Returns an at-most-five-minute delegation and its expiry. |
| `GET /api/integrations/capabilities` | Application bearer plus `capabilities:read`. Returns registered application ID, bound tenant ID, granted scopes, and application identity mode. |
| `GET /api/integrations/identity` | Application bearer plus `X-Kalai-Delegation` and `identity:resolve`. Returns verified employee identity mode without disclosing internal employee identifiers. |

Use `Authorization: Bearer <application credential>` for the two server-to-server GET routes. Kalai derives the tenant from the verified registration. It rejects query parameters, tenant selection headers, browser origins, and ambiguous authentication headers. Supported explicit scopes are `capabilities:read`, `identity:resolve`, and internal `readiness:validate`. Advisory, requested review, formal evaluation, and ingestion remain future permissions.

The readiness adapter accepts the bearer and delegation in process, verifies them through the same resolver, and invokes Phase 6.1 with the verified user and tenant. Phase 6.1 rechecks the task, role, department, and references. Application administration, mapping construction, and worker permission changes remain under existing Kalai RBAC.

### Verification and deployment

| Check | Result |
|---|---|
| Complete backend | 301 passed, 3 skipped, and 1 existing Starlette deprecation warning in 11m. The 13 Phase 6.2 and 8 Phase 6.1 tests are included. |
| Focused backend | 24 passed, including 13 Phase 6.2, 8 Phase 6.1, and 3 migration and recovery checks |
| New Phase 6.2 browser acceptance | 1 passed using existing synthetic bootstrap identities |
| Existing isolated browser acceptance | 11 passed across Phase 5.5 through 5.7 and Phase 5A.4 through 5A.7. Total browser coverage was 12 unique scenarios. |
| Python compilation, frontend lint, production build | 110 Python files compiled. Frontend lint and build passed. |
| Paid inference | 0 calls |

Both the SQLite backend regression and the browser runners use independent disposable database targets and guarded startup, blank paid provider credentials, disabled dotenv, and isolated storage and caches. The new browser case disables tracing and screenshots. Failed runs retain a redacted result summary containing outcome counts. Revision `0027_phase62_integrations` is required for deployment. The live development database and services were outside the verification runs.

The initial migration run exposed a recovery baseline allowlist that still recognized only the Phase 5A schema additions. The allowlist now recognizes the three specific Phase 6.2 tables. The populated migration check verifies row contents and schema objects of all existing tables across the upgrade from revision 0026. The first membership-revocation test also encountered the established FK from department membership. The test now uses an existing member without a department assignment and verifies that recreating a tenant membership cannot restore its old mapping.

The complete backend run covered existing authentication and RBAC, tenant isolation, Phase 6.1 and Phase 5A, departmental and upstream revocation, concurrent handoffs and notifications, transaction failures, evaluation immutability, and recovery and migration safety. The three skips were the Windows symlink privilege check, real MinIO, and live Groq vision.

### Requirement traceability

| Requirement | Status | Acceptance evidence |
|---|---|---|
| A. Authorized registration | PASS | Existing tenant Admin API and isolated administrator UI |
| B. Ordinary employee denied | PASS | Existing employee login receives 403 on the registration API |
| C. Valid application authentication | PASS | Server capability check returns the registration's tenant |
| D. Invalid credentials | PASS | Missing, malformed, wrong verifier, unknown ID, and duplicate header cases |
| E. Disabled application | PASS | Disablement denies verification and revokes live credentials |
| F. Revoked credential | PASS | Explicit revoke denies authentication |
| G. Expired credential | PASS | An expired credential fails and a new credential can be issued |
| H. Credential rotation | PASS | Old key is rejected immediately and only the new key is accepted |
| I. Scope denied | PASS | The correct credential with a missing scope is denied |
| J. No scope escalation | PASS | Application bearer cannot use the employee administration API and unsupported scopes fail validation |
| K. Tenant isolation | PASS | Independent companies use the same display name and attempts to select the other tenant are denied |
| L. Independent subject identifiers | PASS | The same subject is used in multiple registrations and tenants |
| M. Verified mapping | PASS | The internal principal resolves the independently mapped subject, employee, and membership |
| N. Unverified employee denied | PASS | Application-only and ordinary employee access tokens cannot serve as delegation |
| O. Impersonation denied | PASS | Other employee mapping, foreign application, foreign tenant, and application-as-employee attempts fail |
| P. Mapping revocation | PASS | Existing proof fails on revocation |
| Q. Disabled employee | PASS | Existing proof fails after account disablement |
| R. Revoked membership | PASS | Removal drops the mapping and recreating membership does not restore access |
| S. Revoked department and upstream access | PASS | Readiness returns only currently authorized upstream work and role removal denies the operation |
| T. Secrets excluded from ordinary responses and audits | PASS | Issuance alone returns raw secret. Database stores a digest. Test queries ordinary responses and audit metadata. |
| U. Authentication creates no formal history | PASS | Database checks submissions, evaluation events, and behavioral memory |
| V. Shared intelligence boundary | PASS | Verified readiness uses the existing Phase 6.1 task resolver |
| W. Unauthorized requests invoke no inference | PASS | Provider tripwire on invalid proof and unallowed modes |
| X. Concurrent mutations | PASS | Duplicate registration, issuance, and rotation races each produce one success |
| Y. Internal authentication compatibility | PASS | Existing session, tenant, RBAC, and Phase 6.1 regressions |
| Fresh and populated disposable migrations | PASS | New head, integrity, zero foreign key violations, existing row and trigger preservation, Alembic check |
| External replay resistance | PARTIAL | Expiry, app and credential binding, and immediate revocation bound replay. Valid bearer credentials and delegation are reusable. |
| Live authenticated browser and production security | NOT TESTED | Only isolated synthetic HTTP and browser checks were performed. Edge rate limits, hardened transport, and multi-worker behavior require deployment validation. |

The host subject is attested by an authorized administrator and confirmed for Kalai access by an employee using their existing active session. Independent identity-provider federation is outside this phase. The verification budget is process-local, with 60 requests per peer and 1,200 total per minute. The deployment should evaluate proxy trust, worker count, and threshold sizing. The isolated SQLite concurrency regression does not establish behavior under production load.

## Phase 6.3 external work and context ingestion

### Contract

Send `POST /api/integrations/v1/work` with `Content-Type: application/json`, `Authorization: Bearer <application credential>`, and `X-Kalai-Delegation: <employee delegation>`. The application needs `work:ingest`. Kalai derives the tenant and employee from the credential and delegation. It rejects caller tenant overrides, browser Origin requests, and authority fields.

| Field | Requirement |
|---|---|
| `version` | Required string `"1"`. |
| `work_id`, `work_revision`, `operation_id` | Required case-sensitive host identifiers, 1–100 ASCII characters. These identify external work and are separate from Kalai database IDs. |
| `modality` | Required `text` or `image`. |
| `content_text` | Optional for a text envelope, up to 40,000 characters. Missing content appears in readiness when the task needs it. |
| `artifact_id` | Optional positive ID for one owned internal upload. Use either text content or an artifact. |
| `task_definition_id` | Optional Kalai published task UUID. The current task must be available to the mapped employee. An administrator can instead bind the host operation. |
| `attributes` | Optional object of up to 48 names, each up to 80 characters. Values may be scalars or flat lists of up to 16 scalars. Attribute strings are limited to 2,048 characters, and the shared service applies the task's declared limits. |
| `source_at` | Optional timezone-aware ISO 8601 host timestamp. This is supplied provenance. |
| `correlation_id`, `idempotency_key` | Optional identifiers with the same bounded syntax. The correlation ID is echoed and can change on retry. Use one stable retry key per revision when supplied. |

The JSON body limit is 256 KiB. Uploads use the existing internal route and its configured limit, capped at 50 MiB for ingestion. Supported artifacts are UTF-8 Markdown within the text budget, JPEG/JPG, and PNG. To grant one upload, the employee supplies its `artifact_id` to the existing `POST /api/integrations/delegations` route. The delegation remains scoped to the application credential, employee mapping, and current session. The ingestion request must name the same upload. Kalai rechecks the checksum against current storage. Supporting file attributes, remote URLs, and multipart intake are outside the v1 contract.

An Admin or Mekanic can call `PUT /api/external-applications/{app_id}/work-operations/{operation_id}` with a `task_definition_id` to bind a published task. The same resource supports `GET` and `DELETE`. If an explicit task disagrees with the mapping, Kalai asks for confirmation. A missing binding produces a resolution requirement. Unknown attribute keys are ignored for task validation, and identity and permission attributes are rejected. Published configuration and currently authorized upstream evidence can satisfy applicable prerequisites. Published onboarding decisions are reused through the configuration they produced.

### Synthetic request examples

Marketing with an administrator-configured operation binding.

```json
{"version":"1","work_id":"campaign-17","work_revision":"r1","operation_id":"campaign_review","modality":"text","content_text":"Proposed copy for the customer launch.","attributes":{"campaign_objective":"Introduce the service","audience":"Existing customers"},"idempotency_key":"campaign-17-r1"}
```

Manufacturing with an employee-authorized image artifact. The synthetic artifact ID is included in the employee's delegation.

```json
{"version":"1","work_id":"inspection-51","work_revision":"r1","operation_id":"inspection","modality":"image","artifact_id":4701,"attributes":{"batch":"LOT-11","stage":"packaging"}}
```

Accounting with an explicit published task.

```json
{"version":"1","work_id":"expense-28","work_revision":"r3","operation_id":"expense_review","modality":"text","task_definition_id":"11111111-1111-4111-8111-111111111111","content_text":"Travel expense awaiting categorization.","attributes":{"transaction_category":"travel","reporting_period":"2026-12","amount":45.25}}
```

### Responses, persistence, and instrumentation

New receipts return 201. An equivalent retry returns 200 with the same `ingestion_id` and fresh readiness. A reused key or revision with changed material data returns 409. The response includes the external identifiers, receipt and correlation IDs, envelope validation, task resolution, readiness, targeted issue fields, and authorized evidence and upstream source versions. A valid envelope can still report missing prerequisites or clarification. Authentication errors return 401. Missing authority returns 403. Unavailable task or artifact identifiers return 404 without foreign-resource details. Invalid media types return 415, oversized payloads return 413, and malformed or unsupported envelopes return 422.

The receipt stores a server-keyed canonical fingerprint and original provenance and readiness metadata. It does not store work text, attribute values, file bytes, or resolved evidence excerpts. Later authorization decisions never read the receipt as proof of access. No receipt deletion schedule is configured in this phase. Receipts remain durable for revision identity and retries, with no public receipt lookup route. Server signing-key changes can invalidate comparisons with previously retained fingerprints.

Ingestion logs count processed outcomes, readiness states, clarification requirements, retrieval invocations, provider calls, conflicts, and receipt creation and reuse. They include context resolution and total runtime. They omit work content, identifiers supplied by the host, and credentials. Deterministic readiness uses the Phase 6.1 service. An authorized receipt does not write a submission, evaluation event, or behavioral-memory record.

### Verification results

| Check | Result |
|---|---|
| Complete backend | 315 passed, 3 skipped, and 1 existing Starlette deprecation warning in 13m 02s. Includes the 14 dedicated Phase 6.3 tests. |
| Focused backend | 35 passed, including 14 Phase 6.3, 13 Phase 6.2, and 8 Phase 6.1 tests. |
| Fresh and populated migration, drift, and downgrade safeguards | 3 focused checks passed. The populated 0027 upgrade preserves existing schema objects, application registrations, credentials, mappings, archives, and immutable evaluation triggers. |
| Browser and API acceptance | 13 unique scenarios passed. This includes the 12 existing browser scenarios and the new Phase 6.3 browser/API scenario. |
| Python compilation, frontend lint, and build | 113 Python files compiled. Frontend lint and production build passed. |
| Paid inference calls | 0 |

Verification used separate disposable databases, storage, caches, and loopback services. The database target was validated before startup. Dotenv and paid provider credentials were disabled. The new browser scenario used the established synthetic administrator and protected failure artifacts with the existing redacted summary approach. The development database and existing services were outside the verification runs.

The final backend run covers Phase 6.1, Phase 6.2, authentication and RBAC, tenant isolation, organizational clarification, departmental and upstream revocation, handoff and notification concurrency, text, image and Copywriting evaluation, storage validation, immutability, and recovery and migration safety. The skips were Windows symlink privileges, the real MinIO integration, and live Groq vision. No failures remained in the final synthetic regression.

### Requirement traceability

| Requirement | Status | Evidence |
|---|---|---|
| A. Marketing text and attributes | PASS | Delegated text ingestion with campaign attributes |
| B. Manufacturing content | PASS | Batch prerequisite and JPG/PNG-capable inspection path, with a PNG integrity test |
| C. Accounting attributes | PASS | Reporting period resolves readiness without a product field |
| D. Verified employee delegation | PASS | Receipt employee matches the scoped mapped identity |
| E–I. Credential, app, scope, and delegation denials | PASS | Invalid and revoked credentials, disabled app, missing scope, and missing delegation all deny before intake |
| J. Tenant and role substitution | PASS | Tenant header and authority fields are rejected |
| K. Foreign task and artifact access | PASS | Scoped task lookup and app-bound upload verification |
| L. Independent work identifiers | PASS | Identical host IDs in separate applications and tenants produce independent receipts |
| M–O. Prerequisites and clarification | PASS | Exact published binding, targeted missing field, and ready results with no unnecessary questions |
| P–Q. Accounting and Manufacturing upstream | PASS | Both authorized sources are returned in the downstream work context |
| R. Revoked upstream permission | PASS | The same receipt receives fresh readiness and drops the revoked upstream source |
| S–T. Content and artifact boundaries | PASS | Unsupported format, oversized body, unsafe path, remote locator, revoked or corrupt upload, and wrong application denied |
| U–W. Retry equivalence, conflict, and concurrency | PASS | Equivalent requests reuse the receipt, changed material conflicts, and two parallel deliveries write one receipt |
| X–Y. Persistence and inference boundary | PASS | No formal records and a provider tripwire on deterministic and denied requests |
| Z. Internal and Phase 6.2 compatibility | PASS | Prior integration and shared intelligence suites |
| Private onboarding answer access | PARTIAL | Uses published decisions. Direct reuse of private answers remains outside the authorized task boundary. |
| Contextual task discovery | PARTIAL | Exact published IDs and approved mappings are supported. Ambiguous or missing associations produce clarification. |
| Live deployment and production security | NOT TESTED | Isolated browser and API fixtures establish functional acceptance. Valid bearer proofs can be replayed within their lifetime. |

## Phase 6.4 integration SDK and application adapters

The SDK uses the production v1 envelope and receipt models, exports a typed adapter interface, and provides a runnable synthetic host harness. The package uses Node fetch with per-attempt timeouts, bounded retries, strict response parsing, and sanitized errors. Identical retries keep the same work identity, serialized payload, correlation ID, and retry key. [SDK integration guide](./SDK_INTEGRATION_GUIDE.md)

### Verification results

| Check | Result |
|---|---|
| Complete backend | 315 passed, 3 skipped, and 1 existing Starlette deprecation warning in 11m 35s |
| SDK unit tests | 11 passed using narrow transport mocks |
| SDK-to-backend host acceptance | 6 real HTTP scenarios passed, including the runnable Accounting example. One Python launcher reports these scenarios and is excluded from the backend suite count. |
| Existing isolated browser/API | 13 unique scenarios passed |
| SDK typecheck and build | Passed |
| Generated contract consistency | Passed |
| Local package | Built, packed, installed offline, imported on Node.js 24.19.0, and type-checked from a separate host directory. The installed archive is retained in `kalai-sdk`. |
| Backend compilation | 117 Python source files compiled |
| Frontend lint and build | Passed |
| Paid inference calls | 0 |

The host scenarios run the SDK against a real isolated loopback listener and use actual Kalai registration, credential, delegation, and work endpoints. A simulated loss discards the first real response after the backend commits its receipt. The second request uses the real endpoint and recovers the same receipt. Provider tripwires and database assertions verify deterministic execution and the formal persistence boundary. The same previously established synthetic users supply all test identities. The disposable runner confirms the database target before startup, disables dotenv and paid credentials, and retains only a redacted failure summary when host tests fail.

Phase 6.4 requires the already established `0028_phase63_ingestion` schema. The live database and its running services were outside verification. No package publication occurred.

The complete backend suite includes Phase 6.1 through 6.3, authentication and RBAC, tenant isolation, departmental and upstream authorization, storage and artifact validation, immutable evaluations, and migration safety and recovery. The skips were Windows symlink privileges, live MinIO, and live Groq vision. SDK unit tests, host scenarios, and browser scenarios are counted separately from this backend total.

### Requirement traceability

| Requirement | Status | Evidence |
|---|---|---|
| A. Initialize from documented configuration | PASS | Unit environment configuration and isolated installation/import |
| B. Marketing work | PASS | Marketing adapter submits to v1 over loopback with the approved operation mapping |
| C. Manufacturing work | PASS | Same SDK accepts an authorized PNG and a lot-based inspection envelope |
| D. Accounting work | PASS | Reporting period with no product fields. Missing period and a later complete revision remain distinct. |
| E. Current employee delegation | PASS | Actual mapping, active session, and application-scoped delegation |
| F. Invalid credential error | PASS | Actual 401 is reported as `authentication` |
| G. Expired employee session | PASS | Still-signed delegation with an expired existing session returns a safe 403 and recovery hint |
| H. Missing application scope | PASS | Actual 403 from v1 stops SDK retries |
| I. Equivalent network retry | PASS | Run loses the committed response and receives a reused receipt over HTTP |
| J. Changed content conflict | PASS | HTTP 409 with `revision_conflict` |
| K. Revision conflict stability | PASS | SDK leaves revision intact and sends no retry |
| L. Bounded retry policy | PASS | Maximum attempts and over-budget `Retry-After` tested |
| M. Timeout handling | PASS | Aborted attempts and safe timeout telemetry |
| N. Unsupported content | PASS | Invalid v1 modalities and remote artifact locators fail SDK shape validation |
| O. Unauthorized artifact | PASS | An upload granted to another registration returns actual 404 |
| P. Detailed readiness result | PASS | Generated result type and real upstream and issue fields |
| Q. Targeted clarification | PASS | The accounting task returns the exact missing period field |
| R. Sufficient context avoids clarification | PASS | Valid Marketing and Accounting work return an empty issues list |
| S. Accounting upstream | PASS | The readiness response includes the current authorized source version |
| T. Manufacturing upstream | PASS | The same response includes authorized Manufacturing availability without host-supplied evidence |
| U. Revoked grant removes context | PASS | Retrying an existing receipt removes revoked material |
| V. Application-scoped host IDs | PASS | Identical work IDs produce independent receipts in separate applications |
| W. Tenant separation | PASS | Independent company succeeds on its own task and receives 404 for a foreign task |
| X. Formal persistence boundary | PASS | Database assertions verify no submissions, formal evaluation events, or behavioral memory |
| Y. Zero deterministic provider calls | PASS | Text and image provider tripwires on the actual backend |
| Z. Existing internal and integration API compatibility | PASS | Existing backend and browser/API suites |
| Public package distribution | NOT TESTED | Local tarball only |
| All production host applications and live deployment | NOT TESTED | Synthetic adapters and disposable loopback environments |

Employee delegation still requires an active Kalai session. HTTP 403 deliberately shares a recovery category for scope, mapping, and session failures. Bearers remain replayable until expiry or revocation. Task selection uses published IDs and administrator-configured bindings. The SDK adds no new task recognition or private onboarding access.

## Phase 6.5 external contextual guidance

The acceptance harness exercises the production v1 work and guidance endpoints with disposable SQLite databases, local storage, isolated caches and loopback ports. Dotenv and paid credentials are disabled. Tests use deterministic inference and semantic-verifier doubles after real authorization, task preparation, retrieval and evidence validation. They establish functional delivery with synthetic work and references. Production model accuracy and live host compatibility remain unmeasured.

### Verification results

| Check | Result |
|---|---|
| Complete backend | 333 passed, 3 skipped, and one existing Starlette deprecation warning in 13m 30s. Skips cover Windows symlink privileges, live MinIO, and live Groq vision. |
| Dedicated backend guidance cases | 18 passed in the separate run. These cases are included in the backend total. |
| SDK unit tests | 14 passed, including 11 intake regressions and 3 guidance tests. |
| SDK over actual HTTP | 9 scenarios passed, including 6 intake regressions and 3 guidance scenarios. The two Python launchers are excluded from the backend test count. |
| Isolated browser/API | 14 unique scenarios passed. The 13 existing cases cover 5.5, 5.6, 5.7, 5A.4–5A.7, 6.2, and 6.3. The added 6.5 case covers scope assignment, findings, revision conflicts, and mapping revocation. |
| Python compilation and schema export | Passed. The checked SDK contract matches the server schemas. |
| SDK package | Build, type check, and independent offline installation and import passed for the local `0.2.0` tarball. |
| Frontend | Lint and production build passed. |

Successful deterministic requests used zero inference calls. Mocked evidence-supported advisory performed one primary invocation and one semantic-verification invocation. The primary outage case attempted one invocation and used no verifier. Paid inference calls were zero.

### Guidance acceptance matrix

| Scenario | Status | Evidence |
|---|---|---|
| A. Authorized deterministic guidance | PASS | Published inspection task evaluated through v1 readiness and the SDK. |
| B. Zero deterministic provider calls | PASS | Readiness, blocked AI, and deterministic accounting advisory return zero. Unexpected provider creation fails the test. |
| C. Explicit AI-assisted advisory | PASS | The SDK reaches the shared requested-review path over HTTP. |
| D. Authorized and applicable provider context | PASS | Mock captures the two authorized upstream sources. Foreign and unrelated handoff sources are excluded. |
| E. Supported Marketing claim | PASS | Valid current locator plus semantic support produces an evidence-linked finding. |
| F. Unsupported Marketing claim | PASS | A valid source locator for a different budget claim produces an unsupported result. |
| G. Configured Manufacturing requirement | PASS | An out-of-range gauge value is flagged. A new in-range revision is ready. |
| H. Authorized Accounting budget | PASS | An approved budget is pinned to the task and an explicitly published numerical cap flags the expense. |
| I. Sufficient context avoids clarification | PASS | An in-range inspection and complete cross-functional readiness require no clarification. |
| J. Targeted clarification | PASS | The result identifies the configured gauge or missing batch field and action. |
| K. Locator and semantic support | PASS | The semantically unrelated result retains its checked locator and is classified as unsupported. |
| L. Foreign-tenant evidence | PASS | A foreign receipt is rejected and foreign fixtures are absent from the provider context. |
| M. Revoked or stale evidence | PASS | A superseded version is withheld. Removing approval produces missing upstream work and blocks AI. |
| N. Revoked departmental access | PASS | Earlier guidance becomes stale. A revocation during inference withholds completed AI findings. |
| O. Missing scope | PASS | Intake-only access and advisory without AI review scope are rejected before provider execution. |
| P. Invalid delegation | PASS | Missing, foreign, and subsequently revoked proof cannot authorize guidance. |
| Q. Disabled app or revoked credential | PASS | Both fail with 401. |
| R. Equivalent retry | PASS | Deterministic retries preserve guidance identity. A concurrent AI retry returns 409 with one provider execution. |
| S. Changed content at the same revision | PASS | The receipt fingerprint mismatch returns a controlled 409. |
| T. New work revision and stale guidance | PASS | A fresh intake receipt binds the new work. The host detects and suppresses guidance for the prior revision. |
| U. Provider unavailable | PASS | A mocked outage produces an unavailable result with one attempted invocation and empty findings. |
| V. Non-formal persistence | PASS | Database rows and employee report are compared before and after advisory. Scoped authorization audits can change. |
| W. Ingestion compatibility | PASS | Backend intake regressions and six original SDK HTTP scenarios. |
| X. Internal formal evaluation compatibility | PASS | Full backend regressions exercise text, image, Copywriting, and immutable formal evaluations. |
| Y. SDK parses real guidance | PASS | Typed results, locators, clarification, stale context, and safe HTTP errors are exercised over loopback. |
| Z. Host display across contexts | PASS | Runnable host renders Marketing evidence, Manufacturing tolerances, Accounting budget, and stale work. |
| Direct private onboarding answer reuse | PARTIAL | Existing published and authorized context only. |
| Completed retry replay and cross-worker AI deduplication | PARTIAL | Scoped worker-local in-flight admission. No completed result retention. |
| End-to-end production guidance accuracy and live host compatibility | NOT TESTED | Functional tests use mocked inference and synthetic fixtures. |

The existing schema head `0028_phase63_ingestion` is sufficient. Guidance adds no migration, formal persistence, recurring provider activity, or new inference provider. [Architecture and currentness rules](./PHASE_6_ARCHITECTURE_PLAN.md#23-phase-65-external-contextual-guidance) · [SDK integration and host example](./SDK_INTEGRATION_GUIDE.md#explicit-guidance)

## Phase 6.6 passive guidance orchestration

Phase 6.6 adds one v1 work-event endpoint and two coordination tables. Verification uses isolated databases, guarded loopback services, synthetic users and work, and mocked inference. The production database is outside the test targets. Functional checks measure whether Kalai admits, suppresses, or withholds a request and how many provider invocations occur. Production guidance accuracy remains unmeasured.

### Verification results

| Check | Result |
|---|---|
| Complete backend | 342 passed and 3 skipped in 18m 14s. Skips cover Windows symlink privileges, live MinIO and live Groq vision. |
| Dedicated passive backend | 9 passed, included in the backend total. The focused passive and migration/recovery run passed all 23 tests. |
| SDK units | 15 passed, including the 14 earlier SDK tests. |
| Real SDK transport | 11 unique scenarios passed. Six intake, three explicit guidance, and two passive host scenarios. |
| Independent processes | One real API coordination scenario passed across two separate Python processes sharing one SQLite database. |
| Isolated browser/API | 15 unique scenarios passed, including the 14 existing cases. The older onboarding case passed after synchronizing navigation with login completion. |
| Build and packaging | Python compilation, schema export check, SDK build and type checking, frontend lint and build, and offline SDK packing passed. |

The synthetic Marketing host made one primary call and one semantic verification call. The duplicate and equivalent checkpoint made zero additional calls. The separate-worker case reserved one admission and made those two logical calls on the first worker, while the second worker suppressed the retry, deferred a new equivalent checkpoint, and refused a separate work admission after budget exhaustion. Manufacturing and Accounting deterministic changes made zero calls. The injected provider outage made one attempted primary call. Paid calls were zero.

### Requirement matrix

| Scenario | Status | Verification |
|---|---|---|
| A. Authorized host event | PASS | Production API accepts a scoped save with a matching receipt. |
| B. Unregistered or disabled application | PASS | Existing application credential checks reject inactive and unknown registrations. |
| C. Missing passive scope | PASS | Passive requests fail before preparation or inference. |
| D. Passive operation without AI scope | PASS | Deterministic output remains available with `ai_disabled`. |
| E. Invalid employee delegation | PASS | Existing delegation boundary applies to every event and protected completion. |
| F. Equivalent work | PASS | Completed checkpoint is suppressed with no additional provider call. |
| G. Incidental metadata | PASS | Changing correlation has no effect on equivalence. |
| H. Material work change | PASS | New draft, inspection and expense revisions are checked. |
| I. Deterministic findings | PASS | Configured gauge and budget constraints invoke zero providers. |
| J. Interpretive finding | PASS | Marketing checkpoint invokes the mock and returns checked evidence locators. |
| K. Rapid changes | PASS | Checkpoint inside the configured debounce is deferred. |
| L. Concurrent equivalent operations | PASS | In-flight duplicate is suppressed while the original holds the database claim. |
| M. Independent workers | PASS | Two isolated processes share claims and budget, and the older result is withheld after a newer checkpoint. |
| N. Concurrent provider budgets | PASS | A separate work stream cannot claim the exhausted application budget. |
| O. Deterministic assistance under budget control | PASS | Deterministic findings are evaluated without spending admission budget. |
| P. New work revision | PASS | Latest ingested revision supersedes outdated work and host display checks currentness. |
| Q. Out-of-order event | PASS | Earlier sequences return stale and do not replace stream state. |
| R. Dismissed finding | PASS | Same material context stays silent and returns no guidance prose for that finding. |
| S. Reassessment | PASS | Revised Marketing work can be reviewed after cooldown. |
| T. Resolved issue | PASS | Correcting a structured manufacturing or accounting prerequisite resolves the previous finding. |
| U. Revoked reference | PASS | Current source versions and approval status are checked through shared guidance. |
| V. Revoked departmental grant | PASS | Required upstream context becomes unauthorized and blocks AI. |
| W. Revoked employee session | PASS | Subsequent passive operation fails authorization. |
| X. Disabled passive guidance | PASS | Administrator scope removal denies further passive events. |
| Y. Explicit operation remains available | PASS | A refreshed delegation with the explicit scope still obtains guidance. |
| Z. Tenant isolation | PASS | A different company's registration cannot use the receipt. |
| AA. Host identifiers across registrations | PASS | Separate registrations keep independent stream and admission state. |
| AB. Irrelevant organizational uncertainty | PASS | Prepared context uses scoped task evidence and excludes unrelated handoffs. |
| AC. Material clarification | PASS | The missing configured field produces targeted clarification and zero AI calls. |
| AD. Non-formal persistence | PASS | Row snapshots and employee reports show only scoped audit changes in domain records. |
| AE. Recoverable provider failure | PASS | Typed failure, consumed admission and a later explicit checkpoint recovery. |
| AF. SDK consumes orchestration results | PASS | Real server responses deliver, suppress, resolve and reject stale findings in the host. |
| AG. Earlier workflows | PASS | Intake and explicit guidance remain available through their own v1 contracts. |
| Crash-safe exactly-once execution | PARTIAL | Durable admission blocks equivalent work during its lease. Provider outcomes may be ambiguous across crashes. |
| Long-term refusal and lifecycle retention | PARTIAL | One day of work-stream state. Expired rows are pruned on traffic for that application. |
| Independent host installation | NOT TESTED | The SDK was built and packaged locally. The requested installation restriction was observed. |
| Live PostgreSQL and real-world AI accuracy | NOT TESTED | Isolated functional verification uses SQLite and mocked inference. |

See the scope activation, admission defaults and retention boundaries in the architecture and SDK documentation. [Architecture](./PHASE_6_ARCHITECTURE_PLAN.md#24-phase-66-passive-guidance) · [SDK and host usage](./SDK_INTEGRATION_GUIDE.md#passive-work-events)

## Phase 6.7 integrated multi-application acceptance

The Phase 6.7 tests exercise one Node SDK harness across four application registrations and three tenant fixtures, plus one inspection interface in a separate browser harness. The Node cases use three adapter types and four work contexts. Cross-functional Marketing reads its authorized Accounting and Manufacturing handoffs inside Kalai. Standalone Marketing, Manufacturing and Accounting work contexts use published task bindings with their own prerequisites. These are synthetic hosts and functions. No third-party application or new employee account was added for Phase 6.7.

### Verification results

| Verification category | Unique results |
|---|---|
| Complete backend regression | 342 passed, 3 skipped in 17m. The skips were Windows symlink privileges, live MinIO and live Groq vision. |
| SDK units | 15 passed. |
| Real SDK-to-backend scenarios | 14 passed, including 3 new integrated Node scenarios. |
| Separate-process API coordination | 4 passed, including two interruption cases and one new concurrent company and revision case. |
| Additional loopback currentness | 3 passed, covering grant revocation, reference-version drift and task changes during inference. |
| Isolated browser/API scenarios | 16 passed, including the new SDK-backed browser host. The legacy Operations Review case passed on an isolated rerun after a parallel-run response timeout. |
| Build and contract checks | Python compilation, frontend lint and build, SDK build and type checking, and schema export check passed. SDK 0.3.0 remains packaged locally. |
| SQLite migration rehearsal | Fresh head and populated `0026 → 0027 → 0028 → 0029` passed. The populated checks preserved 62, 65 and 67 pre-existing tables at the respective steps. Migrated credential and mapping authorization, atomic replacement and rollback passed on disposable copies. |

The dedicated Phase 6.7 entry point reported 7 Python cases passing in 95.08 seconds. One launched the 3 Node scenarios and the other six exercised real HTTP directly. These scenarios belong to the SDK, separate-process, and currentness rows above. They are outside the complete backend count.

A redundant full transport rerun stalled before reporting any case and was stopped. The counts use the completed integrated transport run and the final dedicated run. The initial legacy Operations Review timeout likewise contributes no additional scenario to the browser total.

`python backend/scripts/run_phase64_sdk_acceptance.py --phase67-only` runs the dedicated real HTTP cases. The same entry point without the flag runs the earlier transport suites as well.

### Measured Node host sequence

The dedicated Node harness used four registrations across three tenants, three adapters and four work contexts. The following figures cover that harness run only. They exclude the browser fixture and separate-process crash cases.

| Metric | Observed |
|---|---:|
| Passive events submitted | 18 |
| Structured event responses and HTTP rejections | 14 and 4 |
| Duplicate events suppressed | 1 |
| Deterministic events counted by the host | 7 |
| Responses marked AI-eligible | 5 |
| AI admissions charged | 2 |
| Primary, semantic verification, other provider calls | 2, 2, 0 |
| Provider retries | 0 |
| Budget denials | 1 |
| New findings delivered | 13 |
| Applicable or dismissed findings suppressed | 1 |
| Stale event results rejected by the lifecycle | 1 |
| Clarification items | 5 |
| Node harness elapsed time | 4.394 seconds |

Structured responses include processing, suppression and stale outcomes. Provider counts reflect actual mock calls and the shared execution metrics. One admitted checkpoint can consume up to two direct provider requests. No paid inference was used.

### Requirement matrix

| Requirement | Status | Evidence |
|---|---|---|
| Reusable intelligence engine | PASS | The host scenarios exercise the existing task context and requested-review services through the SDK and production routes. |
| App registration and credential lifecycle | PASS | Real hosts use independent registrations. The auth regressions exercise invalid, expired, revoked and rotated credentials and disabled applications. |
| Employee delegation | PASS | Admin-attested mappings and active existing sessions; a real host logout prevents the next event. Existing auth regressions cover expiry, mapping, membership and scope changes and denied cross-app proof. |
| Intake and revision consistency | PASS | Real SDK receipts are bound to scope, material content and revision. Earlier receipts and modified content are rejected. |
| SDK compatibility | PASS | Existing package build, type and contract checks, unit tests, and real SDK transport passes. Independent installation remains outside the verified result. |
| Explicit guidance | PASS | Scoped explicit guidance remains available independently when passive AI is disabled. |
| Passive guidance | PASS | Scoped saves, checkpoints and dismissals reach the production endpoint. Intake, readiness, explicit advisory, explicit AI and passive operations retain distinct grants. |
| Deterministic-first execution | PASS | Missing objective, invalid gauge and expense constraints produce guidance with zero calls. Duplicate, irrelevant and stale events avoid AI. |
| Provider-bound authorization | PASS | The cross-functional mock sees only applicable source IDs and authorized upstream output. Foreign and irrelevant references are absent. |
| Evidence-supported findings | PASS | Primary and verifier both run through shared review. Supported sources retain checked locators. A conflicting budget claim remains unsupported even with a valid locator. Existing evidence verification regressions cover unrelated and conflicting evidence. |
| Material uncertainty | PASS | Host receives a targeted question for the missing published field. Sufficient context generates no redundant question. |
| Previous onboarding answers | PARTIAL | Published configuration and approved evidence are reused. Shared onboarding reconciliation is covered by existing tests. The external host path does not establish direct reuse of private answers. |
| Cross-worker coordination | PASS | Separate SQLite processes exercise concurrent equivalent events, an older claimant, interrupted execution before and during provider work, lease expiry, and recovery after a new checkpoint. |
| Invocation budgets | PASS | Tests exercise cap, exhaustion, renewal, independent applications, and deterministic assistance during exhaustion. Each application has its own admission accounting rather than an aggregate tenant quota. |
| Provider-call accounting | PASS | Integrated tests measure primary and semantic calls separately. Passive text and image code paths issue up to two direct Groq attempts per admission, with local retrieval planning and no configured HTTP client retries. |
| Event deduplication and ordering | PASS | Retries, changed correlation, out-of-order events and earlier receipts leave newer state intact. |
| Finding lifecycle and currentness | PASS | New findings, dismissal, supersession and deterministic resolution reach hosts. Mid-inference changes withhold older findings. |
| Multi-application integration | PASS | Four separately registered contexts share the SDK and one Node harness. The browser host renders another synthetic workflow. |
| Marketing | PASS | Standalone clarification and cross-functional Marketing evidence are exercised with mapped work. |
| Manufacturing | PASS | The inspection adapter and browser host display and resolve configured prerequisites. |
| Accounting | PASS | The expense adapter applies a configured numeric limit through its published task and resolves the corrected amount. |
| Multi-function collaboration | PASS | The model double receives applicable Accounting budget and Manufacturing availability. A source change or grant revocation makes the earlier result stale. Existing passive tests cover missing and unrelated upstream evidence. |
| Multi-company isolation | PASS | Matching app names, subjects, work, revision and event IDs remain independent across registrations. Cross-company receipt requests return 404. Audit checks exercise scoped visibility. |
| Revocation | PASS | Session logout, grant revocation, reference-version drift and current task changes are tested against the actual service. |
| Non-formal persistence | PASS | Domain rows and employee reports are compared. Receipt, audit and passive coordination changes are allowed operational effects. |
| Browser-visible host behaviour | PASS | A browser user saves, sees a targeted explanation, dismisses it, saves the unchanged work, and corrects the issue. SDK calls originate in the trusted Node test process. |
| Accumulated migration safety | PASS | Fresh and populated SQLite upgrades, guarded target checks, row and schema preservation, drift, integrity, foreign keys, and atomic replacement reversal passed on disposable files. |
| Development deployment readiness | PARTIAL | The SQLite rehearsal passed. A fresh approved maintenance window, source fingerprint and authorized authenticated post-start verification remain required. |
| PostgreSQL and actual deployment concurrency | NOT TESTED | No existing authorized isolated PostgreSQL target was available. SQLite process tests do not establish PostgreSQL performance. |
| End-to-end live model accuracy and penetration testing | NOT TESTED | All inference is mocked. Bearer replay remains possible while credentials and delegation are valid. |

### Readiness decisions

| Decision | Status | Basis |
|---|---|---|
| A. Phase 6 synthetic functional completion | GO | Integrated Node and browser hosts, scoped guidance, process coordination and SQLite migration rehearsal passed. |
| B. Controlled development database deployment | CONDITIONAL | The source and rollback artifact were inspected read-only. Deployment requires a fresh backup, exact candidate verification, authorized service restart and explicit administrator approval. |
| C. Controlled real-world pilot | CONDITIONAL | Start only after an approved dataset and evaluation plan, bounded inference use and a tested rollback and incident path. The synthetic verdicts do not measure model accuracy. |
| D. External host integration pilot | CONDITIONAL | The host must configure its published task mapping, server-side credential and active employee delegation. Independent installation and real third-party workflows remain unverified. |
| E. Production deployment | NO-GO | Live PostgreSQL coordination and capacity, production environment security and real guidance accuracy remain unverified. |
| F. Phase 7 isolated development | GO | The synthetic Phase 6 interfaces and migration baseline can support isolated development. Phase 7 remains a separate task. |

[Integrated architecture](./PHASE_6_ARCHITECTURE_PLAN.md#25-phase-67-integrated-acceptance) · [SDK integration](./SDK_INTEGRATION_GUIDE.md#phase-6-integrated-use) · [Development deployment procedure](./DATABASE_INTEGRITY_RECOVERY_PLAN.md#18-phase-6-accumulated-development-migration)

### Approved Phase 6 development deployment

Development deployment was applied on 2026-12-05. The source was confirmed at 0026. Only the disposable candidate ran migrations 0027–0029. On a separate smoke copy, backend startup, frontend connectivity, health, readiness, and the registration, delegation, intake, guidance and passive routes passed operational checks.

The active database now reports `0029_phase66_passive`, integrity `ok`, zero foreign-key violations and runtime foreign-key enforcement enabled. Row comparisons preserved historical data, recovery provenance, archives and immutability triggers. The unauthenticated probe appended one expected authorization-denied audit. The backend and frontend remained operational across separate checks, including a Chromium check against the actual backend. The original database and fresh independent backup remain available.

Live authenticated acceptance remains **NOT TESTED** because the verification harness had no authorized existing browser session. This applies to tenant selection, professional roles, active rubrics, historical submissions and evaluations, departmental collaboration, application administration, and integration configuration. This deployment establishes the development operational result alongside the earlier synthetic acceptance. It does not exercise paid inference or establish production readiness. [Execution record and rollback artifacts](./DATABASE_INTEGRITY_RECOVERY_PLAN.md#181-executed-development-deployment)

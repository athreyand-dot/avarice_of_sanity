# Post-Phase 8 Release Preparation

Status: prepared; no deployment, migration, Git operation or live integration is authorized.

## 2026-12-07 execution record

| Area | Result | Observed evidence |
|---|---|---|
| Git baseline | PASS | Local `main` initialized; 257 safe source/documentation files committed; zero remotes; databases, `.env`, recovery backups, uploads, storage, dependencies and build artifacts excluded. |
| Secret/staged scan | PASS | No AWS, Groq-key, private-key or embedded-password patterns were found in committed source; `.env.example` is the only environment template. The real `.env` was not opened or committed. |
| PostgreSQL fresh migration | PASS | PostgreSQL 17.5 loopback cluster migrated cleanly through `0033_phase8_host_feedback`; Alembic reported no drift. |
| PostgreSQL populated migration | PASS | Synthetic tenant/user/membership rows remained usable while upgrading `0031 -> 0032 -> 0033`. |
| PostgreSQL constraints/immutability | PASS | Feedback and host-feedback update triggers, tenant/fingerprint unique indexes and partial active-scope index were observed. |
| PostgreSQL Phase 8/recovery | PASS | 18 Phase 8/migration tests passed, 1 skipped; 14 recovery tests passed. |
| PostgreSQL performance | PASS for synthetic scope | Active lookup: 56 SQL statements, 52.0 ms; 10 sources + 4 holdout: 56 SQL statements, p50 46.2 ms, p95 57.1 ms; 4-worker concurrency passed in the Phase 8 suite. |
| Backup/restore/sanitize | PASS | Synthetic custom-format dump restored at `0033`; tenant/user rows survived; restore learning/discovery sanitization reported 0 remaining policies and 0 derived records. |
| SDK | PASS | 16 SDK unit tests passed; dedicated SDK fixture passed 6 integration, 3 guidance and 2 passive scenarios. `--phase67-only` passed 3 Node host tests and 7 enclosing Python scenarios. |
| Frontend/browser | PASS | Lint and build passed; 2 fresh Phase 8 Playwright tests passed. |
| Complete backend regression | PASS | 373 passed, 3 skipped, zero failures. |
| Production/paid providers | GATED | No Groq, MinIO, live host or employee pilot was activated. |
| Deployment and active migration | GATED | No active database or production service was changed. |

The source baseline commit is `6ee03b6ebc6148f018bbeda308dcbfd434576d14`. PostgreSQL migration-safety and release-verification fixes are committed in the follow-up release commit `9646b59`.

## Release boundary

Freeze the deterministic Phase 8 scope at schema `0033_phase8_host_feedback`. Do not implement later roadmap phases or alter the accepted architecture:

- no new provider or model-training pipeline;
- no live Groq, MinIO, live host or employee pilot in release acceptance;
- no cross-tenant or cross-company policy sharing;
- no automatic rubric mutation or employee scoring;
- deterministic paths remain provider-free.

The repository boundary is the workspace folder `C:\Users\Percy_Venom\Downloads\POC - Mass Unemployment`. Git is available (`2.55.0.windows.5`) but no repository exists and no initialization was performed.

## Safe Git preparation

1. Git initialization requires written authorization.
2. Before initialization, inspect the root `.gitignore`, preserve the documented secret/database exclusions, and confirm no `.env` file is staged.
3. Initialize only after an administrator reviews the candidate baseline.
4. Verify the candidate baseline with:

```powershell
git status --ignored --short
git check-ignore -v backend/kalai.db backend/recovery_backups backend/storage/uploads backend/.env
git ls-files | Select-String -Pattern '(?i)(\.env($|\.)|\.db$|\.sqlite3?$|recovery_backups|storage[/\\]uploads)'
```

Use a secret scanner against the candidate index before the baseline commit. Synthetic passwords in acceptance tests are not production credentials, but every production-like bearer, token, key and connection string must be removed or rotated.

Database files, SQLite recovery backups, uploaded employee work, storage embeddings, virtual environments, dependency directories and build artifacts are excluded by the root [.gitignore](.gitignore). Existing recovery and employee-content directories are evidence/data stores, not source.

## Reproducible baseline

Captured toolchain:

| Component | Baseline |
|---|---|
| Git | 2.55.0.windows.5 |
| Node | v24.19.0 |
| npm | 11.17.0 |
| Python | 3.12.10 |
| Frontend lock | `kalai-frontend/package-lock.json` lockfile 3 |
| Backend runtime | pinned by `backend/requirements.txt` |
| Backend test runtime | `backend/requirements-test.txt` |
| SDK | `@kalai/integration-sdk` 0.3.0, Node >=22 |
| Schema head | `0033_phase8_host_feedback` |

Environment configuration uses [backend/.env.example](backend/.env.example). Never copy a real secret into source control. Production requires `ENVIRONMENT=production`, PostgreSQL `DATABASE_URL`, a secret of at least 32 characters, HTTPS origins and injected provider/object-storage credentials.

Verification baseline:

```powershell
Set-Location backend
.\.venv\Scripts\python.exe -m pytest -q
.\.venv\Scripts\python.exe -m pytest -q tests/test_phase8_learning.py tests/test_phase8_completion.py
.\.venv\Scripts\python.exe -m pytest -q tests/test_migration_safety.py tests/test_integrity_recovery.py
.\.venv\Scripts\python.exe -m compileall -q app scripts
.\.venv\Scripts\python.exe -m alembic upgrade head
.\.venv\Scripts\python.exe -m alembic check

Set-Location ..\kalai-frontend
npm ci
npm run lint
npm run build
npm run test:phase8:browser

Set-Location ..\kalai-sdk
npm run typecheck
npm run build
npm test
npm run test:integration
python ..\backend\scripts\export_integration_contract.py --check
```

Run migrations and tests only against disposable SQLite/PostgreSQL instances. The full backend result is recorded in [PHASE_8_VERIFICATION.md](PHASE_8_VERIFICATION.md): 372 passed and 3 skipped.

## PostgreSQL verification package

Authorization prerequisites:

- create an isolated PostgreSQL cluster and database;
- use a dedicated migration owner and application role;
- block network access except the approved operator and release runner;
- create encrypted backups and retain the pre-migration backup outside the application;
- keep live providers, live object storage and real employee data unavailable.

Migration sequence:

```powershell
Set-Location backend
$env:ENVIRONMENT='test'
$env:PYTHON_DOTENV_DISABLED='1'
$env:DATABASE_URL='postgresql+psycopg://<migration-owner>@<isolated-host>:<port>/<isolated-db>'
python -m alembic upgrade 0031_phase7_clarification
python -m alembic upgrade 0032_phase8_learning
python -m alembic upgrade 0033_phase8_host_feedback
python -m alembic current
python -m alembic check
python -m pytest tests/test_migration_safety.py tests/test_integrity_recovery.py -q
python -m pytest tests/test_phase8_learning.py tests/test_phase8_completion.py -q
```

Acceptance checks:

| Check | Required result |
|---|---|
| Fresh migration | Alembic current is `0033_phase8_host_feedback`; no drift |
| Populated upgrade | Existing evaluation, manager-review and Phase 6/7 rows and triggers remain unchanged |
| Feedback immutability | `feedback_events` update and delete guards reject mutation |
| Host-feedback immutability | PostgreSQL trigger rejects every update |
| Active scope uniqueness | Only one active `learning_versions` row exists per tenant and exact scope |
| Concurrent activation | One transition wins; stale revision and duplicate activation are rejected |
| Suspension/rollback | State and revision changes are serialized and cache invalidation is complete |
| Tenant isolation | Foreign-tenant, foreign-work and foreign-host feedback reads return denial |
| Retention | Paged purge removes derived records and invalidates dependent learning |
| Recovery downgrade | Recovery history blocks downgrade; populated learning history blocks downgrade |
| Restore sanitization | Restored app/work discovery stays disabled and derived feedback/learning records are purged |
| Backup restore | Restored database migrates only in the isolated target and passes integrity/foreign-key checks |

Keep the SQLite run results separate from PostgreSQL target-engine evidence. PostgreSQL concurrency and restore behavior are currently unverified.

## Authenticated deployment smoke test

Run only in an authorized pre-production environment with synthetic accounts and no real employee data.

1. Sign in as a synthetic tenant admin and Mekanic.
2. Verify evaluation submission/revision/review behavior is unchanged.
3. Verify retrieval filters, source versions and revocation behavior.
4. Verify passive and explicit guidance reject stale revisions and denied mappings.
5. Verify discovery policy default-off, delivered notice, roster and retention enforcement.
6. Verify learning policy default-off; enable only with synthetic notice.
7. Submit two independent feedback events, validate, generate a candidate and run a two-case holdout.
8. Verify a separate approver can approve only an exact passing shadow run.
9. Activate, suspend and restore an exact scope; confirm cache invalidation.
10. Submit unauthorized, cross-tenant and cross-department requests; require 403/404 without content disclosure.
11. Purge a bounded page and verify revocation disables retrieval/passive guidance.
12. Record HTTP status, tenant ID, route, role, data set, provider-call count and latency per case.

Expected provider cost in deterministic smoke tests is zero. Live Groq smoke tests require separate authorization and a provider call ledger.

## Controlled host integration

Host integration requires:

- named tenant and host owner;
- approved work-use contract and exact data minimization list;
- published task mapping or exact task ID;
- application credential in a server secret store;
- employee-issued, short-lived delegation;
- least-privilege scopes;
- approved revision and event sequence handling;
- stale, retry, dismissal and revocation tests;
- separate live-host change approval.

Acceptance thresholds remain to be set from independently reviewed results. Minimum evidence:

- zero deterministic provider calls for readiness/saved-event paths;
- independent guidance relevance precision and recall, plus material-issue recall;
- evidence locator and semantic-support accuracy;
- false/unqualified intervention rate;
- stale and revoked guidance suppression;
- provider attempt and paid-cost ledger when enabled;
- p50/p95/p99 end-to-end latency with PostgreSQL and with the complete target stack;
- SDK retry, transport conflict and authorization redaction behavior.

Stop the integration for unexpected provider calls, scope exposure, employee-data mismatch, stale guidance rendering or cost-budget exceedance.

## Employee pilot

No employee pilot is authorized until:

1. approved tenant, role, task, brand and evidence inventory;
2. frozen independent work-quality labels;
3. employee notice and data-use consent;
4. reviewer separation and approval authority;
5. provider-cost and latency ceilings;
6. data retention and purge schedule;
7. incident, suspension and rollback owner;
8. written pilot stop criteria and executive/tenant approval.

Pilot stop criteria include authorization failure, cross-tenant disclosure, unsupported factual guidance, provider spend above ceiling, degraded latency, unexplained cost accounting or revocation failing to suppress guidance.

## Deployment prerequisites

- encrypted PostgreSQL target with least-privilege migration/application roles;
- verified backup, restore and RPO/RTO procedures;
- secret manager entries for `SECRET_KEY`, Groq key and object-storage credentials;
- HTTPS and exact CORS origins;
- persistent object storage with encrypted media, lifecycle and access controls;
- persistent embedding cache or approved cold-start procedure;
- monitoring for migration, 5xx, auth, provider calls, cost, guidance stale state and purge jobs;
- change approval and named rollback operator;
- no active database or migration until authorization.

Existing provider configuration remains Groq: default text `llama-3.3-70b-versatile`, vision `qwen/qwen3.8-27b`, 30-second text and 60-second vision timeout settings. Preserve existing provider boundaries and deterministic zero-call behavior.

## Rollback procedure

For application-only rollback:

1. stop workers and routing to the new release;
2. restore the previous application artifact;
3. verify the previous Alembic version remains compatible;
4. run authenticated synthetic smoke checks;
5. keep the learning policy and restored discovery/work purposes disabled until reapproved.

Do not downgrade the database after migration `0033` if recovery history or learning feedback/host-feedback history exists. PostgreSQL downgrade is additionally blocked by populated controlled-learning history and recovery safeguards.

For data or migration rollback:

1. take and verify an immediate backup;
2. restore to the isolated target or prior environment;
3. run integrity, foreign-key and trigger checks;
4. run restore sanitization before workers become active;
5. verify purge, learning disablement and discovery disablement;
6. preserve immutable evaluation and audit history.

## Unresolved roadmap requirements

- live host collection and trusted host-subject contract;
- independent real-world work-quality and employee-outcome datasets;
- real effectiveness benchmarking;
- operational purge and monitoring schedule;
- PostgreSQL migration, trigger, lock and restore acceptance;
- live provider and live MinIO validation;
- production deployment authorization;
- real employee pilot;
- active database migration;
- cross-functional/semantic discovery providers not part of the accepted Phase 8 scope.

## Priority execution checklist

1. Obtain written authorization for Git initialization and baseline commit.
2. Secret-scan and verify `.gitignore` exclusions before staging.
3. Create an isolated PostgreSQL verification cluster and encrypted backup.
4. Run migration, trigger, immutability, concurrency, retention and restore-sanitizer acceptance.
5. Run authenticated pre-production smoke tests with synthetic identities.
6. Freeze independent datasets and review labels for host/pilot acceptance.
7. Obtain separate host credential/mapping authorization.
8. Obtain separate provider-cost and employee-pilot authorization.
9. Only then authorize active migration and deployment.

## Staging acceptance on 2026-12-07

This rehearsal supersedes the earlier local staging and repository-status statements in this document. The starting branch was `main` at `e901ebc5afd5eec48abb56bef0bc5f889c422485`, with a clean worktree, an empty index, and zero remotes. `git check-ignore` confirmed exclusions for environment files, databases, uploads, recovery and staging backups, virtual environments, dependencies, and build output. PostgreSQL dump files were kept under the ignored `backups/` directory. A pattern scan of indexed source found one placeholder PostgreSQL URL in `README.md` and no credential matches requiring remediation. The environment template was checked by path only.

The staging artifact was the Git snapshot plus the local host-feedback HTTP 429 fix in `backend/app/passive_guidance.py`, SHA-256 `f84477b7ae624de8a1575e80dfc5ba7a3e99b768987d5cbac0ab6d53b19cef75`. The baseline regression returned HTTP 429 without `Retry-After`. The fix preserves `Retry-After` and returns `rate_limited`, matching the other v1 integration routes. The fix and regression test are unstaged.

| Component | Staging configuration |
|---|---|
| Runtime | Windows x64, Python 3.12.10, FastAPI 0.115.6, Uvicorn 0.30.6, SQLAlchemy 2.0.36, psycopg 3.2.1, Node 24.19.0, SDK 0.3.0 |
| Database | Portable PostgreSQL 17.12, loopback listener, SCRAM-SHA-256, dedicated cluster administrator, migration owner and restricted runtime account |
| App | Loopback API, `ENVIRONMENT=test`, isolated upload and embedding paths, fresh signing key, synthetic tenant administrators, Mekanic, workers, and local synthetic integration credentials |
| Isolation | Dotenv disabled, provider credentials cleared, backend Python network guard restricted to loopback, local storage and keyword-fallback retrieval |
| Binary | EDB Windows x64 archive verified against SHA-256 `a2cd8a774389347b70be7748ac4a37ef43cb6ee539c5fc3e85ae264b15e4a04c`. [EDB binary downloads](https://www.enterprisedb.com/download-postgresql-binaries?lang=en) |

### Schema and targeted regressions

- A blank PostgreSQL database migrated to `0033_phase8_host_feedback`. Alembic found no drift. The empty `0033 → 0031 → 0033` round trip passed.
- The populated `0031 → 0032 → 0033` run preserved row counts and digests across nine tables. The seed contained a submission and revision, an evaluation and manager review, a Phase 6 receipt and passive stream, a Phase 7 discovery policy, seven observations, and six checkpoints. Evaluation and manager-review trigger definitions matched. PostgreSQL rejected an update and a delete on each immutable history table after the upgrade. Alembic found no schema drift.
- Focused disposable SQLite coverage returned 43 passed and one Windows symlink skip across Phase 8, migration safety, integrity recovery, evaluation contracts, and Phase 7 remediation. After the fix, the Phase 8 completion and passive-guidance suites passed 15 tests and the SDK contract export matched.
- The SDK build and 16 unit tests passed. The separate offline SDK suite passed 11 Python scenarios and the nested Node suites passed 6 ingestion, 3 guidance, 2 passive, and 3 combined host cases. Explicit AI fixture scenarios used local stubs. Frontend lint and build passed, and two authenticated Phase 8 Playwright tests passed on disposable SQLite.

### Authenticated PostgreSQL smoke and measurements

- Tenant 3 hosted the governed workflow. Tenant 4 requests for foreign publication and submission records received 404. Foreign-tenant learning policy and retrieval received 403 without exposing content. An ordinary worker received 403 on the administrator feedback list. The synthetic Mekanic authenticated successfully.
- The API accepted submissions and exact revisions. Finalization returned 409 before a matching evaluation existed and succeeded after inserting a synthetic evaluation for that exact revision and content hash. The authenticated workflow response returned the expected evaluation and revision identifiers. Task publication, default-disabled discovery and learning policies, roster and delivered notice, and deterministic discovery batches all passed.
- Two independently submitted training cases and two later holdout cases with four labels passed shadow review. The baseline matched zero holdout cases and the candidate matched two with zero regressions. Separate reviewer, shadow operator, and approver accounts were used. Explicit guidance, passive reference delivery, host-feedback replay, and database write guards passed. Rejecting reference version 1 through the authenticated update route created version 2, suspended learning, removed the reference from retrieval, and resolved the prior passive finding.
- The SDK ran against the staged API through a loopback HTTP shim for the short 429s. Ingestion, readiness, host feedback, and passive guidance retried byte-identical bodies after 1,034, 1,523, 1,029, and 1,025 ms respectively. The readiness case used an HTTP-date header. Explicit AI guidance made one attempt at the shim. At the real API rate limit, the four routes each delivered `rate_limited` with `Retry-After: 60`, and the SDK made one attempt per operation under its 3-second retry budget.

Each row used 40 authenticated requests to `POST /api/learning/reference-guidance` against the same active scope. Timing includes the loopback HTTP request and response. P99 is the maximum in each 40-request sample.

| Concurrent clients | Requests/s | p50 ms | p95 ms | p99 ms | HTTP errors | Provider calls |
|---:|---:|---:|---:|---:|---:|---:|
| 1 | 8.28 | 115.30 | 135.25 | 243.95 | 0 | 0 |
| 4 | 9.19 | 409.38 | 564.27 | 590.64 | 0 | 0 |
| 8 | 8.84 | 877.28 | 1,049.05 | 1,120.21 | 0 | 0 |

The PostgreSQL database occupied 14,685,875 bytes and showed six database sessions immediately after load. Throughput plateaued near nine requests per second while tail latency grew with concurrency on this host. The measurements cover one synthetic data set, one API worker, and a local PostgreSQL and storage configuration.

A separate 40-request run at four clients verified the actual Uvicorn worker PID after an earlier sample picked up the Windows virtual-environment launcher. The repeat achieved 9.44 requests/s with p50/p95/p99 of 406.79/539.42/555.54 ms and zero HTTP errors or provider calls. The Uvicorn worker used 158.75 MiB working set and 10.69 CPU seconds cumulatively. The PostgreSQL postmaster used 18.08 MiB working set and 0.14 CPU seconds cumulatively. Postmaster figures cover the parent process. This database was 14,325,427 bytes with five sessions at sampling.

### Restart and rollback

- The rehearsal stopped the API, performed a PostgreSQL fast shutdown, restarted PostgreSQL and the API, and authenticated the administrator, historic employee, and Mekanic. The saved passive event stayed suppressed as a duplicate. Retention removed four ineligible feedback events in pages of at most two, with zero provider calls.
- `pg_dump -Fc` ran under the staging migration owner. Each dump was encrypted in memory with AES-256-GCM before writing to the ignored backup directory. `pg_restore --single-transaction --exit-on-error` loaded each copy into a separate empty database. The runner verified the source schema revision and zero unvalidated foreign keys before opening the API. Encryption keys were scoped to the rehearsal process.
- The first active-restore comparison counted appended authorization audit entries as changed history. The targeted replay verified the original audit rows by their pre-probe ID range. It confirmed that the restored active policy could apply before sanitation, then verified zero rows in all eight derived tables, five submitted-work observations removed, and one learning policy disabled. Digests matched for all five evaluations, one review, five submissions, two receipts, and 551 original audit rows. The authorized pre-sanitize lookup appended nine `resource_authorization_decision` entries. The restored API returned 403 for learning retrieval and host feedback and suppressed the prior learned passive finding with zero provider calls.
- The revoked-source dump contained one suspended version, one candidate, six native feedback records, one host-feedback record, six validations, one shadow run, and six lineage rows. The sanitizer purged all eight derived tables, removed five submitted-work observations, and disabled one learning policy. The five evaluations, one review, five submissions, two external receipts, and 1,375 existing audit rows matched their pre-sanitize digests. The restarted restore returned 403 for learning retrieval and host feedback, and passive guidance omitted the learned finding.
- The PostgreSQL restore harness ran `reset_restored_work_discovery` and `reset_restored_learning` while each restored API was stopped. The existing standalone sanitizer CLI accepts disposable SQLite targets. The local harness provided the PostgreSQL guard and execution sequence for this rehearsal.
- An attempted downgrade of the populated staging head to `0032` was refused because host feedback history existed. The separate pre-migration backup restored at `0031`; its populated history, foreign keys, and guards passed verification. The rehearsal then migrated that copy to `0033` and started the prior application artifact at `6ee03b6ebc6148f018bbeda308dcbfd434576d14`. Authenticated evaluation-history and Mekanic sign-in smoke checks passed, with no schema drift at the head.

| Dump | Encrypted bytes | Backup ms | Restore ms | SHA-256 of encrypted dump |
|---|---:|---:|---:|---|
| Pre-migration `0031` | 329,262 | 334.1 | 1,510.3 | `dc6e4d03ba3c2e00f68923bb68f38c6fbd0f5c80a9562936e03259c74021481e` |
| Active `0033` | 381,357 | 361.3 | 1,534.6 | `cb10404bff288bf0f85482e0de9fe3dc63f371937d1fe85681eb1a334044db09` |
| Revoked `0033` | 382,310 | 355.4 | 1,589.2 | `23404f1917640fb1b3ca25e21319972f55802665599d872cf302cca2dc71ae35` |
| Active `0033` targeted replay | 375,701 | 375.2 | 1,610.0 | `9a516324f3de1eb2edc5f9a1552c5427f69d3db1d040de79332b6454bc0a2c82` |

### Readiness and remaining gates

**Local staging acceptance passes** for the tested Git snapshot plus the HTTP 429 fix. Populated migration history, active and revoked restore evidence, and the combined SDK rate-limit behavior all passed. The deterministic PostgreSQL harness recorded zero attempted provider calls.

**Operational readiness remains gated.** Review and commit the tested patch and produce the immutable release artifact. Agree on target-stack latency, capacity, and resource limits and validate them with production-like load. Establish the PostgreSQL sanitize runbook, durable backup key custody, retention and off-host recovery, object-storage recovery, RPO/RTO, monitoring, and the purge schedule. Live Groq, MinIO, trusted host work, real employee pilots, active database migration, remote Git push, and production rollout require separate authorization. The synthetic holdout supports lifecycle verification. Real-world effectiveness requires independent outcomes.

Raw local evidence is in [the main PostgreSQL run](backups/kalai-stage-a9d4/acceptance-result.log), [the active restore replay](backups/kalai-stage-a9d4/active-restore-result.log), [the authenticated HTTP ledger](backups/kalai-stage-a9d4/http-ledger.log), and [the focused SQLite test report](staging-sqlite.log). The original main log includes the audit-count assertion failure resolved by the targeted replay.

## Operational readiness and capacity validation on 2026-12-07

The host-feedback retry fix and its regression are committed locally at `f0d44bcfb9698af3d558bef3070c92f67f046a02`. Review confirmed that the endpoint propagates the existing limiter's `Retry-After`, returns `rate_limited`, and retains `Cache-Control: no-store`. The focused backend run passed 42 tests with one Windows symlink skip. All 16 SDK unit tests, the SDK build and typecheck, and the generated contract check passed. Alembic reports one head at `0033_phase8_host_feedback`.

### Retrieval profile

The benchmark replayed authenticated `POST /api/learning/reference-guidance` calls against the same active synthetic tenant and approved reference, with two training cases and two holdout cases. The staging stack used Windows x64 with 16 logical processors, Python 3.12.10, Uvicorn 0.30.6, FastAPI 0.115.6, SQLAlchemy 2.0.36, psycopg 3.2.1, and PostgreSQL 17.12 with 64 MiB shared buffers and 100 server connections. Providers were guarded and reference embeddings used local keyword fallback. The harness exercised one, two, and four Uvicorn workers with persistent loopback HTTP connections. Default pooling provided five retained and ten overflow connections per worker; the other runs bounded each worker at two or five.

- **Synchronous work and the database.** On one worker and one client, 64 requests took 6.98 s, with 6.38 s of API CPU and 0.78 s of sampled PostgreSQL process CPU. Median handler time was 99.23 ms, of which 26.18 ms was SQL cursor execution wall time. The sum of the two live preference checks took 72.56 ms at the median. The serial profiler measured 20 reference-authorization decisions and identified 30 surplus membership reads across duplicate privilege lookups and audit entries. Under concurrency, cursor wall time includes client scheduling and database waits. PostgreSQL process CPU excludes short-lived processes missed by sampling.
- **Worker throughput.** One worker delivered about 9–10 requests/s from one to 32 clients while p95 rose from 122 to 4,155 ms. With two workers and the default pool, four clients delivered 17.47 requests/s at 424.03 ms p95. Four workers with bounded five-connection pools delivered 30.65 requests/s at 412.11 ms p95 with eight clients. At 16 clients that setup reached 1,033.34 ms p95. These bursts show the trade-off between parallelism, latency, and resource use.
- **Connection checkout.** On one worker at four clients, pool checkout p95 was 0.03 ms. At eight clients it reached 55.61 ms with the default pool and 502.24 ms with a five-connection limit, while throughput remained about 9.5 requests/s. Under the default pool at 32 clients, checkout p95 reached 2,359.47 ms at the 15-connection cap. Increasing the pool did not resolve the low-concurrency throughput plateau. Keep an explicit aggregate connection budget and reserve slots for maintenance and administration.
- **Confirmed code change.** Each reference authorization now reads the role and subroles as a fresh projection and uses the role from that same decision when recording its audit entry. Home-tenant privileges are still read when authorizing across tenant context. Each request still executes both preference validation passes and the live reference, department, and grant checks. The profiled route fell from 129 to 99 SQL statements per successful request, and both traces wrote the authorization audit batch.

| Workers and pool | Clients | Before req/s | After req/s | Before p50/p95/p99 ms | After p50/p95/p99 ms |
|---|---:|---:|---:|---|---|
| One, default | 1 | 9.17 | 10.33 | 105.40 / 122.00 / 226.17 | 93.43 / 106.25 / 197.10 |
| One, default | 4 | 9.61 | 11.42 | 401.58 / 510.66 / 529.26 | 332.52 / 450.02 / 584.24 |
| One, default | 8 | 9.40 | 10.91 | 821.40 / 987.53 / 1,032.82 | 706.59 / 955.25 / 1,023.02 |

The earlier uninstrumented one-worker rehearsal measured p95 of 135.25, 564.27, and 1,049.05 ms at the same three client counts. The table compares the instrumented replays, which used the same workload and metric definitions. At four clients the candidate lowered p50 and p95 while the observed p99 rose in the 64-request sample.

### Multi-worker capacity

One worker's default pool allows 15 concurrent database checkouts. With two such workers, reserve up to 30 app connections plus separate capacity for maintenance, monitoring, migrations, and recovery. The monitored peaks below exclude the sampler. CPU seconds cover the sample window, memory is the summed API worker working set at the end, and SQL counts cover the request path and audit batch. Pool pre-ping and transaction-control timing appear in wall time and pool metrics outside the cursor statement count.

| Two workers, default pool | Before req/s | After req/s | Before p50/p95/p99 ms | After p50/p95/p99 ms | After API CPU s / MiB | After PostgreSQL CPU s / MiB | Peak connections | Errors / provider calls |
|---:|---:|---:|---|---|---|---|---:|---|
| 4 clients | 17.47 | 19.42 | 283.55 / 424.03 / 452.64 | 238.77 / 340.95 / 477.02 | 6.50 / 297.40 | 1.44 / 133.91 | 4 | 0 / 0 |
| 8 clients | 17.60 | 21.34 | 461.16 / 666.58 / 784.94 | 341.56 / 485.20 / 616.64 | 6.36 / 303.99 | 1.53 / 228.39 | 8 | 0 / 0 |
| 16 clients | 17.37 | 20.49 | 835.92 / 1,145.69 / 1,168.23 | 740.39 / 943.31 / 1,014.24 | 6.70 / 305.95 | 0.89 / 276.45 | 16 | 0 / 0 |
| 32 clients | 14.78 | 17.88 | 1,956.28 / 3,761.59 / 4,072.02 | 1,629.39 / 2,249.19 / 2,920.30 | 11.48 / 315.46 | 1.67 / 264.30 | 29 | 0 / 0 |

All successful candidate rows used 99 cursor statements per request versus 129 at baseline. Four workers with five connections each reached 32.76 requests/s at 388.76 ms p95 with eight clients and used 586.49 MiB of API working set. At 32 clients that configuration reached 34.36 requests/s, 1,349.66 ms p95, 18 sampled database connections and 609.99 MiB of API working set. Pool caps in these comparative rows were harness settings. PostgreSQL working-set totals can include shared pages across processes, and the CPU series can miss children that exited before the final sample.

**Start local staging with two Uvicorn workers, the default pool, up to four concurrent retrievals, and up to 17 requests/s for this route.** The 512-request run with four clients sustained 21.52 requests/s over 23.79 seconds, at p50/p95/p99 of 240.22/314.70/387.75 ms. It used 46.34 API CPU seconds, 305.79 MiB of API working set, and four sampled database sessions. The 17 requests/s starting rate leaves a 20% margin against that measured rate. The eight-client result is a short burst near a provisional 500 ms p95 target. Validate the margin again with representative tenant sizes, the intended TLS ingress, approved storage, and mixed endpoint traffic. For multi-worker deployment, verify aggregate external integration limits at the trusted ingress since the existing application limiter counts requests per worker.

Across the matrix, 2,976 authenticated requests completed in 36 samples with zero HTTP errors and zero deterministic provider calls. [All concurrency, latency, SQL, CPU, memory, connection and error measurements](backups/kalai-ops-a9d4/capacity-evidence.csv)

### Operator procedures

**Backup and custody.** Use a dedicated database backup identity with read access to the required schemas. Take a consistent `pg_dump -Fc` and pair it with the corresponding upload inventory and exact object versions or files. Quiesce writes for local storage so the database and file snapshots share a recovery point. Record the release commit, Alembic revision, capture time, object count, ciphertext SHA-256, object checksums, and wrapping-key identifier. Use a fresh AES-256-GCM data key per backup and an operator-managed wrapping key. Publish the encrypted bundle and authenticated catalog entry to an append-only backup location, replicate to a separate failure domain, and give restore operators separately auditable key access. After rotation, retain decryption access for archived key versions through expiration. Confirm the secondary copy by reopening it and validating a restore. The local rehearsal uses RSA-3072 wrapping, Windows current-user DPAPI for the private key, and a second local directory for the ciphertext copy. Production custody, off-host replication, and durability across host loss require deployment approval and a target-environment drill.

**Retention.** Proposed starting policy is a daily recovery point and a pre-change recovery point, with 14 daily, 8 weekly, and 12 monthly generations. Apply policy to authenticated catalog timestamps and verified recovery points. Hold pre-change backups through the change window and explicit sign-off, preserve legal or incident holds, and quarantine unverified bundles for investigation. Keep the latest verified generation even if its age is outside the normal tiers. Dry-run against a copy of the inventory first. The synthetic retention exercise retained 31 of 501 fixture entries across all tiers and holds. It removed 470 eligible mock entries from the disposable inventory. Set the exact period from approved RPO and retention requirements before enabling expiry.

**Restore and sanitize.** Choose the cataloged recovery point. Authenticate its receipt, verify the outer digest, decrypt using the recorded key, then verify the dump and object hashes before populating a target. Restore into an empty quarantined database and separate storage root with both application workers and external credentials offline. Use `pg_restore --single-transaction --exit-on-error --no-owner --no-acl`; grant runtime rights explicitly. Compare the recovered Alembic revision, run schema parity checks, confirm validated foreign keys, and test update and delete refusal on immutable evaluation/review rows. Run `reset_restored_work_discovery` and `reset_restored_learning` against that exact target while it remains quarantined. Re-open the database in a separate session to verify disabled work use and learning, zero derived learning rows, absence of submitted-work observations, and unchanged protected row digests. Account separately for any newly appended audit entries. Start local workers and verify authenticated tenant access, denied cross-tenant storage access, uploaded-object checksum, no learned findings through passive guidance, and denial of host feedback for the disabled learning purpose. Reissue integration credentials and reopen approved purposes only after operator sign-off.

**Rollback.** Stop admission and drain the approved workers. Keep a verified pre-change backup and the prior application artifact. For an application-only rollback, start the previous build against the verified compatible schema and smoke-test sign-in and immutable evaluation reads. For data rollback, restore the pre-change generation into a separate target, verify its object inventory and schema, and repeat quarantine and sanitization before any routing change. Preserve the current failed target and logs for investigation. Treat populated `0033` or recovery history as requiring restore-based rollback. Measure from incident declaration through verified routing for RTO, and compare the selected checkpoint timestamp against last known committed work for RPO. The synthetic command timings only measure the local backup/restore steps.

### Monitoring requirements

| Signal | Proposed response |
|---|---|
| Deterministic provider attempt, successful cross-tenant request, stale guidance after revocation, or immutable history mutation | Page the on-call owner immediately, stop the affected rollout, preserve request and artifact IDs, and review the audit trail. |
| Retrieval latency, throughput, and queueing | Record p50/p95/p99 and requests/s by route and release, along with worker count, in-flight requests, and auth-aware outcome codes. Measure at the trusted ingress and backend. Use the validated staging envelope to set the initial alert threshold, then refine with target-stack evidence. |
| HTTP 5xx, timeouts, 429s, and 403/404 denials | Track by route and status, show client and server retries and `Retry-After`, and alert on sustained 5xx or timeout increases. Review auth denials and 429s by tenant-safe aggregate. Page for an authorization boundary failure. |
| PostgreSQL connections and service | Track active/idle sessions, headroom to the connection limit after reserved operator and job capacity, pool waits, transaction time, locks, top query shapes, and audit write volume. Use CPU, RAM, disk, and pool waits together when diagnosing saturation. |
| Backup, restore, and purge | Record latest verified secondary backup age, catalog and key checks, restore drill duration, sanitizer results, remaining purge backlog, and missed jobs. Escalate a missed RPO, failed integrity check, or restored derived evidence immediately. |

Initial alert windows and thresholds require a named on-call owner, representative traffic, and operational sign-off. Rehearsal checks run on demand.

Use these draft thresholds for a target-stack rehearsal. At the four-in-flight and 17 requests/s local starting envelope, flag retrieval p95 above 500 ms or pool checkout p95 above 50 ms for three consecutive one-minute windows with at least 100 requests per window. Flag 5xx and timeout rates above 1% over five minutes with at least 100 requests. Warn when 70% of the app connection budget is in use and page if operator-reserved capacity is threatened. For the proposed daily backup class, page when the newest verified secondary copy is older than 24 hours, or when integrity, unwrap, or restore verification fails. The rehearsal gives step timings for an RTO exercise, and the end-to-end RTO target still needs owner approval.

### Recovery evidence and release verdicts

- The profiled authorization change is committed locally at `369e99cb7b9960789377aa3d60b8616ef73f4347`. The Git blob `0241f079fc5c904d752614eb956c3a8d0f24443c` matches the profiled source. The affected authorization, direct intelligence, passive guidance, and Phase 8 suites passed 28 tests. The prior focused 429, migration and recovery run passed 42 tests with one Windows symlink skip. The SDK generated contract matched again after the optimization. The frontend build passed and both Phase 8 browser tests passed on a freshly migrated disposable SQLite database.
- Authenticated PostgreSQL smoke covered separate operators and tenants, submission and revision finalization, task publication, governed learning and holdout review, retrieval, passive guidance, and synthetic storage. The candidate then passed authenticated revocation, the combined SDK 429 test, restart, bounded purge, and both sanitized restores. Short SDK 429s replayed identical bodies for ingestion, readiness, passive guidance, and host feedback. The real limiter's 60-second delay stopped each SDK operation after one network attempt under its 3-second retry budget.
- The copied active and revoked archives reopened in separate processes with the persisted custody key and restored one synthetic object each. The restored API verified its SHA-256 through authorized downloads from separate storage roots. A wrong catalog digest, modified ciphertext with the digest recomputed, and an independent wrong wrapping key were all rejected. The decrypted active and revoked databases each contained one learning version, six native feedback events, and one host feedback event before quarantine sanitization. Both were purged, five submitted-work observations were removed from each copy, and protected history digests were preserved. Both restored services denied learned retrieval and host feedback and suppressed the learned passive finding.
- The pre-change archive restored at `0031` in 6.04 seconds, including separate archive verification and database checks. The active restore took 10.08 seconds including negative integrity probes, and the revoked restore took 6.65 seconds. The pre-change copy preserved the populated history, migrated to `0033`, and served authenticated evaluation history under the previous `e901ebc5afd5eec48abb56bef0bc5f889c422485` application artifact. Alembic found no drift. Direct downgrade of the populated `0033` staging database was refused and its head survived. This rehearses local schema and data recovery, application rollback, and immutable history verification.

| Area | Verdict |
|---|---|
| Capacity | **Pass within the measured local envelope.** Two workers with default pooling, four concurrent retrievals and an initial 17 requests/s admit rate provide margin against the 512-request result. |
| Staging | **Pass for the authenticated synthetic PostgreSQL scenario.** The 429 change and measured query reduction preserve the tested tenant boundary, evaluation guards, revocation, and zero deterministic provider calls. |
| Operational | **Local procedures verified.** Deployment remains gated on approved off-host immutable retention, managed wrapping-key custody, the target-stack backup and restore drill, defined RPO/RTO, production-like capacity and ingress limits, and staffed monitoring and rollback ownership. |
| Production | **Gated.** Separate authorization and validation are required for the intended ingress and storage, live providers and hosts, real data and employee outcomes, active migration, and production rollout. |

Evidence is available in the [operational rehearsal](backups/kalai-ops-a9d4/operational-validation.log), [authorization regression](backups/kalai-ops-a9d4/authorization-regression.log), [browser regression](backups/kalai-ops-a9d4/browser-regression.log), [retention exercise](backups/kalai-ops-a9d4/retention.log), and [custody guard check](backups/kalai-ops-a9d4/custody-guard.log).

## Target infrastructure preparation on 2026-12-07

The deployment target is pending selection. The application, frontend, and SDK inputs still match `0b945857ae252427b55d8cb55c0747899123c4c2`, and the recorded schema head is `0033_phase8_host_feedback`. The local Docker client and Compose are available. The Docker daemon is stopped, so this turn validated preparation files without starting containers or contacting a database.

The [portable staging runbook](deploy/staging/README.md) and [Compose package](deploy/staging/compose.yaml) specify PostgreSQL 17, two Uvicorn workers, default pooling, four concurrent retrievals, and a 17 req/s ingress rate. They also define private networks, stage-specific secret files, persistent volumes, TLS, health probes, safe log fields, and the recovery sequence. The API uses local storage with offline embedding settings and blank Groq credentials. The prior local 21.52 req/s and 240/315/388 ms result remains the sizing baseline. Target performance, TLS and admission behavior, and container recovery require a new staging run on the selected stack.

| Area | Disposition |
|---|---|
| Deployment preparation | Static Compose validation, ingress policy assertions, staging guard checks, and the frozen frontend build with the HTTPS staging origin passed. Container build and runtime checks remain for the approved Docker host. |
| Target stack | Pending target selection, isolated deployment, ingress and SDK verification, and target capacity measurements. |

## Docker acceptance closeout on 2026-12-08

### Authenticated HTTPS capacity

The original `kalai-p8-accept-01` containers for `2d2248a3c83bc0384addc373798f991cee2edb02` were stopped when the rehearsal began. They were restarted from the existing local images. The load driver trusted the staging TLS certificate, signed in as a synthetic employee, and sent valid POSTs to `/api/learning/reference-guidance`. Every HTTP 200 returned a reference match and reported zero provider calls. The fixture had 128 approved documents with current keyword chunks and no live model dependency. The original release used two Uvicorn workers, a two-CPU API limit and PostgreSQL 17.

Each matrix cell scheduled arrivals for 14 seconds at the indicated target. A busy client skipped its next scheduled arrival, so the **sent** count is the actual offered load. Admitted throughput divides the number of 200s by elapsed time including request drain. Latencies describe admitted requests. Resource columns show sampled peak CPU percent and MiB. Docker CPU percent uses 100% per core. PostgreSQL session peaks include active and idle application connections. All rows had zero 5xx, timeouts and reported provider calls.

| Clients | Scheduled req/s | Sent | Admitted req/s | p50/p95/p99 ms | Rate/connection 429 | API CPU/MiB | DB CPU/MiB | Ingress CPU/MiB | DB sessions |
|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| 1 | 15 | 32 | 2.27 | 353/536/642 | 0/0 | 111.6/307.5 | 20.5/67.1 | 4.5/7.0 | 2 |
| 1 | 17 | 28 | 1.97 | 410/582/874 | 0/0 | 113.2/307.2 | 22.9/69.1 | 0.1/6.9 | 2 |
| 1 | 19 | 35 | 2.50 | 346/429/660 | 0/0 | 128.0/293.8 | 12.8/70.9 | 4.6/6.8 | 2 |
| 4 | 15 | 79 | 5.48 | 581/1035/1675 | 0/0 | 197.1/334.8 | 29.1/91.9 | 4.8/6.6 | 4 |
| 4 | 17 | 85 | 5.92 | 577/905/973 | 0/0 | 197.7/349.5 | 34.8/101.4 | 0.3/7.0 | 5 |
| 4 | 19 | 86 | 5.99 | 561/861/957 | 0/0 | 200.8/336.2 | 26.2/114.9 | 0.3/6.7 | 6 |
| 8 | 15 | 209 | 5.85 | 586/935/971 | 0/125 | 203.2/356.6 | 36.9/121.7 | 5.1/6.8 | 6 |
| 8 | 17 | 236 | 5.46 | 640/1160/1219 | 1/156 | 204.0/356.6 | 36.6/126.5 | 1.6/7.1 | 6 |
| 8 | 19 | 264 | 6.02 | 592/859/1029 | 28/150 | 199.9/336.1 | 45.1/133.0 | 5.1/7.3 | 6 |

- **Rate limit.** A 30-second 28 req/s schedule sent 839 valid requests. The rate stage rejected 332 and passed 507 to the connection stage (16.9 req/s). Of the latter, the connection stage rejected 343 and 164 returned HTTP 200. Ingress logs distinguish both limiters and every 429 carried `Retry-After: 1`. API/DB/ingress peak CPU and memory were 195.7%/373.4 MiB, 49.5%/160.8 MiB and 5.1%/7.1 MiB. The sampler saw seven application DB sessions.
- **Concurrency limit.** Eight clients sent 210 valid requests over 15 seconds at 14 req/s. The rate stage passed all 210. A bounded PostgreSQL lock held retrievals for 12 seconds to expose simultaneous admission. The sampler observed four active retrieval sessions repeatedly during the hold. The connection stage rejected 194 requests. All 16 admitted requests completed. The no-lock eight-client 15 req/s matrix cell independently recorded 125 connection rejects and zero rate rejects.
- **Capacity verdict.** The original Docker stack failed the provisional 17 req/s and 500 ms p95 envelope. The four-client cell scheduled at 17 req/s sent about 6 req/s, completed 5.92 req/s and reached 905 ms at p95. API CPU approached its quota while sampled DB sessions remained well below the 30-connection pool budget. The measurements cover the observed fixture and host over short windows. Sustainable production capacity remains unverified.

The candidate ingress was retested at the 17 req/s schedule against the same original API, PostgreSQL and fixture. The isolated ingress comparison recorded zero 5xx and zero provider calls.

| Clients | Sent | Admitted req/s | p50/p95/p99 ms | Rate/connection 429 | API CPU/MiB | DB CPU/MiB | Ingress CPU/MiB | DB sessions |
|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| 1 | 37 | 2.59 | 320/489/759 | 0/0 | 116.8/313.8 | 24.2/138.1 | 0.2/5.4 | 2 |
| 4 | 79 | 5.52 | 596/956/1772 | 0/0 | 193.1/333.0 | 33.1/163.9 | 0.7/5.6 | 6 |
| 8 | 237 | 5.80 | 682/918/974 | 2/152 | 199.6/365.3 | 36.2/170.3 | 0.8/5.8 | 6 |

### Recovery and release verification

The original ingress produced 20 HTTP 502s during 52 probes across an API restart. The final 502 arrived 5.19 seconds after the restart command was issued. The recovery candidate adds a readiness subrequest and a controlled 503 for NGINX-generated upstream failures. The startup gate requires a database prepared for restoration, an explicitly pinned recovery decision, a fresh signing key and a rotated password for the one approved existing synthetic identity. Authorization and the database startup marker are committed together.

- **Start and restart.** A fresh candidate database initialized and the configured synthetic Mekanic signed in through HTTPS. The cold restored Compose deployment reached readiness in 18.91 seconds after authorization. The controlled restart returned three HTTP 503s with `Retry-After: 1` on each of `/ready` and the authenticated API probe, with zero 502s. Both returned 200 again about 7 seconds after the restart command. Repeated probes confirmed recovery.
- **Recovery gate.** Starting the API or running ordinary initialization before authorization failed. A wrong decision digest and a conflicting membership were rejected. The old employee password, bearer token and application credential each returned 401. A second backed-up identity also received 401. The approved user signed in with the replacement password and retrieved the original object. Cross-tenant access and restored learning each returned 403. Existing revocation timestamps and protected evaluation, uploaded-file and original audit history digests matched. No post-start SQL was used to authorize the restored service.
- **Backup and integrity.** The encrypted PostgreSQL dump SHA-256 was `6bb2598cd1f601bd9dfffda9f09fefb696c6ab4f35c1f5c3f77518de2041b2a4`. The encrypted upload archive SHA-256 was `40686dfd072c062b1268f71569e87a4247708f6f5cc9df3f8c0e9e5ebcb70005`. Both were reopened, authenticated and checked against their plaintext digests. Modified ciphertext failed AES-GCM authentication even when the outer digest check was bypassed for that probe. Both restored files matched the source volume inventory. The authenticated object SHA-256 was `8ce05c45eca517008169212936505909119ae9fd470d67fe2856a5753160fa52`. The timer reached verified HTTPS access in 70.02 seconds, including backup capture, original-stack restart, quarantine, deliberate negative approval checks and candidate startup. The local drill used an in-process encryption key and kept plaintext archives in memory.
- **Rollback.** The candidate was stopped and authenticated readiness, submission reads, object checksums and retrieval passed on the original retained stack. The original API image was `sha256:195f8dac22b7efb4cc174b6e6435247ac9dd23a19e9aa8742943fe95d4697536` and ingress was `sha256:443a9ac1665b942d5b4c391883dd9e849cc5feb87949a58e38110bf01d40c45e`. Candidate API and ingress were `sha256:73fb8191ab7c95bc304bc09aaa39f50dc4f8731631a7b2c0c17182d537188bd6` and `sha256:12cdb97fb72943ebd7b60c19f0c290616dcb8fdb2bf2345e6dd291ea8b37b6f2`, layered offline on the original images. This verifies fallback to the original data slot and exact artifacts. The first fallback workflow probe used an incomplete hand-built evaluation fixture. The replay used the supported submission read and verified the restored evaluation at the database digest level.
- **Cleanup.** The temporary restore project and its volumes, generated recovery secrets, encrypted trial archives and DPAPI credential cache were removed. Both temporary source identities were disabled, their sessions revoked and their password hashes invalidated. The fixture application, mapping and credential were revoked. The original stack remained ready and the retired logins and application token returned 401.
- **Regressions.** The focused Phase 8, migration safety and integrity-recovery suite passed 33 tests with one skip. The SDK build and all 16 unit tests passed. Application, frontend and SDK source stayed at the deployment commit.

**Production readiness remains gated.** The synthetic runtime and recovery checks support a local staging closeout. Approvals for production deployment, active data, external providers, managed custody, off-host retention, target-environment RPO/RTO, capacity and operational ownership remain separate.

## Retrieval performance optimization on 2026-12-08

### Reproduction and profiler findings

The comparison starts at `55885f2` and schema `0033_phase8_host_feedback`. It uses a fresh synthetic PostgreSQL 17.12 project. Timed `POST /api/learning/reference-guidance` requests carry a synthetic employee session over verified HTTPS. The driver compares each admitted response with the baseline reference IDs, ordering, versions, categories and provider count. The main fixture has one eligible work item and 128 approved references with current keyword chunks. A second fixture activates a real ranking policy through the normal Phase 8 review and shadow workflow using ten training sources, four holdout labels and 128 references. All successful requests reported zero provider calls.

The host has an AMD Ryzen 7 6800HS and 16 logical processors. Docker Desktop reported 16 logical CPUs and 12,136,083,456 bytes of VM memory. Python was 3.12.10 on Windows and 3.12.16 in Docker. Both used SQLAlchemy 2.0.36, FastAPI 0.115.6, Uvicorn 0.30.6 and psycopg 3.2.1. The matched tests use two Uvicorn workers, two logical CPUs for the API, the default SQLAlchemy pool of five retained and ten overflow connections per worker, and the same loopback NGINX image and readiness behavior with a 17 req/s rate and four in-flight requests. Windows API workers use process affinity. Docker uses a two-CPU quota and 1 GiB API memory limit. The lab database has a two-CPU quota, 1 GiB memory limit, 60 connections and 128 MiB shared buffers. The ingress has a one-CPU quota and 256 MiB memory limit. The native API comparison first shares the same Docker database via its published loopback port, which adds a host-to-VM database hop. The native database comparison restores that same synthetic data into a fresh PostgreSQL 17.12 Windows process.

The client schedules arrivals independently of request completion. A scheduled arrival above the client's in-flight bound is skipped and counted. Sent requests are actual offered traffic. Admitted rates divide HTTP 200s by elapsed time including drain, and percentiles are for HTTP 200s. SQL counts include application cursor statements and batched audit writes. Pool pre-ping and transaction protocol are timed separately. CPU and memory are sampled peaks, with Docker reporting 100% per core. PostgreSQL session counts include idle application connections and exclude the monitoring role.

For the matched four-client Docker keyword workload, membership queries fell from 130 to 3, department membership reads from 129 to 2, and chunk reads from 129 to 1. Median SQL time measured at the driver fell from 434 to 26 ms. One PostgreSQL `EXPLAIN ANALYZE` probe took 0.19 ms at the server for a single-document existence check and 0.35 ms for the batched join returning 128 rows. Median authorization CPU fell from 185 to 7 ms and total handler CPU from 318 to 50 ms. The detailed baseline profile showed 128 per-document authorization calls, repeated ORM execution and approximately 0.53 seconds of first-use embedding initialization on a cold worker. Warm attempts at an unavailable local embedding added about 2.35 ms elapsed to the median baseline request. With a reviewed active policy, learning checks remain the largest stage. They measured 153 ms median elapsed in the optimized two-core Docker run, including current-source validation and the post-retrieval recheck. JSON serialization was under 0.1 ms on that fixture.

Authorization now reads role, department and grant inputs as sets, computes the existing decision and permission revision for each document, and retains its audit entry. Retrieval reads authorized current chunks together, verifies live document version and permission revision, and locks and rechecks only legacy documents that need indexing. It calls the existing local query embedding only when eligible chunks have compatible vectors. The embedding diagnostics therefore count actual invocations. Learning's pre- and post-retrieval validation still runs, and the SDK, Groq configuration, schema and ingress defaults are preserved.

### Matched before and after

The original 21.52 req/s native harness and the 5.92 req/s Docker closeout used different fixture and deployment conditions. The following measurements use the shared fixture and HTTPS method. Every row had zero unexpected HTTP or transport errors.

| API and build | Clients | Scheduled / sent / skipped | 200 / 429 | Admitted req/s | p50 / p95 / p99 ms | Median SQL |
|---|---:|---:|---:|---:|---:|---:|
| Native baseline, shared Docker DB | 1 | 238 / 20 / 218 | 20 / 0 | 1.31 | 671 / 779 / 1608 | 406 |
| Native baseline, shared Docker DB | 4 | 425 / 101 / 324 | 101 / 0 | 3.96 | 917 / 1171 / 1236 | 406 |
| Native baseline, shared Docker DB | 8 | 306 / 306 / 0 | 74 / 232 | 4.04 | 930 / 1208 / 1354 | 406 |
| Docker baseline | 1 | 238 / 35 / 203 | 35 / 0 | 2.46 | 342 / 441 / 455 | 406 |
| Docker baseline | 4 | 425 / 134 / 291 | 134 / 0 | 5.27 | 695 / 1090 / 1353 | 406 |
| Docker baseline | 8 | 306 / 306 / 0 | 102 / 204 | 5.55 | 710 / 981 / 1148 | 406 |
| Docker optimized | 1 | 238 / 111 / 127 | 111 / 0 | 7.92 | 79 / 177 / 187 | 24 |
| Docker optimized | 4 | 425 / 414 / 11 | 414 / 0 | 16.53 | 89 / 228 / 288 | 24 |
| Docker optimized | 8 | 306 / 306 / 0 | 304 / 2 | 16.87 | 100 / 208 / 274 | 24 |
| Docker baseline, active ranking | 4 | 340 / 87 / 253 | 87 / 0 | 4.22 | 897 / 1299 / 1407 | 477 |
| Docker optimized, active ranking | 4 | 595 / 367 / 228 | 367 / 0 | 10.42 | 295 / 520 / 579 | 95 |

The 92-second Docker soak at 18 scheduled req/s with eight clients sent all 1,656 arrivals. It admitted 1,548 requests at **16.82 req/s**, with p50/p95/p99 of **100/227/304 ms**. Ingress returned 90 rate and 18 concurrency 429s, with zero 5xx, transport errors or providers. Peak API CPU and memory were 169.5% and 295.8 MiB, PostgreSQL 55.6% and 207.6 MiB, ingress 1.6% and 6.2 MiB, and the database sampler saw seven application sessions. In the four-client comparison, API peak CPU and memory fell from 194.2% and 355.6 MiB to 156.6% and 292.1 MiB, and peak DB sessions fell from eight to six.

With PostgreSQL running natively on its own two logical CPUs, the four-client baseline sent 128 of 510 scheduled arrivals and skipped 382. It returned 127 HTTP 200s and one 503, at 4.14 admitted req/s with p50/p95/p99 of 846/1299/1808 ms. The optimized run sent 460, skipped 50 and returned 460 HTTP 200s, at 15.31 admitted req/s with p50/p95/p99 of 151/328/475 ms. It also fell from 406 to 24 SQL statements, and median SQL elapsed fell from 480 to 45 ms. Native API peak CPU and summed process working set fell from 185.7% and 402.8 MiB to 154.7% and 327.3 MiB. Native PostgreSQL peaked at 41.3% and 284.6 MiB before and 43.6% and 326.3 MiB after, with seven application sessions in both cases. Together with the shared-database comparison, this reproduces the repeated-query cost on both hosts. The results do not isolate a general Windows-to-Linux or hypervisor overhead figure.

### Docker resource and admission sweep

Custom pools have zero overflow. Only lab configurations change rates, connection caps, workers and pooling. Database and ingress quotas match the benchmark baseline. Each row offered 18 scheduled req/s, and all skipped arrivals are included below. Resource cells show sampled peak CPU percent and MiB. The suite sampled each request's SQL count and checked every admitted response for parity. All rows had zero 5xx, timeouts and provider calls.

| Fixture | API CPUs / workers / pool | Ingress rate / cap | Clients | Sent / skipped | 200 / rate 429 / cap 429 | Admitted req/s | p50 / p95 / p99 ms | SQL | API CPU/MiB | DB CPU/MiB | Ingress CPU/MiB | DB sessions |
|---|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| Keyword | 1 / 1 / 2 | 17 / 4 | 8 | 414 / 0 | 260 / 22 / 132 | 11.23 | 301 / 448 / 526 | 24 | 100.7/128.5 | 29.0/226.1 | 1.1/6.3 | 2 |
| Keyword | 2 / 1 / default | 17 / 4 | 8 | 413 / 1 | 191 / 23 / 199 | 8.26 | 354 / 1024 / 3164 | 24 | 107.9/128.7 | 30.6/239.8 | 1.7/5.9 | 4 |
| Keyword | 2 / 2 / 2 | 17 / 4 | 8 | 486 / 0 | 430 / 26 / 30 | 15.90 | 152 / 319 / 422 | 24 | 160.6/296.4 | 35.0/288.7 | 1.6/6.2 | 4 |
| Keyword | 4 / 2 / default | 17 / 4 | 8 | 990 / 0 | 916 / 54 / 20 | 16.60 | 117 / 244 / 332 | 24 | 162.1/298.2 | 60.8/326.5 | 1.8/6.2 | 6 |
| Active ranking | 4 / 4 / 3 | 17 / 4 | 8 | 630 / 0 | 432 / 34 / 164 | 12.30 | 261 / 427 / 512 | 95 | 261.6/542.6 | 87.4/373.7 | 1.4/6.0 | 9 |
| Active ranking | 4 / 4 / 3 | 17 / 8 | 12 | 1440 / 0 | 1320 / 79 / 41 | 16.43 | 336 / 596 / 721 | 95 | 364.5/560.6 | 89.0/425.6 | 1.8/6.7 | 12 |
| Active ranking | 6 / 4 / 3 | 18 / 8 | 12 | 1170 / 0 | 1083 / 0 / 87 | 16.57 | 348 / 652 / 808 | 95 | 376.5/563.4 | 84.7/448.5 | 1.7/6.8 | 12 |
| Keyword | 2 / 2 / default | 18 / 8 | 12 | 936 / 0 | 934 / 0 / 2 | 17.90 | 131 / 287 / 404 | 24 | 187.5/300.4 | 46.4/511.8 | 2.1/6.4 | 9 |
| Active ranking | 6 / 6 / 3 | 18 / 8 | 12 | 1530 / 0 | 1470 / 0 / 60 | 17.25 | 326 / 559 / 707 | 95 | 447.8/805.0 | 97.4/577.8 | 2.0/6.6 | 18 |
| Active ranking | 8 / 8 / 3 | 18 / 8 | 12 | 1170 / 0 | 1047 / 0 / 123 | 16.07 | 283 / 549 / 2459 | 95 | 404.0/1041.4 | 82.2/625.7 | 2.3/6.4 | 19 |

The two-CPU keyword path met the 17 req/s and 500 ms p95 goal at the measured diagnostic settings of 18 req/s and eight in flight. The original four-request cap remains in the release. The one-CPU, one-worker and small-pool runs missed 17 admitted req/s. A reviewed active policy adds substantial current-source checks and the second validation after retrieval. Its six-CPU, six-worker trial with 1 GiB of API memory, three DB connections per worker and the wider diagnostic ingress is the smallest tested active-ranking setup to reach 17 admitted req/s. It missed the latency target at 559 ms p95. The eight-CPU, eight-worker trial used a 1.5 GiB API limit and missed both targets. No tested infrastructure minimum meets both goals on the active workload. Pool checkout stayed below 1 ms at the median in all active-ranking resource sweep rows, and JSON serialization remained below 0.1 ms.

### Regression and recovery evidence

- The focused authorization, dynamic planning, evidence, Phase 7, Phase 8, migration and integrity suite passed 79 tests with one skip. Eight additional legacy reference and retrieval tests passed. The Phase 8 browser suite passed both lifecycle and tenant-isolation tests on a fresh local SQLite migration. The SDK build and all 16 unit tests passed. Running the combined SDK integration suite twice exposed a process-local 60-second verification budget shared by its temporary HTTP servers. Each temporary loopback server now starts with a fresh verification budget, matching a new real worker and retaining the same per-worker limit. The combined rerun passed all 11 scenarios, and the isolated Phase 6.7 suite passed all seven.
- A separate synthetic restore authenticated its in-memory encrypted archives, rejected modified ciphertext, and matched uploaded-object checksums, preexisting audit rows and protected database history. Evaluation updates and deletes were refused. Startup without authorization and an invalid decision digest were rejected. After authorization, old passwords, bearer tokens and application credentials returned 401, approved access worked, cross-tenant access returned 403 and restored learning stayed disabled. Verified HTTPS recovery took 45.02 seconds. The restart served controlled 503s with `Retry-After: 1` and zero 502s. Both readiness and authenticated access returned 200 after 7.36 seconds from the start of polling.
- The fallback took 27.55 seconds to verify readiness, sign-in, submission, object and identical retrieval on the retained original release slot. The optimized API image was `sha256:f7b00acf7e62280928310fb91201128d76f6a277cf2b0e4d27db1ceb11f1a853`. The retained API image was `sha256:73fb8191ab7c95bc304bc09aaa39f50dc4f8731631a7b2c0c17182d537188bd6`. Both used ingress `sha256:12cdb97fb72943ebd7b60c19f0c290616dcb8fdb2bf2345e6dd291ea8b37b6f2`. The restore used encrypted database and object digests `322f9a15e8d1441806dbac70fab371a260d494a954bbb67e04105606700e66b2` and `4f5044d942d43a78600fbd2f0a5b000e0c80b471f64e002ab03dcfeca32331e6`.
- The temporary Docker projects and their volumes, the stopped native PostgreSQL data directory and the generated lab secrets were removed. Measurement results, sanitized profiles and checksum evidence were retained. The existing `kalai-p8-accept-01` services remained healthy.

**Readiness verdict.** The optimized synthetic runtime, authorization, SDK, browser, recovery and rollback checks passed. The tested diagnostic keyword profile meets the capacity target. The release defaults and the active-ranking workload have no demonstrated pass at both 17 admitted req/s and 500 ms p95. Production capacity and operational approvals remain gated.

## Active ranking performance closeout on 2026-12-08

The baseline is `a5f0336`, schema `0033_phase8_host_feedback`, and API image `sha256:f7b00acf7e62280928310fb91201128d76f6a277cf2b0e4d27db1ceb11f1a853`. The prior diagnostic benchmark reached 17.25 req/s and 559 ms p95 for active ranking on six CPUs and six workers. This closeout seeded a separate PostgreSQL 17.12 Compose project. It used a 128-reference keyword tenant and a second 128-reference tenant with a reviewed active version, ten training sources, and four holdout labels. The driver sent valid employee bearer sessions to `POST /api/learning/reference-guidance` over verified loopback HTTPS. Each HTTP 200 matched the baseline reference IDs, ordering, versions, categories and provider count exactly.

### Profile and optimization

- The baseline made 95 application SQL statements for an active request. The detailed probe counted 24 tenant membership reads, 23 department membership reads, seven task reads, three submission reads, four candidate queries, two shadow-run queries and six feedback-event queries. It hydrated 28 feedback events and 28 validation rows across the two checks. The baseline two-CPU saturation probe measured about 440 ms median wall time for the learning-policy calls and about 101 ms of CPU under load. JSON serialization was about 0.05 ms and JSON rendering about 0.03 ms at the median.
- Permission inputs now load in sets across the reviewers, sources and approver in one validation pass. The existing per-user, per-reference decisions are evaluated and audited when used, including their department and grant revision digests. The route clears the pass data before its post-retrieval check. The active version lookup reads its tenant-matched candidate and shadow run in the same query, using fresh ORM values. The work context query joins each eligible submission to its exact current published task version and performing role. It carries the task schema and submission context in that query.
- The first candidate probe reduced active ranking to 51 SQL statements and keyword lookup to 22. It counted eight membership reads, seven department membership reads, and four task reads across an active request. Its detailed query split was 24 before retrieval, nine during retrieval and 18 after retrieval, including the audit write. Lineage and validation hydration still occurs in both passes so that the second check sees current data. The current indexes cover tenant and scope filtering, active scope lookup and both lineage joins. On the disposable dataset PostgreSQL executed the ten-row candidate source probe in 0.049 ms and the 14-row scoped feedback probe in 0.114 ms. The measured cost was repeated access, query construction and validation rather than an unindexed scan, so the schema stays at the same revision.
| Operational | Provisional 24-hour RPO, four-hour RTO, daily encrypted backups with 30-day retention, independent off-host custody, monthly recovery tests, and primary/secondary operator roles are documented for approval. Managed backup, alert delivery, and recovery drills await the approved environment. |
| Production | Gated on target-stack evidence, approved recovery/key custody and named operators, tested monitoring and recovery, and separate rollout and active-migration authorization. |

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

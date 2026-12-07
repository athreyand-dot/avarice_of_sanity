# Database Integrity Investigation and Recovery Plan

**Status:** Phase 5A development migration completed on 2026-12-04. Migration `0026_phase5a6_department_handoffs` is live, integrity is `ok`, and FK violations are zero. The 178 pre-existing audit records and recovery archives remain preserved; post-recovery startup/readiness audit appends are legitimate application activity. Backend PID 14624 and frontend PID 9160 are running on ports 8000 and 5173. Live authenticated account access remains for manual verification.
**Investigation date:** 2026-12-03.

## Executive decision

The development database is structurally readable but fails referential-integrity checks. Its current revision is `0022_phase5a2_organizational_inference`. No evidence establishes that it was historically upgraded to `0023`; the `0023` table is absent now. The report of a prior upgrade/downgrade cannot be independently confirmed or disproved from the current database.

A timestamped SQLite-backup-API copy and independent disposable copies were created. The safety backup and baseline disposable copy preserve the current 21 foreign-key violations. A guarded, migration-backed preservation architecture was implemented and exercised on a separate disposable clone; that clone passed integrity checks and migration through `0024`. This does not authorize or establish a repair on the development database. No trustworthy pre-incident baseline was found. The exact origin of the missing parents remains unresolved, so no development-database recovery action is currently evidence-safe.

## 1. Current database status and safety backup

| Item | Result |
|---|---|
| Source | `backend/kalai.db` |
| Effective URL with dotenv disabled, from `backend\` | `sqlite:///./kalai.db` |
| Resolved source path | `C:\Users\Percy_Venom\Downloads\POC - Mass Unemployment\backend\kalai.db` |
| Alembic revision | `0022_phase5a2_organizational_inference` |
| `PRAGMA integrity_check` | `ok` |
| `PRAGMA foreign_key_check` | 21 violations |
| `organizational_relationships` | Absent |
| Evaluation immutability triggers | Present: evaluation-event update/delete and manager-review update/delete guards |
| Development database modified during this investigation | No |

### Safety backup

- Backup: `backend/recovery_backups/kalai-known-violations-20261203T140011Z.db`
- Manifest with **all table counts**: `backend/recovery_backups/kalai-known-violations-20261203T140011Z.json`
- Created: `2026-12-03T14:00:11.470017+00:00`
- Source and backup size: `1,171,456` bytes each
- Backup file SHA-256: `213892a5ee337ceb222aa0ff33a2cd1d5f8c3a9417f588c16e3581ecb3c7587a`
- Logical SQLite dump SHA-256, source and backup: `d4759586f605c1f040a5e188f1aabcdbf52a8fa8fd64a47fcc8f21f3a96cf2e9`
- Backup opened independently: yes; integrity `ok`; foreign-key violations `21`.

The source file SHA-256 differs from the backup file SHA-256 because SQLite's backup API does not promise identical physical page bytes. The logical schema/data dump hashes match. The backup is a snapshot of the **current state with known violations**, not a verified pre-incident baseline.

### Table-count highlights

The manifest records counts for every table. Relevant counts are:

| Table | Rows |
|---|---:|
| tenants | 10 |
| users | 9 |
| memberships | 9 |
| audit_logs | 178 |
| rubric_versions | 33 |
| rubric_criteria | 143 |
| evaluation_events | 3 |
| submissions | 9 |
| reference_documents | 7 |
| task_definitions | 0 |

## 2. Complete foreign-key violation inventory

`PRAGMA foreign_key_check` returned 21 constraint violations: 17 references from 9 audit rows, plus 4 rubric-to-tenant references. `PRAGMA foreign_key_list` confirmed the referenced columns are the parent `id` columns. Dates below are the database's stored timestamps.

| # | Child row | FK id / child column → referenced column | Missing parent | Stored creation time and relevant record | Classification and use |
|---:|---|---|---|---|---|
| 1 | `audit_logs` 169 | 0 / `actor_user_id` → `users.id` | user 9 | 2026-11-30 03:51:27.498775; `user_registered`, resource user 9, details identify tenant 10 | Historical record requiring preservation; origin of missing parent unresolved. |
| 2 | `audit_logs` 169 | 1 / `tenant_id` → `tenants.id` | tenant 10 | Same registration event as #1 | Historical record requiring preservation; no tenant deletion path found. |
| 3 | `audit_logs` 170 | 0 / `actor_user_id` → `users.id` | user 9 | 2026-11-30 03:51:27.678066; `login`, resource auth session 42 | Historical record requiring preservation; session 42 is absent. |
| 4 | `audit_logs` 170 | 1 / `tenant_id` → `tenants.id` | tenant 10 | Same login event as #3 | Historical record requiring preservation. |
| 5 | `audit_logs` 171 | 0 / `actor_user_id` → `users.id` | user 9 | 2026-11-30 03:51:33.882410; `login`, resource auth session 43 | Historical record requiring preservation; session 43 is absent. |
| 6 | `audit_logs` 171 | 1 / `tenant_id` → `tenants.id` | tenant 10 | Same login event as #5 | Historical record requiring preservation. |
| 7 | `audit_logs` 173 | 0 / `actor_user_id` → `users.id` | user 11 | 2026-11-30 03:52:00.422288; `user_registered`, resource user 11, details identify tenant 12 | Historical record requiring preservation; origin of missing parent unresolved. |
| 8 | `audit_logs` 173 | 1 / `tenant_id` → `tenants.id` | tenant 12 | Same registration event as #7 | Historical record requiring preservation. |
| 9 | `audit_logs` 174 | 0 / `actor_user_id` → `users.id` | user 9 | 2026-11-30 03:53:07.070293; `logout`, resource auth session 9 | Historical record requiring preservation. |
| 10 | `audit_logs` 174 | 1 / `tenant_id` → `tenants.id` | tenant 10 | Same logout event as #9 | Historical record requiring preservation. |
| 11 | `audit_logs` 175 | 0 / `actor_user_id` → `users.id` | user 11 | 2026-11-30 03:53:29.268065; `login`, resource auth session 44 | Historical record requiring preservation; session 44 is absent. |
| 12 | `audit_logs` 175 | 1 / `tenant_id` → `tenants.id` | tenant 12 | Same login event as #11 | Historical record requiring preservation. |
| 13 | `audit_logs` 176 | 0 / `actor_user_id` → `users.id` | user 11 | 2026-11-30 03:53:59.073669; global `reference_list_global`, `tenant_id` is NULL | Historical record requiring preservation; no tenant association is stored. |
| 14 | `audit_logs` 177 | 0 / `actor_user_id` → `users.id` | user 11 | 2026-11-30 03:54:39.234002; `reference_created`, tenant 12, reference resource 8, slug `browser-ui-check` | Historical record requiring preservation; origin is not proven disposable. |
| 15 | `audit_logs` 177 | 1 / `tenant_id` → `tenants.id` | tenant 12 | Same reference creation event as #14 | Historical record requiring preservation. |
| 16 | `audit_logs` 178 | 0 / `actor_user_id` → `users.id` | user 11 | 2026-11-30 03:55:02.822706; `reference_deleted`, tenant 12, reference resource 8, same slug | Historical record requiring preservation; document 8 is absent now. |
| 17 | `audit_logs` 178 | 1 / `tenant_id` → `tenants.id` | tenant 12 | Same reference deletion event as #16 | Historical record requiring preservation. |
| 18 | `rubric_versions` 28 | 1 / `tenant_id` → `tenants.id` | tenant 10 | 2026-11-30 03:51:27.357182; `v1`, text/general/all, `is_active=1` | Unresolved origin; requires explicit administrator decision. Flagged active, but no tenant can select it. |
| 19 | `rubric_versions` 29 | 1 / `tenant_id` → `tenants.id` | tenant 10 | 2026-11-30 03:51:27.372801; `v1`, image/general/all, `is_active=1` | Unresolved origin; requires explicit administrator decision. Flagged active, but no tenant can select it. |
| 20 | `rubric_versions` 32 | 1 / `tenant_id` → `tenants.id` | tenant 12 | 2026-11-30 03:52:00.290933; `v1`, text/general/all, `is_active=1` | Unresolved origin; requires explicit administrator decision. Flagged active, but no tenant can select it. |
| 21 | `rubric_versions` 33 | 1 / `tenant_id` → `tenants.id` | tenant 12 | 2026-11-30 03:52:00.299297; `v1`, image/general/all, `is_active=1` | Unresolved origin; requires explicit administrator decision. Flagged active, but no tenant can select it. |

### Related-record and operational impact

- Existing tenant IDs are 1–9 and 11. Missing tenant IDs are 10 and 12.
- Existing user IDs are 1–8 and 10. Missing user IDs are 9 and 11.
- Neither missing user has a current membership or current auth session referencing that user. The audit rows remain.
- Tenants 10 and 12 have no other tenant-scoped records found beyond the four audit rows and two rubric versions each.
- Auth-session resource IDs 42, 43 and 44 in audit rows are absent. Reference document 8 is absent, but its creation/deletion audit entries remain. These audit resource identifiers are not relational foreign keys.
- All four affected rubrics retain their three criteria. Text rubrics retain `clarity`, `goal_alignment`, and `supporting_evidence`; image rubrics retain `visual_clarity`, `composition`, and `color_contrast`.
- None of the four rubrics is referenced by an evaluation event or task-rubric association. No task definitions exist in this database.
- The three extant evaluation events reference rubric IDs 15, 15, and 11, not affected rubrics 28, 29, 32, or 33. No evaluation score, snapshot, or immutable event was changed.
- The four evaluation-history immutability triggers remain present.
- The affected audit rows are historical accountability records. The rubrics are marked active in their row data, but cannot currently be selected through a valid tenant identity. No finding establishes whether they were deliberately deleted, were test residue, or became orphaned through an external database operation.
- Row classifications use the requested categories: audit violations are **historical records requiring preservation** with **unresolved origin**; rubric violations have **unresolved origin** and **require an explicit administrator decision** because their active flag conflicts with the missing tenant. No violation is classified as a recoverable original parent, incorrect association, confirmed legitimate deletion, or confirmed disposable synthetic residue because the available evidence does not establish any of those cases.

## 3. Root-cause investigation

### Confirmed

1. At the initial investigation, `backend/app/database.py` did not enable `PRAGMA foreign_keys=ON`; an isolated application connection returned `0`. The app engine now installs a per-connection hook, asserts that SQLite accepted it, and focused tests verify both orphan-insert and referenced-parent-delete rejection.
2. The initial SQLite runtime connections therefore did not enforce declared foreign keys. That historical control gap can permit orphaned rows, but it does not identify which operation caused these specific violations. Runtime and migration SQLite connections now enable and verify FK enforcement.
3. `settings.DATABASE_URL` defaults to the relative URL `sqlite:///./kalai.db`. From the backend working directory this resolves to `backend\kalai.db`. `alembic/env.py` takes its URL from settings and writes it into Alembic's config; `alembic.ini` has no protective URL of its own.
4. The registration handler creates a tenant and starter rubrics. The affected rubric timestamps immediately precede the associated registration audit timestamps, matching that application path. This establishes how those rows could have been created, not why their parents are now missing.
5. No tenant- or user-deletion endpoint/service was found. Existing organizational role/responsibility archival is not tenant/user deletion.
6. Migrations `0022` and `0023` do not delete tenants, users, audit rows, or rubrics. Migration `0023` only adds/drops `organizational_relationships` and its indexes. It is not a supported cause of these violations.
7. Test modules use `Base.metadata.drop_all()` on configured test engines. Several accept `KALAI_TEST_DATABASE_URL`; before this work, that override was not centrally checked against the resolved engine path. Migration and test database paths are now explicitly validated against disposable-only locations before destructive test cleanup. This was a hazardous path if misconfigured, but does **not** prove it caused the current selective orphans.

### Not established

- No shell/execution history or reliable before-image identifies the exact command or actor that produced the current orphaned rows.
- Current audit events show registrations, logins, and reference create/delete activity around the affected IDs. This resembles UI/test activity but is not sufficient to call the records synthetic or disposable.
- The claimed transient `0022 -> 0023 -> 0022` operation is not recorded in available repository evidence. The current revision/table state is compatible with a downgrade having occurred but does not prove one. No evidence ties that report to the orphaning.

### Candidate database comparison

`backend/phase1-ui-acceptance.db` contains numeric IDs 10/12 and user IDs 9/11, but it is not a trustworthy recovery source: tenant 10 has a different creation date; tenant 12 was created after the affected November 30 audit events; user 9 belongs to tenant 8 there; user 11 belongs to tenant 10 there. Those conflicts rule it out as an exact before-image. Other local database files did not establish the missing parents.

## 4. Repair alternatives

No repair was safe to perform without an administrator decision or authoritative source data.

### Audit rows 169–178

| Alternative | Evidence and preservation | Impact, migration, rollback, and risk |
|---|---|---|
| Restore the original tenant/user records from a trustworthy backup | Preferred only if a source establishes the exact identities and complete original rows, including their membership and user state. Current candidates do not. | Preserves audit associations and does not rewrite evaluations. Requires data restoration; could restore incorrect identities/credentials if guessed. Test on a disposable clone first. Roll back from a new pre-repair SQLite backup. |
| Retain historical IDs while separating them from live FK references | Implemented in migration `0024` with nullable non-FK actor/tenant snapshot fields and recovery-item provenance. On a confirmed repair, the original IDs are copied to snapshots and only invalid live FK columns are nulled. | Preserves audit payloads and rows but changes live FK associations. Requires explicit approval before applying to development. Tests verify snapshots are not exposed through APIs or used for authorization. Roll back from the immediate pre-repair backup; do not erase provenance to downgrade. |
| Leave unchanged | Safest current action. | Preserves records and current associations as recorded, but `foreign_key_check` remains failing. No migration or data loss. |

Do not delete the audit entries, fabricate users/tenants, or silently change their actor/tenant associations.

### Rubric rows 28, 29, 32, and 33

| Alternative | Evidence and preservation | Impact, migration, rollback, and risk |
|---|---|---|
| Restore original tenant parents from a trustworthy backup | No such baseline is currently available. | Preserves rubric-to-tenant associations and leaves evaluation history intact. Restoration must include exact tenant identity and associated records, not a placeholder. |
| Preserve and quarantine the orphan rubrics if the tenants were intentionally removed | Implemented in migration `0024` as separate tenantless version/criteria archives, retaining original tenant IDs, active state, complete rubric content, and provenance. The approved-on-clone recovery operation moves each affected row out of live configuration only after checking all incoming references. | Requires explicit approval before applying to development. No current evaluations or tasks reference these rubrics, but archiving active-flag rows is still a configuration change. Does not rewrite evaluations. Roll back by restoring the immediate pre-repair backup; migration downgrade refuses after recovery provenance exists. |
| Leave unchanged | Safest current action. | All four rubric versions and twelve criteria remain present; `foreign_key_check` remains failing. |

Do not delete rubric versions or criteria, alter evaluations/snapshots, invent tenants, or restore only a skeletal tenant row.

## 5. Disposable-copy validation

An independent copy was made from the safety backup using SQLite's backup API:

- Target: `%LOCALAPPDATA%\Temp\kalai-disposable-recovery-20261203T193229.db`
- Resolved URL: `sqlite:///C:/Users/Percy_Venom/AppData/Local/Temp/kalai-disposable-recovery-20261203T193229.db`
- Actual resolved target was verified distinct from `backend\kalai.db`, under the system temp directory, and named as disposable.
- Dotenv was disabled for the associated Python validation; provider credentials were not used.
- Copy SHA-256 equals the safety-backup SHA-256.

No repair was attempted because all identified repair choices require either an unavailable authoritative source or an administrator decision.

| Check | Safety backup | Disposable copy |
|---|---:|---:|
| `integrity_check` | `ok` | `ok` |
| `foreign_key_check` violations | 21 | 21 |
| tenants / users / memberships | 10 / 9 / 9 | 10 / 9 / 9 |
| audit logs | 178 | 178 |
| rubric versions / criteria | 33 / 143 | 33 / 143 |
| evaluation events / submissions | 3 / 9 | 3 / 9 |
| reference documents / task definitions | 7 / 0 | 7 / 0 |
| evaluation and manager-review immutability triggers | 4 present | 4 present |
| evaluation rows and rubric references | Identical | Identical |

This first disposable copy is a no-op preservation check, not a repaired copy. The later disposable-only preservation-design test and its measured results are recorded in section 10. Neither copy is the development database.

## 6. Permanent schema and migration verification

- No Alembic command was run against the development database.
- Recovery preservation schema is represented in ORM metadata and additive migration `0024_integrity_recovery_preservation`, following `0023_phase5a3_organizational_relationships`.
- Disposable database copies upgrade to `0024` before recovery. The recovery service refuses targets at any other revision.
- Fresh isolated upgrade to head and `alembic check` pass with no drift. A populated clone upgrades through the migration chain with FK enforcement enabled.
- Downgrade from `0024` is allowed when no recovery-run provenance exists and passes an isolated test. Once recovery has committed, downgrade refuses to drop the preserved history; rollback must restore a pre-recovery copy.
- The populated `0010 -> 0016` regression initially exposed an Alembic harness issue: reading `PRAGMA foreign_keys` autobegan a SQLAlchemy transaction before Alembic's transaction context, leaving migration changes uncommitted on connection close. The Alembic environment now commits that read-only pragma transaction before running migrations. The regression is included in the backend suite.

## 7. Fail-closed isolation safeguards

Changes made in this investigation:

- `backend/alembic/env.py` refuses migration execution unless dotenv is disabled and explicit disposable-migration authorization is set. Only file-backed SQLite databases in a system-temp path with the expected disposable filename are permitted; development/production databases and protected hard-link aliases are denied.
- SQLite migration connections enable and assert FK enforcement. The read-only pragma check is committed before Alembic opens its migration transaction.
- `backend/app/migration_safety.py` resolves the SQLAlchemy URL and declared path, denies symlinks/junctions and protected file aliases, and requires an existing explicit disposable target beneath the system temp directory.
- `backend/tests/conftest.py` forces dotenv off, selects test mode with inference credentials disabled, supplies a unique temp database by default, and validates the actual SQLAlchemy engine URL against temp-path, symlink/junction, and protected-file-alias rules before destructive cleanup fixtures.
- `backend/app/database.py` now enables and verifies SQLite FK enforcement for every application engine connection.
- `backend/app/integrity_recovery.py` and `backend/scripts/recover_database_integrity.py` provide guarded `clone`, read-only `inspect`, and explicitly authorized transactional `apply` operations. They verify the backup manifest and fingerprint, actual `PRAGMA database_list` target, current source fingerprint, exact violation inventory and dependencies, rollback snapshot, row preservation, final integrity, idempotency, and operator provenance.
- Protected hard-link aliases are rejected by migration safety tests. Symlink rejection has a platform-conditional test because Windows may deny symlink creation without the required system permission. Existing Phase 4.6 and Phase 5.5 acceptance scripts retain their own path checks.

Verification:

- Direct Alembic invocation without the safety environment failed closed before connecting.
- Recovery and migration safety tests exercise URL/path mismatches, protected development paths, backup integrity, hard links and conditional symlinks, missing authorization, source changes, unexpected violations, transactional rollback including a simulated keyboard interruption, retained rollback snapshots, idempotency, audit and rubric preservation, API/RBAC isolation, migration drift, and downgrade behavior.
- Final focused recovery/migration suite after the CLI and isolation changes: **21 passed, 1 skipped**. The Windows symlink test was skipped because this environment lacks the privilege to create symlinks; the hard-link protected-alias test passed. The only warning was the existing Starlette `BlockingPortal` deprecation.
- Complete backend suite on the final implementation: **252 passed, 3 skipped**, one existing Starlette `BlockingPortal` deprecation warning. The three skips were conditional integration/platform cases; no paid or live inference call ran.
- One disposable-only fail-closed test turns FK enforcement off on a raw fixture connection solely to construct an unexpected extra violation. The recovery service, migration path, and all repair transactions require FK enforcement on; this fixture does not represent a repair technique.

Required migration invocation environment:

```powershell
$env:PYTHON_DOTENV_DISABLED = "1"
$env:ENVIRONMENT = "test"
$env:KALAI_ALLOW_DISPOSABLE_MIGRATION = "1"
$env:KALAI_DISPOSABLE_DATABASE_PATH = "C:\Users\<user>\AppData\Local\Temp\kalai-disposable-example.db"
$env:DATABASE_URL = "sqlite:///C:/Users/<user>/AppData/Local/Temp/kalai-disposable-example.db"
```

The resolved URL and declared path must match exactly. Do not point these variables at the development database or the recovery backup.

## 8. Proposed development-database repair procedure (not executed)

The current recovery CLI intentionally cannot target `backend/kalai.db` or any protected database. Do not bypass that guard. A separate explicit administrator approval for the staged procedure was later received, but that attempt aborted at the shutdown gate; this report does not override the CLI guard or authorize an alternate direct-database command.

1. The administrator approved the documented audit-snapshot and orphan-rubric archival treatment for the exact source state. Revalidate that approval before any future attempt. Do not fabricate parents; if authoritative evidence is found that changes the approved associations or affected rows, stop and obtain approval for the changed treatment.
2. In a maintenance window, stop writers and create a new, non-overwriting SQLite-backup-API snapshot of the then-current development database. Independently open it and record file and logical hashes, revision, integrity/FK checks, schema, counts, triggers, audit/rubric/evaluation fingerprints, and timestamp. This fresh snapshot—not the old known-violations snapshot—is the rollback point.
3. Use the guarded CLI only on a newly named disposable clone of the verified backup. Set dotenv disabled and inference credentials blank. Upgrade the clone to migration head `0024`; run `inspect`; review the exact affected IDs and source fingerprint. After explicit authorization, run `apply` on that clone with a new rollback-copy path and operator identity.
4. Require the clone to pass `integrity_check`, `foreign_key_check`, Alembic drift, audit-content/snapshot comparison, rubric/archive/criteria comparison, evaluation immutability, tenant/membership consistency, published task/reference checks, API/RBAC isolation, and all relevant regression tests. Stop on any unexpected row, changed fingerprint, dependency, violation, or migration drift.
5. Present the exact dry-run, before/after evidence and tested migration to the administrator for a separate, explicit approval to alter the development database. No such approval is granted here.
6. Only after that approval, prepare a separately reviewed, narrow production procedure that repeats all source and target identity checks and backup guarantees. The current CLI must remain disposable-only; do not weaken its guard or pass the development path to it. Run the approved production procedure once, while writers are stopped, and immediately repeat the same verification on the live file.
7. Preserve the fresh pre-repair backup unchanged. Roll back only by restoring that exact backup after stopping writers and verifying its hash and identity. Do not roll back by deleting archive/provenance rows, disabling FK enforcement, or reconstructing parent rows from guesses.

### Disposable rehearsal command sequence

The following is an operator procedure for a new disposable clone only. Use a unique directory/name each time; do not substitute `backend\kalai.db` or the safety backup as `--database-path`/`--target-path`.

```powershell
Set-Location "C:\Users\Percy_Venom\Downloads\POC - Mass Unemployment\backend"
$env:PYTHON_DOTENV_DISABLED = "1"
$env:ENVIRONMENT = "test"
$env:GROQ_API_KEY = ""
$token = [guid]::NewGuid().ToString("N")
$root = Join-Path $env:TEMP "kalai-recovery-disposable-$token"
New-Item -ItemType Directory -Path $root
$target = Join-Path $root "kalai-disposable-recovery-$token.db"
$backup = Join-Path (Get-Location) "recovery_backups\kalai-known-violations-20261203T140011Z.db"
$manifest = Join-Path (Get-Location) "recovery_backups\kalai-known-violations-20261203T140011Z.json"
.\.venv\Scripts\python.exe scripts\recover_database_integrity.py clone `
  --verified-backup $backup `
  --backup-manifest $manifest `
  --expected-backup-sha256 213892a5ee337ceb222aa0ff33a2cd1d5f8c3a9417f588c16e3581ecb3c7587a `
  --disposable-root $root `
  --target-path $target
$env:KALAI_ALLOW_DISPOSABLE_MIGRATION = "1"
$env:KALAI_DISPOSABLE_DATABASE_PATH = $target
$env:DATABASE_URL = "sqlite:///" + ($target -replace '\\', '/')
.\.venv\Scripts\python.exe -m alembic upgrade head
```

Run `inspect` with the same backup arguments plus `--database-url $env:DATABASE_URL --database-path $target --disposable-root $root`. Review the complete JSON and record its `source_fingerprint`. Only after the required separate administrator authorization, run `apply` with those same arguments plus `--expected-source-fingerprint <reviewed fingerprint> --rollback-backup-path (Join-Path $root "kalai-disposable-rollback-$token.db") --operator-identity <authorized operator> --authorize-recovery`. Verify the returned rollback hash and all post-repair checks. These commands do not authorize any operation on the development database.

## 9. Administrator decisions and remaining uncertainties

1. Can an authoritative backup/source for tenants 10 and 12 and users 9 and 11 be identified?
2. If not, should audit foreign-key associations be preserved through immutable historical ID snapshots and nullable live FKs, or left untouched?
3. If parent deletion is confirmed, should the four active-flag rubric rows be archived/quarantined while preserving their tenant ID as historical metadata?
4. Is there execution/test-run evidence that proves the affected registration and `browser-ui-check` activity was disposable? The name alone is insufficient.
5. Is there migration command history that confirms the reported transient `0023` upgrade/downgrade?

At the end of this initial investigation, the development database remained unchanged and Phase 5A.4 was paused. The later approved recovery and post-recovery closure are recorded in sections 14 and 16.

## 10. Guarded disposable recovery architecture and acceptance

The user authorized implementing and testing a maintainable recovery design on disposable data only. No repair SQL or migration was executed against `backend/kalai.db`, the safety backup, or the baseline disposable copy.

### Isolation and targets

- Source: the timestamped safety backup containing the known 21 violations.
- Earlier disposable design target: `%LOCALAPPDATA%\Temp\kalai-disposable-recovery-design-2d0be481b99e4679b2c5d1a8c6903766.db` (the first preservation proof of concept, before the permanent `0024` model/migration).
- Final recovery-service, CLI, and migration acceptance used separate unique targets under pytest's system-temporary directory; the end-to-end CLI test created its clone with the SQLite backup API.
- Before repair, the resolved database URL and absolute path were checked against the declared disposable target; it was under the system temp directory and differed from the development database.
- `PYTHON_DOTENV_DISABLED=1`; provider credentials were blank and no inference/provider calls were made.
- The repair used `PRAGMA foreign_keys=ON`; FK enforcement was not disabled.

### Preservation design and effect

1. **Audit rows 169, 170, 171, 173, 174, 175, 176, 177, and 178:** retained all 9 original audit rows and their meaningful event content. The design copied invalid actor and tenant identifiers into explicit historical snapshot fields and nulled only the invalid live FK values. No audit ownership was reassigned, no audit event was deleted, and the original identifiers remain available as historical provenance.
2. **Rubric versions 28, 29, 32, and 33:** moved all four versions and their 12 criteria, without changing their content, to tenantless archive tables with original tenant IDs preserved as historical values. No replacement tenant was created. These versions had no evaluation or task-rubric references in the source snapshot; all three existing evaluation events referenced rubric IDs 15, 15, and 11. Task definitions numbered zero.
3. The schema and service are implemented as a permanent, migration-backed architecture, but the live data repair remains **not approved**. It changes live audit FK values and moves active-flag rubric rows out of live configuration; product/admin approval is still required.

### Before-and-after validation

| Check | Before repair, disposable clone | After repair, before migration | After migration to 0024 |
|---|---:|---:|---:|
| `PRAGMA integrity_check` | `ok` | `ok` | `ok` |
| `PRAGMA foreign_key_check` | 21 | 0 | 0 |
| tenants / users / memberships | 10 / 9 / 9 | 10 / 9 / 9 | 10 / 9 / 9 |
| live audit rows | 178 | 178 | 178 |
| live rubric versions / criteria | 33 / 143 | 29 / 131 | 29 / 131 |
| archived rubric versions / criteria | 0 / 0 | 4 / 12 | 4 / 12 |
| total live + archived versions / criteria | 33 / 143 | 33 / 143 | 33 / 143 |
| evaluation events / submissions | 3 / 9 | 3 / 9 | 3 / 9 |
| reference documents / task definitions | 7 / 0 | 7 / 0 | 7 / 0 |
| evaluation and manager-review immutability triggers | 4 present | 4 present | 4 present |

Audit records and their non-FK content, archived rubric/criterion content, evaluation rows, core FK definitions, and immutability triggers matched the pre-repair snapshots. The evaluation content digest remained `26344cc5174c3e3e9fb0450dae0df7459093e550917a906dbdd15583bd953c55`. Update and delete attempts against evaluation events continued to raise the immutability error. Tenant and membership counts were unchanged; there were no task or published-task associations to the affected rubrics. No historical evaluation was rewritten.

### Migration and drift outcome

- Added migration `0024_integrity_recovery_preservation` after `0023_phase5a3_organizational_relationships`. ORM models represent all four recovery/archive tables and both nullable audit snapshot columns.
- Upgraded the isolated populated clone from revision `0022` to `0024` with SQLite FK enforcement on; migration `0023` created `organizational_relationships` (zero rows), and `0024` created recovery provenance and archive schema.
- Fresh migration-to-head and `alembic check` pass without drift. A downgrade with no recovery run was verified to remove only the empty `0024` schema; downgrade after a successful recovery run refuses to drop provenance or archived history.
- After recovery and migration: `integrity_check=ok`, `foreign_key_check=0`, expected recovery/archive tables present, and four evaluation/review immutability triggers preserved.

### Migration harness regression and correction

The populated `0010 -> 0016` regression exposed an Alembic transaction issue: reading the SQLite FK pragma autobegan a SQLAlchemy transaction before `context.begin_transaction()`, and migration changes were not committed when the connection closed. `alembic/env.py` now commits the pragma read before Alembic starts. The regression and migration safety checks run only with explicitly resolved disposable paths.

### Acceptance results

- Recovery CLI end-to-end test: cloned the verified backup into a new disposable directory, upgraded that copy to `0024`, inspected the exact 21 violations, applied only after explicit disposable authorization, verified zero remaining FK violations, and confirmed the independent rollback backup exists.
- Final focused recovery and migration-safety tests: **21 passed, 1 skipped**; skipped only because Windows denied symlink creation (`WinError 1314`). Hard-link alias denial passed. Simulated transaction failures and keyboard interruption rolled back; the retained rollback snapshots remained independently readable with 21 original violations.
- `python -m compileall -q app scripts alembic tests`: passed.
- Full backend suite on the final implementation: **252 passed, 3 skipped**, one existing Starlette deprecation warning. The run deliberately began with `PYTHON_DOTENV_DISABLED=0`, a non-empty placeholder `GROQ_API_KEY`, and no explicit `DATABASE_URL`; `tests/conftest.py` forced dotenv off, blanked the key, selected test mode, and supplied a unique disposable SQLite URL before application imports. A separate safety-only pytest run with an inherited URL pointing at the development filename passed because the test harness replaced it with its isolated default. No paid inference calls were made.

### Execution anomaly

During troubleshooting, a conditional cleanup command targeted the exact path `%LOCALAPPDATA%\Temp\kalai-disposable-migration-debug-001.db`. The path is absent now, but its prior existence was not checked or recorded before the command; therefore it is unknown whether a file was removed. No claim is made about that file's prior contents or ownership. This path was not the development database or the named safety backup. No further cleanup or recovery action was taken for it.

### Production readiness

The isolated implementation proves a schema-backed preservation approach can resolve these structural FK violations without dropping audit or evaluation history. It does not resolve the original identity questions: missing tenants/users were not reconstructed. The administrator approved preserving audit identifiers as historical snapshots and archiving the four affected rubric versions and criteria for the exact source state; this treatment has not been applied to development. Runtime FK enforcement, migration guards, recovery CLI, models and migration are implemented. The approved attempt aborted before any database write. Revalidate the source and approval, and establish complete service shutdown before any continuation.

## 11. Final browser regression, read-only preflight, and deployment rehearsal

**Status:** All requested regression and disposable deployment rehearsals passed. At completion of that work, the development database and verified safety backup were unchanged and no live maintenance had begun. The later approved shutdown attempt and its abort are recorded in section 12. Phase 5A.4 remains paused.

### Browser regression

| Command | Result |
|---|---|
| `npm run lint` | PASS |
| `npm run build` | PASS; TypeScript and Vite production build |
| `npm run test:phase55:browser` | PASS; 1 Playwright acceptance |
| `npm run test:phase56:browser` | PASS; 1 Playwright acceptance |
| `npm run test:phase57:browser` | PASS; 5 tenant-routing checks |

The acceptance runners were updated to meet the current fail-closed migration guard: they now declare `ENVIRONMENT=test`, `PYTHON_DOTENV_DISABLED=1`, `KALAI_ALLOW_DISPOSABLE_MIGRATION=1`, and the exact absolute `KALAI_DISPOSABLE_DATABASE_PATH`. Their databases use the required disposable filename prefix. The Vite cache, backend storage, embedding cache, test reports, databases, and service ports are isolated per run; Phase 5.6 and 5.7 cleanup now also verifies the temporary-root boundary. The three suites completed using unique loopback ports and removed their task-created temporary roots. During those acceptance runs, the pre-existing development listener on port 8000 was not stopped or reused.

Phase 5.5 and 5.6 created only synthetic employee fixtures in their temporary acceptance databases; Phase 5.7 used synthetic tenant/admin fixtures there. Those temporary databases were removed. No employee, tenant, or membership was added to the development database. The acceptance process had no inference credentials and the suites used their existing offline mocks. FastEmbed logged model-download attempts; the support process blocked all non-loopback network access, and each suite fell back to keyword-searchable reference chunks. No paid/live inference call succeeded or was made.

### Latest read-only development preflight

The effective SQLAlchemy URL resolved to `C:\Users\Percy_Venom\Downloads\POC - Mass Unemployment\backend\kalai.db`; read-only `PRAGMA database_list` returned that same absolute main-database path. The current snapshot is unchanged from the previously verified source:

| Check | Latest result |
|---|---|
| File size | 1,171,456 bytes |
| Physical SHA-256 | `cbc7f7f9ef0d273023d1a6f9fc405954ad027aacc1dbad246df53100825884f3` |
| SQLite `.iterdump()` logical SHA-256 | `d4759586f605c1f040a5e188f1aabcdbf52a8fa8fd64a47fcc8f21f3a96cf2e9` |
| Alembic revision | `0022_phase5a2_organizational_inference` |
| `PRAGMA integrity_check` | `ok` |
| `PRAGMA foreign_key_check` | 21, the same exact set in section 2 |
| Journal mode / sidecars | `delete`; neither `kalai.db-wal` nor `kalai.db-shm` exists |
| Counts | 178 audit rows; 33 rubric versions; 143 criteria; 3 evaluation events; 9 submissions; 10 tenants; 9 users; 9 memberships |
| Evaluation immutability | `evaluation_events_no_delete`, `evaluation_events_no_update`, `evaluation_manager_reviews_no_delete`, and `evaluation_manager_reviews_no_update` remain present |
| Verified safety backup | `backend\recovery_backups\kalai-known-violations-20261203T140011Z.db`; SHA-256 `213892a5ee337ceb222aa0ff33a2cd1d5f8c3a9417f588c16e3581ecb3c7587a`; manifest and contents independently verified |

The two logical hashes use different canonicalization methods and are not directly comparable to each other; each matched its corresponding source/backup calculation. The `.iterdump()` fingerprint matches the verified safety backup. A new read-only SQLite-backup-API snapshot was independently reopened and verified at `2026-12-03T17:03:01Z`; it had size 1,171,456 bytes and SHA-256 `213892a5ee337ceb222aa0ff33a2cd1d5f8c3a9417f588c16e3581ecb3c7587a`, and matched the source logical content, revision, integrity, FK count, and table counts. It was removed after independent verification. This snapshot contains the current 21 known violations; it is not a pre-incident baseline.

At the original preflight, a Python process was listening on `127.0.0.1:8000` (PID 16288). At that time, `openfiles /query` could not enumerate local handles because the system global flag is disabled and access was denied. The subsequent approved shutdown attempt and its separate handle checks are recorded in section 12. Two older temporary directories outside this task's runs were observed and left untouched.

The physical and logical fingerprints, revision, and record counts did not change from the previous verified backup. No fresh reassessment of the violation classifications was required. The original safety-backup SHA-256 remains `213892a5ee337ceb222aa0ff33a2cd1d5f8c3a9417f588c16e3581ecb3c7587a`.

### Isolated deployment rehearsal

The rehearsal used the current source snapshot and its exact known violation set, entirely on disposable SQLite files under a unique `kalai-recovery-disposable-*` temporary directory. The source was opened read-only; dotenv and all inference credentials were disabled. Task-created rehearsal files were removed after verification.

The tested order is dictated by the current CLI: clone a verified snapshot; upgrade first to `0023_phase5a3_organizational_relationships`, then to `0024_integrity_recovery_preservation`; run Alembic drift checks; run read-only `inspect`; review the exact source fingerprint; only then invoke explicitly authorized `apply` on that disposable clone. `inspect` and `apply` reject targets below revision `0024`, so recovery-before-migration is not the supported CLI order.

| Rehearsal check | Result |
|---|---|
| Fresh snapshot | Opened independently; `integrity_check=ok`, 21 FK violations, revision `0022`; table counts matched source |
| Migrations | Reached `0023` and then `0024`; `organizational_relationships` exists; the original 21 violations remained unchanged before recovery |
| Alembic drift | `No new upgrade operations detected` before and after recovery |
| Recovery dry run | `ready`; exactly 9 audit rows and 4 rubric versions selected from the 21 known violations |
| Recovery apply | `21 -> 0` FK violations; 9 audit rows preserved; 4 rubric versions and 12 criteria archived; evaluation events and existing immutability triggers unchanged |
| Record preservation | Audit count 178; live rubric versions/criteria 29/131 plus 4/12 archived; evaluation events/submissions 3/9; tenants/memberships 10/9; original logical-row fingerprint reconstructed exactly |
| Other associations | Reference documents/chunks and existing task/publication association table contents were unchanged |
| Runtime/API check | Application lifespan started against a separate recovered disposable clone. Existing users only were used; no users or memberships were added. Existing-tenant selection, active rubric retrieval, and historical evaluation event 3 through submission 9 succeeded. An ordinary user's cross-tenant selection returned 403. No archived rubric was returned as active. |
| Immutability | Evaluation update and delete attempts were rejected; runtime SQLite FK enforcement was on |
| Replacement/rollback | Windows same-volume `System.IO.File.Replace` succeeded on disposable files. The swapped copy passed at revision `0024` with zero FK violations. A second `File.Replace` restored the original revision `0022`, `integrity_check=ok`, and 21 known violations. |
| Real resources | Development file hash/revision/violations and original backup hash were unchanged; no service was stopped |

The application startup rehearsal initially exposed that setting `DEFAULT_TENANT_NAME` to a tenant's display name did not necessarily match its stored slug. The rehearsal was corrected to use the exact existing slug; no application change or new tenant was needed.

### Deployment choice and remaining operational limits

**Recommended: Option A, staged recovery followed by a same-volume atomic replacement during a maintenance window.** The current CLI deliberately rejects the development database, and migration and recovery are separate operations. A direct in-place procedure would expose the live file to an intermediate migrated-but-unrecovered state and is not supported by the implemented CLI. No migration bypass or direct-development `apply` path should be added.

Option A keeps the live file untouched while migration, dry-run, recovery, API, tenant, rubric, evaluation, and integrity checks run on an isolated copy. It still requires a full backend write freeze from before the fresh snapshot through final verification; writes after the snapshot would not be included. The replacement causes service downtime until startup and post-swap checks pass. The staged file must be copied to a unique sibling path on the same volume as `kalai.db`; use `System.IO.File.Replace` only after verifying that all DB handles are closed. If the atomic replace fails, stop and investigate; do not fall back to copying over the active file.

Current SQLite journal mode is `delete` and there are no WAL/SHM sidecars. If that changes before an approved window, stop writers first, take the fresh SQLite-backup-API snapshot, checkpoint WAL with `PRAGMA wal_checkpoint(TRUNCATE)` and verify completion, close the checkpoint connection, then archive any remaining `-wal`/`-shm` sidecars under a unique maintenance path rather than deleting or reusing them. Never replace the main database while a connection or stale sidecar may be attached to it. On rollback, restore the fresh pre-repair snapshot as a matched database state; do not pair the recovered main file with old WAL/SHM files.

Option B (transactional recovery/migration directly on development) is **not recommended and not currently executable**: the migration guard and recovery CLI reject the protected path, and the schema upgrade is not inside the recovery service's transaction. No one-off override is authorized. Any future change to support direct operation would need a separate design, tests, and explicit approval; this plan does not create that bypass.

### Narrow approval record template (not an execution record)

This template was prepared before the later explicit approval. The administrator subsequently approved the exact source path, fingerprints, revision, violation set, preservation treatment, target revision, staged execution mode, and rollback procedure in the conversation. The approved attempt was aborted before making a backup or changing the database; it did not create an execution record or authorize bypassing the guarded disposable-only CLI. A fresh backup path/hash and a verified maintenance interval would still be required before a future replacement.

```json
{
  "authorized": false,
  "database_path": "C:\\Users\\Percy_Venom\\Downloads\\POC - Mass Unemployment\\backend\\kalai.db",
  "expected_source_sha256": "cbc7f7f9ef0d273023d1a6f9fc405954ad027aacc1dbad246df53100825884f3",
  "expected_iterdump_sha256": "d4759586f605c1f040a5e188f1aabcdbf52a8fa8fd64a47fcc8f21f3a96cf2e9",
  "expected_source_revision": "0022_phase5a2_organizational_inference",
  "approved_violations": "The exact 21 row/FK/column/missing-parent entries below",
  "preservation_treatment": "Audit snapshots; archive rubric versions 28, 29, 32, 33 and their 12 criteria without fabricating parents",
  "target_revision": "0024_integrity_recovery_preservation",
  "fresh_backup_path": "<new unique verified backup path>",
  "fresh_backup_sha256": "<verified hash>",
  "execution_mode": "staged_atomic_replacement",
  "maintenance_window": {"start": "<UTC>", "end": "<UTC>"},
  "rollback_procedure": "Restore the exact fresh pre-repair backup after closing all database handles",
  "approved_by": "<administrator>",
  "approved_at": "<UTC>",
  "single_use_nonce": "<unique value>"
}
```

The exact violation set that would have to be approved is:

```text
audit_logs 169: fk 0 actor_user_id=9 -> users.id; fk 1 tenant_id=10 -> tenants.id
audit_logs 170: fk 0 actor_user_id=9 -> users.id; fk 1 tenant_id=10 -> tenants.id
audit_logs 171: fk 0 actor_user_id=9 -> users.id; fk 1 tenant_id=10 -> tenants.id
audit_logs 173: fk 0 actor_user_id=11 -> users.id; fk 1 tenant_id=12 -> tenants.id
audit_logs 174: fk 0 actor_user_id=9 -> users.id; fk 1 tenant_id=10 -> tenants.id
audit_logs 175: fk 0 actor_user_id=11 -> users.id; fk 1 tenant_id=12 -> tenants.id
audit_logs 176: fk 0 actor_user_id=11 -> users.id
audit_logs 177: fk 0 actor_user_id=11 -> users.id; fk 1 tenant_id=12 -> tenants.id
audit_logs 178: fk 0 actor_user_id=11 -> users.id; fk 1 tenant_id=12 -> tenants.id
rubric_versions 28: fk 1 tenant_id=10 -> tenants.id
rubric_versions 29: fk 1 tenant_id=10 -> tenants.id
rubric_versions 32: fk 1 tenant_id=12 -> tenants.id
rubric_versions 33: fk 1 tenant_id=12 -> tenants.id
```

The source fingerprint, backup path/hash, maintenance interval, approver, and nonce must be recorded for the actual window; the preflight values above are not a standing authorization. The current disposable-only CLI does not consume this approval record and still refuses the development path. The record is a human approval gate for the separately reviewed file-replacement step, not an unrestricted software bypass.

### Exact proposed maintenance commands (not executed)

These are the tested disposable commands; replace the fresh backup inputs only after an administrator approves the exact source and snapshot. Do not substitute `backend\kalai.db` for `$target`. The fresh snapshot recipe below is a read-only SQLite backup operation and writes only unique backup/manifest files. It must be run during the approved maintenance window, after stopping writers and confirming no database handles remain.

```powershell
Set-Location "C:\Users\Percy_Venom\Downloads\POC - Mass Unemployment\backend"
$env:PYTHON_DOTENV_DISABLED = "1"
$env:ENVIRONMENT = "test"
$env:GROQ_API_KEY = ""
@'
import json, sqlite3
from pathlib import Path
from sqlalchemy.engine import make_url
from app.config import settings

url = make_url(settings.DATABASE_URL)
if url.get_backend_name() != "sqlite" or not url.database:
    raise SystemExit("Configured database URL is not a file-backed SQLite database.")
configured = Path(url.database)
resolved = configured.resolve(strict=True) if configured.is_absolute() else (Path.cwd() / configured).resolve(strict=True)
expected = (Path.cwd() / "kalai.db").resolve(strict=True)
if resolved != expected:
    raise SystemExit("Configured database path differs from the specifically approved development path.")
connection = sqlite3.connect(resolved.as_uri() + "?mode=ro", uri=True)
try:
    connection.execute("PRAGMA query_only=ON")
    databases = connection.execute("PRAGMA database_list").fetchall()
finally:
    connection.close()
main_path = Path(next(row[2] for row in databases if row[1] == "main")).resolve(strict=True)
if main_path != expected:
    raise SystemExit("SQLite main database path does not match the approved development path.")
print(json.dumps({"resolved_database_path": str(resolved), "database_list": databases}))
'@ | .\.venv\Scripts\python.exe -
if ($LASTEXITCODE -ne 0) { throw "Read-only database path verification failed" }

$env:KALAI_BACKUP_SOURCE = (Resolve-Path .\kalai.db).Path
$env:KALAI_BACKUP_DIRECTORY = Join-Path (Get-Location) "recovery_backups"
@'
import hashlib, json, os, sqlite3, uuid
from datetime import datetime, timezone
from pathlib import Path

source = Path(os.environ["KALAI_BACKUP_SOURCE"]).resolve(strict=True)
directory = Path(os.environ["KALAI_BACKUP_DIRECTORY"]).resolve(strict=True)
stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
backup = directory / f"kalai-maintenance-{stamp}-{uuid.uuid4().hex}.db"
manifest_path = backup.with_suffix(".json")
if backup.exists() or manifest_path.exists():
    raise SystemExit("Refusing to overwrite an existing backup or manifest.")
source_sha_before = hashlib.sha256(source.read_bytes()).hexdigest()

def readonly(path):
    connection = sqlite3.connect(path.as_uri() + "?mode=ro", uri=True)
    connection.execute("PRAGMA query_only=ON")
    return connection

def inspect(connection):
    tables = [row[0] for row in connection.execute(
        "SELECT name FROM sqlite_master WHERE type='table' ORDER BY name"
    )]
    counts = {
        table: connection.execute(
            'SELECT COUNT(*) FROM "' + table.replace('"', '""') + '"'
        ).fetchone()[0]
        for table in tables
    }
    digest = hashlib.sha256()
    for line in connection.iterdump():
        digest.update(line.encode("utf-8"))
        digest.update(b"\n")
    return {
        "integrity": [row[0] for row in connection.execute("PRAGMA integrity_check")],
        "foreign_keys": connection.execute("PRAGMA foreign_key_check").fetchall(),
        "revision": connection.execute(
            "SELECT version_num FROM alembic_version"
        ).fetchone()[0],
        "counts": counts,
        "logical_sha256": digest.hexdigest(),
    }

before_connection = readonly(source)
before = inspect(before_connection)
before_connection.close()
fd = os.open(str(backup), os.O_CREAT | os.O_EXCL | os.O_WRONLY)
os.close(fd)
source_connection = readonly(source)
destination_connection = sqlite3.connect(str(backup))
try:
    source_connection.backup(destination_connection)
finally:
    destination_connection.close()
    source_connection.close()

verified_connection = readonly(backup)
verified = inspect(verified_connection)
verified_connection.close()
after_connection = readonly(source)
after = inspect(after_connection)
after_connection.close()
if before["logical_sha256"] != after["logical_sha256"]:
    raise SystemExit("Source changed during backup; reject this snapshot.")
if after["logical_sha256"] != verified["logical_sha256"]:
    raise SystemExit("Backup differs from the quiesced source; reject this snapshot.")
if before["integrity"] != ["ok"] or after["integrity"] != ["ok"]:
    raise SystemExit("Source integrity check failed; reject this snapshot.")
if verified["integrity"] != ["ok"]:
    raise SystemExit("Backup integrity check failed; reject this snapshot.")
if before["foreign_keys"] != after["foreign_keys"] or after["foreign_keys"] != verified["foreign_keys"]:
    raise SystemExit("Foreign-key violations changed during backup; reject this snapshot.")
source_sha_after = hashlib.sha256(source.read_bytes()).hexdigest()
if source_sha_before != source_sha_after:
    raise SystemExit("Source file changed during backup; reject this snapshot.")
record = {
    "source_database": str(source),
    "backup_database": str(backup.resolve()),
    "backup_created_at_utc": datetime.now(timezone.utc).isoformat(),
    "source_size_bytes": source.stat().st_size,
    "backup_size_bytes": backup.stat().st_size,
    "source_sha256": source_sha_after,
    "backup_sha256": hashlib.sha256(backup.read_bytes()).hexdigest(),
    "source_logical_sha256": after["logical_sha256"],
    "backup_logical_sha256": verified["logical_sha256"],
    "alembic_revision": verified["revision"],
    "source_integrity_check": before["integrity"],
    "source_foreign_key_violation_count": len(before["foreign_keys"]),
    "backup_integrity_check": verified["integrity"],
    "backup_foreign_key_violation_count": len(verified["foreign_keys"]),
    "foreign_key_violations": [list(row) for row in verified["foreign_keys"]],
    "table_record_counts": verified["counts"],
    "classification": "Current development state; not a verified pre-incident baseline.",
}
with manifest_path.open("x", encoding="utf-8") as manifest_file:
    json.dump(record, manifest_file, indent=2)
    manifest_file.write("\n")
print(json.dumps(record, indent=2))
'@ | .\.venv\Scripts\python.exe -
if ($LASTEXITCODE -ne 0) { throw "Fresh backup failed; do not use it" }

$token = [guid]::NewGuid().ToString("N")
$root = Join-Path $env:TEMP "kalai-recovery-disposable-$token"
New-Item -ItemType Directory -Path $root
$target = Join-Path $root "kalai-disposable-recovery-$token.db"
$rollback = Join-Path $root "kalai-disposable-rollback-$token.db"
$backup = "<path printed by the successful snapshot command>"
$manifest = [System.IO.Path]::ChangeExtension($backup, ".json")
$backupHash = (Get-FileHash -LiteralPath $backup -Algorithm SHA256).Hash.ToLowerInvariant()

.\.venv\Scripts\python.exe scripts\recover_database_integrity.py clone `
  --verified-backup $backup `
  --backup-manifest $manifest `
  --expected-backup-sha256 $backupHash `
  --disposable-root $root `
  --target-path $target
if ($LASTEXITCODE -ne 0) { throw "Disposable clone failed" }

$env:KALAI_ALLOW_DISPOSABLE_MIGRATION = "1"
$env:KALAI_DISPOSABLE_DATABASE_PATH = $target
$env:DATABASE_URL = "sqlite:///" + ($target -replace '\\', '/')
.\.venv\Scripts\python.exe -m alembic upgrade 0023_phase5a3_organizational_relationships
if ($LASTEXITCODE -ne 0) { throw "Migration to 0023 failed" }
.\.venv\Scripts\python.exe -m alembic upgrade head
if ($LASTEXITCODE -ne 0) { throw "Migration to 0024 failed" }
.\.venv\Scripts\python.exe -m alembic check
if ($LASTEXITCODE -ne 0) { throw "Alembic drift check failed" }

.\.venv\Scripts\python.exe scripts\recover_database_integrity.py inspect `
  --verified-backup $backup `
  --backup-manifest $manifest `
  --expected-backup-sha256 $backupHash `
  --database-url $env:DATABASE_URL `
  --database-path $target `
  --disposable-root $root
```

The snapshot recipe was exercised against a separate disposable SQLite database, including independent reopen, matching logical content, integrity, exact FK list, record counts, manifest fields, and no-overwrite naming. Any failure may leave a uniquely named partial backup; do not use or overwrite it. Preserve it for investigation and start with a new unique name only after the failure is understood.

Review the complete `inspect` output and compare its `source_fingerprint` and exact planned rows with the approved record. Only for the disposable clone, run:

```powershell
.\.venv\Scripts\python.exe scripts\recover_database_integrity.py apply `
  --verified-backup $backup `
  --backup-manifest $manifest `
  --expected-backup-sha256 $backupHash `
  --database-url $env:DATABASE_URL `
  --database-path $target `
  --disposable-root $root `
  --expected-source-fingerprint "<exact source_fingerprint from inspect>" `
  --rollback-backup-path $rollback `
  --operator-identity "<authorized operator>" `
  --authorize-recovery
if ($LASTEXITCODE -ne 0) { throw "Disposable recovery failed" }
.\.venv\Scripts\python.exe -m alembic check
if ($LASTEXITCODE -ne 0) { throw "Post-recovery Alembic drift check failed" }
```

Run all integrity, preservation, runtime-FK, authentication, tenant, active-rubric, historical-evaluation, and trigger checks from this report. If any check differs, do not stage or replace.

The real maintenance sequence, after separate explicit authorization, is: enter the approved maintenance window; enable maintenance mode and stop all database writers through their normal service manager; verify no database process handles remain; generate a new non-overwriting SQLite-backup-API snapshot and manifest in `backend\recovery_backups`; verify source path, backup path, hashes, revision, exact violation set, integrity and record counts against the signed-off record; rerun the disposable commands above using that fresh snapshot; start the application only against a separate recovered disposable clone for API acceptance; close it; archive any remaining old sidecars; copy the verified recovered file from `$target` to a unique sibling on the same volume as `kalai.db`; compare source and stage hashes; then atomically replace using:

```powershell
$live = Join-Path (Get-Location) "kalai.db"
$staged = Join-Path (Get-Location) ("kalai.db.stage-" + $token)
$swapRollback = "<new unique path under recovery_backups>"
$verifiedRecovered = "<verified recovered $target path>"
if ((Test-Path -LiteralPath $swapRollback) -or (Test-Path -LiteralPath $staged)) {
  throw "Refusing to overwrite an existing stage or rollback file"
}
[System.IO.File]::Copy($verifiedRecovered, $staged, $false)
$sourceHash = (Get-FileHash -LiteralPath $verifiedRecovered -Algorithm SHA256).Hash
$stagedHash = (Get-FileHash -LiteralPath $staged -Algorithm SHA256).Hash
if ($sourceHash -ne $stagedHash) { throw "Staged database hash differs from verified recovery output" }
if ([System.IO.Path]::GetPathRoot($staged) -ne [System.IO.Path]::GetPathRoot($live)) {
  throw "Stage must be on the same volume as the active database"
}
[System.IO.File]::Replace($staged, $live, $swapRollback)
```

The exact `.NET File.Replace` operation and reverse replacement were exercised on disposable files on this Windows machine. After the real swap, while services remain stopped, re-open the active file read-only and verify the actual path, revision `0024`, `integrity_check=ok`, zero FK violations, all preservation counts and triggers, then start the application and verify authentication, tenant selection, active rubric availability and historical evaluation access. Keep the fresh pre-repair backup and the `File.Replace` rollback file unchanged until the administrator accepts the post-start checks.

If any post-swap check fails, keep services stopped, preserve the failed recovered file and its sidecars under unique quarantine names, and restore the exact fresh pre-repair snapshot (revision `0022`, 21 known violations) with a same-volume atomic replacement:

```powershell
$live = Join-Path (Get-Location) "kalai.db"
$freshBackup = "<approved fresh pre-repair snapshot path>"
$rollbackStage = Join-Path (Get-Location) ("kalai.db.rollback-stage-" + $token)
$failedRecovered = "<new unique path under recovery_backups>"
if ((Test-Path -LiteralPath $rollbackStage) -or (Test-Path -LiteralPath $failedRecovered)) {
  throw "Refusing to overwrite an existing rollback stage or failed-recovery file"
}
[System.IO.File]::Copy($freshBackup, $rollbackStage, $false)
if ((Get-FileHash -LiteralPath $freshBackup -Algorithm SHA256).Hash -ne
    (Get-FileHash -LiteralPath $rollbackStage -Algorithm SHA256).Hash) {
  throw "Rollback stage differs from the verified pre-repair snapshot"
}
[System.IO.File]::Replace($rollbackStage, $live, $failedRecovered)
```

Recheck its hash, logical fingerprint, integrity and violation set before restarting. Never restore only a main file while stale sidecars remain. The rollback intentionally returns to the known-violations state and is not a successful repair.

### Remaining decisions and approval boundary

The identities/origin of tenants 10 and 12 and users 9 and 11 remain unresolved; no parents were fabricated. The four affected rubrics and twelve criteria were preserved in the restricted archive under the approved treatment. Sections 12 and 13 are historical aborted attempts; section 14 records the subsequent approved completion. Phase 5A.4 remains paused.

## 12. Explicitly approved recovery attempt — aborted before backup

**Outcome:** The administrator explicitly authorized the scoped recovery on 2026-12-03. The attempt did not proceed to a fresh backup, disposable clone, migration, recovery, staged replacement, or restart. The live database and its existing verified safety backup remain unchanged.

### Shutdown and isolation checks

- Identified PID `16288` as the Python/Uvicorn backend process. Its working directory was confirmed as `C:\Users\Percy_Venom\Downloads\POC - Mass Unemployment\backend`; its API identified as the Kalai application and had reported database readiness before shutdown.
- The process was not a Windows service or reload-managed process; its parent process was absent. Its observed launch used the system Python rather than the repository README's documented virtual-environment/reload command, so the established restart configuration was not confirmed. No `.env` file was read.
- Graceful Ctrl+C and Ctrl+Break signals stopped the listener on port `8000`. After a 30-second wait, PID `16288` remained alive with 34 threads, while no process owned a port-8000 listener. It was not force-terminated. The frontend listener on port `5173` was left running.
- Windows Restart Manager reported no process using the database or its WAL/SHM sidecars, and a read-only exclusive `FileShare.None` open succeeded. The database was in `DELETE` journal mode with no WAL/SHM files. These checks show no current database handle, but do not establish that the still-running backend process cannot resume database work.
- Because the backend process had not exited and its verified restart configuration was unknown, the required safe maintenance state could not be established. Recovery was aborted before creating a fresh backup. No Alembic or recovery command was run against either the development database or a clone, and no replacement or service restart was attempted.

### Final read-only source verification

After shutdown signals, a fresh read-only check confirmed the exact approved source state:

| Check | Result |
|---|---|
| Resolved path and `PRAGMA database_list` main path | `C:\Users\Percy_Venom\Downloads\POC - Mass Unemployment\backend\kalai.db` |
| Physical SHA-256 | `cbc7f7f9ef0d273023d1a6f9fc405954ad027aacc1dbad246df53100825884f3` |
| Logical `.iterdump()` SHA-256 | `d4759586f605c1f040a5e188f1aabcdbf52a8fa8fd64a47fcc8f21f3a96cf2e9` |
| Alembic revision | `0022_phase5a2_organizational_inference` |
| `PRAGMA integrity_check` | `ok` |
| `PRAGMA foreign_key_check` | 21; exact approved violation set matched |
| Counts | 178 audit rows; 33 rubric versions; 143 criteria; 3 evaluation events; 9 submissions; 10 tenants; 9 users; 9 memberships |
| Immutability triggers | All four previously recorded evaluation triggers remain present |
| Sidecars | No `kalai.db-wal` or `kalai.db-shm` |
| Backend PID/listener | PID `16288` still alive; no listener on port `8000` |

No fresh maintenance-window backup was created, so the previous safety backup remains the only verified backup and was not modified. The source remains in the known-violations state, not a verified pre-incident baseline. To continue, first stop the exact backend from its owning console or confirmed process manager and verify that it exits; then establish how to restart it without reading `.env` or exposing credentials. Revalidate the source and the administrator's authorization before any fresh backup or recovery step.

## 13. Resumed authorization preflight — stopped because backend remains active

**Checked:** 2026-12-04 08:55 +05:30. This was a read-only preflight; recovery stopped at the required active-backend gate.

- Current process inspection identified the previously known Kalai backend as `python.exe`, PID `16288`, running from `C:\Users\Percy_Venom\AppData\Local\Programs\Python\Python312\python.exe`, with the same recorded start time (`2026-11-30T11:59:20.3744818+05:30`) and backend command-line match. This identifies the live process rather than assuming an old PID still refers to it. Its parent PID is `3816`; the process is not listed as a Windows service. No attempt was made to signal or terminate it.
- No process was listening on port `8000`. The process inventory did not identify a second Kalai backend listener/process. The known backend nevertheless remains active, so automatic restart prevention and full maintenance isolation are **not established**. The previously confirmed launch method still does not provide a verified restart configuration.
- Windows Restart Manager reported no process using `kalai.db` or its `-wal`/`-shm` sidecars. Journal mode is `DELETE`; neither sidecar exists. This does not satisfy the shutdown gate while the backend process remains alive.
- The database authorization state still matches exactly: resolved and actual main path `backend\kalai.db`; SHA-256 `cbc7f7f9ef0d273023d1a6f9fc405954ad027aacc1dbad246df53100825884f3`; logical `.iterdump()` SHA-256 `d4759586f605c1f040a5e188f1aabcdbf52a8fa8fd64a47fcc8f21f3a96cf2e9`; revision `0022_phase5a2_organizational_inference`; `integrity_check=ok`; the exact approved 21 FK violations; and the previously recorded table counts and immutability triggers.
- The original safety backup remains at `backend\recovery_backups\kalai-known-violations-20261203T140011Z.db`, size 1,171,456 bytes and SHA-256 `213892a5ee337ceb222aa0ff33a2cd1d5f8c3a9417f588c16e3581ecb3c7587a`. It was not modified.
- At this preflight, no fresh backup, clone, migration, recovery, replacement, or restart was performed. The subsequent approved termination and complete recovery are recorded in section 14.

## 14. Approved development recovery — completed

**Execution date:** 2026-12-04. The administrator's explicit approval covered the exact development path, source fingerprints, 21-violation set, preservation treatment, target revision, staged replacement, and rollback procedure. No production database was accessed. Phase 5A.4 remains paused.

### Stuck backend isolation and targeted termination

- Reidentified PID `16288` as the Kalai backend using its current image/path, creation time, command line, and working directory: system `Python312\python.exe`, created `2026-11-30T11:59:20.3744818+05:30`, command `-m uvicorn app.main:app --host 127.0.0.1 --port 8000`, working directory `backend`. Its parent was absent; its only child was `conhost.exe`; no Windows service or matching scheduled task was found.
- Port `8000` had no listener. The process had no database/WAL/SHM handle according to Restart Manager; an exclusive read open succeeded. CPU usage was unchanged over a three-second interval. Its remaining TCP endpoints were a local loopback socket pair, with no external client or port-8000 connection. No active database transaction or relevant child worker was found.
- After creating and independently verifying the fresh backup below, the exact identified process was terminated with a PID-specific operation. It exited; port `8000` had no listener and no replacement Uvicorn backend was found before migration or replacement. The source fingerprint and exact violation set were rechecked immediately after termination and remained unchanged.

### Fresh maintenance-window backup and source revalidation

| Item | Verified value |
|---|---|
| Source and actual SQLite main path | `C:\Users\Percy_Venom\Downloads\POC - Mass Unemployment\backend\kalai.db` |
| Fresh SQLite backup | `backend\recovery_backups\kalai-maintenance-20261204T033646Z-e4002b8558db471494b4992f00be6135.db` |
| Manifest | `backend\recovery_backups\kalai-maintenance-20261204T033646Z-e4002b8558db471494b4992f00be6135.json` |
| Backup creation time | `2026-12-04T03:36:46.365048Z` |
| Source / backup size | 1,171,456 / 1,171,456 bytes |
| Source SHA-256 | `cbc7f7f9ef0d273023d1a6f9fc405954ad027aacc1dbad246df53100825884f3` |
| Backup SHA-256 | `213892a5ee337ceb222aa0ff33a2cd1d5f8c3a9417f588c16e3581ecb3c7587a` |
| Source / backup logical SHA-256 | `d4759586f605c1f040a5e188f1aabcdbf52a8fa8fd64a47fcc8f21f3a96cf2e9` |
| Revision / integrity / FK violations | `0022_phase5a2_organizational_inference` / `ok` / the exact approved 21 |
| Journal / sidecars | `DELETE`; no WAL or SHM |
| Backup verification | Independently reopened; logical fingerprint, revision, integrity, exact FK list, counts, and triggers matched source |

The original known-violations safety backup remains unchanged at `backend\recovery_backups\kalai-known-violations-20261203T140011Z.db`, SHA-256 `213892a5ee337ceb222aa0ff33a2cd1d5f8c3a9417f588c16e3581ecb3c7587a`. Both snapshots represent the known-violations state, not a pre-incident baseline.

### Isolated migration and recovery

- Cloned the verified fresh backup to `C:\Users\Percy_Venom\AppData\Local\Temp\kalai-recovery-disposable-a42d9f6b8c074132b8a934d6c6d77e19\kalai-disposable-recovery-a42d9f6b8c074132b8a934d6c6d77e19.db`. Before each migration, the configured SQLAlchemy URL and `PRAGMA database_list` main path were verified to resolve to that explicitly disposable target.
- With dotenv disabled and inference credentials blank, upgraded the clone in the maintained order: `0022` → `0023_phase5a3_organizational_relationships` → `0024_integrity_recovery_preservation`. `alembic check` passed (`No new upgrade operations detected`).
- Recovery `inspect` reported `ready`, exactly 21 known violations, nine affected audit rows, four orphaned rubric versions and twelve criteria, with no unresolved items. Its migrated-source fingerprint was `316a1c0bd6f9b3772b1bbcffff44e2f17b873f02e5482ee739db83e5507ca674`.
- The guarded transactional `apply` completed with recovery run ID `64f905e8-af21-4676-b86a-94a96bce620d`: FK violations `21 -> 0`, integrity `ok`, nine audit rows preserved, four versions and twelve criteria archived, evaluation events unchanged, and immutability triggers unchanged. Post-recovery Alembic drift check passed.

### Preservation and isolated application validation

- Canonical row-level comparison against the fresh backup found all 49 unaffected original tables unchanged. All 178 audit rows remained; the approved 17 invalid live FK associations were cleared and their original identifiers retained in nine actor snapshots and eight tenant snapshots. No audit content was rewritten.
- Rubric versions `28`, `29`, `32`, and `33` and all twelve associated criteria were compared field-for-field with their restricted archive copies. Live rubric versions/criteria are `29/131`; archived versions/criteria are `4/12`. No archived rubric is in live configuration.
- Evaluation events and submissions remained exactly `3/9`; tenants/users/memberships remained `10/9/9`. All unaffected rows and associations matched; all four evaluation immutability triggers were unchanged.
- On a separate app-test copy, startup and `/health` passed; an existing account's tenant-scoped active rubric, historical submission and evaluation were available; a cross-tenant request returned `403`; archived rubrics were not public; a historical snapshot ID did not authenticate; runtime FK enforcement was on; evaluation update/delete attempts were rejected. No user account was created. Because all existing database sessions were expired, one short-lived test `AuthSession` was created only in this disposable smoke copy; no credential or token was used against development.

### Atomic replacement and post-recovery verification

- Persisted the recovered candidate at `backend\recovery_backups\kalai-recovered-candidate-20261204T041200Z-a42d9f6b8c074132b8a934d6c6d77e19.db` (SHA-256 `431c1136efc97be1d9c15aeeebbe659dad0d7ac66ffa1c385487c14edd923414`) and the transactional pre-apply rollback at `backend\recovery_backups\kalai-preapply-rollback-20261204T041200Z-a42d9f6b8c074132b8a934d6c6d77e19.db` (SHA-256 `06cecae36d3cb8c1bd56e4f8c7fc99bfa0e5b771a53623b43ae6c1019acf9056`; revision `0024`, integrity `ok`, 21 pre-recovery violations).
- Rechecked the source fingerprint, backup manifest, stage hash, no-listener/no-handle state, and absent sidecars. Used the rehearsed same-volume `System.IO.File.Replace` operation. The original live file was preserved at `backend\recovery_backups\kalai-live-rollback-20261204T041200Z-a42d9f6b8c074132b8a934d6c6d77e19.db`, SHA-256 `cbc7f7f9ef0d273023d1a6f9fc405954ad027aacc1dbad246df53100825884f3`.
- The actual `backend\kalai.db` now has SHA-256 `431c1136efc97be1d9c15aeeebbe659dad0d7ac66ffa1c385487c14edd923414`, logical SHA-256 `2b359130f4238c23b8b91205cabc122018da79dd95d46975a8ba0bb69699ed55`, revision `0024_integrity_recovery_preservation`, `integrity_check=ok`, zero FK violations, and no WAL/SHM files. It contains 178 audit rows; `29/131` live and `4/12` archived rubric versions/criteria; 3 evaluation events; 9 submissions; 10 tenants; 9 users; and 9 memberships. Recovery provenance contains one run and 13 item records. The organizational relationship table is present and empty.
- At the initial post-replacement check, the backend launched with the observed system Python, working directory, and Uvicorn arguments, explicitly targeting `sqlite:///./kalai.db`, with dotenv and inference credentials disabled and migration-bypass variables unset. PID `20012` returned a healthy `/health`; runtime SQLite reported `foreign_keys=1`. A later final check found PID `20012` absent and port `8000` without a listener; see section 15.
- Frontend `http://127.0.0.1:5173/` returned `200` at the initial check and again at the final check. Backend unauthenticated `/api/me` returned expected `401` during the initial check. Live authenticated login was not tested: no authorized credentials were supplied and all pre-existing sessions were expired. Tenant isolation and authenticated history/rubric access were verified on the separate smoke copy, not by using credentials against development.
- At the initial post-replacement check, no rollback was needed. All prior backups and rollback artifacts remain available. No paid inference call, new user creation, new submission, or evaluation generation was performed. The subsequently detected row change is preserved separately and awaits administrator review; no rollback/restart was attempted.

## 15. Post-replacement audit additions — investigated and retained

**Detected:** 2026-12-04 during final read-only verification after documentation updates. The verified staged candidate and exact original rollback remain unchanged.

- Read-only canonical row-fingerprint comparison against the candidate found audit row ID 179 as the first post-replacement append, no removed audit row, and no row differences in any other historical table. No non-auto schema/index/trigger differences were found.
- Audit ID 179 was created `2026-12-04 03:47:20.341213`, with action `authorization_denied`, outcome `denied`, resource type `api_route`, resource ID `/api/me`, method `GET`, status `401`, reason `unauthenticated`, and no actor or tenant association. It correlates with the direct unauthenticated `/api/me` smoke request.
- Backend startup and later frontend browser verification produced audit ID 180, created `2026-12-04 03:57:53.544835`, with the same `authorization_denied` / `api_route` / `/api/me` / `GET` / `401` / `unauthenticated` shape. This correlates with the browser-origin smoke request and is also a legitimate denied-request audit, not a permission grant or cross-tenant access event.
- The application code path is `log_authorization_denial` in [backend/app/main.py](./backend/app/main.py): it creates `authorization_denied` records for Starlette 401/403 responses, has no actor/tenant for an unauthenticated request, and commits the audit before returning the denial.
- All original candidate audit IDs 1–178 remain present with unchanged canonical row fingerprints. No original evaluation event, submission, tenant, user, membership, live rubric, archived rubric, or criterion changed. The live database remains revision `0024_integrity_recovery_preservation`, `integrity_check=ok`, and zero FK violations.
- The unexpected-state snapshot is retained at `backend\recovery_backups\kalai-unexpected-postrecovery-20261204T034925Z-0252066da8ac.db`, physical SHA-256 `5aa048c765be30d16a836e083392e64a36c3303929772db88187ac7322ec0d89`, containing audit row 179. It is not a rollback or replacement target; row 180 is a later expected denied-request append.
- The live database now contains 180 audit rows. Physical/logical fingerprints are point-in-time values and are not retained as permanent invariants while expected application writes occur.

## 16. Backend restart and operational smoke closure

- PID `20012` exited after its successful startup, and no application exception or crash evidence was found in captured Uvicorn logs or matching Windows Application/WER events. The startup-window stderr/stdout captures show startup completion and the request listeners. The prior exit is attributed to the earlier process-launch lifecycle/terminal closure, not to database recovery or a dependency/runtime defect.
- Backend PID `21164` was started using the system Python 3.12.10 interpreter, working directory `backend`, module `app.main:app`, host `127.0.0.1`, port `8000`, persistent stdout/stderr log files under `%TEMP%`, dotenv disabled, development environment, explicit `DATABASE_URL=sqlite:///./kalai.db`, and a process-local blank Groq key. The configuration resolves SQLite main to `C:\Users\Percy_Venom\Downloads\POC - Mass Unemployment\backend\kalai.db`; runtime SQLAlchemy reports `PRAGMA foreign_keys=1`. Existing provider configuration files were not removed or modified.
- PID `21164` remains running across separate tool and browser commands and owns the port-8000 listener. `/health` and `/ready` return `200`. Persistent startup logs record server process 21164, application startup complete, and Uvicorn listening on port 8000.
- Frontend `http://127.0.0.1:5173/` returns `200` and redirects to `/login`. The frontend defaults `VITE_API_BASE` to `http://localhost:8000`; live browser calls from `http://127.0.0.1:5173` reached `http://127.0.0.1:8000/health` successfully and received JSON `{"status":"ok"}`.
- An unauthenticated browser request to `/api/me` was denied with HTTP `401` and JSON `{"detail":"Authentication required"}`. It is audit row 180 and has no actor or tenant. No credentials were entered, no live account/session was fabricated, no account was created, no submission or evaluation was generated, and no paid inference call occurred.
- Live tenant selection, active-rubric availability, historical submission/evaluation access, and authenticated account access remain unverified because no valid live credential or pre-existing session was available. They remain recorded as passed on the separate disposable acceptance copy only.
- Database recovery operational closure is passed: revision `0024_integrity_recovery_preservation`, integrity `ok`, FK violations `0`, 180 audit rows (178 original plus two documented expected denials), 29 live rubric versions/131 criteria, 4 archived rubric versions/12 archived criteria, 3 evaluation events, 9 submissions, 10 tenants, 9 users, 9 memberships, and all four evaluation immutability triggers. Phase 5A.4 remains paused.

## 17. Phase 5A populated migration rehearsal and approval-gated development deployment

**Status:** The populated rehearsal passed on isolated copies. The active development database remains at revision `0024_integrity_recovery_preservation`; no Phase 5A migration or replacement was run against it. No service was stopped for this work. The exact target is `0026_phase5a6_department_handoffs`. This section supersedes earlier forward-looking migration targets for Phase 5A deployment; sections 14–16 remain the historical recovery record.

### 17.1 Read-only active-database preflight

Preflight was performed against the resolved SQLite main database using a read-only connection and `PRAGMA database_list`. A second read-only transaction compared every table's rows and all trigger definitions with the verified fresh preflight snapshot.

| Property | Read-only result |
|---|---|
| Resolved active file / SQLite main path | `C:\Users\Percy_Venom\Downloads\POC - Mass Unemployment\backend\kalai.db` |
| Current Alembic revision | `0024_integrity_recovery_preservation` |
| `PRAGMA integrity_check` | `ok` |
| `PRAGMA foreign_key_check` | 0 violations |
| Schema tables | 58 |
| Evaluation immutability triggers | 4; both update/delete guards for `evaluation_events` and `evaluation_manager_reviews` |
| Recovery provenance | 1 `integrity_recovery_runs` record and 13 `integrity_recovery_items`; historical archive has 4 rubric versions and 12 criteria |
| Historical/current business records | 10 tenants, 9 users, 9 memberships, 6 professional roles, 9 submissions, 3 evaluation events, 29 live rubric versions/131 criteria, 7 reference documents/16 chunks |
| Organizational candidate rows | 0 inferences, observations and relationships; no derived authorization was activated |
| Row/trigger comparison to fresh preflight backup | All 58 table sets and all existing rows match; all 4 trigger definitions match; no added, removed or changed rows |

The complete table counts at this snapshot are:

| Table | Rows | Table | Rows |
|---|---:|---|---:|
| `alembic_version` | 1 | `archived_orphaned_rubric_criteria` | 12 |
| `archived_orphaned_rubric_versions` | 4 | `audit_logs` | 180 |
| `auth_sessions` | 41 | `behavioral_memories` | 0 |
| `clarification_answer_revisions` | 0 | `clarification_questions` | 0 |
| `clarification_requirements` | 0 | `clarification_rounds` | 0 |
| `clarification_sufficiency` | 0 | `configuration_proposals` | 0 |
| `copywriting_pilot_configs` | 3 | `evaluation_events` | 3 |
| `evaluation_manager_reviews` | 0 | `expansion_sessions` | 0 |
| `integrity_recovery_items` | 13 | `integrity_recovery_runs` | 1 |
| `memberships` | 9 | `onboarding_claims` | 0 |
| `onboarding_context_versions` | 0 | `onboarding_documents` | 0 |
| `onboarding_extracted_claims` | 0 | `onboarding_sessions` | 0 |
| `organizational_conflicts` | 0 | `organizational_grounding_operations` | 0 |
| `organizational_inference_sources` | 0 | `organizational_inferences` | 0 |
| `organizational_observations` | 0 | `organizational_relationships` | 0 |
| `products` | 0 | `professional_responsibilities` | 0 |
| `professional_responsibility_references` | 0 | `professional_responsibility_versions` | 0 |
| `professional_role_migration_issues` | 0 | `professional_roles` | 6 |
| `proposal_review_decisions` | 0 | `proposal_revisions` | 0 |
| `publication_entity_mappings` | 0 | `publication_operations` | 0 |
| `reference_chunks` | 16 | `reference_documents` | 7 |
| `reference_products` | 0 | `rubric_criteria` | 131 |
| `rubric_versions` | 29 | `submission_revisions` | 0 |
| `submissions` | 9 | `task_definition_versions` | 0 |
| `task_definitions` | 0 | `task_version_references` | 0 |
| `task_version_responsibilities` | 0 | `task_version_roles` | 0 |
| `task_version_rubrics` | 0 | `tenant_invitations` | 0 |
| `tenant_professional_role_configs` | 60 | `tenants` | 10 |
| `uploaded_files` | 2 | `users` | 9 |

At the earlier active-file preflight, the physical SHA-256 was `9a489866e22c0894dff2528d09bc65347724b4533e7d0ab1f436893700bfbfbb`; the contemporaneous canonical schema/row/trigger fingerprint was `8d057a358c096c84b2c0786d997d4d103aeac651efebb5917ce4cface30d0569`. These are point-in-time records, not enduring invariants. A subsequent direct physical-hash read was refused by Windows while the existing backend held the file open; the backend was not stopped to obtain another hash. The current read-only row/trigger comparison against the verified SQLite-backup-API snapshot passed for every table. The SQLite backup's physical hash is expected to differ from the main file hash because SQLite's backup API does not preserve physical page bytes.

The 180 audit rows comprise the 178 historical rows preserved through recovery and two documented, expected unauthenticated `/api/me` denials (IDs 179 and 180; no actor or tenant). No later row changes were found in this comparison. The exact row values were compared without emitting them into this report. Historical fingerprint values in earlier reports (`da084…` and `59e103…`) used different, incompletely recorded canonicalization; they are not comparable to each other or to the newly documented schema/row/trigger method. Do not infer a data change from a method-only digest difference.

At preflight, the application services were left running: backend PID `21164`, system Python 3.12.10, `python.exe -m uvicorn app.main:app --host 127.0.0.1 --port 8000`, working directory `backend`, explicit development SQLite URL `sqlite:///./kalai.db`, dotenv disabled and process-local blank Groq key; frontend PID `39484`, Vite on `127.0.0.1:5173`. No credentials or `.env` values were read. Neither service was stopped.

### 17.2 Safety snapshots and isolated populated rehearsal

A fresh SQLite-backup-API snapshot was independently reopened and verified. It did not replace any existing backup.

| Artifact | Path | SHA-256 |
|---|---|---|
| Fresh pre-Phase-5A backup | `backend\recovery_backups\kalai-pre-phase5a-deployment-20261204T095124Z-26573f08.db` | `3404977336803baeeee9bcd291136402a7e460d400a3b92a9961b5dd5be9a8ac` |
| Prior known-violations snapshot | `backend\recovery_backups\kalai-known-violations-20261203T140011Z.db` | `213892a5ee337ceb222aa0ff33a2cd1d5f8c3a9417f588c16e3581ecb3c7587a` |
| Prior maintenance snapshot | `backend\recovery_backups\kalai-maintenance-20261204T033646Z-e4002b8558db471494b4992f00be6135.db` | `213892a5ee337ceb222aa0ff33a2cd1d5f8c3a9417f588c16e3581ecb3c7587a` |
| Original live rollback | `backend\recovery_backups\kalai-live-rollback-20261204T041200Z-a42d9f6b8c074132b8a934d6c6d77e19.db` | `cbc7f7f9ef0d273023d1a6f9fc405954ad027aacc1dbad246df53100825884f3` |
| Pre-apply rollback | `backend\recovery_backups\kalai-preapply-rollback-20261204T041200Z-a42d9f6b8c074132b8a934d6c6d77e19.db` | `06cecae36d3cb8c1bd56e4f8c7fc99bfa0e5b771a53623b43ae6c1019acf9056` |
| Recovered candidate | `backend\recovery_backups\kalai-recovered-candidate-20261204T041200Z-a42d9f6b8c074132b8a934d6c6d77e19.db` | `431c1136efc97be1d9c15aeeebbe659dad0d7ac66ffa1c385487c14edd923414` |
| Post-recovery audit snapshot | `backend\recovery_backups\kalai-unexpected-postrecovery-20261204T034925Z-0252066da8ac.db` | `5aa048c765be30d16a836e083392e64a36c3303929772db88187ac7322ec0d89` |

All listed backup files remain present. Historical snapshots have different purposes and must not be overwritten, promoted as the new migration candidate, or confused with the fresh pre-Phase-5A backup.

The maintained disposable-only migration guard was used on a clone of the fresh backup. Before each migration, the SQLAlchemy engine's actual `PRAGMA database_list` main path was checked against the declared disposable target. Only that clone received:

```powershell
python -m alembic upgrade 0025_phase5a5_department_authorization
python -m alembic upgrade 0026_phase5a6_department_handoffs
python -m alembic check
```

Result: revision `0026_phase5a6_department_handoffs`; `alembic check` reported no new upgrade operations; SQLite integrity passed; there were zero foreign-key violations. Row-level comparisons over all 57 pre-existing data tables and all pre-migration columns found no changed rows. Tenants, memberships, professional roles, responsibilities/task definitions, references/chunks, submissions, evaluation events and historical audit content were preserved. All 4 evaluation immutability triggers were unchanged. The recovery run/item provenance (1/13) and archived rubric versions/criteria (4/12) were preserved.

The new department membership, grant, handoff and notification tables were empty after migration. No reference was assigned a department; no inferred entity or relationship activated a department, membership, grant, permission, task dependency or handoff. The tenant-scoped department constraints and the unique handoff event/destination and notification recipient/event constraints are available. No database recovery logic was re-run.

Migration candidate (not used by the app smoke test):

`C:\Users\PERCY_~1\AppData\Local\Temp\kalai-phase5a-deploy-skh9b36x\kalai-disposable-phase5a8-e49764c0eab14b8383b8ee83742794f9.db`

SHA-256: `01698d8227dd2cfcd11828cb47b7036ac1921b7b0b2f6e738f725bc1a26c6a08`.

The documented disposable-engine preflight was rerun read-only against this candidate: its SQLAlchemy `PRAGMA database_list` target matched the resolved candidate path, and its SHA-256 remained unchanged. The migrated application smoke used a separate disposable copy, leaving both the active database and staged migration candidate unchanged.

### 17.3 Application compatibility and embedding readiness

- Separate migrated-copy backend startup, `/health`, `/ready` and OpenAPI returned `200`; the frontend root returned `200` and browser-origin health/OpenAPI requests reached the isolated backend. Protected requests without a token returned the expected `401`. Handoff, notification, task-context, submission and reference routes were present.
- No authorized live credentials were supplied. Existing authorized account access, authenticated tenant selection, active rubric, historical submission/evaluation retrieval, and authenticated cross-tenant denial/revocation flows were therefore **not** exercised against the migrated app copy. Existing focused synthetic tests cover these policy cases. No account was created.
- Six expected `authorization_denied` audit rows (IDs 181–186) were generated by unauthenticated probes only in the separate app-smoke copy. They are not in the active database or staged migration candidate. No paid inference or live provider call was made.
- The configured embedding model is `BAAI/bge-small-en-v1.5`, FastEmbed `0.9.1`, 384 dimensions. Its cache is present at `backend\storage\embeddings`. An offline vector-retrieval smoke, with model downloads disabled, returned two vector-ranked chunks from approved tenant-8 reference 6/version 2 (scores `0.989071` and `0.933922`). This was actual embedding retrieval, not keyword fallback. Authorization and approved-reference filters were applied. This smoke does not establish real-corpus accuracy.

### 17.4 Approval-only development migration procedure

**This is the approval-gated procedure that was used for the successful 2026-12-04 migration.** It requires an explicit administrator approval for a fresh maintenance window and exact source state, target revision, newly created backup, tested candidate, rollback artifacts and service restart plan. Earlier recovery approvals did not authorize a Phase 5A migration. Do not repeat the prior Windows console-signal experiments; do not use or add a migration-guard bypass.

1. **Revalidate scope and source.** Confirm the exact active path above and current revision `0024_integrity_recovery_preservation`. Take a fresh read-only revision, integrity, FK, full table-count, trigger and row-fingerprint snapshot. Compare historical rows to the administrator-reviewed baseline and classify any legitimate new application records before proceeding. If the revision, data, trigger set, integrity or FK results differ from the reviewed record, stop for new approval.
2. **Shut down only with explicit approval.** Enter the approved maintenance window, enable maintenance/read-only mode if available, then stop the identified backend and frontend through their confirmed owning process manager/console. Confirm process identity, command line, executable, start time and working directory before a PID-specific stop. Do not stop a process based on port alone. Confirm both expected processes have exited, port 8000 has no listener, Windows Restart Manager reports no database/sidecar handles, an exclusive file-open check succeeds, no WAL/SHM sidecars remain (or handle them by the already-tested checkpoint/archive procedure in section 11), and no other writer or scheduled task is active. If any check is inconclusive, abort without replacing the database.
3. **Obtain a new unique SQLite-backup-API snapshot during the approved window.** Do not reuse the December backup as the operational restore point. Write a new database and manifest under `backend\recovery_backups` using the maintained no-overwrite snapshot recipe in section 11. Independently reopen and verify its actual source/backup paths, SHA-256 values, logical row content, revision, integrity, FK violations, counts, trigger definitions and manifest. Preserve every existing backup listed in section 17.2. Set `$backup` to the exact newly created file path, `$manifest = [System.IO.Path]::ChangeExtension($backup, ".json")`, and `$backupHash` to the verified SHA-256; do not use a historical path or hash.
4. **Clone the fresh snapshot to a new explicit disposable target.** From `backend`, create a unique system-temp root/target and run the maintained clone command:

   ```powershell
   $root = Join-Path $env:TEMP ("kalai-phase5a-disposable-" + [guid]::NewGuid().ToString("N"))
   New-Item -ItemType Directory -Path $root
   $target = Join-Path $root ("kalai-disposable-phase5a-" + [guid]::NewGuid().ToString("N") + ".db")
   .\.venv\Scripts\python.exe scripts\recover_database_integrity.py clone `
     --verified-backup $backup `
     --backup-manifest $manifest `
     --expected-backup-sha256 $backupHash `
     --disposable-root $root `
     --target-path $target
   if ($LASTEXITCODE -ne 0) { throw "Disposable clone failed" }
   ```

   Do not use the active filename or any protected backup path as a migration target. Compare the clone to the fresh snapshot at row level before migration.
5. **Apply the two migrations to that disposable target only.** In the same PowerShell process, set:

   ```powershell
   $env:PYTHON_DOTENV_DISABLED = "1"
   $env:ENVIRONMENT = "test"
   $env:KALAI_ALLOW_DISPOSABLE_MIGRATION = "1"
   $env:KALAI_DISPOSABLE_DATABASE_PATH = $target
   $env:DATABASE_URL = "sqlite:///" + ($target -replace '\\', '/')
   ```

   Before **each** Alembic command, run this actual-engine preflight from `backend`; it validates the maintained disposable-only guard and compares the engine's connected main path to the exact target:

   ```powershell
   @'
   from pathlib import Path
   from app.config import settings
   from app.database import create_database_engine
   from app.migration_safety import validate_disposable_migration_target

   target = Path(__import__("os").environ["KALAI_DISPOSABLE_DATABASE_PATH"]).resolve()
   declared = validate_disposable_migration_target(
       database_url=settings.DATABASE_URL,
       declared_path=str(target),
       allow_disposable_migration=__import__("os").environ.get("KALAI_ALLOW_DISPOSABLE_MIGRATION"),
       dotenv_disabled=__import__("os").environ.get("PYTHON_DOTENV_DISABLED"),
       environment=settings.ENVIRONMENT,
   )
   engine = create_database_engine(settings.DATABASE_URL)
   try:
       with engine.connect() as connection:
           actual = Path(connection.exec_driver_sql("PRAGMA database_list").fetchone()[2]).resolve()
           if actual != target or declared != target:
               raise RuntimeError(f"Refusing unexpected migration target: {actual}")
           print(f"Verified disposable migration target: {actual}")
   finally:
       engine.dispose()
   '@ | .\.venv\Scripts\python.exe -
   if ($LASTEXITCODE -ne 0) { throw "Disposable engine target verification failed" }
   .\.venv\Scripts\python.exe -m alembic upgrade 0025_phase5a5_department_authorization
   if ($LASTEXITCODE -ne 0) { throw "Migration 0025 failed" }
   ```

   Repeat the same preflight (do not skip it) before:

   ```powershell
   .\.venv\Scripts\python.exe -m alembic upgrade 0026_phase5a6_department_handoffs
   if ($LASTEXITCODE -ne 0) { throw "Migration 0026 failed" }
   .\.venv\Scripts\python.exe -m alembic check
   if ($LASTEXITCODE -ne 0) { throw "Alembic drift check failed" }
   ```

6. **Validate and rehearse application compatibility on a second disposable copy.** Never run the app smoke against the migration candidate or active database. Verify revision `0026_phase5a6_department_handoffs`, `integrity_check=ok`, zero FK violations, Alembic drift, full row-level preservation of every pre-existing table/column, all four historical immutability triggers, recovery provenance, tenant/membership/role/task/reference/submission/evaluation/audit content, new constraints and empty inferred-permission state. Repeat backend/frontend health, OpenAPI and authorized application checks only where an existing credential is available; do not create an account. No paid inference calls.
7. **Approve replacement separately.** Present the new source fingerprint, fresh backup/manifest hashes, the disposable candidate hash, all preservation output, exact source and target paths, downtime, process identities, restart configuration and rollback artifact names to the administrator. Wait for explicit approval of these exact values. A changed source, candidate, revision or maintenance window requires renewed approval.
8. **Stage and atomically replace.** Keep all services stopped and all DB handles closed. Copy the fully verified candidate to a new unique sibling file on the same volume as `backend\kalai.db`; verify its hash equals the candidate. Confirm the new rollback path is unique and does not exist. Use the already-tested `System.IO.File.Replace($staged, $live, $rollback)` procedure in section 11. If the atomic replace fails, stop and investigate; never fall back to copying over the active file.
9. **Validate before restart.** Open the replaced active file read-only and confirm `PRAGMA database_list` resolves to the exact active path, revision is `0026_phase5a6_department_handoffs`, integrity is `ok`, foreign-key violations are zero, all row-preservation assertions pass, the four immutability triggers remain intact, and new department/handoff tables contain no inferred activations. Confirm no sidecar or unexpected schema objects exist.
10. **Restart and check readiness.** Start the backend with the recorded executable `C:\Users\Percy_Venom\AppData\Local\Programs\Python\Python312\python.exe`, working directory `backend`, and command `-m uvicorn app.main:app --host 127.0.0.1 --port 8000`. Preserve the existing startup configuration: `PYTHON_DOTENV_DISABLED=1`, `ENVIRONMENT=development`, explicit `DATABASE_URL=sqlite:///./kalai.db`, process-local blank Groq key, and no migration-guard variables. Do not read `.env` files. Start the frontend with its existing manager. Verify backend `/health` and `/ready`, frontend root and browser-origin backend health, runtime `PRAGMA foreign_keys=1`, and approved authenticated tenant/rubric/history and collaboration checks when authorized credentials are provided. Do not create accounts. Capture every expected audit record and verify no unauthorized cross-tenant access or permission activation.
11. **Rollback on failure.** Keep services stopped. Preserve the failed replacement and any sidecars under new unique quarantine names; do not delete, overwrite or silently reuse them. Independently verify the fresh pre-migration backup, copy it to a new unique sibling on the same volume, verify the copy hash, then use `System.IO.File.Replace` to restore the exact revision-0024 backup while preserving the failed database under a new rollback/quarantine name. Re-run read-only integrity, FK, row-count and trigger checks. Do not automatically replay application writes; inventory any expected post-restart audit/activity and obtain administrator review if rollback could discard legitimate records. Restart only after rollback validation and the approved service manager/configuration are confirmed.
12. **Close the window.** Keep the fresh backup, migration candidate, failed-file quarantine (if any), and both `File.Replace` rollback artifacts unchanged until the administrator accepts the post-start checks and retention policy. Record the actual target revision, source and stage hashes, all row-level assertions, process identities, health results and expected audit additions. Do not treat this procedure as approval to execute it.

The procedure's preparation/review state was superseded by the explicit administrator approval and successful execution recorded in 17.5. Development deployment is **APPLIED** at revision `0026_phase5a6_department_handoffs`.

### 17.5 Executed approval-gated development migration

**Execution status:** Completed successfully on 2026-12-04 under the administrator's explicit migration approval.

- Final regression before maintenance: Phase 5A.8 focused suite **9 passed**; complete isolated backend suite **280 passed, 3 skipped**. The notification-flush rollback assertion was included in the focused suite. No paid inference calls were made.
- Revalidated source: `C:\Users\Percy_Venom\Downloads\POC - Mass Unemployment\backend\kalai.db`; revision `0024_integrity_recovery_preservation`; physical SHA-256 `9a489866e22c0894dff2528d09bc65347724b4533e7d0ab1f436893700bfbfbb`; integrity `ok`; zero FK violations; four evaluation immutability triggers; no WAL/SHM/journal sidecars.
- Identified and stopped backend PID `21164` and frontend PID `39484`. No unrelated process was terminated. The 8000 and 5173 listeners were confirmed closed before snapshot/replacement.
- Fresh maintenance backup: `backend\recovery_backups\kalai-pre-phase5a-deployment-20261204T103608Z-228d7b65.db`; manifest: `kalai-pre-phase5a-deployment-20261204T103608Z-228d7b65.json`; SHA-256 `3404977336803baeeee9bcd291136402a7e460d400a3b92a9961b5dd5be9a8ac`; logical SHA-256 `479bfbcde972e93d473242e81b4470f8e2ac4b8ef52543c9116036f0255b01f6`; revision 0024; integrity `ok`; zero FK violations. The earlier failed no-manifest snapshot `kalai-pre-phase5a-deployment-20261204T103546Z-754eb6f2.db` was preserved and not used.
- Disposable migration candidate: `C:\Users\Percy_Venom\AppData\Local\Temp\kalai-recovery-disposable-4e23c9420f5a4415ba7995b63fa61385\kalai-disposable-phase5a-aa42fc5a690c4f8c948a4b67425683d8.db`; candidate SHA-256 `01698d8227dd2cfcd11828cb47b7036ac1921b7b0b2f6e738f725bc1a26c6a08`. Migrations 0025 and 0026 were applied only to this candidate; actual engine paths were verified before each migration; Alembic drift was clean.
- Candidate verification: revision `0026_phase5a6_department_handoffs`; integrity `ok`; zero FK violations; no pre-existing data-row drift outside Alembic revision; recovery run/item counts `1/13`; archived rubric versions/criteria `4/12`; four evaluation immutability triggers intact.
- New entity activation state: departments `0`, department memberships `0`, department resource grants `0`, department handoffs `0`, handoff notifications `0`. No inferred organizational entity activated a department, membership, permission, dependency or handoff.
- Separate application smoke copy: `C:\Users\Percy_Venom\AppData\Local\Temp\kalai-phase5a-app-smoke-650a638c471d406a8bec8ff6281ec72a\kalai-disposable-app-smoke.db`. Backend smoke port `8011` and frontend smoke port `5191` passed startup, `/health`, `/ready`, OpenAPI, frontend root and unauthenticated `/api/me` 401. Department, department-members, reference-grant, handoff and notification OpenAPI paths were present. No paid provider call or live-account session was created.
- Controlled replacement: candidate hash matched staged hash and live replacement hash. Live rollback artifact: `backend\recovery_backups\kalai-phase5a-live-rollback-20261204T104004Z-2c5e6df661c44ae9bdb9c69e67cb9693.db`.
- Post-replacement live verification: revision 0026; integrity `ok`; zero FK violations; no sidecars; live SHA-256 `01698d8227dd2cfcd11828cb47b7036ac1921b7b0b2f6e738f725bc1a26c6a08`; four triggers; recovery/provenance counts preserved; no new departmental activations.
- Restart: backend PID `14624` with the system Python 3.12 executable, working directory `backend`, `ENVIRONMENT=development`, `PYTHON_DOTENV_DISABLED=1`, `DATABASE_URL=sqlite:///./kalai.db`, process-local blank Groq key and no migration guard variables. Frontend PID `9160` on port 5173. `/health`, `/ready`, frontend root and backend OpenAPI reached `200`; unauthenticated `/api/me` returned `401`.
- Runtime database verification: exact live `PRAGMA database_list` path; `PRAGMA foreign_keys=1`; separate post-start read confirmed revision 0026, integrity `ok` and zero FK violations. Startup/`/api/me` verification added one legitimate audit row (180 to 181); no unauthorized membership or permission was created.
- Authenticated verification limitation: no authorized live credentials were supplied, so authenticated tenant/rubric/history/cross-tenant or revocation behavior was not exercised against the live database. Existing synthetic authorization checks passed in the isolated suites.

### 17.6 Resumed checkpoint verification

Resumed verification on 2026-12-04 confirmed that no additional migration or recovery step was pending. The live database remains at revision `0026_phase5a6_department_handoffs`, with `integrity_check=ok`, zero foreign-key violations, four evaluation immutability triggers and all new activation tables empty. Backend PID `14624` and frontend PID `9160` remained running across separate verification commands; `/health`, `/ready` and the frontend root returned `200`. The live audit count remained 181. All backup and rollback artifacts remain preserved.

## 18. Phase 6 accumulated development migration

### Read-only preflight and disposable rehearsal

Read-only SQLite inspection resolved the active file to `backend/kalai.db`. It reported revision `0026_phase5a6_department_handoffs`, `integrity_check=ok`, zero foreign-key violations, delete journal mode, and four historical immutability triggers. The snapshot contained 10 tenants, 9 users, 9 memberships, 9 submissions, 3 evaluation events, 1 recovery run, and 13 recovery items. The named Phase 5A live rollback artifact is still present. A fresh pre-window backup is required for this migration.

Windows listener inspection returned no listeners on the recorded development ports 8000 and 5173. The services were left in their observed state. The existing rollback artifact was inspected read-only and reported revision `0024_integrity_recovery_preservation`, integrity `ok`, and zero foreign-key violations.

`backend/scripts/phase67_migration_rehearsal.py` opened the development source with SQLite `mode=ro` and ran migrations on a separate SQLite backup-API copy. It verified each resolved disposable target before migration. It compared every pre-existing table row-for-row and all previous schema objects before and after each step, preserving 62, then 65, then 67 tables. A synthetic credential and mapping were inserted on the disposable 0027 copy and a synthetic receipt on the disposable 0028 copy. The rehearsal verified fresh migration, Alembic drift, structural integrity, zero foreign-key violations, recovery archives, unchanged triggers, and a successful same-volume atomic replace and reverse replace. It discarded its disposable copies.

A separate smoke copy accepted the migrated synthetic application credential and resolved its migrated mapping through the production delegation and authorization services. The session was synthetic and existed only in that isolated copy. The inspected development database has no Phase 6 credentials at revision 0026.

### Procedure for an approved maintenance window

1. Record the exact resolved source, fresh backup, candidate, same-volume stage, rollback and quarantine paths. Record the approver, maintenance window, current process identities, restart configuration, and expected source and target revisions. Confirm the source matches read-only preflight.
2. During the approved window, freeze writes and stop only the approved database writers through their service manager. Confirm all handles are closed. Take a new non-overwriting SQLite backup-API snapshot and record its hash, revision, integrity, keys, rows and schema. Follow the existing sidecar procedure in section 11 if journal mode has changed.
3. Rehearse on an independent disposable copy of that fresh snapshot. Use the guarded Phase 6 migration runner in test mode with dotenv disabled and paid keys blank. Validate the target before each of `upgrade 0027_phase62_integrations`, `upgrade 0028_phase63_ingestion` and `upgrade 0029_phase66_passive`. Run `alembic check`, SQLite integrity and foreign-key checks, exact row comparisons, evaluation and manager-review immutability checks, and preservation of archived and integration records. Run service smoke on a second authorized disposable copy.
4. Present the exact live and staged fingerprints, fresh backup and manifest, smoke results, and rollback paths for separate administrator approval. If the source, candidate, scope, or maintenance window changes, recheck and obtain updated approval.
5. Keep writers stopped. Copy the verified candidate to a unique sibling of the active database on the same volume. Verify hashes and that the rollback name is unused. Use `[IO.File]::Replace($staged, $live, $rollback)`. Preserve the rollback file. If replacement fails, investigate before trying any other operation.
6. Open the replaced file read-only. Check exact path and head `0029_phase66_passive`, integrity, foreign keys, preserved rows and schema, and expected empty passive coordination tables. Restart only the approved services. Verify health, frontend startup, and authenticated scope, tenant and historical access using an authorized existing account.
7. If post-swap checks fail, keep writers stopped, preserve the failed file and any matched sidecars, and use the pre-window database image as the staged rollback source. The same atomic operation preserves the failed image under the unique quarantine name. Validate the restored revision, records, integrity and process targets before restart. Review any intervening writes with the administrator before rollback can discard them.

With `$candidate` set to the independently verified, uniquely named disposable candidate copied from the fresh snapshot, run the guarded commands from `backend`.

```powershell
$phase6Candidate = (Resolve-Path -LiteralPath $candidate).Path
$env:DATABASE_URL = 'sqlite:///' + ($phase6Candidate -replace '\\', '/')
$env:KALAI_DISPOSABLE_DATABASE_PATH = $phase6Candidate
$env:KALAI_ALLOW_DISPOSABLE_MIGRATION = '1'
$env:PYTHON_DOTENV_DISABLED = '1'
$env:ENVIRONMENT = 'test'
$env:GROQ_API_KEY = ''
foreach ($phase6Revision in @(
  '0027_phase62_integrations',
  '0028_phase63_ingestion',
  '0029_phase66_passive'
)) {
  .\.venv\Scripts\python.exe -m alembic upgrade $phase6Revision
  if ($LASTEXITCODE) { throw "Migration failed at $phase6Revision" }
}
.\.venv\Scripts\python.exe -m alembic check
if ($LASTEXITCODE) { throw 'Alembic drift check failed' }
```

Alembic's existing guard verifies the resolved target for each invocation. Compare rows, schema and integrity with the pre-step snapshots before approving any staged replacement.

The rehearsal granted no authority to deploy, start or stop services, or perform recovery. [Phase 6.7 readiness decisions](./PHASE_6_VERIFICATION.md#phase-67-integrated-multi-application-acceptance)

### 18.1 Executed development deployment

**Applied on 2026-12-05** under the administrator's explicit approval for `backend/kalai.db`, revision `0026_phase5a6_department_handoffs` through `0029_phase66_passive`.

- Preflight resolved the exact approved path and found revision 0026, integrity `ok`, zero foreign-key violations, delete journal mode, and no journal sidecars. An exclusive SQLite transaction acquired and released without writes before backup and again before replacement. The development ports had no listeners. The unrelated Node listener on port 5188 was left running.
- The fresh SQLite backup-API copy matched the original logical fingerprint `2ef917fc110ff449d5abefac657ac4f939b6418cb5400657c075cdfd87017beb`. Backup SHA-256 is `fbb7d9497924125df5a7f9cef0a4448e5df49f79c9531e3e00a6a815bdd236f4`. [Maintenance backup](./backend/recovery_backups/kalai-pre-phase6-deployment-20261205T052452Z-4ea5c059.db) · [Fingerprint manifest](./backend/recovery_backups/kalai-pre-phase6-deployment-20261205T052452Z-4ea5c059.json)
- Verified disposable targets preserved 62, 65, and 67 pre-step tables row-for-row through revisions 0027, 0028, and 0029. Alembic drift was clean. Integrity and foreign-key checks passed. All seven new integration, receipt, and passive tables were empty before replacement.
- A separate smoke copy passed startup, runtime foreign-key enforcement, health, readiness, frontend API targeting and CORS, and OpenAPI coverage of the Phase 6 routes. Seven protected requests without credentials returned 401 on the smoke copy. The candidate hash was unchanged by smoke testing. No genuine account, app registration, or permission was created for smoke testing.
- One same-volume `System.IO.File.Replace` installed the staged file. Its immediate SHA-256 matched the candidate, `21fc02f9ad45e460554a2f1fc8152f1098096e3aa17b9c745d054e3a02b01ab3`. The saved original matched the pre-swap live SHA-256 `75cb276fa57a1fb338234eca9a2c0227fafa11957fda05fb2e6e435a6644183b`. [Original database rollback file](./backend/recovery_backups/kalai-phase6-live-rollback-20261205T052452Z-4ea5c059.db)
- Post-start verification confirmed revision `0029_phase66_passive`, integrity `ok`, zero foreign-key violations, and application-engine `PRAGMA foreign_keys=1` for the exact live path. All original data rows and historical schema objects were preserved. This includes the four immutability triggers, one recovery run and 13 recovery items, four archived rubric versions and 12 archived criteria, and three historical evaluation events. An update and delete were both rejected by the historical evaluation triggers on the disposable smoke copy. The unauthenticated `/api/me` probe appended one expected `authorization_denied` audit record. Pre-existing audit rows were unchanged.
- Backend PID **37640** owns **127.0.0.1:8000**. Frontend PID **42980** owns **127.0.0.1:5173**. Both remained on the same listeners across separate checks. A browser loaded the frontend sign-in screen and received 200 responses from the actual backend health and readiness routes. The approved services used the established local configuration with dotenv disabled and blank process-local inference credentials during verification. No model setting was edited or paid inference invoked.
- No existing authorized browser session was available to the verification harness. Authenticated tenant selection, professional roles, active rubrics, historical submissions and evaluations, departmental collaboration, application administration, and existing integration configuration were not exercised on the active database.

Rollback was not required. The verified independent maintenance backup and exact original rollback file remain available. All previously existing backup and recovery artifacts were left in place.

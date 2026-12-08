# Kalai Phase 8 portable staging

This configuration packages the frozen application, frontend, and SDK contract from release 0b945857ae252427b55d8cb55c0747899123c4c2 and expects schema 0033_phase8_host_feedback. It is prepared for a future synthetic staging deployment on an approved Docker host.

## Starting infrastructure

| Item | Proposed staging configuration |
|---|---|
| Host | Linux x86-64 Docker Engine with Compose v2 or later. Start with 6 logical CPUs, 6 GiB of RAM, and 20 GiB of free disk for the images, test data, and rotated logs. Reserve separate build and encrypted backup capacity for larger fixtures. |
| API | Two Uvicorn workers and the release's default SQLAlchemy pool. The API container has a 2 CPU / 1 GiB cap. Five retained and ten overflow connections per worker mean a maximum of 30 API connections. |
| PostgreSQL | PostgreSQL 17, SCRAM authentication, 60 max connections, 128 MiB shared buffers, and a 2 CPU / 1 GiB container cap. Reserve connections for migrations, backup, restore, and diagnostics. Database port 5432 stays on the internal network. |
| Ingress | One NGINX instance, TLS 1.2/1.3, 1 CPU / 256 MiB cap, and a host-loopback-only port. NGINX serves the frontend and uses a private application network to reach the API. Docker DNS re-resolves the API service after recreation. |
| Storage and egress | Project-scoped persistent volumes for PostgreSQL and the application upload/cache root. The API belongs only to internal networks. Groq credentials are blank and model cache access is offline. Use synthetic identities, payloads, and files. |
| Identities | Separate cluster administrator, migration owner, runtime role, backup reader, signing key, and synthetic Mekanic credential. The setup service shares the isolated database network namespace so Alembic's existing loopback guard can enforce the disposable migration boundary. |

The release's local benchmark is the sizing reference. Four clients reached 21.52 requests/s with p50/p95/p99 of 240/315/388 ms. It recorded zero errors and provider calls. Establish the target limits again with container CPU and memory limits, real staging ingress, storage, and the intended traffic mix.

The shared ingress zones admit retrieval at 17 requests/s with a short burst of three excess requests and reject when four requests are in flight. NGINX uses a leaky bucket, so a measured one-second interval can include an initial burst. For v1 and the identity/capability integration routes, the template admits one request per second across the ingress with no configured burst. Ingress-generated 429 responses carry JSON error rate_limited and Retry-After: 1. API-generated responses and Retry-After headers pass through. The backend budget remains per worker. A future replicated ingress requires an aggregate budget across replicas. [NGINX request limiting](https://nginx.org/en/docs/http/ngx_http_limit_req_module.html)

## Inputs and deployment commands

Use a fresh project name and a staging-only TLS port on the selected host. Check for conflicting projects and port listeners before starting anything. Keep the non-secret variable file and secret directory outside the checkout. Set KALAI_STAGING_SECRET_DIR to an absolute path to the restricted directory. Keep the frontend origin, published port, and TLS certificate SAN aligned. Use a local trusted test certificate or a staging CA issued certificate with a matching SAN. Trust that CA for SDK and browser tests.

Create these files through the operator's staging credential workflow.

| Files | Contents |
|---|---|
| db_admin, db_migrator, db_runtime, db_backup | Four independently generated passwords of at least 24 characters. |
| signing_key | A separate random signing secret of at least 32 characters. |
| mek_password | A separately generated synthetic Mekanic password of at least 24 characters. |
| tls.crt, tls.key | HTTPS certificate chain and its private key. |

Restrict the secret directory to the staging operator. File-backed Compose secrets can retain host ownership and permissions. The non-root API and setup UID 10001 must be able to read their mounted files. On Linux one option is a mode-0700 parent directory with mode-0644 individual input files. Docker Desktop deployments should apply the corresponding host ACL and verify mounting and access. Use example.com for the synthetic Mekanic email. Give the restore project a fresh signing key and distinct synthetic Mekanic credentials.

The commands below are for an authorized future staging operator. They use Bash and an explicit variable file to avoid implicit dotenv loading.

```sh
cp deploy/staging/staging.env.template /secure/operator/staging.vars
# Set the staging-only secret directory and origin in staging.vars.
compose_file="$PWD/deploy/staging/compose.yaml"
dc() {
  docker compose --env-file /secure/operator/staging.vars \
    -f "$compose_file" --project-name kalai-p8-stg-01 "$@"
}

git diff --exit-code 0b945857ae252427b55d8cb55c0747899123c4c2 -- backend kalai-frontend kalai-sdk
dc config --quiet
dc ps --all
# After staging authorization and image review
dc build --pull api ingress
dc up -d --wait --wait-timeout 180
dc ps --all
curl --fail --cacert /secure/operator/staging-ca.crt https://localhost:8443/health
curl --fail --cacert /secure/operator/staging-ca.crt https://localhost:8443/ready
```

The base image defaults are version-family tags. Resolve approved image digests and record the built API and ingress image IDs for a repeatable deployment. The setup job installs the schema and seeds the default synthetic tenant and Mekanic for an empty database before the two API workers start. The API launch checks the schema revision and database startup authorization. Upgrade a previously deployed unmarked database through a quarantined restore to a separate project. Ingress starts after the API is healthy. Once running, NGINX checks API readiness before proxying API requests and returns a JSON 503 with Retry-After during upstream connection and readiness failures. The external /ready probe tests TLS, routing, API response and database connectivity. Use dc stop for a controlled halt and keep the named volumes and prior images for recovery.

Before declaring staging acceptance, test authentication, tenant isolation, immutable evaluation guards, exact reference revocation, and SDK retry handling. Pace authenticated retrieval at 4, 8, and 16 req/s, then probe saturation with a bounded synthetic burst. Capture offered and admitted throughput, p50/p95/p99, ingress 429 and API errors separately, CPU, memory, PostgreSQL sessions, pool wait, SQL counts, and deterministic provider attempts. Test the concurrency cap under more than four simultaneous requests as a separate case. Verify 429 headers survive the ingress, the SDK preserves the request on retries, and a direct connection to the API or database is unavailable from the external test network. Rehearse container restart and application rollback before accepting the measured capacity.

## Encrypted backup and recovery

**Provisional for approval.** RPO 24 hours, end-to-end RTO 4 hours, daily encrypted backups with 30-day retention, additional pre-change backups, and a monthly recovery drill. Retain the newest verified recovery point and incident or legal holds through explicit release. Confirm the policy and the restore time budget before enabling expiry or schedules.

Use a designated infrastructure administrator for backup, monitoring, and incident command. The secondary recovery operator should be able to independently retrieve a verified copy, obtain approved access to the encryption identity, and complete a restore. Use approved access-controlled off-host storage with write-once retention or equivalent deletion controls. Store the age decryption identity, or the corresponding managed key, with an independent custodian. The staging host needs only recipients for encryption. Retain old key versions until every backup that requires them expires. Verify an independently retrieved ciphertext copy and its authenticated catalog before claiming off-host durability.

### Capture and verify a recovery point

Install the approved age client and provide a file of approved public recipients. Stop ingress and API writers for this local-filesystem snapshot while PostgreSQL stays available. On backup failure preserve the last verified backup, check the logs, and bring the staging service back using the normal health checks. Capture database and files as one catalog entry.

```sh
set -euo pipefail
umask 077
dc stop ingress api
mkdir /secure/operator/kalai-backup-generation
cd /secure/operator/kalai-backup-generation
dc exec -T db sh -ec '
  PGPASSWORD="$(cat /run/secrets/db_backup)" exec pg_dump \
    -h 127.0.0.1 -U kalai_backup -d kalai_phase8_staging -Fc --no-owner --no-acl
' | age -R /secure/operator/age-recipients.txt -o db.dump.age.part
dc run --rm --no-deps -T --entrypoint tar api -C /var/lib/kalai/uploads -cf - . \
  | age -R /secure/operator/age-recipients.txt -o uploads.tar.age.part
mv db.dump.age.part db.dump.age
mv uploads.tar.age.part uploads.tar.age
sha256sum db.dump.age uploads.tar.age > SHA256SUMS
cd -
dc up -d --wait api ingress
```

Record both ciphertext digests, release/image IDs, schema, timestamps in UTC, upload inventory, key ID, and staging project in the authenticated catalog. Push the complete generation to the approved off-host archive only after both streams succeed, and record independent verification before expiry eligibility. Compute RPO from the latest committed recovery point that can be restored. Measure RTO from incident declaration through verified service recovery, including key access and download time.

### Quarantined restore and application rollback

1. Select a complete generation from the authenticated catalog and verify the downloaded ciphertext digests. Decrypt with the custodian on an authorized recovery workstation into a restricted path on encrypted storage. Verify that pg_restore can list the dump and the upload archive contains only expected relative files and directories. Retain the signed catalog as evidence. Reject a mismatch before applying any data.
2. Define a separate dc function using absolute paths, a fresh recovery project name, distinct secrets and a spare loopback port. Supply a newly generated signing key and put the approved user's new temporary password in the recovery project's mek_password secret. Tag the verified release API image for that recovery project or rebuild from the same verified source and base digests. Leave ingress and API stopped. Prepare the empty staging database and its roles before applying the dump. Preparation records quarantine in PostgreSQL and withholds runtime database access.

```sh
dc up -d --wait db
dc run --rm --no-deps setup prepare-restore
dc exec -T db sh -ec '
  PGPASSWORD="$(cat /run/secrets/db_admin)" exec pg_restore \
    -h 127.0.0.1 -U postgres -d kalai_phase8_staging --role=kalai_migrator \
    --single-transaction --exit-on-error --no-owner --no-acl
' < /secure/recovery/db.dump
dc run --rm --no-deps -T --entrypoint tar api -C /var/lib/kalai/uploads -xf - \
  < /secure/recovery/uploads.tar
```

3. Obtain an independent recovery decision for this backup generation. The operator's authenticated catalog should bind the selected backup and the decision file SHA-256. The decision JSON has exactly three top-level fields. Set `decision_id` to the recorded approval identifier, `source_signing_key_sha256` to the cataloged SHA-256 of the source signing key after trimming trailing CR/LF, and `identity` to the approved existing active synthetic user's `id`, `email`, home `tenant_id`, and full `memberships` array sorted by tenant ID. Each membership contains `tenant_id`, `role` and `subroles`. The recovery password must differ from this identity's backed-up password. Keep the decision and its authenticated digest under operator control.

```sh
dc run --rm --no-deps \
  -v /secure/recovery/decision.json:/run/secrets/recovery_decision:ro \
  -e KALAI_RECOVERY_DECISION_SHA256="$approved_decision_sha256" \
  setup sanitize
```

4. Review the sanitizer's schema and foreign-key checks, protected history digests, learning purge, and disabled work purposes. The authorization step atomically grants runtime access, records the decision and binds startup to the new signing key. It rotates the approved password, disables other backed-up identities and effective department access, and revokes backed-up sessions, integration credentials, mappings and unredeemed invitations. Existing revocation timestamps and historical records are preserved. Recovery startup skips automatic Mekanic provisioning. Reissue additional access through separately approved workflows. Verify evaluation and manager-review UPDATE and DELETE refusal and compare restored uploads to the recorded inventory. Start API and ingress, then test the approved login, denial of backed-up credentials, authorized object checksum, cross-tenant denial, disabled learning and readiness. Record the recovery point, elapsed time, and approval disposition. Use a fresh encrypted recovery workspace and remove decrypted copies under the approved handling procedure.
5. For application rollback, drain ingress and stop the API, then verify the previous image is compatible with the current Alembic head before starting it. Save the current release and data evidence. For data rollback, restore the prior generation into a separate project using the preceding quarantine sequence. Populated Phase 8 and recovery history require restore-based rollback. Keep the failed staging project available to the operator until the rollback review ends.

## Monitoring and escalation

Access logs are JSON with route groups, upstream and total latency, upstream and egress status, limiter decisions, and Retry-After. They omit payloads, query strings and credentials. Rotating Docker logs retain a local diagnostic buffer. An approved collector should aggregate these records in staging and combine them with container CPU/memory and database session, lock, wait, and storage metrics. Inspect health and current resource use using dc ps and Docker stats for the staging project. For provider signals, collect the application provider-attempt and call counts from structured application logs and the deterministic smoke responses. Have the operator verify the collector mapping with synthetic successes, limiter rejections, timeouts, and a rejected backup before relying on it.

```sh
dc ps
dc logs --since 10m ingress api
docker stats --no-stream $(dc ps -q)
dc exec -T db sh -ec '
  PGPASSWORD="$(cat /run/secrets/db_admin)" exec psql -X -v ON_ERROR_STOP=1 \
    -h 127.0.0.1 -U postgres -d kalai_phase8_staging \
    -c "SELECT usename, state, wait_event_type, count(*) FROM pg_stat_activity WHERE datname = current_database() GROUP BY 1,2,3 ORDER BY 1,2,3"
'
```

| Draft rule for approval | Response |
|---|---|
| Retrieval p95 above 500 ms or pool checkout p95 above 50 ms for three consecutive one-minute windows with at least 100 requests per window | Infrastructure administrator checks worker CPU, connection checkout, and database time. Reduce admission if queues are growing. |
| 5xx or timeout rate above 1% over five minutes with at least 100 requests | Administrator checks API readiness, ingress-to-API connectivity, worker restarts, and database health. Escalate if a rollout caused the regression. |
| Container CPU above 85% of quota or memory above 80% for five minutes, or database app sessions above 21 of the 30-connection budget | Check throttling, OOM events, locks, slow queries, and load mix. Page if operator-reserved connections are threatened. |
| Rising ingress 429 counts or an SDK retry regression | Review rate and concurrency rejects separately from upstream 429s; compare offered versus admitted requests and Retry-After. Check the aggregate quota before adding an ingress replica. |
| No verified off-host copy within 24 hours, decrypt or checksum failure, or overdue monthly restore drill | Page the administrator and secondary recovery operator. Protect the last verified generation and suspend expiry while investigating. |
| Any deterministic provider attempt, tenant boundary failure, revoked learned guidance, or immutable-history mutation | Page immediately, stop admission, preserve request and release identifiers, and quarantine the affected data before recovery. |

These are proposed thresholds. The designated administrator owns triage and the decision to stop service. The secondary recovery operator validates key access and independent recovery. A designated release owner signs off on capacity and rollback readiness before staging cutover. Actual ownership, alert routing, backup schedules, expiry, and recovery objectives await approval.

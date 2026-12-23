This repository contains the Kalai AI Guiding System's Phase 1 foundation and text/image-guiding workflows, with Phase 6 database and retrieval optimizations.

## Target product scope

The active customer scope is:

- marketing agencies and marketing departments;
- manufacturing companies and manufacturing departments;
- accounting firms and accounting departments.

The engine remains configurable and profession-independent. Software-company fixtures may remain as historical verification evidence, but software companies are not an active target demographic or future acceptance requirement.

Tenant, department, professional role and work-item concepts are kept separate. Departments are dynamically configured organizational functions within tenants, not separate tenants. See [ORGANIZATIONAL_COLLABORATION_PLAN.md](ORGANIZATIONAL_COLLABORATION_PLAN.md) and [PHASE_6_ARCHITECTURE_PLAN.md](PHASE_6_ARCHITECTURE_PLAN.md).

## Organizational understanding

Kalai is designed to infer organizational structure from authorized tenant evidence before requesting clarification. Existing roles, responsibilities, tasks, references, submissions and confirmed organizational claims are evidence sources; inferred entities and relationships remain provisional and never grant permissions or activate workflows automatically.

Clarification is a targeted fallback for unresolved, ambiguous, conflicting or stale material information. It is not a mandatory organizational-chart questionnaire. See [ORGANIZATIONAL_INFERENCE_PLAN.md](ORGANIZATIONAL_INFERENCE_PLAN.md).

## Included

- FastAPI backend with authentication, tenant separation, RBAC, secure uploads, and audit logging.
- PostgreSQL-ready SQLAlchemy models with Alembic migration structure.
- React + Vite frontend with login, registration, dashboard shell, submission UI, and history view.
- Backend test suite covering auth, tenant isolation, file integrity, and permission enforcement.
- Text and JPEG/PNG image review, evidence-checked feedback, revision review, and reviewed final output.
- Groq provider adapter with server-side API key configuration, structured JSON responses, and request timeouts.
- Tenant-scoped versioned qualitative rubrics and protected Markdown references. Admin and Mekanic users manage references in tenant mode; Mekanic global reference listing requires explicit `scope=global`.
- Mekanic users can select any tenant to read, revise, review, and finalize its submissions and uploaded work; creating a submission still requires the submitter to be a member of that tenant. Other users can switch only among tenants where they have memberships.
- Immutable evaluation events and per-user recurring-pattern memory updated only after successful reviews.


Authoritative permissions and scope rules are documented in [RBAC_POLICY.md](RBAC_POLICY.md).

### External API integration and retrieval evaluation

The backend API is independent of React. Adapters authenticate with `POST /api/auth/login` and send `Authorization: Bearer <access_token>` on protected requests. Requests use the caller's home tenant by default; `X-Tenant-ID: <tenant_id>` selects another tenant only when the caller has access to it. Product selection remains optional.

The core text workflow contracts are:

- `POST /api/submissions`: `{ "title": "...", "work_type": "text", "content_text": "...", "product_id": 123 }`; `product_id` may be omitted. Add `role_context` only with fields allowed for the submitter's assigned subrole.
- `POST /api/submissions/{submission_id}/review`: returns a list of review events. Each event includes its `subrole`, `revision_id`, provider/model, and `result`; retrieval traceability is exposed in `result.retrieved_references` as `{ "source_id", "version", "category", "relevance_score", "search_type" }`.
- `POST /api/submissions/{submission_id}/revisions`: `{ "content_text": "..." }`; returns the persisted revision ID and revision number. Review a revision using `POST /api/submissions/{submission_id}/revisions/{revision_id}/review`.
- `GET /api/submissions/{submission_id}/workflow`: returns the submission, ordered revisions, and evaluation history, including the referenced source IDs and versions.

Product and reference setup uses `POST /api/products` and `POST /api/references` with manager authorization. Product references use category `product_truth` and `product_ids`; shared audience guidance uses the existing `creative_brief` category, and task/channel guidance uses `platform_guidelines`. No company-specific retrieval rules or new reference categories are required.

The retrieval evaluator reports Recall@K, Precision@K, product-truth contamination (an approved product-truth source not associated with the selected product), retrieval grounding accuracy, missing-product-identity detection, and mean retrieval latency. Precision@K is relevant product-truth sources divided by the number of product-truth sources actually returned, capped at K; a short result list is not penalized for returning fewer than K items. Run the synthetic 200-product regression (which emits a JSON summary) from `backend`. Clear any inherited test-database override first; the test fixture recreates application tables:

```powershell
Remove-Item Env:KALAI_TEST_DATABASE_URL -ErrorAction SilentlyContinue
..\.venv\Scripts\python.exe -m pytest tests\test_copywriting.py -q -s -k synthetic_retrieval_metrics_with_hundreds_of_similar_products
```

The synthetic set and any future approved real-document evaluation must be reported separately. The synthetic set uses deterministic test embeddings and makes no Groq calls; its timing is not a production latency estimate.

For approved company Markdown references, use the separate [real reference-library evaluation guide](backend/REAL_REFERENCE_EVALUATION.md). It requires independently human-reviewed labels and runs against disposable in-memory SQLite; it does not import synthetic labels, modify reference approvals, or call Groq. The current real-document result is blocked because no authorized company Markdown corpus or reviewed dataset was supplied; see the [blocked report](backend/reports/real-reference-evaluation.md).

The [one-brand onboarding bundle](backend/evaluation/real_reference_one_brand/README.md) contains a ready-to-populate folder layout and 25 draft-only evaluation questions. Run its `--validate-only` command before retrieval. Its pending placeholder documents and draft labels intentionally keep evaluation blocked until approved sources and human-reviewed labels are supplied.

Adaptive Retrieval plans category-specific queries from the assigned subrole, task, submission, and available evaluation context. It assesses relevant-category coverage and relevance, makes at most one reformulated retry per evaluation, and reports selected sources, versions, scores, and missing evidence. Structured diagnostics include planned and covered categories, retry attempts, and query fingerprints; decision logs omit raw submission and query text.

The Reference Library replaces its account switcher with checkboxes for filtering by one or more work subroles. Select **All subroles** to show every reference, or select multiple roles to show references for any selected role plus references shared with all subroles; tenant access remains scoped to the currently selected account.

Manager score overrides, corrected feedback, comments, and final approval are stored separately from immutable AI evaluation results. These corrections are retained for future human calibration but never update rubric rules automatically. The employee's original submission is not rewritten.

## Local setup

### Backend

```bash
cd backend
..\.venv\Scripts\python.exe -m pip install -r requirements.txt
$env:DATABASE_URL = "sqlite:///./kalai.db"
$env:SECRET_KEY = "set-a-long-random-secret"
$env:EMBEDDING_CACHE_DIR = ".\storage\embeddings"
..\.venv\Scripts\alembic.exe upgrade head
..\.venv\Scripts\python.exe -m scripts.reindex_references
..\.venv\Scripts\uvicorn.exe app.main:app --reload --host 127.0.0.1 --port 8000
```

#### Creating an initial Admin account locally

The public registration endpoint creates regular users only. For a new, isolated tenant, run the local bootstrap command from `backend` using the same configured database as the application:

```powershell
..\.venv\Scripts\python.exe -m scripts.bootstrap_admin `
  --username admin `
  --email admin@example.com `
  --tenant-name "Admin's Tenant" `
  --tenant-slug admin-tenant
```

The command prompts twice for an Admin password without echoing it, requires at least 16 characters, rejects passwords matching the username or email, and requires typing `CREATE ADMIN` before it writes. It refuses to reuse an existing user or tenant; it creates an Admin membership, starter text/image rubrics, and an audit record. This local bootstrap requires backend/database access and is not exposed as a public API.

#### Importing rubric data locally

Rubric versions can be imported directly into the configured database without running the frontend or an HTTP API. Prepare UTF-8 JSON using [`backend/rubrics.example.json`](backend/rubrics.example.json), then run from `backend`:

```powershell
..\.venv\Scripts\python.exe -m scripts.import_rubric `
  --file rubrics.example.json `
  --tenant-slug admin-tenant `
  --actor-user-id 1
```

Use `--tenant-id <id>` instead of `--tenant-slug`. `--actor-user-id` is optional and is used only for audit attribution. The import validates duplicate versions, subroles, general/copywriting types, copywriting weights and gates, and scoring anchors. It atomically activates the imported version for each matching rubric scope. This command requires backend/database access and does not expose a public upload route.

The first reference indexing run downloads the BGE-small model into `EMBEDDING_CACHE_DIR`; keep this directory persistent across backend restarts. To measure local retrieval quality, run `..\.venv\Scripts\python.exe -m scripts.benchmark_reference_retrieval` from `backend`. It prints a JSON report for similar synthetic products, including ranking scores, query latency, missing product context, and whether top-1 matched the expected reference; it does not call Groq. Tenant, brand, task, subrole, and approval filtering are evaluated deterministically by `..\.venv\Scripts\python.exe -m pytest tests\test_copywriting.py -q`. That suite also exercises the authenticated review API directly, without React. Existing references can be reindexed after a model/runtime update with `..\.venv\Scripts\python.exe -m scripts.reindex_references`; this command requires the local embedding model and fails explicitly if embeddings cannot be generated.

For PostgreSQL, set `DATABASE_URL` to a PostgreSQL connection string before running Alembic and the API, for example `postgresql+psycopg://user:password@localhost:5432/kalai`. The driver also accepts the `postgresql://` form and selects psycopg 3.

#### Disposable local PostgreSQL on Windows (without Docker)

Download the official portable PostgreSQL 17 Windows binaries and run the server locally (no Windows service or administrator install required):

```powershell
$root = Join-Path $env:TEMP "kalai-postgresql"
$archive = Join-Path $env:TEMP "postgresql-17.5-1-windows-x64-binaries.zip"
curl.exe -L -o $archive https://get.enterprisedb.com/postgresql/postgresql-17.5-1-windows-x64-binaries.zip
New-Item -ItemType Directory -Force $root | Out-Null
tar.exe -xf $archive -C $root pgsql/bin pgsql/lib pgsql/share
$env:PATH = "$root\pgsql\bin;$env:PATH"
$data = Join-Path $env:TEMP "kalai-postgresql-data"
initdb.exe -D $data -U postgres --auth=trust --encoding=UTF8 --no-locale
pg_ctl.exe -D $data -l (Join-Path $env:TEMP "kalai-postgresql.log") -o "-h 127.0.0.1 -p 55432" start
createdb.exe -h 127.0.0.1 -p 55432 -U postgres kalai_phase1
$env:DATABASE_URL = "postgresql+psycopg://postgres@127.0.0.1:55432/kalai_phase1"
$env:KALAI_TEST_DATABASE_URL = $env:DATABASE_URL
```

`trust` authentication is limited to this disposable, loopback-only test cluster. Do not expose it to a network or reuse it for production.

Run migration checks and the backend integration/security suite against the disposable PostgreSQL database:

```powershell
Set-Location backend
..\.venv\Scripts\python.exe -m pip install -r requirements-test.txt
..\.venv\Scripts\alembic.exe upgrade head
..\.venv\Scripts\alembic.exe check
..\.venv\Scripts\python.exe -m pytest tests -q
```

The test fixture drops and recreates application tables, so `KALAI_TEST_DATABASE_URL` must point only to a disposable database. Without that variable the tests use an isolated temporary SQLite database.

#### Production object storage

The existing `S3CompatibleStorageService` uses boto3's S3 client with path-style addressing. It uploads objects with `PutObject`, retrieves them with `GetObject`, and removes them with `DeleteObject`. The object key is scoped to tenant and user; the application records a SHA-256 digest and checks the downloaded bytes against the digest stored in PostgreSQL. The configured service must support these S3 operations, SigV4, HTTPS, path-style bucket addressing, and per-object metadata. The adapter does not create buckets or configure provider-side access policies, encryption, versioning, lifecycle, or backups.

**Recommendation: Amazon S3 Standard in the same AWS Region as the backend**, if AWS is an acceptable deployment provider. It offers the smallest configuration delta: the S3 endpoint is implicit, and when the backend runs on AWS, boto3 can obtain short-lived credentials from its workload IAM role instead of static access keys. It is the native S3 API and has managed durability, availability, versioning, replication, and lifecycle options. Select a Region and estimate storage, requests, retention, and outbound transfer with the [AWS pricing page and calculator](https://aws.amazon.com/s3/pricing/); exact charges vary by Region and workload. This is a recommendation, not a provider migration or a claim that AWS is the lowest-cost choice.

| Option | Adapter fit | Operations and support | License and indicative cost |
| --- | --- | --- | --- |
| **Amazon S3 Standard (recommended)** | Native S3; set bucket and Region; no custom endpoint. IAM workload role is preferred when hosted on AWS. | Fully managed; AWS operates the service. Versioning and cross-Region replication are available but must be configured. | Proprietary managed service. Storage, requests, retrieval, and transfer are metered; use the live AWS calculator. |
| **Cloudflare R2 Standard** | S3-compatible API; set account endpoint, bucket, `S3_REGION=auto`, and scoped R2 credentials. Check the current API compatibility matrix for every required operation. | Fully managed; no storage-server fleet to operate. | Proprietary managed service. Published Standard rates list $0.015/GB-month, $4.50/million Class A operations, $0.36/million Class B operations, and no Internet-egress fee; included monthly allowances apply. |
| **Backblaze B2** | S3-compatible HTTPS endpoint and bucket-specific credentials; set `S3_ENDPOINT_URL` and `S3_REGION`. | Fully managed; test the exact S3 operations in this adapter against the chosen region. | Proprietary managed service. Published pay-as-you-go storage is $6.95/TB per 30 days; egress is free up to 3x average monthly storage, then $0.01/GB. |
| **Wasabi Hot Cloud Storage** | S3-compatible; set provider endpoint, region, bucket, and application key. | Fully managed; confirm current regional endpoints and access policies with Wasabi. | Proprietary managed service. Published pay-as-you-go rate is $7.99/TB/month with no egress/API fees, a 1-TB/account minimum monthly charge, and a 90-day minimum storage duration. |
| **MinIO AIStor** | S3 API; requires a reachable endpoint and storage credentials. | Self-hosted or vendor-supported deployment; the team remains responsible for capacity, patching, monitoring, recovery, and high availability. Paid tiers offer vendor support; obtain a quote and confirm support/SLA. | AIStor Free is listed for single-node use with self-service support; commercial tiers require a quote. The former MinIO Community repository states it is no longer maintained and is source-only under AGPLv3; do not treat an unmaintained community build as a supported production service. |

Prices and product terms above are indicative, were checked on 2026-11-03, and can change. They are not an apples-to-apples estimate: provider region, minimum billable duration, request volume, storage class, support, redundancy, taxes, and data transfer affect the total. If minimizing object-storage and Internet-egress spend matters more than a native AWS endpoint, compare R2 and B2 with a realistic access/retention estimate. **Do not switch providers until ownership, data residency, costs, support/SLA, and a restore plan are approved.**


##### Configuration and credentials

Keep local development on `STORAGE_BACKEND=local`. For an approved S3 deployment, set `STORAGE_BACKEND=s3`, `S3_BUCKET`, and `S3_REGION`. Leave `S3_ENDPOINT_URL` unset for AWS S3; for an S3-compatible provider, set it to that provider's HTTPS S3 API endpoint and use the exact region value it documents (`auto` for R2). Set `S3_ACCESS_KEY_ID` and `S3_SECRET_ACCESS_KEY` only when the hosting platform cannot provide workload identity. On AWS, attach a least-privilege IAM role to the workload so boto3 uses short-lived credentials through its standard credential chain. Do not use root/administrator keys, commit credentials, place them in frontend configuration, print them in logs, or pass them in shell history. Store any required static keys in the deployment secret manager, rotate them, and scope them to the application bucket/prefix with only required object access. Enable TLS, block public bucket access, and use the provider's default server-side encryption or an explicitly approved KMS key.

AWS S3 example (with an attached workload role; no static access keys or custom endpoint):

```dotenv
STORAGE_BACKEND=s3
S3_BUCKET=kalai-uploads-prod
S3_REGION=us-east-1
```

S3-compatible services additionally require their documented endpoint, region, and a scoped application key supplied through the deployment secret manager. For example, R2 uses the account endpoint `https://<ACCOUNT_ID>.r2.cloudflarestorage.com` and `S3_REGION=auto`. Do not copy placeholder values as credentials.

The adapter needs object `Put`, `Get`, and `Delete` permissions on the application's bucket. Configure the bucket and its security/retention controls administratively; the app does not provision them. The 50-MiB per-file upload limit, `.md`/`.jpg`/`.jpeg`/`.png` allowlist, tenant/user ownership checks, and SHA-256 validation remain in force regardless of provider.

##### Backups and recovery

PostgreSQL backups do **not** contain uploaded objects. Configure an independent object recovery path: enable object versioning or provider-supported replication/backup, set retention/lifecycle according to recovery requirements, and protect the destination account and credentials separately. For self-hosted object storage, include the object data, metadata/configuration, encryption keys, and off-host copies in tested backup/restore procedures. Coordinate the database backup point with the object-storage recovery point. Object versioning alone is not an independent backup if an attacker or administrator can remove versions.

##### Deployment verification

Before cutover, use a dedicated non-production bucket and verify the configured endpoint is reachable over TLS. Using the production backend's actual service identity, test a small `.md` file and PNG/JPEG images through the application: upload, retrieve and byte-compare, verify the recorded SHA-256, confirm another tenant/user cannot retrieve it, tamper with a disposable test object and confirm integrity failure is detected, and confirm missing-object/provider failures are explicit and sanitized. Run the existing image/text Input → Review → Output regression suite and confirm unsupported file formats remain rejected. Test provider-side versioning/replication and restore a database plus objects into an isolated recovery environment; verify tenant access, checksums, and workflow before production cutover. Never perform corruption or restore tests against production objects.

#### API latency measurement

With the backend running against the desired database, from `backend` run:

```powershell
..\.venv\Scripts\python.exe scripts\benchmark_api.py --base-url http://127.0.0.1:8000 --requests 200 --concurrency 10
```

The script registers a disposable benchmark user, authenticates once, and measures submissions retrieval plus daily and monthly report endpoints concurrently over a reused HTTP client connection. Pass `--evaluation-samples 5` to perform five live text-provider evaluations; this can incur provider usage and creates benchmark submissions. It prints p50/p95 and min/max milliseconds. Record the database, hosting, data volume, and evaluation model with results; benchmark values are environment-specific.

#### Production operations

- Keep `GET /health` as a process liveness check and configure orchestrator readiness against `GET /ready`, which verifies database connectivity. Both responses are sanitized and contain no configuration values.
- Apply schema updates before starting new application workers: `..\.venv\Scripts\alembic.exe upgrade head`; verify model/schema parity with `..\.venv\Scripts\alembic.exe check`.
- Run the backend with `ENVIRONMENT=production`, PostgreSQL, a high-entropy `SECRET_KEY` of at least 32 characters, and TLS at the trusted ingress. Store provider and object-storage credentials in a deployment secret store, not source control or client configuration. Restrict CORS origins to deployed frontend origins.
- Operational warning logs contain evaluation reason codes and tenant/submission identifiers, or a database exception class for readiness failures. They deliberately omit request bodies, uploaded content, authorization headers, provider responses, and credentials.
- Use `pg_dump --format=custom --no-owner --file="$backupFile" --dbname="$env:PGDATABASE"` with PostgreSQL connection settings and a permission-restricted `%APPDATA%\postgresql\pgpass.conf`; do not put passwords in command arguments. Restore to a separate database with `pg_restore --clean --if-exists --no-owner --dbname="$env:PGDATABASE" "$backupFile"`, then verify migrations, `/ready`, tenant access, and file checksums before cutover. Schedule backups and perform restore drills according to the deployment’s recovery objectives.
- Database backups do not contain uploaded S3 objects. Enable encryption and versioning or replication to an independently protected bucket, retain object backups at least as long as database backups, and validate restored objects against stored SHA-256 checksums. Coordinate the database snapshot and object recovery point; do not make a restored database public before authorization checks.
- `GET /api/submissions` retains its existing unpaginated response when called without parameters. API consumers can request stable bounded pages with `?limit=100&offset=0` (maximum limit 500); pagination is optional for backward compatibility.

### Frontend

```bash
cd kalai-frontend
npm install
npm run dev -- --host 127.0.0.1 --port 5173
```

## Default environment variables

- DATABASE_URL
- SECRET_KEY
- ENVIRONMENT
- ACCESS_TOKEN_EXPIRE_MINUTES
- STORAGE_BACKEND
- STORAGE_PATH
- S3_ENDPOINT_URL
- S3_BUCKET
- S3_REGION
- S3_ACCESS_KEY_ID
- S3_SECRET_ACCESS_KEY
- MAX_FILE_SIZE
- CORS_ORIGINS
- MEKANIC_EMAIL
- MEKANIC_PASSWORD
- DEFAULT_TENANT_NAME
- GROQ_API_KEY
- GROQ_MODEL
- GROQ_VISION_MODEL
- GROQ_VISION_TIMEOUT_SECONDS
- GROQ_TIMEOUT_SECONDS

Set `ENVIRONMENT=production` in deployments; startup then rejects the development secret and non-PostgreSQL databases. Only `local` and `s3` storage backends are accepted; unsupported values fail at startup rather than silently falling back.

#### AI review

Add your `GROQ_API_KEY` to `backend\.env` (the file is Git-ignored). The backend loads that file at startup; environment variables already set by the process take precedence. The key is never sent to the browser or written to audit records. `GROQ_MODEL` defaults to `openai/gpt-oss-120b` in the local `backend\.env` file and `llama-3.3-70b-versatile` when unset; `GROQ_TIMEOUT_SECONDS` defaults to `30`. If the provider is not configured or does not return a valid response with source-matching evidence, the review fails explicitly and is not recorded as successful.

Image evaluation uses a separate vision-capable adapter and `GROQ_VISION_MODEL` (defaults to `qwen/qwen3.8-27b`); it never assumes the text model can process images. Groq's vision API accepts base64 data URLs; the configured model supports JPEG and PNG in live inference tests. The vision request uses the model's documented no-reasoning mode and has an independent `GROQ_VISION_TIMEOUT_SECONDS` limit (default `60`). Primary image reviews continue to accept JPEG/PNG. Uploads verify SHA-256 integrity. Image feedback is tied to visible details; unverifiable properties such as materials, construction, or product specifications are rejected or marked not assessable.

New tenants receive separate versioned qualitative `v1` rubrics for text (clarity, goal alignment, and supporting evidence) and images (visual clarity, composition, and color/contrast). A Mekanic can create later versions through `POST /api/rubric/versions`, specifying `work_type` as `text` or `image`; `GET /api/rubric?work_type=image` retrieves the active image rubric. Rubric versions contain no numeric score or business weights. Reviews and revisions are available from Submission History; only successfully reviewed text or images can be finalized. Daily and monthly evaluation reports are available at `GET /api/reports/daily?date=YYYY-MM-DD` and `GET /api/reports/monthly?month=YYYY-MM`. Reports use UTC calendar boundaries, compare findings to the previous day or month, separate text and image results, and preserve rubric-version distinctions. Users see their own records; Admins see their authorized tenant, and Mekanics select an authorized tenant. OKF remains out of scope.

The workflow endpoints are under `/api/submissions/{id}` (`/review`, `/revisions`, `/workflow`, and `/finalize`). `/api/rubric` returns the active text rubric by default; Mekanic-only changes use `/api/rubric/versions`. Authenticated users can retrieve their tenant's Markdown references; Mekanic/Admin users can create, update, and delete references under `/api/references`. Backend clients with Mekanic or Admin authorization in the selected tenant can submit a multipart Markdown file and JSON metadata to `POST /api/reference-upload-requests`; the upload is always created as `pending` and recorded in the audit log. Global reference listing is Mekanic-only and read-only; reference create, upload-request, update, and delete operations require tenant scope and reject `scope=global`. Example from PowerShell, using a local Markdown file:

```powershell
curl.exe -X POST http://127.0.0.1:8000/api/reference-upload-requests `
  -H "Authorization: Bearer <access_token>" `
  -H "X-Tenant-ID: <tenant_id>" `
  -F 'metadata_json={"slug":"twin-birds-brand-guidelines","title":"Twin Birds Brand Guidelines","subrole":"all","category":"brand_guidelines","brand":"Twin Birds"}' `
  -F "file=@.\reference_inbox\twin-birds-brand-guidelines.md;type=text/markdown"
```

Run the command from `backend`. The upload endpoint checks the requester's manager authorization and tenant access, accepts only UTF-8 `.md` files up to 20 KB, forces `approval_status` to `pending`, and records the requester in the audit log. It is an API path only; the Reference Library UI remains available to Mekanic/Admin users.

#### User work subroles

Users can be assigned one or more work subroles: Copywriter, Influencer Reachout, Media Buying, Creative Generation, Creative Strategy, and Ad Analyst. Admins and Mekanics can manage work-subrole assignments from **User subroles** or through `GET /api/users` and `PUT /api/users/{user_id}/subroles`. Mekanics can also change an existing tenant member's account role among `user`, `admin`, and `mekanic` through **User subroles** or `PUT /api/users/{user_id}/role`; successful changes are audited, and the API prevents removing a tenant's last Mekanic. Only Mekanics can change account roles. Users choose one of their manager-assigned subroles when submitting text or image work; the review uses that subrole's rubric. Newly registered users start as `Unassigned` and must ask a Mekanic or Admin to assign a subrole before submitting work for review.

The active general rubric is specific to both work type (`text` or `image`) and subrole. A subrole with no configured rubric does not inherit another subrole's rubric; Mekanics must configure its rubric in **Rubric settings** before work assigned to it can be reviewed. The weighted Copywriting rubric is available only for the Copywriter subrole. Submitters do not select a work subrole: each submission is reviewed for every subrole assigned to its submitter. Mekanics can select both rubric values in **Rubric settings** or provide `subrole` and `work_type` to `GET /api/rubric` and `POST /api/rubric/versions`.

Reference entries remain Markdown. New entries default to one subrole in **Reference Library** and can instead be shared with all subroles; the scope can also be changed when editing an entry. Reviews search shared references plus entries for the relevant subrole. Existing references remain shared after migration. Daily and monthly reports can be filtered by subrole using the `subrole` query parameter.

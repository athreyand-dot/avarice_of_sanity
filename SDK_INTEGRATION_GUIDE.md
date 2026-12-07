# Kalai integration SDK

`@kalai/integration-sdk` version 0.3.0 is a TypeScript package for Node.js 22 or later. It exports ESM JavaScript and declarations and uses the built-in Node fetch implementation. The SDK ships without runtime dependencies and implements v1 intake, explicit guidance, and passive work events.

## Install locally

From the Kalai repository root, use the existing frontend TypeScript toolchain to build and pack the SDK.

```powershell
npm ci --prefix kalai-frontend
npm --prefix kalai-sdk run build
npm pack ./kalai-sdk
```

From the host application's project directory, install the resulting local package.

```powershell
npm install <path-to-kalai-repository>/kalai-sdk/kalai-integration-sdk-0.3.0.tgz
```

The archive is available at `kalai-sdk/kalai-integration-sdk-0.3.0.tgz` in this workspace. The package is private and intended for local distribution. Use it in a trusted Node service. The application credential belongs in that service's secret store.

## Register and authorize

1. A tenant Admin or authorized Mekanic creates an application under **External applications** and grants `work:ingest`. The equivalent endpoints are `POST /api/external-applications` and `PATCH /api/external-applications/{app_id}`.
2. The administrator issues a server credential from **Server credential** or `POST /api/external-applications/{app_id}/credentials`. Save the one-time result in the host's secret store.
3. An authorized administrator attests the host subject and creates the employee mapping through `POST /api/external-applications/{app_id}/mappings`. The request contains `subject` and the selected Kalai `user_id`.
4. The mapped employee signs in to Kalai. With their current employee bearer, they call `POST /api/integrations/delegations` with the assigned `application_id` and `mapping_id`. Include `artifact_id` if the operation needs an owned upload. The optional `X-Tenant-ID` selection belongs to this employee-authenticated endpoint. The delegation lasts at most five minutes and is limited by the current session and application credential.
5. Transfer only the delegation to the trusted host for that work operation. The host uses its application credential and supplies the delegation separately to the SDK for each call.

Optional administrator mappings bind an application operation to a published task via `PUT /api/external-applications/{app_id}/work-operations/{operation_id}` with `task_definition_id`. An authorized caller can instead provide the exact published task ID in the envelope. Kalai resolves the current task version, employee role, requirements, and authorized upstream context. No duplicate task database or organizational configuration is required in the host.

## Configure and call

Provide `KALAI_API_URL` as an origin such as `https://kalai.example.invalid`. Inject `KALAI_APPLICATION_CREDENTIAL` into the server process through its secret manager. The SDK also accepts trusted values via `new KalaiClient({ baseUrl, applicationCredential })`. HTTPS is required outside loopback. Redirects are rejected.

```ts
import { KalaiClient, KalaiError } from '@kalai/integration-sdk'

export async function submitDraft(delegation: string, draft: string) {
  const client = KalaiClient.fromEnvironment()
  try {
    return await client.ingest({
      work_id: 'campaign-17',
      work_revision: 'r1',
      operation_id: 'marketing',
      modality: 'text',
      content_text: draft,
      attributes: { audience: 'Existing customers' },
      idempotency_key: 'campaign-17-r1',
    }, { delegation })
  } catch (error) {
    if (error instanceof KalaiError) {
      return { error: error.category, status: error.status, hint: error.message }
    }
    throw error
  }
}
```

Applications can hold a shared `KalaiClient` for metrics and configuration. Employee delegation is supplied for one invocation and is never retained in the client.

| SDK method | Purpose |
|---|---|
| `new KalaiClient(options)` | Configure a trusted server origin and credential, with optional timeout and retry limits. |
| `KalaiClient.fromEnvironment(options?)` | Read the same configuration from the server's injected environment. |
| `ingest(work, { delegation })` | Validate and submit the v1 work envelope. |
| `ingestAdapted(adapter, hostWork, { delegation })` | Convert a host record through a typed `WorkAdapter<T>` and submit it. |
| `checkReadiness(work, ingestionId, options)` | Check configured prerequisites and current evidence with zero provider calls. Requires `readiness:validate`. |
| `requestGuidance(work, ingestionId, options)` | Request deterministic advisory with `guidance:advisory`. Pass `assistance: 'ai'` and grant `guidance:review` as well to allow evidence-verified AI assistance. |
| `metrics()` | Snapshot local request, attempt, retry, timeout, conflict, receipt reuse, duration, and readiness counters. |

`WorkAdapter<T>` implements `toWork(hostWork): WorkInput | Promise<WorkInput>`. It supplies work ID, revision, operation, content, contextual attributes, and any actual task or artifact association. The client adds version `"1"` and a correlation ID when omitted. Callers may supply their own correlation ID and stable retry key. Kalai continues to enforce all authorization, task selection, and evidence rules.

## Readiness, errors, and retries

`ingest` returns a typed receipt. Read its `readiness`, `issues`, `task_resolution`, `evidence`, and `upstream` fields. Missing prerequisites and clarification are successful receipt responses. Use `issues[].field` and `issues[].action` to present targeted follow-up. The receipt disposition is `created` or `reused`.

Store a stable external ID for each host work item. Use a new revision ID when material content changes. Retry equivalent data using the same work ID, revision, operation, and optional retry key. For example, `campaign-17` remains stable while source revisions move from `r1` to `r2`. A 409 revision conflict is surfaced as `KalaiError` and the SDK makes no changes to the submitted identifiers.

The default limit is three attempts, including the initial attempt, and a 15-second timeout per attempt covering headers and response body. The SDK retries network interruptions, timeouts, 429, and HTTP 500, 502, 503, and 504. It sends the same serialized body on every attempt. Local backoff starts at 250 ms and doubles up to 5 seconds. A valid `Retry-After` is honored when it fits within the configured maximum delay. A longer delay is returned to the host so it can decide when to resubmit. Authorization errors, validation failures, conflicts, and unsupported successful responses stop the retry loop.

`KalaiError` exposes a safe category, a static actionable message, an HTTP status when available, and a recognized server code when supplied. The 403 response intentionally groups insufficient scope, expired employee session, and invalid delegation or mapping. Check all of those conditions when recovering from an authorization error. Arbitrary response text and transport or adapter exception messages are excluded. Metrics are in memory and include no payloads, credentials, or identifiers. Provider calls are measured by the server rather than inferred by the SDK.

## Artifacts and synthetic host examples

Send text directly, within the existing 40,000-character and 256 KiB JSON limits. For Markdown, JPEG/JPG, or PNG, the employee uploads using the existing Kalai upload flow and binds the upload ID to their delegation. Set `artifact_id` in the envelope, using `text` for Markdown or `image` for JPEG/PNG. The existing upload size ceiling is 50 MiB, with the endpoint's text budget still applying to Markdown. The SDK neither reads local file paths nor uploads or fetches arbitrary URLs.

The repository contains sample adapters for campaign copy, manufacturing inspection, and accounting entries. They use the same client and v1 API while translating different host record shapes. From `kalai-sdk`, with host application credentials already configured per the steps above, run one example.

```powershell
$env:KALAI_API_URL = 'https://kalai.example.invalid'
$env:KALAI_OPERATION = 'expense_review'
$env:KALAI_WORK_ID = 'demo-expense-001'
$env:KALAI_WORK_REVISION = 'r1'
# Inject KALAI_APPLICATION_CREDENTIAL and KALAI_EMPLOYEE_DELEGATION securely for this process.
node examples/run.mjs accounting
```

Use `marketing` or `manufacturing` with the corresponding approved operation. For a direct task ID, set `KALAI_TASK_ID`. For an authorized manufacturing image, set `KALAI_ARTIFACT_ID` to the delegated upload ID. The harness displays readiness and targeted issues, or a sanitized error if authorization or validation fails.

When rotating an application credential, replace it in the server secret store and construct a new client. Obtain a new employee delegation linked to that credential. The previous credential is revoked immediately. Application disablement and mapping or session revocation take effect on subsequent requests. Valid bearer credentials and delegation can still be replayed until expiry or revocation.

## Verification commands

```powershell
npm --prefix kalai-sdk run typecheck
npm --prefix kalai-sdk run build
npm --prefix kalai-sdk test
python backend/scripts/export_integration_contract.py --check
python backend/scripts/run_phase64_sdk_acceptance.py
```

The SDK unit tests use mocked transport for serialization, faults, limits, and redaction. Host acceptance uses real SDK HTTP requests against a guarded disposable loopback backend with established synthetic fixtures. It covers representative mappings and authorization boundaries. [Exact results and acceptance matrix](./PHASE_6_VERIFICATION.md#phase-64-integration-sdk-and-application-adapters)

## Explicit guidance

Provide the same work envelope used for intake and its `receipt.ingestion_id`. Include the actively delegated content or artifact reference. `work:ingest` authorizes obtaining a receipt. Each guidance operation uses its own scope and a current employee delegation. Enable guidance scopes before the employee issues the delegation.

```ts
const receipt = await client.ingest(work, { delegation })
const result = await client.requestGuidance(work, receipt.ingestion_id, {
  delegation,
  guidanceId: hostActionId,
  observedContext: priorResult?.context_revision,
  assistance: 'ai',
})
if (isGuidanceCurrent(result, currentHostWork)) {
  renderGuidance(result)
}
```

Import `isGuidanceCurrent` from the SDK. It compares the host operation, work ID, and revision. A server response with `previous_context: 'stale'` supersedes the earlier response for the same receipt and guidance mode. A `409 stale_context` means context changed during the AI request. Discard that result and request guidance again explicitly with current work. A `409 revision_conflict` requires an intake receipt for the correct revision.

Use `findings` for recommendations and evidence locators and `clarification` for actions that need employee input. Evidence inventories give reference IDs and versions. The finding's category says whether its cited evidence semantically supports the finding. `unsupported_claim` means available evidence did not establish the claim. `uncertain` and `conflicting_evidence` call for verification. Provider status and call count describe the execution. Guidance has no approval or performance-history effect.

Deterministic operations use bounded SDK retries with the original serialized body and guidance ID. The SDK sends AI advisory once. On a timeout the server may still be running, and an equivalent in-flight request to the same worker returns `409 guidance_in_progress`. A new explicit request after completion can incur another provider call. The server retains no completed guidance response or cross-worker retry state.

Run the server-side demo with `node examples/run.mjs marketing ai-guidance`, `node examples/run.mjs manufacturing readiness`, or `node examples/run.mjs accounting guidance`. If an existing receipt is available, set `KALAI_INGESTION_ID` with matching demo work to skip intake. The optional synthetic values `KALAI_DEMO_COPY`, `KALAI_DEMO_GAUGE`, and `KALAI_DEMO_AMOUNT` select the sample content. `KALAI_OBSERVED_CONTEXT` and `KALAI_ACTIVE_REVISION` exercise stale guidance presentation. [Phase 6.5 verification](./PHASE_6_VERIFICATION.md#phase-65-external-contextual-guidance)

## Passive work events

Ask the tenant administrator to enable `guidance:passive` on the registration, and grant `guidance:passive-ai` when the host needs interpretive checkpoints. Obtain the employee's current delegation after any scope change. Keep the credential and event submission on the host server.

```ts
const result = await client.submitWorkEvent({
  event_id: savedEvent.id,
  sequence: savedEvent.sequence,
  kind: 'saved',
  ingestion_id: receipt.ingestion_id,
  work,
}, { delegation })
if (isPassiveResultCurrent(result, activeWork, latestSequence)) {
  updateFindings(result.findings, result.delivery)
}
```

Use a host sequence that increases across revisions of one work stream. Reuse the serialized event identity and sequence for a transport retry. Send `kind: 'checkpoint', assistance: 'ai'` only when the host knows the employee has reached a checkpoint that calls for interpretation. Send `kind: 'dismiss'` with `dismiss: [findingId]` to silence that finding for the current context. Mark resolved and superseded findings accordingly.

The SDK bounds network retries with the same event. A duplicate has no redisplay payload. A response with `retry: 'new_checkpoint'` is an instruction the host can consider at a later eligible checkpoint with current delegation and a fresh event ID and sequence. Clear visible guidance when the result is stale or the employee loses access. A 409 `event_conflict` indicates conflicting reuse of the current identity or sequence. A 409 `revision_conflict` indicates the work differs from its intake receipt. A 403 indicates the requested passive operation lacks current authorization.

If the original response was lost after its event completed, an equivalent retry confirms suppression and cannot recover the original prose. The employee can still request explicit guidance for the current revision through the separate explicit scopes.

## Phase 6 integrated use

The verified host supplies a trusted HTTPS server URL, a server-side application bearer, the employee's current Kalai delegation, and work and event identities. It sends the allowed work fields and content or an employee-bound upload. The host either supplies an existing published task identifier or uses an operation that a tenant administrator mapped to one. A host does not configure Kalai's departments, permissions, rubric, references or upstream context.

The repository exercises this flow through a Node host harness with three adapters and a separate synthetic browser interface that calls the SDK from Node. Application names and work IDs can overlap across distinct registrations and companies. The browser keeps delegated credentials in its trusted Node process. Synthetic acceptance uses the package built from this workspace. The independent package installation exercise remains skipped under the user's installation constraint. [Integrated results](./PHASE_6_VERIFICATION.md#phase-67-integrated-multi-application-acceptance)

Run `node examples/run.mjs manufacturing event` or select `marketing` or `accounting`. Supply `KALAI_EVENT_SEQUENCE` and the source revision or receipt. For the optional checkpoint use `KALAI_EVENT_KIND=checkpoint` and `KALAI_EVENT_ASSISTANCE=ai`. For a dismissal use `KALAI_EVENT_KIND=dismiss` and comma-separated IDs in `KALAI_DISMISS_FINDINGS`. Use `KALAI_ACTIVE_REVISION` or `KALAI_ACTIVE_SEQUENCE` to demonstrate a response reaching a host whose work has moved on. [Detailed orchestration policy and retention](./PHASE_6_ARCHITECTURE_PLAN.md#24-phase-66-passive-guidance)

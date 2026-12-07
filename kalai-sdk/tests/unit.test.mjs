import assert from 'node:assert/strict'
import { test } from 'node:test'
import { setTimeout as wait } from 'node:timers/promises'
import { isGuidanceCurrent, isPassiveResultCurrent, KalaiClient, KalaiError } from '@kalai/integration-sdk'

const credential = `kalai_app_${'0'.repeat(36)}.${'s'.repeat(43)}`
const delegation = 'kalai_delegate_synthetic.header.signature'
const work = { work_id: 'work-1', work_revision: 'r1', operation_id: 'review', modality: 'text', content_text: 'Synthetic draft' }
const client = (options = {}) => new KalaiClient({
  baseUrl: 'http://127.0.0.1:39172', applicationCredential: credential, retryDelayMs: 0, ...options,
})
const response = (value, status = 200, headers = {}) => Response.json(value, { status, headers })
const options = { delegation }

function receipt(body, idempotency = 'created') {
  return {
    ingestion_id: 'synthetic-receipt', work_id: body.work_id, work_revision: body.work_revision,
    operation_id: body.operation_id, correlation_id: body.correlation_id, validation: 'validated',
    readiness: 'missing_prerequisite', task_resolution: 'mapped', task_definition_id: null, task_version_id: null,
    issues: [{ state: 'missing_prerequisite', field: 'batch', action: 'Provide a batch.' }],
    evidence: [], upstream: [], idempotency,
  }
}

function category(expected) {
  return (error) => error instanceof KalaiError && error.category === expected
}

const ingestionId = 'cab58cd1-8af2-4368-9048-3ce35a3af8a4'

test('passive retries keep event sequence and filter stale results', async (t) => {
  const bodies = []
  t.mock.method(globalThis, 'fetch', async (url, request) => {
    assert.equal(url, 'http://127.0.0.1:39172/api/integrations/v1/work-events')
    bodies.push(request.body)
    if (bodies.length === 1) throw new TypeError('Lost response')
    const body = JSON.parse(request.body)
    return response({
      version: '1', event_id: body.event_id, sequence: body.sequence, ingestion_id: body.ingestion_id,
      work_id: body.work.work_id, work_revision: body.work.work_revision, operation_id: body.work.operation_id,
      correlation_id: body.work.correlation_id, status: 'suppressed', reason: 'duplicate', material_change: false,
      readiness: 'ready', ai_eligible: true, provider_calls: 0, provider_status: 'not_requested', delivery: 'silent',
      retry: 'none', findings: [], issues: [], clarification: [], context_revision: 'a'.repeat(64),
    })
  })
  const sdk = client()
  const result = await sdk.submitWorkEvent({
    event_id: 'checkpoint-3', sequence: 3, kind: 'checkpoint', assistance: 'ai', ingestion_id: ingestionId, work,
  }, options)
  assert.equal(new Set(bodies).size, 1)
  assert.equal(result.reason, 'duplicate')
  assert.equal(isPassiveResultCurrent(result, work, 3), true)
  assert.equal(isPassiveResultCurrent(result, work, 4), false)
  assert.equal(isPassiveResultCurrent({ ...result, status: 'stale' }, work, 3), false)
})

function guidance(body) {
  return {
    version: '1', guidance_id: body.guidance_id, ingestion_id: body.ingestion_id,
    work_id: body.work.work_id, work_revision: body.work.work_revision,
    operation_id: body.work.operation_id, correlation_id: body.work.correlation_id,
    mode: body.mode, assistance: body.assistance, readiness: 'missing_prerequisite', context_sufficient: false,
    task_resolution: 'mapped', task_definition_id: null, task_version_id: 10,
    context_revision: 'a'.repeat(64), context_changed_since_ingestion: true, previous_context: 'stale',
    issues: [], clarification: [{ state: 'missing_prerequisite', field: 'batch', action: 'Provide a batch.' }],
    findings: [{
      category: 'evidence_supported', field: null, requirement: 'claims',
      explanation: 'Check the claim.', recommendation: 'Use the approved wording.',
      semantic_support: 'supported',
      evidence: [{ reference_id: 3, version: 2, chunk_id: 16 }],
    }],
    responsibilities: ['Check supported claims'], completion_expectations: ['Use the approved product specification'],
    evidence: [{ reference_id: 3, version: 2 }], upstream: [], provider_status: 'not_requested',
    provider_calls: 0, persistence: 'none',
  }
}

test('guidance serializes one operation and validates structured findings and clarification', async (t) => {
  const bodies = []
  t.mock.method(globalThis, 'fetch', async (url, request) => {
    assert.equal(url, 'http://127.0.0.1:39172/api/integrations/v1/guidance')
    bodies.push(request.body)
    if (bodies.length === 1) throw new TypeError('Lost connection')
    const body = JSON.parse(request.body)
    assert.equal(body.guidance_id, 'host-request')
    assert.equal(body.observed_context, 'b'.repeat(64))
    assert.equal(body.mode, 'readiness')
    assert.equal(body.assistance, 'deterministic')
    return response(guidance(body))
  })
  const sdk = client()
  const result = await sdk.checkReadiness(work, ingestionId, {
    ...options, guidanceId: 'host-request', observedContext: 'b'.repeat(64),
  })
  assert.equal(new Set(bodies).size, 1)
  assert.equal(result.findings[0].evidence[0].chunk_id, 16)
  assert.equal(result.clarification[0].field, 'batch')
  assert.equal(result.previous_context, 'stale')
  assert.equal(isGuidanceCurrent(result, work), true)
  assert.equal(isGuidanceCurrent(result, { ...work, work_revision: 'r2' }), false)
})

test('explicit AI requests time out after one attempt without exposing credentials', async (t) => {
  const transport = t.mock.method(globalThis, 'fetch', async (_url, request) => {
    assert.equal(JSON.parse(request.body).assistance, 'ai')
    await wait(500, undefined, { signal: request.signal })
    throw new Error(credential)
  })
  const sdk = client({ timeoutMs: 5 })
  await assert.rejects(sdk.requestGuidance(work, ingestionId, { ...options, assistance: 'ai' }), (error) =>
    category('timeout')(error) && !error.stack.includes(credential) && !error.stack.includes(delegation))
  assert.equal(transport.mock.callCount(), 1)
})

test('guidance rejects mismatched identity and stops on scope and revision conflicts', async (t) => {
  const cases = [
    [200, 'unsupported_response', (body) => ({ ...guidance(body), work_revision: 'r2' })],
    [403, 'authorization', () => ({ error: 'authorization_denied', detail: delegation })],
    [409, 'conflict', () => ({ error: 'revision_conflict', detail: credential })],
  ]
  for (const [status, expected, payload] of cases) {
    const transport = t.mock.method(globalThis, 'fetch', async (_url, request) =>
      response(payload(JSON.parse(request.body)), status))
    await assert.rejects(client().requestGuidance(work, ingestionId, options), (error) =>
      category(expected)(error) && !error.stack.includes(credential) && !error.stack.includes(delegation))
    assert.equal(transport.mock.callCount(), 1)
    transport.mock.restore()
  }
})

test('serializes the generated v1 envelope and preserves detailed readiness', async (t) => {
  t.mock.method(globalThis, 'fetch', async (url, request) => {
    assert.equal(url, 'http://127.0.0.1:39172/api/integrations/v1/work')
    assert.equal(request.redirect, 'manual')
    assert.equal(request.headers.Authorization === `Bearer ${credential}`, true)
    assert.equal(request.headers['X-Kalai-Delegation'] === delegation, true)
    const body = JSON.parse(request.body)
    assert.equal(body.version, '1')
    assert.equal(body.work_revision, 'r1')
    assert.match(body.correlation_id, /^[0-9a-f-]{36}$/)
    return response(receipt(body), 201)
  })
  const sdk = client()
  const result = await sdk.ingest(work, options)
  assert.deepEqual(result.issues, [{ state: 'missing_prerequisite', field: 'batch', action: 'Provide a batch.' }])
  assert.equal(sdk.metrics().readiness.missing_prerequisite, 1)
  assert.equal(sdk.metrics().attempts, 1)
})

test('retries an unchanged serialized body and accepts the reused receipt', async (t) => {
  const bodies = []
  t.mock.method(globalThis, 'fetch', async (_url, request) => {
    bodies.push(request.body)
    if (bodies.length === 1) throw new TypeError('Synthetic network interruption')
    if (bodies.length === 2) return response({ error: 'rate_limited' }, 429, { 'Retry-After': '0' })
    return response(receipt(JSON.parse(request.body), 'reused'))
  })
  const sdk = client()
  const result = await sdk.ingest({ ...work, idempotency_key: 'retry-1' }, options)
  assert.equal(new Set(bodies).size, 1)
  assert.equal(JSON.parse(bodies[0]).idempotency_key, 'retry-1')
  assert.equal(result.idempotency, 'reused')
  assert.equal(sdk.metrics().retries, 2)
  assert.equal(sdk.metrics().receiptsReused, 1)
})

test('bounds network and server failures', async (t) => {
  const transport = t.mock.method(globalThis, 'fetch', async () => response({ error: 'storage_unavailable' }, 503))
  const sdk = client({ maxAttempts: 2 })
  await assert.rejects(sdk.ingest(work, options), category('service_unavailable'))
  assert.equal(transport.mock.callCount(), 2)
  assert.equal(sdk.metrics().failed, 1)
})

test('a broken successful response stream retries the same work', async (t) => {
  let first = true
  const transport = t.mock.method(globalThis, 'fetch', async (_url, request) => {
    if (first) {
      first = false
      return new Response(new ReadableStream({
        start(controller) { controller.error(new TypeError('Interrupted response')) },
      }), { status: 201, headers: { 'Content-Type': 'application/json' } })
    }
    return response(receipt(JSON.parse(request.body), 'reused'))
  })
  assert.equal((await client().ingest(work, options)).idempotency, 'reused')
  assert.equal(transport.mock.callCount(), 2)
})

test('stops when Retry-After is longer than the allowed delay', async (t) => {
  const transport = t.mock.method(globalThis, 'fetch', async () => response({ error: 'rate_limited' }, 429, { 'Retry-After': '60' }))
  await assert.rejects(client().ingest(work, options), (error) =>
    category('rate_limited')(error) && error.retryAfterMs === 60000)
  assert.equal(transport.mock.callCount(), 1)
})

test('timeouts abort attempts and are counted', async (t) => {
  const transport = t.mock.method(globalThis, 'fetch', async (_url, request) => {
    await wait(500, undefined, { signal: request.signal })
    throw new Error('Attempt should have aborted')
  })
  const sdk = client({ timeoutMs: 5, maxAttempts: 2 })
  await assert.rejects(sdk.ingest(work, options), category('timeout'))
  assert.equal(transport.mock.callCount(), 2)
  assert.equal(sdk.metrics().timeouts, 2)
})

test('does not retry authorization or change a conflicting revision', async (t) => {
  for (const [status, code, expected] of [
    [401, 'authentication_denied', 'authentication'],
    [403, 'authorization_denied', 'authorization'],
    [409, 'revision_conflict', 'conflict'],
  ]) {
    const mocked = t.mock.method(globalThis, 'fetch', async (_url, request) => {
      assert.equal(JSON.parse(request.body).work_revision, 'r1')
      return response({ error: code }, status)
    })
    const sdk = client()
    await assert.rejects(sdk.ingest(work, options), (error) => category(expected)(error) && error.serverCode === code)
    assert.equal(mocked.mock.callCount(), 1)
    if (status === 409) assert.equal(sdk.metrics().revisionConflicts, 1)
    mocked.mock.restore()
  }
})

test('rejects unsupported versions, content, authority claims, and malformed delegation before transport', async (t) => {
  const transport = t.mock.method(globalThis, 'fetch', async () => { throw new Error('Unexpected transport') })
  const sdk = client()
  await assert.rejects(sdk.ingest({ ...work, version: '2' }, options), category('unsupported_version'))
  await assert.rejects(sdk.ingest({ ...work, artifact_id: 'https://example.invalid/a' }, options), category('invalid_payload'))
  await assert.rejects(sdk.ingest({ ...work, tenant_id: 99 }, options), category('invalid_payload'))
  await assert.rejects(sdk.ingest({ ...work, attributes: new Date() }, options), category('invalid_payload'))
  await assert.rejects(sdk.ingest({ ...work, work_id: 'work-1\n' }, options), category('invalid_payload'))
  await assert.rejects(sdk.ingest(work, { delegation: 'invalid' }), category('invalid_delegation'))
  await assert.rejects(sdk.ingest(work, { delegation: delegation + '\n' }), category('invalid_delegation'))
  assert.equal(transport.mock.callCount(), 0)
  assert.equal(sdk.metrics().validationFailures, 7)
})

test('rejects malformed, unexpected, mismatched, and redirected receipts', async (t) => {
  const responses = [
    () => response({ readiness: 'ready' }, 201),
    () => new Response('{bad json}', { status: 201, headers: { 'content-type': 'application/json' } }),
    (body) => response({ ...receipt(body), diagnostic: 'foreign detail' }, 201),
    (body) => response({ ...receipt(body), work_revision: 'r2' }, 201),
    () => new Response(null, { status: 307, headers: { Location: 'https://example.invalid' } }),
  ]
  for (const build of responses) {
    const transport = t.mock.method(globalThis, 'fetch', async (_url, request) => build(JSON.parse(request.body)))
    await assert.rejects(client().ingest(work, options), category('unsupported_response'))
    assert.equal(transport.mock.callCount(), 1)
    transport.mock.restore()
  }
})

test('does not expose credentials or work in external errors, adapter errors, or metrics', async (t) => {
  t.mock.method(globalThis, 'fetch', async () => response({ error: credential, detail: delegation }, 403))
  const sdk = client()
  const redacted = (error) => {
    for (const value of [credential, delegation, work.content_text]) {
      assert.equal([error.stack, JSON.stringify(error), JSON.stringify(sdk.metrics()), JSON.stringify(sdk)]
        .some((reported) => reported.includes(value)), false)
    }
    return true
  }
  await assert.rejects(sdk.ingest(work, options), redacted)
  await assert.rejects(sdk.ingestAdapted({ toWork() { throw new Error(credential) } }, work, options), redacted)
})

test('validates trusted configuration and supports environment initialization', (t) => {
  for (const baseUrl of ['http://example.invalid', 'https://user@example.invalid', 'https://example.invalid?q=x', 'bad']) {
    assert.throws(() => client({ baseUrl }), category('invalid_configuration'))
  }
  assert.throws(() => client({ maxAttempts: 6 }), category('invalid_configuration'))
  assert.throws(() => client({ applicationCredential: 'malformed' }), category('invalid_configuration'))
  t.mock.property(process, 'env', {
    KALAI_API_URL: 'https://kalai.example.invalid',
    KALAI_APPLICATION_CREDENTIAL: credential,
  })
  assert.equal(KalaiClient.fromEnvironment() instanceof KalaiClient, true)
})

test('submitHostFeedback validates v1 host feedback contract and preserves replay', async (t) => {
  const seen = []
  t.mock.method(globalThis, 'fetch', async (url, init) => {
    seen.push({ url, body: JSON.parse(init.body) })
    return response({
      version: '1',
      feedback_id: '00000000-0000-4000-8000-000000000099',
      reused: seen.length > 1,
      kind: 'guidance_accepted',
      provider_calls: 0,
    })
  })
  const sdk = client()
  const payload = {
    guidance_event_id: 'evt-host-1',
    sequence: 1,
    ingestion_id: '11111111-1111-4111-8111-111111111111',
    work_id: 'host-work-1',
    work_revision: '1',
    operation_id: 'review',
    finding_id: 'a'.repeat(64),
    kind: 'guidance_accepted',
  }
  const first = await sdk.submitHostFeedback(payload, options)
  const second = await sdk.submitHostFeedback(payload, options)
  assert.equal(first.reused, false)
  assert.equal(second.reused, true)
  assert.equal(first.provider_calls, 0)
  assert.equal(seen[0].body.version, '1')
  await assert.rejects(sdk.submitHostFeedback({ ...payload, version: '2' }, options), category('unsupported_version'))
  await assert.rejects(sdk.submitHostFeedback({ ...payload, finding_id: 'not-a-sha256' }, options), category('invalid_payload'))
})

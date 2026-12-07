import assert from 'node:assert/strict'
import { spawnSync } from 'node:child_process'
import { readFileSync } from 'node:fs'
import { test } from 'node:test'
import { KalaiClient, KalaiError } from '@kalai/integration-sdk'
import { accountingAdapter, manufacturingAdapter, marketingAdapter } from '../examples/adapters.mjs'

const fixture = JSON.parse(readFileSync(0, 'utf8'))
const origin = new URL(fixture.baseUrl)
assert.equal(origin.hostname, '127.0.0.1')
const realFetch = globalThis.fetch
globalThis.fetch = (url, init) => {
  assert.equal(new URL(url).origin, origin.origin)
  return realFetch(url, { ...init, redirect: 'manual' })
}

const sdk = (identity) => new KalaiClient({
  baseUrl: origin.origin, applicationCredential: identity.credential, maxAttempts: 2, retryDelayMs: 0,
})
const proof = (identity) => ({ delegation: identity.delegation })
const draft = {
  work_id: 'sdk-shared', work_revision: 'r1', operation_id: 'marketing',
  modality: 'text', content_text: 'Synthetic sample', task_definition_id: fixture.marketingTask,
}
const isError = (category, status) => (error) =>
  error instanceof KalaiError && error.category === category && error.status === status

test('three host adapters reach actual readonly readiness in their own task scopes', async () => {
  const marketing = await sdk(fixture.marketing).ingestAdapted(marketingAdapter, {
    campaignRecord: 'sdk-shared', copyVersion: 'r1', operation: 'marketing',
    draft: 'Campaign for the new product', audience: 'Existing customers', objective: 'Introduce the product',
  }, proof(fixture.marketing))
  assert.equal(marketing.readiness, 'ready')
  assert.equal(marketing.task_resolution, 'mapped')
  assert.deepEqual(marketing.issues, [])
  assert.deepEqual(new Set(marketing.upstream.map((source) => source.reference_id)), new Set([
    fixture.accountingReference, fixture.manufacturingReference,
  ]))
  const manufacturing = await sdk(fixture.manufacturing).ingestAdapted(manufacturingAdapter, {
    inspectionId: 'sdk-shared', reportRevision: 'r1', operation: 'inspection', taskId: fixture.manufacturingTask,
    artifactId: fixture.artifactId, lot: 'LOT-21', stage: 'packaging',
  }, proof(fixture.manufacturing))
  assert.equal(manufacturing.readiness, 'ready')
  const accounting = {
    entryId: 'sdk-shared', amendment: 'r1', operation: 'expense_review', taskId: fixture.accountingTask,
    description: 'Monthly travel expense', period: '', category: 'travel',
  }
  const missing = await sdk(fixture.accounting).ingestAdapted(accountingAdapter, accounting, proof(fixture.accounting))
  assert.equal(missing.readiness, 'missing_prerequisite')
  assert.equal(missing.issues[0]?.field, 'reporting_period')
  const complete = await sdk(fixture.accounting).ingestAdapted(accountingAdapter, {
    ...accounting, amendment: 'r2', period: '2026-12',
  }, proof(fixture.accounting))
  assert.equal(complete.readiness, 'ready')
  assert.deepEqual(complete.issues, [])

  const demo = spawnSync(process.execPath, ['examples/run.mjs', 'accounting'], {
    encoding: 'utf8', timeout: 20000, windowsHide: true,
    env: {
      ...process.env,
      KALAI_API_URL: origin.origin, KALAI_APPLICATION_CREDENTIAL: fixture.accounting.credential,
      KALAI_EMPLOYEE_DELEGATION: fixture.accounting.delegation, KALAI_TASK_ID: fixture.accountingTask,
      KALAI_OPERATION: 'expense_review', KALAI_WORK_ID: 'sdk-demo-command', KALAI_WORK_REVISION: 'r1',
    },
  })
  assert.equal(demo.status, 0)
  assert.equal(JSON.parse(demo.stdout).readiness, 'ready')
  assert.equal([fixture.accounting.credential, fixture.accounting.delegation].some((value) =>
    (demo.stdout + demo.stderr).includes(value)), false)
})

test('a response lost after commit is recovered through a real equivalent HTTP retry', async (t) => {
  const transport = globalThis.fetch
  let firstId
  const bodies = []
  t.mock.method(globalThis, 'fetch', async (url, init) => {
    bodies.push(init.body)
    const response = await transport(url, init)
    if (bodies.length === 1) {
      assert.equal(response.status, 201)
      firstId = (await response.json()).ingestion_id
      throw new TypeError('Simulated loss of an already committed HTTP response')
    }
    return response
  })
  const client = sdk(fixture.marketing)
  const result = await client.ingest({ ...draft, work_id: 'sdk-retry', idempotency_key: 'retry-1' }, proof(fixture.marketing))
  assert.equal(result.idempotency, 'reused')
  assert.equal(result.ingestion_id, firstId)
  assert.equal(bodies[0], bodies[1])
  assert.equal(client.metrics().retries, 1)
})

test('concurrent ingestion shares a receipt and changed same-revision content stays a conflict', async () => {
  const work = { ...draft, work_id: 'sdk-concurrent' }
  const client = sdk(fixture.marketing)
  const results = await Promise.all([client.ingest(work, proof(fixture.marketing)), client.ingest(work, proof(fixture.marketing))])
  assert.equal(results[0].ingestion_id, results[1].ingestion_id)
  assert.deepEqual(results.map((item) => item.idempotency).sort(), ['created', 'reused'])
  await assert.rejects(client.ingest({ ...work, content_text: 'Revised content' }, proof(fixture.marketing)),
    (error) => isError('conflict', 409)(error) && error.serverCode === 'revision_conflict')
  assert.equal(client.metrics().attempts, 3)
})

test('server rejects revoked credentials, disabled apps, expired sessions and unverified employee authority', async () => {
  const key = fixture.marketing.credential
  const invalid = { ...fixture.marketing, credential: key.slice(0, -1) + (key.endsWith('A') ? 'B' : 'A') }
  for (const context of [invalid, fixture.revoked, fixture.disabled]) {
    await assert.rejects(sdk(context).ingest(draft, proof(context)), isError('authentication', 401))
  }
  for (const context of [fixture.scope, fixture.removed, fixture.expired]) {
    const client = sdk(context)
    await assert.rejects(client.ingest(draft, proof(context)), (error) =>
      isError('authorization', 403)(error) && /session/.test(error.message)
      && ![context.delegation, context.credential].some((value) => error.stack.includes(value)))
    assert.equal(client.metrics().attempts, 1)
  }
  const path = origin.origin + '/api/integrations/v1/work'
  const bearer = { Authorization: `Bearer ${fixture.marketing.credential}`, 'Content-Type': 'application/json' }
  assert.equal((await fetch(path, { method: 'POST', headers: bearer, body: '{}' })).status, 403)
  const delegated = { ...bearer, 'X-Kalai-Delegation': fixture.marketing.delegation }
  assert.equal((await fetch(path, { method: 'POST', headers: delegated, body: '{bad' })).status, 422)
  assert.equal((await fetch(path, {
    method: 'POST', headers: delegated, body: JSON.stringify({ ...draft, version: '1', role_id: 'admin' }),
  })).status, 422)
})

test('separate registrations and companies isolate host IDs, tasks and artifacts', async () => {
  const shared = { ...draft, work_id: 'sdk-isolation' }
  const first = await sdk(fixture.marketing).ingest(shared, proof(fixture.marketing))
  const second = await sdk(fixture.second).ingest(shared, proof(fixture.second))
  const third = await sdk(fixture.accounting).ingest({ ...shared, task_definition_id: fixture.accountingTask }, proof(fixture.accounting))
  assert.equal(new Set([first.ingestion_id, second.ingestion_id, third.ingestion_id]).size, 3)
  await assert.rejects(sdk(fixture.accounting).ingest(shared, proof(fixture.accounting)), isError('resource_unavailable', 404))
  await assert.rejects(sdk(fixture.marketing).ingest({
    work_id: 'sdk-foreign-artifact', work_revision: 'r1', operation_id: 'inspection', modality: 'image',
    task_definition_id: fixture.manufacturingTask, artifact_id: fixture.artifactId,
  }, proof(fixture.marketing)), isError('resource_unavailable', 404))
})

test('a prior receipt never restores revoked departmental evidence', async () => {
  const client = sdk(fixture.marketing)
  const request = { ...draft, work_id: 'sdk-revocation' }
  const before = await client.ingest(request, proof(fixture.marketing))
  const revoke = await fetch(origin.origin + `/api/references/${fixture.accountingReference}/department-grants/${fixture.grantId}`, {
    method: 'DELETE', headers: { Authorization: fixture.adminAuthorization, 'X-Tenant-ID': String(fixture.tenant) },
  })
  assert.equal(revoke.status, 200)
  const after = await client.ingest(request, proof(fixture.marketing))
  assert.equal(after.ingestion_id, before.ingestion_id)
  assert.equal(after.readiness, 'unauthorized_upstream_work')
  assert.deepEqual(after.upstream.map((source) => source.reference_id), [fixture.manufacturingReference])
  assert.ok(!after.evidence.some((source) => source.reference_id === fixture.accountingReference))
})

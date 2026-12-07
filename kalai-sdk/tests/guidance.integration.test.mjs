import assert from 'node:assert/strict'
import { spawnSync } from 'node:child_process'
import { readFileSync } from 'node:fs'
import { test } from 'node:test'
import { isGuidanceCurrent, KalaiClient, KalaiError } from '@kalai/integration-sdk'

const fixture = JSON.parse(readFileSync(0, 'utf8'))
const origin = new URL(fixture.baseUrl)
assert.equal(origin.hostname, '127.0.0.1')
const realFetch = globalThis.fetch
globalThis.fetch = (url, init) => {
  assert.equal(new URL(url).origin, origin.origin)
  return realFetch(url, { ...init, redirect: 'manual' })
}

function host(scenario, action, settings = {}) {
  const target = fixture.contexts[scenario]
  const invocation = spawnSync(process.execPath, ['examples/run.mjs', scenario, action], {
    encoding: 'utf8', timeout: 20000, windowsHide: true,
    env: {
      KALAI_API_URL: origin.origin, KALAI_APPLICATION_CREDENTIAL: target.credential,
      KALAI_EMPLOYEE_DELEGATION: target.delegation, KALAI_TASK_ID: target.task,
      KALAI_WORK_ID: 'guidance-demo', ...settings,
    },
  })
  assert.equal(invocation.status, 0, invocation.stderr)
  assert.ok(!invocation.stdout.includes(target.credential) && !invocation.stdout.includes(target.delegation))
  return JSON.parse(invocation.stdout)
}

test('marketing host displays evidence-backed findings and both upstream versions', () => {
  const guidance = host('marketing', 'ai-guidance', {
    KALAI_DEMO_COPY: 'The approved marketing campaign budget is 100 synthetic units.',
  })
  assert.equal(guidance.provider_status, 'completed')
  assert.equal(guidance.provider_calls, 2)
  assert.ok(guidance.findings.some((item) => item.category === 'evidence_supported' && item.evidence.length))
  assert.deepEqual(new Set(guidance.upstream.map((item) => item.reference_id)), new Set([fixture.budget, fixture.product]))
})

test('manufacturing and accounting hosts render configured findings and stale work', () => {
  const inspection = host('manufacturing', 'readiness', { KALAI_DEMO_GAUGE: '3' })
  assert.equal(inspection.provider_calls, 0)
  assert.equal(inspection.findings[0].field, 'gauge_reading')
  assert.equal(inspection.clarification[0].field, 'gauge_reading')
  const expense = host('accounting', 'guidance', { KALAI_DEMO_AMOUNT: '125' })
  assert.equal(expense.provider_calls, 0)
  assert.equal(expense.findings[0].field, 'amount')
  assert.deepEqual(expense.evidence, [{ reference_id: fixture.budget, version: 1 }])
  const stale = host('manufacturing', 'readiness', { KALAI_DEMO_GAUGE: '3', KALAI_ACTIVE_REVISION: 'r2' })
  assert.deepEqual(stale, { status: 'stale', work_revision: 'r1' })
})

test('actual transport validates receipt identity, scoped access, and revision conflicts', async () => {
  const target = fixture.contexts.marketing
  const client = new KalaiClient({ baseUrl: origin.origin, applicationCredential: target.credential })
  const options = { delegation: target.delegation, guidanceId: 'real-guidance' }
  const work = {
    work_id: 'sdk-guidance-retry', work_revision: 'r1', operation_id: 'campaign', modality: 'text',
    content_text: 'Synthetic work', task_definition_id: target.task,
  }
  const receipt = await client.ingest(work, options)
  const result = await client.requestGuidance(work, receipt.ingestion_id, options)
  assert.equal(result.guidance_id, 'real-guidance')
  assert.equal(result.provider_calls, 0)
  const repeated = await client.requestGuidance(work, receipt.ingestion_id, { ...options, observedContext: result.context_revision })
  assert.equal(repeated.previous_context, 'current')
  assert.equal(isGuidanceCurrent(result, { ...work, work_revision: 'r2' }), false)
  await assert.rejects(client.requestGuidance({ ...work, content_text: 'Changed' }, receipt.ingestion_id, options),
    (error) => error instanceof KalaiError && error.serverCode === 'revision_conflict')
  const other = fixture.contexts.accounting
  await assert.rejects(client.requestGuidance(work, receipt.ingestion_id, { delegation: other.delegation }),
    (error) => error instanceof KalaiError && error.category === 'authorization')
})

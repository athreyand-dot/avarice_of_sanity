import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'
import { performance } from 'node:perf_hooks'
import { test, after } from 'node:test'
import { setTimeout as wait } from 'node:timers/promises'
import { isPassiveResultCurrent, KalaiClient, KalaiError } from '@kalai/integration-sdk'
import { accountingAdapter, manufacturingAdapter, marketingAdapter } from '../examples/adapters.mjs'

const { origin, contexts, upstream, employeeLogout } = JSON.parse(readFileSync(0, 'utf8'))
assert.equal(new URL(origin).hostname, '127.0.0.1')
const fetchLocal = globalThis.fetch
globalThis.fetch = (url, init) => {
  assert.equal(new URL(url).origin, origin)
  return fetchLocal(url, { ...init, redirect: 'manual' })
}
const counts = {
  submitted: 0, accepted: 0, rejected: 0, duplicates: 0, deterministic: 0,
  aiEligible: 0, providerCalls: 0, budgetDenials: 0, findingsDelivered: 0,
  findingsSuppressed: 0, staleRejected: 0, clarifications: 0,
}
const started = performance.now()
after(() => console.log('Phase 6.7 Node fixture measurements ' + JSON.stringify({
  ...counts, elapsedMs: Math.round(performance.now() - started),
})))

function host(name) {
  const identity = contexts[name]
  const sdk = new KalaiClient({ baseUrl: origin, applicationCredential: identity.credential, maxAttempts: 1 })
  const options = { delegation: identity.delegation }
  return {
    ingest: (work) => sdk.ingest(work, options),
    explicit: (work, receipt) => sdk.requestGuidance(work, receipt, options),
    async event(work, receipt, sequence, extra = {}) {
      counts.submitted++
      try {
        const result = await sdk.submitWorkEvent({
          event_id: `overlap-event-${sequence}`, sequence, kind: 'saved', work, ingestion_id: receipt,
          ...extra,
        }, options)
        counts.accepted++
        counts.duplicates += Number(result.reason === 'duplicate')
        counts.deterministic += Number(extra.assistance !== 'ai' && result.status !== 'stale' && result.reason !== 'duplicate')
        counts.aiEligible += Number(result.ai_eligible)
        counts.providerCalls += result.provider_calls
        counts.budgetDenials += Number(result.reason === 'budget_exhausted')
        counts.findingsDelivered += result.findings.filter((entry) => entry.state === 'new').length
        counts.findingsSuppressed += result.findings.filter((entry) => ['applicable', 'dismissed'].includes(entry.state)).length
        counts.staleRejected += Number(result.status === 'stale')
        counts.clarifications += result.clarification.length
        return result
      } catch (error) {
        counts.rejected++
        throw error
      }
    },
  }
}

const marketing = (copyVersion, draft, objective = 'Inform the customer') => marketingAdapter.toWork({
  campaignRecord: 'overlap-work', copyVersion, operation: 'review', draft,
  audience: 'Synthetic customers', objective,
})
const checkpoint = { kind: 'checkpoint', assistance: 'ai' }
const status = (expected) => (error) => error instanceof KalaiError && error.status === expected

test('cross-functional Marketing host carries one employee through the full revision and dismissal lifecycle', async () => {
  const app = host('crossFunctional')
  const first = marketing('r1', 'Synthetic phase67 launch uses the approved budget and package availability.')
  const receipt = await app.ingest(first)
  assert.equal(receipt.task_resolution, 'mapped')
  assert.equal(receipt.readiness, 'ready')
  assert.deepEqual(new Set(receipt.upstream.map((source) => source.reference_id)), new Set(upstream))
  const saved = await app.event(first, receipt.ingestion_id, 1)
  assert.equal(saved.provider_calls, 0)
  assert.equal(saved.clarification.length, 0)
  const revised = marketing('r2', 'Synthetic phase67 revised copy uses the current budget and availability.')
  const revisedReceipt = await app.ingest(revised)
  const reviewed = await app.event(revised, revisedReceipt.ingestion_id, 2, checkpoint)
  const finding = reviewed.findings.find((item) => item.guidance?.semantic_support === 'supported')
  assert.ok(finding?.guidance.evidence.length)
  assert.equal(reviewed.provider_calls, 2)
  assert.equal(isPassiveResultCurrent(reviewed, revised, 2), true)
  assert.equal((await app.event(revised, revisedReceipt.ingestion_id, 2, checkpoint)).reason, 'duplicate')
  const dismissed = await app.event(revised, revisedReceipt.ingestion_id, 3, {
    kind: 'dismiss', dismiss: [finding.finding_id],
  })
  assert.equal(dismissed.findings[0].state, 'dismissed')
  assert.equal((await app.event({ ...revised, correlation_id: 'incidental' },
    revisedReceipt.ingestion_id, 4, checkpoint)).provider_calls, 0)
  await wait(1100)
  const later = marketing('r3', 'Synthetic phase67 claim requires 125 units of the campaign budget.')
  const laterReceipt = await app.ingest(later)
  assert.equal(isPassiveResultCurrent(reviewed, later, 2), false)
  const next = await app.event(later, laterReceipt.ingestion_id, 5, checkpoint)
  assert.ok(next.findings.some((item) => item.state === 'superseded'))
  assert.ok(next.findings.some((item) => item.guidance?.category === 'unsupported_claim'))
  assert.equal((await app.event(revised, revisedReceipt.ingestion_id, 6)).reason, 'obsolete_revision')
  const another = { ...later, work_id: 'budget-check' }
  const anotherReceipt = await app.ingest(another)
  assert.equal((await app.event(another, anotherReceipt.ingestion_id, 1, checkpoint)).reason, 'budget_exhausted')
  await assert.rejects(host('accounting').event(later, laterReceipt.ingestion_id, 7), status(404))
  assert.equal((await fetch(origin + '/api/auth/logout', {
    method: 'POST', headers: { Authorization: employeeLogout },
  })).status, 200)
  await assert.rejects(app.event(later, laterReceipt.ingestion_id, 7, checkpoint), status(403))
})

test('standalone Marketing receives targeted clarification and keeps explicit guidance independent', async () => {
  const app = host('marketing')
  const first = marketing('r1', 'Synthetic phase67 standalone copy.', '')
  const receipt = await app.ingest(first)
  const needsInput = await app.event(first, receipt.ingestion_id, 1)
  assert.equal(needsInput.clarification[0].field, 'campaign_objective')
  const revised = marketing('r2', 'Synthetic phase67 standalone copy with the objective supplied.')
  const revisedReceipt = await app.ingest(revised)
  const result = await app.event(revised, revisedReceipt.ingestion_id, 2, checkpoint)
  assert.equal(result.reason, 'ai_disabled')
  assert.equal(result.provider_calls, 0)
  assert.ok(result.findings.some((finding) => finding.state === 'resolved'))
  assert.equal((await app.explicit(revised, revisedReceipt.ingestion_id)).readiness, 'ready')
})

test('Manufacturing and Accounting use scoped published limits for the same host identifiers', async () => {
  for (const [name, adapter, incorrect, correct, field] of [
    ['manufacturing', (revision, value) => manufacturingAdapter.toWork({
      inspectionId: 'overlap-work', reportRevision: revision, operation: 'review',
      observations: 'Synthetic phase67 gauge record.', lot: '7', stage: 'inspection', gaugeReading: value,
    }), 3, 2.6, 'gauge_reading'],
    ['accounting', (revision, value) => accountingAdapter.toWork({
      entryId: 'overlap-work', amendment: revision, operation: 'review',
      description: 'Synthetic phase67 expense record.', period: '2026-12', category: 'travel', amount: value,
    }), 125, 90, 'amount'],
  ]) {
    const app = host(name)
    const first = adapter('r1', incorrect)
    const receipt = await app.ingest(first)
    const result = await app.event(first, receipt.ingestion_id, 1)
    assert.equal(result.findings[0].guidance.field, field)
    assert.equal(result.provider_calls, 0)
    const revised = adapter('r2', correct)
    const revisedReceipt = await app.ingest(revised)
    const fixed = await app.event(revised, revisedReceipt.ingestion_id, 2)
    assert.equal(fixed.findings[0].state, 'resolved')
    assert.equal(fixed.provider_calls, 0)
    await assert.rejects(app.event({ ...revised, content_text: 'Different stored revision content' },
      revisedReceipt.ingestion_id, 3), (error) => status(409)(error) && error.serverCode === 'revision_conflict')
  }
})

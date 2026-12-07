import assert from 'node:assert/strict'
import { spawnSync } from 'node:child_process'
import { readFileSync } from 'node:fs'
import { test } from 'node:test'

const fixture = JSON.parse(readFileSync(0, 'utf8'))
assert.equal(new URL(fixture.baseUrl).hostname, '127.0.0.1')

function event(context, sequence, settings = {}) {
  const identity = fixture.contexts[context]
  const invocation = spawnSync(process.execPath, ['examples/run.mjs', context, 'event'], {
    encoding: 'utf8', timeout: 30000, windowsHide: true,
    env: {
      KALAI_API_URL: fixture.baseUrl, KALAI_APPLICATION_CREDENTIAL: identity.credential,
      KALAI_EMPLOYEE_DELEGATION: identity.delegation, KALAI_TASK_ID: identity.task,
      KALAI_WORK_ID: 'passive-host', KALAI_EVENT_SEQUENCE: String(sequence), ...settings,
    },
  })
  assert.equal(invocation.status, 0, invocation.stderr)
  return JSON.parse(invocation.stdout)
}

test('marketing checkpoint uses AI once and suppresses duplicate and incidental events', () => {
  const settings = {
    KALAI_EVENT_KIND: 'checkpoint', KALAI_EVENT_ASSISTANCE: 'ai',
    KALAI_DEMO_COPY: 'The approved marketing campaign budget is 100 synthetic units.',
  }
  const first = event('marketing', 1, settings)
  assert.equal(first.provider_calls, 2)
  assert.ok(first.findings.some((item) => item.guidance?.evidence.length > 0))
  assert.equal(event('marketing', 1, settings).reason, 'duplicate')
  const unchanged = event('marketing', 2, settings)
  assert.equal(unchanged.reason, 'unchanged')
  assert.equal(unchanged.provider_calls, 0)
})

test('manufacturing and accounting edits update passive findings without inference', () => {
  for (const [context, setting, field, wrong, right] of [
    ['manufacturing', 'KALAI_DEMO_GAUGE', 'gauge_reading', '3', '2.6'],
    ['accounting', 'KALAI_DEMO_AMOUNT', 'amount', '125', '90'],
  ]) {
    const first = event(context, 1, { [setting]: wrong })
    assert.equal(first.provider_calls, 0)
    assert.equal(first.findings[0].guidance.field, field)
    const corrected = event(context, 2, { [setting]: right, KALAI_WORK_REVISION: 'r2' })
    assert.equal(corrected.findings[0].state, 'resolved')
    assert.equal(corrected.provider_calls, 0)
    assert.equal(event(context, 3, { [setting]: wrong }).status, 'stale')
  }
})

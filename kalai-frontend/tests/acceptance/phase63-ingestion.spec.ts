import { expect, test } from '@playwright/test'
import type { WorkInput } from '../../../kalai-sdk/dist/index.js'

const frontend = process.env.PHASE5A6_FRONTEND_URL as string
const api = process.env.PHASE5A6_API_URL as string
const guidance = process.env.KALAI_PHASE65_ONLY === '1'
const browserHost = process.env.KALAI_PHASE67_ONLY === '1'
const passive = browserHost || process.env.KALAI_PHASE66_ONLY === '1'

test(browserHost ? 'inspection host displays, dismisses and resolves real SDK findings' :
  passive ? 'admin enables passive events and the host sees findings resolve' : guidance ? 'admin grants guidance and mapped employee gets revision-bound advice'
  : 'mapped employee ingests work and sees current readiness on retry', async ({ page, request }) => {
  await page.route('**/*', async (route) => {
    const origin = new URL(route.request().url()).origin
    if (origin === frontend || origin === api) await route.continue()
    else await route.abort('blockedbyclient')
  })
  await page.goto('/login')
  await page.getByLabel('Email', { exact: true }).fill('phase55-admin@example.com')
  await page.getByLabel('Password', { exact: true }).fill('Phase55AcceptanceAdmin!2026')
  await page.getByRole('button', { name: 'Sign in', exact: true }).click()
  await page.getByRole('link', { name: 'External applications', exact: true }).click()
  await page.getByLabel('Application name').fill('Inspection workspace')
  await page.getByRole('button', { name: 'Register application' }).click()
  await page.getByLabel('Ingest work and check readiness').check()
  if (guidance) {
    await page.getByLabel('Check readiness', { exact: true }).check()
    await page.getByLabel('Request advisory guidance', { exact: true }).check()
    await expect(page.getByLabel('Allow AI-assisted advisory guidance', { exact: true })).not.toBeChecked()
  }
  if (passive) {
    await page.getByLabel('Enable passive guidance from host work events', { exact: true }).check()
    await expect(page.getByLabel('Allow AI-assisted passive guidance', { exact: true })).not.toBeChecked()
  }
  const saved = page.waitForResponse((response) => response.url().includes('/external-applications/') && response.request().method() === 'PATCH')
  await page.getByRole('button', { name: 'Save scopes' }).click()
  expect((await saved).status()).toBe(200)

  const appId = await page.getByLabel('Registered applications').inputValue()
  const token = await page.evaluate(() => localStorage.getItem('kalai_token') || '')
  const admin = { Authorization: `Bearer ${token}` }
  const me = await request.get(`${api}/api/me`, { headers: admin })
  expect(me.status()).toBe(200)
  const employee = await me.json() as { id: number, subroles: string[] }
  const app = `${api}/api/external-applications/${appId}`
  const credential = await request.post(`${app}/credentials`, { headers: admin, data: {} })
  expect(credential.status()).toBe(201)
  const key = (await credential.json() as { secret: string }).secret
  const mapping = await request.post(`${app}/mappings`, { headers: admin, data: { user_id: employee.id, subject: 'inspection-subject' } })
  expect(mapping.status()).toBe(201)
  const mappingId = (await mapping.json() as { id: string }).id
  const delegated = await request.post(`${api}/api/integrations/delegations`, {
    headers: admin, data: { application_id: appId, mapping_id: mappingId },
  })
  expect(delegated.status()).toBe(201)
  const delegation = (await delegated.json() as { delegation: string }).delegation
  const headers = { Authorization: `Bearer ${key}`, 'X-Kalai-Delegation': delegation }

  const definition = await request.post(`${api}/api/task-definitions`, { headers: admin, data: { key: 'inspection-work' } })
  expect(definition.status()).toBe(200)
  const taskId = (await definition.json() as { id: string }).id
  const task = `${api}/api/task-definitions/${taskId}`
  const version = await request.post(`${task}/versions`, { headers: admin, data: {
    name: 'Inspection record',
    professional_role_ids: employee.subroles,
    input_schema: [{ key: 'batch', label: 'Batch', type: 'short_text', required: true }],
  } })
  expect(version.status()).toBe(200)
  const versionId = (await version.json() as { id: number }).id
  expect((await request.post(`${task}/versions/${versionId}/publish`, { headers: admin })).status()).toBe(200)
  expect((await request.put(`${app}/work-operations/inspection`, {
    headers: admin, data: { task_definition_id: taskId },
  })).status()).toBe(200)

  if (browserHost) {
    // This synthetic host exposes one browser action. Its SDK and secrets stay in Node.
    const { isPassiveResultCurrent, KalaiClient } = await import('../../../kalai-sdk/dist/index.js')
    const sdk = new KalaiClient({ baseUrl: api, applicationCredential: key })
    let sequence = 0
    let revision = 0
    let lastBatch: string | undefined
    let findingId: string | undefined
    await page.exposeFunction('hostWorkAction', async (batch: string, dismiss: boolean) => {
      if (batch !== lastBatch) {
        revision++
        lastBatch = batch
      }
      const work: WorkInput = {
        work_id: 'browser-host-inspection', work_revision: `r${revision}`, operation_id: 'inspection',
        modality: 'text', content_text: 'Synthetic inspection report.', attributes: { batch },
      }
      const receipt = await sdk.ingest(work, { delegation })
      const result = await sdk.submitWorkEvent({
        event_id: `host-${++sequence}`, sequence, kind: dismiss ? 'dismiss' : 'saved',
        ingestion_id: receipt.ingestion_id, work, dismiss: dismiss && findingId ? [findingId] : undefined,
      }, { delegation })
      if (!isPassiveResultCurrent(result, work, sequence)) return { status: 'Stale', message: '', canDismiss: false }
      const fresh = result.findings.find((item) => item.state === 'new' && item.guidance)
      findingId = fresh?.finding_id ?? findingId
      const status = result.findings.some((item) => item.state === 'resolved') ? 'Resolved'
        : result.findings.some((item) => item.state === 'dismissed') ? 'Dismissed'
          : fresh ? 'Clarification needed' : 'Saved'
      return { status, message: fresh?.guidance?.recommendation ?? '', canDismiss: Boolean(fresh) }
    })
    await page.setContent(`
      <main>
        <h1>Inspection host</h1>
        <label for="host-batch">Batch number</label>
        <input id="host-batch">
        <button id="host-save">Save inspection</button>
        <button id="host-dismiss" hidden>Dismiss finding</button>
        <p id="host-status" role="status"></p>
        <p id="host-guidance"></p>
      </main>
      <script>
        const get = (id) => document.getElementById(id);
        async function send(dismiss) {
          get('host-save').disabled = true;
          get('host-dismiss').disabled = true;
          try {
            const result = await window.hostWorkAction(get('host-batch').value, dismiss);
            get('host-status').textContent = result.status;
            get('host-guidance').textContent = result.message;
            get('host-dismiss').hidden = !result.canDismiss;
          } finally {
            get('host-save').disabled = false;
            get('host-dismiss').disabled = false;
          }
        }
        get('host-save').onclick = () => send(false);
        get('host-dismiss').onclick = () => send(true);
      </script>`)
    await page.getByRole('button', { name: 'Save inspection' }).click()
    await expect(page.getByRole('status')).toHaveText('Clarification needed')
    await expect(page.getByText('Provide Batch.')).toBeVisible()
    await page.getByRole('button', { name: 'Dismiss finding' }).click()
    await expect(page.getByRole('status')).toHaveText('Dismissed')
    await expect(page.getByText('Provide Batch.')).toHaveCount(0)
    await page.getByRole('button', { name: 'Save inspection' }).click()
    await expect(page.getByRole('status')).toHaveText('Dismissed')
    await expect(page.getByRole('button', { name: 'Dismiss finding' })).toBeHidden()
    await page.getByLabel('Batch number').fill('LOT-17')
    await page.getByRole('button', { name: 'Save inspection' }).click()
    await expect(page.getByRole('status')).toHaveText('Resolved')
    return
  }

  const submit = (data: Record<string, unknown>, requestHeaders = headers) =>
    request.post(`${api}/api/integrations/v1/work`, { headers: requestHeaders, data })
  const body = {
    version: '1', work_id: 'inspection-11', work_revision: 'r1', operation_id: 'inspection',
    modality: 'text', content_text: 'Packaging seams were inspected.',
  }
  const missing = await submit(body)
  expect(missing.status()).toBe(201)
  const missingReceipt = await missing.json()
  expect(missingReceipt.issues[0].field).toBe('batch')
  const submitEvent = (work: Record<string, unknown>, ingestionId: string, sequence: number) =>
    request.post(`${api}/api/integrations/v1/work-events`, { headers, data: {
      version: '1', event_id: `browser-${sequence}`, sequence, kind: 'saved', work, ingestion_id: ingestionId,
    } })
  if (passive) {
    const initial = await submitEvent(body, missingReceipt.ingestion_id, 1)
    expect(initial.status()).toBe(200)
    const first = await initial.json()
    expect(first.findings[0].state).toBe('new')
    expect(first.provider_calls).toBe(0)
    expect((await (await submitEvent(body, missingReceipt.ingestion_id, 1)).json()).reason).toBe('duplicate')
  }
  const complete = { ...body, work_revision: 'r2', attributes: { batch: 'LOT-11' }, idempotency_key: 'retry-11' }
  const ready = await submit(complete)
  expect(ready.status()).toBe(201)
  const receipt = await ready.json()
  expect(receipt.readiness).toBe('ready')
  const retry = await submit(complete)
  expect(retry.status()).toBe(200)
  expect((await retry.json()).ingestion_id).toBe(receipt.ingestion_id)
  expect((await submit({ ...complete, content_text: 'changed' })).status()).toBe(409)
  expect((await submit(complete, { ...headers, ...{ 'X-Tenant-ID': '2' } })).status()).toBe(403)
  const advise = (work: Record<string, unknown>, ingestionId: string, extra = {}) =>
    request.post(`${api}/api/integrations/v1/guidance`, { headers, data: {
      version: '1', guidance_id: 'browser-guidance', ingestion_id: ingestionId,
      mode: 'advisory', work, ...extra,
    } })
  if (guidance) {
    const missingAdvice = await advise(body, missingReceipt.ingestion_id)
    expect(missingAdvice.status()).toBe(200)
    const feedback = await missingAdvice.json()
    expect(feedback.clarification[0].field).toBe('batch')
    expect(feedback.provider_calls).toBe(0)
    expect(feedback.persistence).toBe('none')
    const current = await advise(complete, receipt.ingestion_id, { mode: 'readiness' })
    expect(current.status()).toBe(200)
    expect((await current.json()).work_revision).toBe('r2')
    expect((await advise(complete, missingReceipt.ingestion_id)).status()).toBe(409)
    expect((await advise(complete, receipt.ingestion_id, { assistance: 'ai' })).status()).toBe(403)
  }
  if (passive) {
    const edited = await submitEvent(complete, receipt.ingestion_id, 2)
    expect(edited.status()).toBe(200)
    expect((await edited.json()).findings[0].state).toBe('resolved')
  }
  expect((await request.delete(`${app}/mappings/${mappingId}`, { headers: admin })).status()).toBe(204)
  expect((await submit(complete)).status()).toBe(403)
  if (guidance) expect((await advise(complete, receipt.ingestion_id)).status()).toBe(403)
  if (passive) expect((await submitEvent(complete, receipt.ingestion_id, 3)).status()).toBe(403)
})

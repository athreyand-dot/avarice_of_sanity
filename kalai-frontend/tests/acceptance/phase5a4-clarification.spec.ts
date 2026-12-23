import { test, expect, type Page } from '@playwright/test'
import { mkdir, writeFile } from 'node:fs/promises'
import path from 'node:path'

const frontendUrl = requiredEnv('PHASE5A4_FRONTEND_URL')
const apiUrl = requiredEnv('PHASE5A4_API_URL')
const resultFile = requiredEnv('PHASE5A4_RESULT_FILE')

function requiredEnv(key: string): string {
  const value = process.env[key]
  if (!value) throw new Error(`Missing required acceptance environment variable: ${key}`)
  return value
}

async function signIn(page: Page) {
  await page.goto(`${frontendUrl}/login`, { waitUntil: 'domcontentloaded' })
  await page.getByLabel('Email', { exact: true }).fill('phase55-admin@example.com')
  await page.getByLabel('Password', { exact: true }).fill('Phase55AcceptanceAdmin!2026')
  await page.getByRole('button', { name: 'Sign in', exact: true }).click()
  await page.waitForURL(/\/dashboard$/, { timeout: 15_000 })
}

async function createContextSession(page: Page, intendedUse: string, approvalText: string[], createNew = true) {
  await page.goto(`${frontendUrl}/onboarding`, { waitUntil: 'domcontentloaded' })
  if (createNew) {
    await page.getByRole('button', { name: 'New draft', exact: true }).click()
  }
  await page.getByLabel('Company identity', { exact: true }).fill('Phase 5A4 Browser Company')
  await page.getByLabel('Business description', { exact: true }).fill('An isolated synthetic quality organization.')
  await page.getByLabel('Intended use of Kalai', { exact: true }).fill(intendedUse)
  await page.getByLabel('Change summary', { exact: true }).fill('Phase 5A4 browser acceptance.')
  await page.getByRole('button', { name: 'Save partial context', exact: true }).click()
  const contextResponse = await page.waitForResponse((response) =>
    response.url().startsWith(apiUrl)
    && /^\/api\/onboarding\/sessions\/[^/]+\/context$/.test(new URL(response.url()).pathname)
    && response.request().method() === 'PUT'
  )
  const sessionId = new URL(contextResponse.url()).pathname.split('/')[4]
  await page.evaluate(async ({ apiUrl, sessionId, intendedUse }) => {
    const token = localStorage.getItem('kalai_token') || ''
    const tenantId = localStorage.getItem('kalai_tenant_id') || ''
    const headers = { 'Content-Type': 'application/json', Authorization: `Bearer ${token}`, 'X-Tenant-ID': tenantId }
    await fetch(`${apiUrl}/api/onboarding/sessions/${sessionId}/context`, {
      method: 'PUT',
      headers,
      body: JSON.stringify({
        change_summary: 'Approved evidence-supported browser context',
        context: {
          company_identity: 'Phase 5A4 Browser Company',
          business_description: 'An isolated synthetic quality organization.',
          intended_use: intendedUse,
          industry: 'Synthetic quality',
          existing_professional_functions: ['Quality Inspector'],
          common_work_types: ['packaging and stitching inspection'],
          expected_deliverables: ['inspection report'],
          approval_structure: [],
          available_knowledge_sources: [],
        },
      }),
    }).then(async (response) => {
      if (!response.ok) throw new Error(`Evidence context update failed: ${response.status}`)
    })
  }, { apiUrl, sessionId, intendedUse })
  await page.reload({ waitUntil: 'domcontentloaded' })
  const draftSelector = page.locator('select').filter({ has: page.locator(`option[value="${sessionId}"]`) })
  await draftSelector.selectOption(sessionId)
  const analysisResponse = page.waitForResponse((response) =>
    response.url().startsWith(apiUrl)
    && /clarification\/analyze$/.test(new URL(response.url()).pathname)
  )
  await page.getByRole('button', { name: 'Analyze gaps', exact: true }).click()
  await page.getByRole('button', { name: 'Confirm & Run', exact: true }).click()
  await analysisResponse
  const generationResponse = page.waitForResponse((response) =>
    response.url().startsWith(apiUrl)
    && /clarification\/generate$/.test(new URL(response.url()).pathname)
  )
  await page.getByRole('button', { name: 'Generate clarification round', exact: true }).click()
  await page.getByRole('button', { name: 'Confirm & Run', exact: true }).click()
  await generationResponse
  await page.waitForTimeout(500)
  return { sessionId, approvalText }
}

test('Phase 5A4 zero-question and targeted-answer browser acceptance', async ({ browser }) => {
  const context = await browser.newContext({ viewport: { width: 1440, height: 1000 } })
  const page = await context.newPage()
  const failures: string[] = []

  try {
    await context.route('**/*', async (route) => {
      const url = route.request().url()
      const origin = new URL(url).origin
      if (url.startsWith('data:') || origin === new URL(frontendUrl).origin || origin === new URL(apiUrl).origin) {
        await route.continue()
      } else {
        failures.push(`blocked external request: ${url}`)
        await route.abort('blockedbyclient')
      }
    })
    await signIn(page)
    const zeroSession = await createContextSession(page, 'Inspect packaging and stitching against the approved tenant quality standard.', [])

    await expect(page.getByText('Context sufficiency:', { exact: false })).toBeVisible()
    const questionRegion = page.getByRole('region', { name: 'Clarification questions' })
    await expect(questionRegion).toHaveCount(0)

    const approvalSession = await page.evaluate(async ({ apiUrl, sessionId }) => {
      const token = localStorage.getItem('kalai_token') || ''
      const tenantId = localStorage.getItem('kalai_tenant_id') || ''
      const headers = { 'Content-Type': 'application/json', Authorization: `Bearer ${token}`, 'X-Tenant-ID': tenantId }
      await fetch(`${apiUrl}/api/onboarding/sessions/${sessionId}/context`, {
        method: 'PUT',
        headers,
        body: JSON.stringify({
          change_summary: 'Approval-sensitive browser case',
          context: {
            company_identity: 'Phase 5A4 Browser Company',
            business_description: 'An isolated synthetic quality organization.',
            intended_use: 'Authorize the final synthetic quality budget.',
            industry: 'Synthetic quality',
            existing_professional_functions: [],
            common_work_types: ['quality budget approval'],
            expected_deliverables: ['approved budget'],
            approval_structure: [],
            available_knowledge_sources: [],
          },
        }),
      }).then(async (response) => {
        if (!response.ok) throw new Error(`Context update failed: ${response.status}`)
      })
      await fetch(`${apiUrl}/api/onboarding/sessions/${sessionId}/clarification/analyze`, {
        method: 'POST',
        headers,
      })
      const generate = await fetch(`${apiUrl}/api/onboarding/sessions/${sessionId}/clarification/generate`, {
        method: 'POST',
        headers,
        body: JSON.stringify({}),
      })
      if (!generate.ok) throw new Error(`Generate failed: ${generate.status}`)
      return { sessionId }
    }, { apiUrl, sessionId: zeroSession.sessionId })
    await page.goto(`${frontendUrl}/onboarding`, { waitUntil: 'domcontentloaded' })
    await page.waitForTimeout(750)
    const questionText = page.getByRole('region', { name: 'Clarification questions' }).locator('.content-panel').first()
    await expect(questionText).toBeVisible({ timeout: 10_000 })
    const questionContent = await questionText.textContent()
    expect(questionContent?.toLowerCase()).toMatch(/approv|authori/)

    const answer = questionText.getByLabel('Answer')
    await answer.fill('Quality Director')
    await questionText.getByRole('button', { name: 'Save answer', exact: true }).click()
    await page.waitForResponse((response) =>
      response.url().startsWith(apiUrl)
      && /clarification\/questions\/[^/]+\/answer$/.test(new URL(response.url()).pathname)
    )
    await page.reload({ waitUntil: 'domcontentloaded' })
    await page.goto(`${frontendUrl}/onboarding`, { waitUntil: 'domcontentloaded' })
    await expect(page.getByText(approvalSession.sessionId, { exact: false })).toHaveCount(0)
    await expect(page.getByRole('region', { name: 'Clarification questions' }).locator('.content-panel')).toHaveCount(0)
  } finally {
    await context.close()
  }

  await mkdir(path.dirname(resultFile), { recursive: true })
  await writeFile(resultFile, JSON.stringify({
    phase: '5A.4',
    caseA: 'zero unnecessary structural questions',
    caseB: 'one approval question answered and reused after reload',
    externalRequestsBlocked: failures.length,
  }, null, 2))
})

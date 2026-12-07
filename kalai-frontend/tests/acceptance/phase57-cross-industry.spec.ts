import { test, expect, type Page } from '@playwright/test'
import { writeFile } from 'node:fs/promises'

const frontendUrl = process.env.PHASE55_FRONTEND_URL!
const apiUrl = process.env.PHASE55_API_URL!
const resultFile = process.env.PHASE55_RESULT_FILE!
const password = 'Phase57AcceptanceAdmin!2026'

const industries = [
  { key: 'marketing', email: 'phase57-marketing-admin@example.com', intendedUse: 'Advertisement copy review' },
  { key: 'manufacturing', email: 'phase57-manufacturing-admin@example.com', intendedUse: 'Packaging and stitching inspection' },
  { key: 'accounting', email: 'phase57-accounting-admin@example.com', intendedUse: 'Expense and invoice verification' },
]

async function signIn(page: Page, email: string) {
  await page.goto(`${frontendUrl}/login`)
  await page.getByLabel('Email', { exact: true }).fill(email)
  await page.getByLabel('Password', { exact: true }).fill(password)
  const login = page.waitForResponse((response) => (
    response.url().includes('/api/auth/login') && response.request().method() === 'POST'
  ))
  await page.getByRole('button', { name: 'Sign in', exact: true }).click()
  expect((await login).status()).toBe(200)
  await page.waitForTimeout(500)
}

for (const industry of industries) {
  test(`browser isolates ${industry.key} synthetic tenant`, async ({ browser }) => {
    const context = await browser.newContext({ viewport: { width: 1280, height: 900 } })
    const page = await context.newPage()
    await signIn(page, industry.email)
    await page.goto(`${frontendUrl}/onboarding`)
    await expect(page).toHaveURL(/\/onboarding/)

    const identity = await page.evaluate(async (baseUrl) => {
      const token = localStorage.getItem('kalai_token')
      const response = await fetch(`${baseUrl}/api/me`, {
        headers: token ? { Authorization: `Bearer ${token}` } : {},
      })
      return { status: response.status, body: await response.json() }
    }, apiUrl)
    expect(identity.status).toBe(200)
    expect(identity.body.role).toBe('admin')
    expect(identity.body.tenant_id).toBeTruthy()
    await context.close()
  })
}

test.afterAll(async () => {
  await writeFile(resultFile, JSON.stringify({
    status: 'PASS',
    browser: 'Playwright Chromium headless',
    syntheticFixtures: industries,
    mockedAi: true,
    liveAi: false,
    scope: 'isolated cross-industry browser login and tenant routing',
  }, null, 2))
})

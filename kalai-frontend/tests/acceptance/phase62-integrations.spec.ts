import { expect, test } from '@playwright/test'

const frontend = process.env.PHASE5A6_FRONTEND_URL as string
const api = process.env.PHASE5A6_API_URL as string

test('administrator manages application scopes and receives each credential once', async ({ page, request }) => {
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
  await page.getByLabel('Application name').fill('Independent workspace')
  await page.getByRole('button', { name: 'Register application' }).click()
  const list = page.getByLabel('Registered applications')
  await expect(page.getByText('Application ID')).toBeVisible()
  const applicationId = await list.inputValue()

  const issue = page.getByRole('button', { name: 'Issue credential' })
  await issue.click()
  await expect(page.getByText('Save this secret now. Kalai only shows it at issuance.')).toBeVisible()
  const secretField = page.getByLabel('Issued secret', { exact: true })
  const first = await secretField.inputValue()
  expect(first.startsWith('kalai_app_')).toBe(true)
  const credentials = (secret: string) => ({ Authorization: `Bearer ${secret}` })
  expect((await request.get(`${api}/api/integrations/capabilities`, { headers: credentials(first) })).status()).toBe(403)
  await page.getByLabel('Inspect application capabilities').check()
  const scopeSaved = page.waitForResponse((response) => response.url().endsWith(applicationId) && response.request().method() === 'PATCH')
  await page.getByRole('button', { name: 'Save scopes' }).click()
  expect((await scopeSaved).status()).toBe(200)
  expect((await request.get(`${api}/api/integrations/capabilities`, { headers: credentials(first) })).status()).toBe(200)

  await page.reload()
  await list.selectOption(applicationId)
  await expect(page.getByRole('list', { name: 'Credential history' })).toBeVisible()
  await expect(secretField).toHaveCount(0)
  const hasSecretOutsideIssuer = await page.evaluate(async ({ api, applicationId }) => {
    const token = localStorage.getItem('kalai_token') || ''
    const response = await fetch(`${api}/api/external-applications/${applicationId}/credentials`, {
      headers: { Authorization: `Bearer ${token}` },
    })
    const records = await response.json() as Record<string, unknown>[]
    return !response.ok || records.some((row) => 'secret' in row || 'secret_digest' in row)
  }, { api, applicationId })
  expect(hasSecretOutsideIssuer).toBe(false)

  await page.getByRole('button', { name: 'Rotate credential' }).click()
  await expect(secretField).toBeVisible()
  const rotated = await secretField.inputValue()
  expect(rotated.startsWith('kalai_app_') && rotated !== first).toBe(true)
  expect((await request.get(`${api}/api/integrations/capabilities`, { headers: credentials(first) })).status()).toBe(401)
  await page.getByRole('button', { name: 'Disable application' }).click()
  await expect(page.getByRole('button', { name: 'Enable application' })).toBeVisible()
  await expect(secretField).toHaveCount(0)
  expect((await request.get(`${api}/api/integrations/capabilities`, { headers: credentials(rotated) })).status()).toBe(401)

  const foreignLogin = await request.post(`${api}/api/auth/login`, {
    data: { email: 'phase57-marketing-admin@example.com', password: 'Phase57AcceptanceAdmin!2026' },
  })
  expect(foreignLogin.status()).toBe(200)
  const foreign = await foreignLogin.json() as { access_token: string }
  const anotherTenant = await request.get(`${api}/api/external-applications/${applicationId}`, {
    headers: credentials(foreign.access_token),
  })
  expect(anotherTenant.status()).toBe(404)
  expect((await request.get(`${api}/api/external-applications`)).status()).toBe(401)
})

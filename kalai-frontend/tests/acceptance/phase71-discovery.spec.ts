import { expect, test } from '@playwright/test'

const api = process.env.PHASE5A6_API_URL as string
const frontend = process.env.PHASE5A6_FRONTEND_URL as string

test('administrator authorizes and runs bounded configuration discovery', async ({ page }) => {
  await page.route('**/*', async (route) => {
    const origin = new URL(route.request().url()).origin
    if (origin === frontend || origin === api) await route.continue()
    else await route.abort('blockedbyclient')
  })
  await page.goto('/login')
  await page.getByLabel('Email', { exact: true }).fill('phase55-admin@example.com')
  await page.getByLabel('Password', { exact: true }).fill('Phase55AcceptanceAdmin!2026')
  await page.getByRole('button', { name: 'Sign in', exact: true }).click()
  await page.getByRole('link', { name: 'Workflow evidence', exact: true }).click()
  await expect(page.getByRole('button', { name: 'Run discovery' })).toBeDisabled()
  await page.getByLabel('Enable discovery', { exact: true }).check()
  await page.getByLabel('Professional roles', { exact: true }).check()
  await page.getByLabel('Published tasks', { exact: true }).check()
  await expect(page.getByLabel('Include separately authorized submitted-work metadata')).not.toBeChecked()
  await page.getByRole('button', { name: 'Save discovery policy' }).click()
  await expect(page.getByText('Discovery policy saved.')).toBeVisible()

  const batch = async (label: string) => {
    const response = page.waitForResponse((item) => item.url().endsWith('/discovery/run'))
    await page.getByRole('button', { name: label }).click()
    const result = await response
    expect(result.ok()).toBe(true)
    const contents = await result.json()
    expect(contents.provider_invocations).toBe(0)
    return contents.complete as boolean
  }
  let complete = await batch('Run discovery')
  for (let pageNumber = 0; !complete && pageNumber < 10; pageNumber += 1) {
    complete = await batch('Continue discovery')
  }
  expect(complete).toBe(true)
  await expect(page.getByText('Discovery pass complete.', { exact: false })).toBeVisible()
  await page.getByRole('button', { name: 'View current observations' }).click()
  await expect(page.locator('summary').first()).toBeVisible()
  await page.locator('summary').first().click()
  await expect(page.getByText('capture policy 1', { exact: false }).first()).toBeVisible()
  await page.getByRole('link', { name: 'Discovery notice', exact: true }).click()
  await expect(page.getByText('Your work metadata is outside the current discovery enrollment.')).toBeVisible()
})

test('authorized administrator sees recurrence, workflow provenance and deterministic advice', async ({ page }) => {
  await page.route('**/*', async (route) => {
    const origin = new URL(route.request().url()).origin
    if (origin === frontend || origin === api) await route.continue()
    else await route.abort('blockedbyclient')
  })
  await page.goto('/login')
  await page.getByLabel('Email', { exact: true }).fill('phase55-admin@example.com')
  await page.getByLabel('Password', { exact: true }).fill('Phase55AcceptanceAdmin!2026')
  await page.getByRole('button', { name: 'Sign in', exact: true }).click()
  await page.getByRole('link', { name: 'Workflow evidence', exact: true }).click()
  await page.getByLabel('Enable discovery', { exact: true }).check()
  await page.getByLabel('Published tasks', { exact: true }).check()
  await page.getByLabel('Include separately authorized submitted-work metadata').check()
  await page.getByLabel('Enrolled employee IDs').fill('1')
  await page.getByLabel('Delivered notice version').fill('synthetic-context-v1')
  await page.getByLabel('Approved retention in days').fill('7')
  await page.getByLabel('Each listed employee received the notice').check()
  await page.getByLabel('Enable administrator advisory checks').check()
  await page.getByRole('button', { name: 'Save discovery policy' }).click()
  await expect(page.getByText('Discovery policy saved.')).toBeVisible()
  for (let batch = 0; batch < 10; batch += 1) {
    const responsePromise = page.waitForResponse((item) => item.url().endsWith('/discovery/run'))
    await page.getByRole('button', { name: batch ? 'Continue discovery' : 'Run discovery' }).click()
    const result = await responsePromise
    expect(result.ok()).toBe(true)
    if ((await result.json()).complete) break
  }
  await expect(page.getByText('Discovery pass complete.', { exact: false })).toBeVisible()
  await page.getByRole('button', { name: 'View current observations' }).click()
  await page.locator('summary').filter({ hasText: 'submitted_work/' }).first().click()
  await page.getByRole('button', { name: 'Assess recurrence' }).click()
  await expect(page.getByText('2 distinct submissions')).toBeVisible()
  await page.getByRole('button', { name: 'Inspect work context' }).click()
  await expect(page.getByRole('heading', { name: 'Work context · explicit' })).toBeVisible()
  await page.getByText('Candidate workflow', { exact: true }).click()
  await expect(page.getByText('declared input note (optional)', { exact: true })).toBeVisible()
  await page.getByRole('button', { name: 'Check advisory readiness' }).click()
  await expect(page.getByText(/Advisory readiness/)).toBeVisible()

  const source = JSON.parse(await page.locator('details').filter({ hasText: 'submitted_work/' }).first()
    .locator('pre').first().textContent() ?? '{}') as { submission_id: number; revision_id?: number }
  await page.getByRole('link', { name: 'Feedback and learning', exact: true }).click()
  await expect(page.getByRole('button', { name: 'Load feedback', exact: true })).toBeDisabled()
  await page.getByLabel('Enable feedback processing').check()
  await page.getByLabel('Delivered notice version').fill('synthetic-learning-v1')
  await page.getByLabel('Confirm the feedback notice was delivered').check()
  await page.getByLabel('Retention days', { exact: true }).fill('7')
  await page.getByLabel('Minimum independent work cases').fill('2')
  await page.getByLabel('Minimum independent holdout cases').fill('2')
  await page.getByRole('button', { name: 'Save policy', exact: true }).click()
  await expect(page.getByText('Learning policy saved.')).toBeVisible()
  await page.getByLabel('Feedback type').selectOption('employee_correction')
  await page.getByLabel('Submission ID').fill(String(source.submission_id))
  if (source.revision_id) await page.getByLabel('Current revision ID').fill(String(source.revision_id))
  await page.getByRole('button', { name: 'Record feedback', exact: true }).click()
  await expect(page.getByText('Feedback recorded for review.')).toBeVisible()
  await page.getByRole('button', { name: 'Load feedback', exact: true }).click()
  await expect(page.getByText(/Work correction for submission/)).toBeVisible()
  await page.getByRole('button', { name: 'Remove my last recorded feedback', exact: true }).click()
  await expect(page.getByText('Your feedback was removed.')).toBeVisible()
  await page.getByRole('button', { name: 'Load feedback', exact: true }).click()
  await expect(page.getByText(/Work correction for submission/)).toHaveCount(0)
})

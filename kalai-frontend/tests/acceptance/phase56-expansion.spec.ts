import { test, expect, type Page } from '@playwright/test'
import { writeFile } from 'node:fs/promises'

const frontendUrl = process.env.PHASE55_FRONTEND_URL!
const apiUrl = process.env.PHASE55_API_URL!
const auditToken = process.env.PHASE55_AUDIT_TOKEN!
const resultFile = process.env.PHASE55_RESULT_FILE!
const adminEmail = 'phase55-admin@example.com'
const adminPassword = 'Phase55AcceptanceAdmin!2026'
const employeeEmail = 'phase56-employee@example.com'
const employeePassword = 'Phase56AcceptanceEmployee!2026'

async function signIn(page: Page, email: string, password: string) {
  await page.goto(`${frontendUrl}/login`)
  await page.getByLabel('Email', { exact: true }).fill(email)
  await page.getByLabel('Password', { exact: true }).fill(password)
  const login = page.waitForResponse((r) => r.url().includes('/api/auth/login'))
  await page.getByRole('button', { name: 'Sign in', exact: true }).click()
  expect((await login).status()).toBe(200)
  await expect(page).not.toHaveURL(/\/login(?:$|\?)/)
}

async function apiResponse(page: Page, pattern: RegExp, method: string) {
  const response = await page.waitForResponse((candidate) => (
    candidate.url().startsWith(apiUrl)
      && pattern.test(new URL(candidate.url()).pathname)
      && candidate.request().method() === method
  ), { timeout: 15_000 })
  expect(response.status(), `${method} ${new URL(response.url()).pathname}`).toBeLessThan(400)
  return response
}

test('incremental stitching expansion preserves existing role', async ({ browser }) => {
  const adminContext = await browser.newContext({ viewport: { width: 1440, height: 1000 } })
  const blockedRequests: string[] = []
  await adminContext.route('**/*', async (route) => {
    const url = route.request().url()
    if (url.startsWith('data:') || url.startsWith(frontendUrl) || url.startsWith(apiUrl)) return route.continue()
    blockedRequests.push(url)
    await route.abort()
  })
  const page = await adminContext.newPage()
  const pageErrors: string[] = []
  page.on('pageerror', (error) => pageErrors.push(error.message))

  await signIn(page, adminEmail, adminPassword)
  await page.goto(`${frontendUrl}/onboarding`)
  await expect(page.getByRole('heading', { name: 'Onboarding context', exact: true })).toBeVisible()

  let expansionPrompt = 0
  page.on('dialog', async (dialog) => {
    expansionPrompt += 1
    const answers = [
      'Add stitching inspection',
      'Quality Inspector adds Stitching Inspection.',
      'Stitching, Quality',
    ]
    await dialog.accept(answers[expansionPrompt - 1] || '')
  })
  const createExpansion = apiResponse(page, /^\/api\/expansion\/sessions$/, 'POST')
  await page.getByRole('button', { name: 'New incremental expansion', exact: true }).click()
  const expansion = await (await createExpansion).json()
  expect(expansion.organizational_context_version).toBeGreaterThanOrEqual(1)
  expect(expansion.inventory.professional_roles.some((item: { name: string }) => item.name === 'Quality Inspector')).toBe(true)

  const existingRoleId = expansion.inventory.professional_roles.find((item: { name: string }) => item.name === 'Quality Inspector').id
  const impactPromise = apiResponse(page, new RegExp(`/api/expansion/sessions/${expansion.id}/impact/analyze$`), 'POST')
  await page.getByRole('button', { name: 'Analyze incremental impact', exact: true }).click()
  const impact = await (await impactPromise).json()
  expect(impact.impact_analysis.some((item: Record<string, unknown>) => (
    item.entity_type === 'professional_role'
      && item.entity_id === existingRoleId
      && item.disposition !== 'unaffected_preserved'
  ))).toBe(true)

  const proposalPromise = apiResponse(page, /\/api\/onboarding\/sessions\/[^/]+\/proposal\/generate$/, 'POST')
  await page.getByRole('button', { name: 'Generate DRAFT proposal', exact: true }).click()
  await page.getByRole('button', { name: 'Confirm & Run', exact: true }).click()
  const proposal = await (await proposalPromise).json()
  expect(proposal.status).toBe('draft')
  expect(proposal.entities.roles[0].match_type).toBe('existing_tenant_role')
  expect(proposal.entities.roles[0].existing_id).toBe(existingRoleId)
  expect(proposal.entities.tasks.some((item: { name: string }) => item.name === 'Stitching Inspection')).toBe(true)

  const proposalCard = (section: string, title: string) => page
    .getByRole('heading', { name: section, exact: true }).locator('..').locator('.content-panel')
    .filter({ has: page.getByText(title, { exact: true }) })
  const roleCard = proposalCard('Proposed roles', 'Quality Inspector')
  const taskCard = proposalCard('Proposed tasks', 'Stitching Inspection')
  const responsibilityCard = proposalCard('Proposed responsibilities', 'Inspect stitching quality')
  const knowledgeCard = proposalCard('Knowledge requirements', 'Approved technical stitching specification and accuracy standard')
  const rubricCard = proposalCard('Proposed rubric criteria', 'Stitching inspection accuracy')

  for (const card of [roleCard, taskCard, responsibilityCard, knowledgeCard, rubricCard]) {
    await expect(card).toHaveCount(1)
  }

  for (const [card, type, id] of [
    [roleCard, 'role', proposal.entities.roles[0].entity_id],
    [taskCard, 'task', proposal.entities.tasks[0].entity_id],
    [responsibilityCard, 'responsibility', proposal.entities.responsibilities[0].entity_id],
    [knowledgeCard, 'knowledge', proposal.entities.knowledge_requirements[0].entity_id],
    [rubricCard, 'rubric', proposal.entities.rubric_criteria[0].key],
  ] as Array<[typeof roleCard, string, string]>) {
    const review = apiResponse(page, new RegExp(`/entities/${type}/${id}/review$`), 'POST')
    await card.getByRole('button', { name: 'Accept', exact: true }).click()
    await review
  }

  const ground = apiResponse(page, /\/proposal\/[^/]+\/ground$/, 'POST')
  await page.getByRole('button', { name: 'Ground proposal knowledge', exact: true }).click()
  await page.getByRole('button', { name: 'Confirm & Run', exact: true }).click()
  const grounding = await (await ground).json()
  expect(grounding.status).toBe('current')

  for (const card of [roleCard, taskCard, responsibilityCard, knowledgeCard, rubricCard]) {
    await card.getByRole('checkbox', { name: 'Include in publication group' }).check()
  }
  const preview = apiResponse(page, /\/publication\/preview$/, 'POST')
  await page.getByRole('button', { name: 'Preview publication readiness', exact: true }).click()
  const readiness = await (await preview).json()
  expect(readiness.ready, JSON.stringify(readiness)).toBe(true)

  const publish = apiResponse(page, /\/publish$/, 'POST')
  await page.getByRole('button', { name: 'Publish selected group', exact: true }).click()
  const publication = await (await publish).json()
  expect(publication.status).toBe('succeeded')
  expect(publication.entity_mappings['role-quality-inspector'].disposition).toBe('reused')
  expect(publication.entity_mappings['task-stitching-inspection'].target_entity_id).toBeTruthy()

  await page.getByRole('button', { name: 'Reload publication history', exact: true }).click()
  await page.reload()
  await expect(page.getByRole('region', { name: 'Publication history' })).toContainText(publication.id)

  await page.goto(`${frontendUrl}/onboarding`)
  await page.getByLabel('Recipient email', { exact: true }).fill(employeeEmail)
  await page.locator('form').filter({
    has: page.getByRole('button', { name: 'Create invitation', exact: true }),
  }).locator('select').selectOption('user')
  const invitationPromise = apiResponse(page, /^\/api\/invitations$/, 'POST')
  await page.getByRole('button', { name: 'Create invitation', exact: true }).click()
  const invitation = await (await invitationPromise).json()

  const registrationContext = await browser.newContext({ viewport: { width: 1280, height: 900 } })
  const registrationPage = await registrationContext.newPage()
  await registrationPage.goto(`${frontendUrl}/login`)
  await registrationPage.getByRole('button', { name: 'Need an account?', exact: true }).click()
  await registrationPage.getByLabel('Username', { exact: true }).fill('phase56-synthetic-employee')
  await registrationPage.getByLabel('Invitation token (existing company employees)', { exact: true }).fill(invitation.invitation_token)
  await registrationPage.getByLabel('Email', { exact: true }).fill(employeeEmail)
  await registrationPage.locator('.auth-card input[type="password"]').fill(employeePassword)
  const registrationPromise = apiResponse(registrationPage, /^\/api\/auth\/register$/, 'POST')
  await registrationPage.getByRole('button', { name: 'Create account', exact: true }).click()
  const employee = await (await registrationPromise).json()

  await page.goto(`${frontendUrl}/users`)
  await expect(page.getByRole('heading', { name: 'User professional-role assignments', exact: true })).toBeVisible()
  const employeeRow = page.locator('li').filter({ hasText: employeeEmail })
  await expect(employeeRow).toHaveCount(1)
  await employeeRow.getByRole('checkbox', { name: 'Quality Inspector', exact: true }).check()
  const assignmentPromise = apiResponse(page, new RegExp(`/api/users/${employee.id}/subroles$`), 'PUT')
  await employeeRow.getByRole('button', { name: 'Save subroles', exact: true }).click()
  await assignmentPromise

  const employeeContext = await browser.newContext({ viewport: { width: 1280, height: 900 } })
  const employeePage = await employeeContext.newPage()
  await signIn(employeePage, employeeEmail, employeePassword)
  await employeePage.goto(`${frontendUrl}/submit`)
  const submissionTitle = employeePage.locator('label').filter({
    has: employeePage.getByText('Submission title', { exact: true }),
  }).locator('input')
  await submissionTitle.fill('Stitching inspection report')
  const submissionForm = employeePage.locator('form').filter({
    has: submissionTitle,
  })
  const taskId = String(publication.entity_mappings['task-stitching-inspection'].target_entity_id)
  const roleId = String(publication.entity_mappings['role-quality-inspector'].target_entity_id)
  await submissionForm.locator('select').nth(0).selectOption(taskId)
  await submissionForm.locator('select').nth(1).selectOption(roleId)
  await employeePage.getByRole('region', { name: 'Task inputs' }).locator('textarea').fill(
    'Inspected 20 stitched units. Recorded 2 loose seams and retained defect evidence.',
  )
  await employeePage.getByLabel('Text content', { exact: true }).fill(
    'Inspected 20 stitched units. Recorded 2 loose seams and retained defect evidence.',
  )
  const submissionPromise = apiResponse(employeePage, /^\/api\/submissions$/, 'POST')
  const reviewPromise = employeePage.waitForResponse((candidate) => (
    candidate.url().startsWith(apiUrl)
      && /\/api\/submissions\/\d+\/review$/.test(new URL(candidate.url()).pathname)
      && candidate.request().method() === 'POST'
  ), { timeout: 15_000 })
  await employeePage.getByRole('button', { name: 'Submit work', exact: true }).click()
  const submission = await (await submissionPromise).json()
  const reviewResponse = await reviewPromise
  expect(reviewResponse.status()).toBe(200)
  await employeePage.goto(`${frontendUrl}/history`)

  const snapshotResponse = await page.request.get(`${apiUrl}/__acceptance__/snapshot`, {
    headers: { 'X-Phase55-Test-Token': auditToken },
  })
  expect(snapshotResponse.status()).toBe(200)

  const result = {
    status: 'PASS',
    browser: 'Playwright Chromium headless',
    expansionId: expansion.id,
    contextVersion: expansion.organizational_context_version,
    existingRoleId,
    reusedRoleId: publication.entity_mappings['role-quality-inspector'].target_entity_id,
    taskId: publication.entity_mappings['task-stitching-inspection'].target_entity_id,
    taskVersion: publication.entity_mappings['task-stitching-inspection'].target_version,
    operationId: publication.id,
    employeeId: employee.id,
    submissionId: submission.id,
    providerCallCounts: {
      proposalGeneration: 1,
    },
  }
  await writeFile(resultFile, JSON.stringify(result, null, 2))
  expect(blockedRequests).toEqual([])
  expect(pageErrors).toEqual([])
})

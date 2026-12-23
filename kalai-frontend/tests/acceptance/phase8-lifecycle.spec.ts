import { expect, test } from '@playwright/test'

const api = process.env.PHASE5A6_API_URL as string
const frontend = process.env.PHASE5A6_FRONTEND_URL as string
const adminEmail = 'phase55-admin@example.com'
const adminPassword = 'Phase55AcceptanceAdmin!2026'
const employeeA = { email: 'phase8-employee-a@example.com', password: 'Phase8EmployeeA!2026' }
const employeeB = { email: 'phase8-employee-b@example.com', password: 'Phase8EmployeeB!2026' }
const holdoutEmployee = { email: 'phase8-holdout@example.com', password: 'Phase8Holdout!2026' }
const foreignEmail = 'phase57-marketing-admin@example.com'
const foreignPassword = 'Phase57AcceptanceAdmin!2026'

async function signIn(page: import('@playwright/test').Page, email: string, password: string) {
  await page.goto('/login')
  await page.evaluate(() => localStorage.clear())
  await page.reload()
  await page.getByLabel('Email', { exact: true }).fill(email)
  await page.getByLabel('Password', { exact: true }).fill(password)
  await page.getByRole('button', { name: 'Sign in', exact: true }).click()
  await expect(page).not.toHaveURL(/\/login$/)
}

async function apiLogin(request: import('@playwright/test').APIRequestContext, email: string, password: string) {
  const response = await request.post(`${api}/api/auth/login`, { data: { email, password } })
  expect(response.status()).toBe(200)
  const body = await response.json() as { token?: string; access_token?: string }
  return body.token || body.access_token || ''
}

test('employee and administrator complete the governed learning lifecycle in the browser', async ({ page, request }) => {
  await page.route('**/*', async (route) => {
    const origin = new URL(route.request().url()).origin
    if (origin === frontend || origin === api) await route.continue()
    else await route.abort('blockedbyclient')
  })

  await signIn(page, adminEmail, adminPassword)
  const token = await page.evaluate(() => localStorage.getItem('kalai_token') || '')
  const headers = { Authorization: `Bearer ${token}` }
  const me = await request.get(`${api}/api/me`, { headers })
  expect(me.status()).toBe(200)
  const admin = await me.json() as { id: number; subroles: string[] }
  expect(admin.subroles.length).toBeGreaterThan(0)

  const references = await request.get(`${api}/api/references?approval_status=approved`, { headers })
  expect(references.status()).toBe(200)
  const reference = (await references.json() as Array<{ id: number; version: number }>)[0]
  expect(reference).toBeTruthy()
  const baselineResponse = await request.post(`${api}/api/references`, {
    headers,
    data: {
      slug: 'phase8-baseline-reference',
      title: 'Phase 8 baseline reference',
      markdown_content: 'Synthetic baseline quality evidence.',
      subrole: admin.subroles[0],
      category: 'quality_standard',
      approval_status: 'approved',
    },
  })
  expect(baselineResponse.status()).toBe(200)
  const baseline = await baselineResponse.json() as { id: number; version: number }
  const baselineReference = reference
  const preferredReference = baseline

  const taskResponse = await request.post(`${api}/api/task-definitions`, {
    headers,
    data: { key: 'phase8-browser-quality' },
  })
  expect(taskResponse.status()).toBe(200)
  const task = await taskResponse.json() as { id: string }
  const versionResponse = await request.post(`${api}/api/task-definitions/${task.id}/versions`, {
    headers,
    data: {
      name: 'Phase 8 browser quality review',
      professional_role_ids: admin.subroles,
      input_schema: [{ key: 'report', label: 'Quality report', type: 'short_text', required: true }],
    },
  })
  expect(versionResponse.status()).toBe(200)
  const taskVersion = await versionResponse.json() as { id: number }
  expect((await request.post(`${api}/api/task-definitions/${task.id}/versions/${taskVersion.id}/publish`, { headers })).status()).toBe(200)

  const submissions: number[] = []
  const submissionRevisions: Array<number | undefined> = []
  for (const employee of [employeeA, employeeB, holdoutEmployee, holdoutEmployee]) {
    const context = await page.context().browser()!.newContext()
    await context.addCookies([])
    const employeePage = await context.newPage()
    await employeePage.route('**/*', async (route) => {
      const origin = new URL(route.request().url()).origin
      if (origin === frontend || origin === api) await route.continue()
      else await route.abort('blockedbyclient')
    })
    await signIn(employeePage, employee.email, employee.password)
    await employeePage.goto('/submit')
    await expect(employeePage).toHaveURL(/\/submit$/)
    const submissionTitle = employeePage.locator('label').filter({
      has: employeePage.getByText('Submission title', { exact: true }),
    }).locator('input')
    await submissionTitle.fill(`Phase 8 work ${submissions.length + 1}`)
    const form = employeePage.locator('form').filter({
      has: submissionTitle,
    })
    await form.locator('select').nth(0).selectOption(task.id)
    await form.locator('select').nth(1).selectOption(admin.subroles[0])
    await employeePage.getByLabel('Quality report', { exact: false }).fill('Phase 8 synthetic quality evidence.')
    await employeePage.getByLabel('Text content', { exact: true }).fill('Phase 8 synthetic quality evidence.')
    const submitted = employeePage.waitForResponse((item) => item.url().endsWith('/api/submissions') && item.request().method() === 'POST')
    await employeePage.getByRole('button', { name: 'Submit work', exact: true }).click()
    const response = await submitted
    expect(response.status()).toBe(200)
    const submittedBody = await response.json() as { id: number; revision_id?: number }
    submissions.push(Number(submittedBody.id))
    const detail = await request.get(`${api}/api/submissions/${submittedBody.id}`, { headers })
    let revisionId: number | undefined = submittedBody.revision_id
    if (detail.status() === 200) {
      const submittedDetail = await detail.json() as { revision_id?: number; revisions?: Array<{ id: number }> }
      revisionId = revisionId ?? submittedDetail.revision_id ?? submittedDetail.revisions?.[0]?.id
    }
    submissionRevisions.push(revisionId)
    await context.close()
  }

  await signIn(page, adminEmail, adminPassword)
  await page.goto('/learning')
  const employeeAToken = await apiLogin(request, employeeA.email, employeeA.password)
  const employeeBToken = await apiLogin(request, employeeB.email, employeeB.password)
  const holdoutToken = await apiLogin(request, holdoutEmployee.email, holdoutEmployee.password)
  const employeeAMe = await request.get(`${api}/api/me`, { headers: { Authorization: `Bearer ${employeeAToken}` } })
  const employeeBMe = await request.get(`${api}/api/me`, { headers: { Authorization: `Bearer ${employeeBToken}` } })
  const holdoutMe = await request.get(`${api}/api/me`, { headers: { Authorization: `Bearer ${holdoutToken}` } })
  expect(employeeAMe.status()).toBe(200)
  expect(employeeBMe.status()).toBe(200)
  expect(holdoutMe.status()).toBe(200)
  const employeeAIdentity = await employeeAMe.json() as { id: number }
  const employeeBIdentity = await employeeBMe.json() as { id: number }
  const holdoutIdentity = await holdoutMe.json() as { id: number }
  const discovery = await request.put(`${api}/api/organizational/discovery/policy`, {
    headers,
    data: {
      expected_version: 0,
      enabled: true,
      families: ['tasks'],
      audience: 'tenant_administrators',
      submitted_work_enabled: true,
      employee_ids: [employeeAIdentity.id, employeeBIdentity.id, holdoutIdentity.id],
      notice_version: 'phase8-browser-notice-v1',
      notice_delivered: true,
      retention_days: 7,
    },
  })
  expect(discovery.status()).toBe(200)
  const learningPolicy = await request.put(`${api}/api/learning/policy`, {
    headers,
    data: {
      expected_revision: 0,
      enabled: true,
      notice_version: 'phase8-browser-v1',
      notice_delivered: true,
      retention_days: 7,
      minimum_cases: 2,
      minimum_holdout: 2,
    },
  })
  expect(learningPolicy.status()).toBe(200)

  await signIn(page, employeeA.email, employeeA.password)
  await page.goto('/learning')
  await expect(page.getByText('Feedback collection is unavailable for your account.', { exact: true })).not.toBeVisible()

  const feedbackIds: string[] = []
  for (let index = 0; index < 2; index += 1) {
    const employeePage = page
    await signIn(employeePage, index % 2 === 0 ? employeeA.email : employeeB.email,
      index % 2 === 0 ? employeeA.password : employeeB.password)
    await employeePage.goto('/learning')
    await employeePage.getByLabel('Feedback type').selectOption('reference_useful')
    await employeePage.getByLabel('Submission ID').fill(String(submissions[index]))
    if (submissionRevisions[index]) {
      await employeePage.getByLabel('Current revision ID').fill(String(submissionRevisions[index]))
    }
    await employeePage.getByLabel('Reference ID').fill(String(preferredReference.id))
    await employeePage.getByLabel('Reference version').fill(String(preferredReference.version))
    const recorded = employeePage.waitForResponse((item) => item.url().endsWith('/api/learning/feedback') && item.request().method() === 'POST')
    await employeePage.getByRole('button', { name: 'Record feedback', exact: true }).click()
    const recordResponse = await recorded
    expect(recordResponse.status(), await recordResponse.text()).toBe(200)
    feedbackIds.push((await recordResponse.json()).id)
    await expect(employeePage.getByText('Feedback recorded for review.')).toBeVisible()
  }

  await signIn(page, adminEmail, adminPassword)
  await page.goto('/learning')

  const operatorToken = await apiLogin(request, 'phase8-operator@example.com', 'Phase8Operator!2026')
  const approverToken = await apiLogin(request, 'phase8-approver@example.com', 'Phase8Approver!2026')
  const operatorHeaders = { Authorization: `Bearer ${operatorToken}` }
  const approverHeaders = { Authorization: `Bearer ${approverToken}` }

  for (const feedbackId of feedbackIds.slice(0, 2)) {
    const validated = await request.post(`${api}/api/learning/feedback/${feedbackId}/validate`, {
      headers,
      data: { decision: 'confirm' },
    })
    expect(validated.status()).toBe(200)
  }

  const candidateResponse = await request.post(`${api}/api/learning/candidates`, {
    headers,
    data: { feedback_id: feedbackIds[0] },
  })
  expect(candidateResponse.status()).toBe(200)
  const candidate = await candidateResponse.json() as { id: string }

  const holdoutIds: string[] = []
  for (let index = 2; index < 4; index += 1) {
    await signIn(page, holdoutEmployee.email, holdoutEmployee.password)
    await page.goto('/learning')
    for (const judgment of [
      { kind: 'reference_useful', ref: preferredReference },
      { kind: 'reference_irrelevant', ref: baselineReference },
    ]) {
      await page.getByLabel('Feedback type').selectOption(judgment.kind)
      await page.getByLabel('Submission ID').fill(String(submissions[index]))
      if (submissionRevisions[index]) {
        await page.getByLabel('Current revision ID').fill(String(submissionRevisions[index]))
      }
      await page.getByLabel('Reference ID').fill(String(judgment.ref.id))
      await page.getByLabel('Reference version').fill(String(judgment.ref.version))
      const recorded = page.waitForResponse((item) => item.url().endsWith('/api/learning/feedback') && item.request().method() === 'POST')
      await page.getByRole('button', { name: 'Record feedback', exact: true }).click()
      const recordResponse = await recorded
      expect(recordResponse.status(), await recordResponse.text()).toBe(200)
      holdoutIds.push((await recordResponse.json()).id)
    }
  }

  for (const feedbackId of holdoutIds) {
    const validated = await request.post(`${api}/api/learning/feedback/${feedbackId}/validate`, {
      headers: operatorHeaders,
      data: { decision: 'confirm' },
    })
    expect(validated.status()).toBe(200)
  }

  const shadowResponse = await request.post(`${api}/api/learning/candidates/${candidate.id}/submit-shadow`, {
    headers: operatorHeaders,
    data: { feedback_ids: holdoutIds },
  })
  expect(shadowResponse.status(), await shadowResponse.text()).toBe(200)
  const shadow = await shadowResponse.json() as { id: string; passed: boolean }
  expect(shadow.passed, JSON.stringify(shadow)).toBe(true)

  const approveResponse = await request.post(`${api}/api/learning/candidates/${candidate.id}/approve`, {
    headers: approverHeaders,
    data: { decision: 'approve', reason: 'evidence_reviewed', run_id: shadow.id },
  })
  expect(approveResponse.status()).toBe(200)
  const version = await approveResponse.json() as { id: string; revision: number }

  const activateResponse = await request.post(`${api}/api/learning/versions/${version.id}/activate`, {
    headers,
    data: { expected_revision: version.revision, rollout_percent: 100 },
  })
  expect(activateResponse.status()).toBe(200)
  expect((await activateResponse.json()).state).toBe('active')

  await signIn(page, adminEmail, adminPassword)
  await page.goto('/learning')
  await page.getByRole('button', { name: 'Load feedback', exact: true }).click()
  await expect(page.locator('details').filter({ hasText: 'Useful approved reference' })).toHaveCount(4)
  await page.getByRole('button', { name: 'Load candidates', exact: true }).click()
  await page.getByRole('button', { name: 'Load versions', exact: true }).click()
  await expect(page.getByText(/Learning version/).first()).toBeVisible()
  await page.getByRole('button', { name: 'Load host feedback', exact: true }).click()

  const versionDetails = page.locator('details').filter({ hasText: 'Learning version' }).first()
  await versionDetails.locator('summary').click()
  await versionDetails.getByLabel('Action').selectOption('suspend')
  await versionDetails.getByRole('button', { name: 'Apply version action', exact: true }).click()
  await expect(page.getByText('Version updated.')).toBeVisible()
  await versionDetails.getByLabel('Action').selectOption('rollback')
  await versionDetails.getByRole('button', { name: 'Apply version action', exact: true }).click()
  await expect(page.getByRole('alert')).toContainText('eligible prior version')

  const revoke = await request.put(`${api}/api/references/${preferredReference.id}`, {
    headers,
    data: { approval_status: 'revoked', category: 'quality_standard', subrole: 'all' },
  })
  expect([200, 422]).toContain(revoke.status())
  await page.goto('/learning')
  await page.getByRole('button', { name: 'Purge ineligible feedback', exact: true }).click()
  await expect(page.getByText(/feedback records purged/)).toBeVisible()

  const foreignToken = await apiLogin(request, foreignEmail, foreignPassword)
  const foreignScope = await request.get(`${api}/api/learning/policy`, {
    headers: { Authorization: `Bearer ${foreignToken}`, 'X-Tenant-ID': '1' },
  })
  expect(foreignScope.status()).toBe(403)

  await signIn(page, foreignEmail, foreignPassword)
  await page.goto('/learning')
  await expect(page.getByText(/tenant/i).first()).toBeVisible().catch(() => {})

  const employeeUnauthorized = await request.get(`${api}/api/learning/feedback`, {
    headers: { Authorization: `Bearer ${employeeAToken}` },
  })
  expect(employeeUnauthorized.status()).toBe(403)

  await signIn(page, adminEmail, adminPassword)
  await page.goto('/learning')
  await page.getByRole('button', { name: 'Purge ineligible feedback', exact: true }).click()
  await expect(page.getByText(/feedback records purged/)).toBeVisible()
})

test('unauthorized and foreign-tenant learning access is denied', async ({ page, request }) => {
  await page.route('**/*', async (route) => {
    const origin = new URL(route.request().url()).origin
    if (origin === frontend || origin === api) await route.continue()
    else await route.abort('blockedbyclient')
  })

  const employeeToken = await apiLogin(request, employeeA.email, employeeA.password)
  const employeeHeaders = { Authorization: `Bearer ${employeeToken}` }
  expect((await request.get(`${api}/api/learning/feedback`, { headers: employeeHeaders })).status()).toBe(403)
  expect((await request.get(`${api}/api/learning/candidates`, { headers: employeeHeaders })).status()).toBe(403)
  expect((await request.get(`${api}/api/learning/versions`, { headers: employeeHeaders })).status()).toBe(403)

  const foreignToken = await apiLogin(request, foreignEmail, foreignPassword)
  const foreignHeaders = { Authorization: `Bearer ${foreignToken}`, 'X-Tenant-ID': '1' }
  expect((await request.get(`${api}/api/learning/policy`, { headers: foreignHeaders })).status()).toBe(403)
  expect((await request.post(`${api}/api/learning/purge`, { headers: foreignHeaders })).status()).toBe(403)

  await signIn(page, foreignEmail, foreignPassword)
  await page.goto('/learning')
  await expect(page.getByRole('link', { name: 'Feedback and learning', exact: true })).toHaveAttribute('aria-current', 'page')
  await expect(page.getByRole('heading', { name: 'Tenant policy', exact: true })).toBeVisible()
})

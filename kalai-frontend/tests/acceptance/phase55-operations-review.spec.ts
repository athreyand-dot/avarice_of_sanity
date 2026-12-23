import { test, expect, type BrowserContext, type Page } from '@playwright/test'
import { mkdir, readFile, writeFile } from 'node:fs/promises'
import path from 'node:path'

const frontendUrl = requiredEnv('PHASE55_FRONTEND_URL')
const apiUrl = requiredEnv('PHASE55_API_URL')
const auditToken = requiredEnv('PHASE55_AUDIT_TOKEN')
const acceptanceRoot = requiredEnv('PHASE55_ACCEPTANCE_ROOT')
const resultFile = requiredEnv('PHASE55_RESULT_FILE')

const adminEmail = 'phase55-admin@example.com'
const adminPassword = 'Phase55AcceptanceAdmin!2026'
const employeeEmail = 'phase55-employee-test@gmail.com'
const employeeUsername = 'phase55-synthetic-employee'
const employeePassword = 'Phase55AcceptanceEmployee!2026'
const referenceText =
  'Review every submitted operations record against its source entry. Record the total number checked, the number reconciled, and each discrepancy with the affected record identifier. Do not mark an unverified record as compliant. Escalate unresolved discrepancies to the operations manager.'
const reportText =
  'Reviewed 12 procurement and receiving records. Matched each purchase order to its invoice and receiving confirmation; 11 records reconciled with no discrepancy. One record, PO-2047 item 3, showed 18 units received against 20 invoiced, a two-unit variance. I verified the source documents, recorded the variance for follow-up, and retained the invoice and receiving references. All other totals and approvals matched the approved operations standard.'

function requiredEnv(key: string): string {
  const value = process.env[key]
  if (!value) throw new Error(`Missing required acceptance environment variable: ${key}`)
  return value
}

function hasExpectedOrigin(url: string): boolean {
  const origin = new URL(url).origin
  return origin === new URL(frontendUrl).origin || origin === new URL(apiUrl).origin
}

async function guardContext(context: BrowserContext, blockedRequests: string[]) {
  await context.route('**/*', async (route) => {
    const url = route.request().url()
    if (url.startsWith('data:') || hasExpectedOrigin(url)) {
      await route.continue()
      return
    }
    blockedRequests.push(url)
    await route.abort('blockedbyclient')
  })
}

async function signIn(page: Page, email: string, password: string) {
  await page.goto(`${frontendUrl}/login`, { waitUntil: 'domcontentloaded' })
  await page.getByLabel('Email', { exact: true }).fill(email)
  await page.getByLabel('Password', { exact: true }).fill(password)
  const loginPromise = page.waitForResponse((response) => (
    response.url().startsWith(apiUrl)
      && new URL(response.url()).pathname === '/api/auth/login'
      && response.request().method() === 'POST'
  ))
  await page.getByRole('button', { name: 'Sign in', exact: true }).click()
  const loginResponse = await loginPromise
  expect(loginResponse.status(), `Login failed for ${email}`).toBe(200)
  await page.goto(`${frontendUrl}/dashboard`, { waitUntil: 'domcontentloaded' })
  await expect(page.getByRole('heading', { name: 'Recent work', exact: true })).toBeVisible()
}

function observeBrowserErrors(
  page: Page,
  pageErrors: string[],
  checkResults: string[],
  apiRequests: string[],
) {
  page.on('pageerror', (error) => pageErrors.push(error.message))
  page.on('request', (request) => {
    const url = new URL(request.url())
    if (url.origin === apiUrl) apiRequests.push(`${request.method()} ${url.pathname}`)
  })
  page.on('console', (message) => {
    if (message.type() === 'error' && !message.text().startsWith('Failed to load resource')) {
      pageErrors.push(message.text())
    }
  })
  page.on('response', async (response) => {
    const url = new URL(response.url())
    if (!url.origin.startsWith(apiUrl) || response.status() < 400) return
    const method = response.request().method()
    const expectedInitialMiss = response.status() === 404
      && method === 'GET'
      && (
        /^\/api\/onboarding\/sessions\/[^/]+\/proposal$/.test(url.pathname)
        || /^\/api\/onboarding\/sessions\/[^/]+\/proposal\/[^/]+\/grounding$/.test(url.pathname)
      )
    if (expectedInitialMiss) {
      checkResults.push(`Expected initial ${method} 404: ${url.pathname}`)
      return
    }
    const body = await response.text().catch(() => '')
    pageErrors.push(`HTTP ${response.status()} ${url.pathname}: ${body}`)
  })
}

async function waitForApiResponse(
  page: Page,
  pathPattern: RegExp,
  method: string,
  timeout = 10_000,
) {
  const response = await page.waitForResponse((candidate) => (
    candidate.url().startsWith(apiUrl)
      && pathPattern.test(new URL(candidate.url()).pathname)
      && candidate.request().method() === method
  ), { timeout })
  expect(response.status(), `${method} ${new URL(response.url()).pathname}`).toBeLessThan(400)
  return response
}

test('post-fix Operations Review browser publication and evaluation', async ({ browser }, testInfo) => {
  const adminContext = await browser.newContext({ viewport: { width: 1440, height: 1000 } })
  const registrationContext = await browser.newContext({ viewport: { width: 1280, height: 900 } })
  const adminPage = await adminContext.newPage()
  const registrationPage = await registrationContext.newPage()
  const blockedRequests: string[] = []
  const pageErrors: string[] = []
  const apiRequests: string[] = []
  const traceContexts = [adminContext, registrationContext]
  const checkResults: string[] = []
  let employeeContext: BrowserContext | undefined
  let employeePage: Page | undefined

  for (const context of traceContexts) {
    await guardContext(context, blockedRequests)
    await context.tracing.start({ screenshots: true, snapshots: true, sources: true })
  }
  for (const page of [adminPage, registrationPage]) {
    observeBrowserErrors(page, pageErrors, checkResults, apiRequests)
  }

  try {
    await signIn(adminPage, adminEmail, adminPassword)
    checkResults.push('Admin independently authenticated in a new browser context.')

    await adminPage.goto(`${frontendUrl}/references`, { waitUntil: 'domcontentloaded' })
    await expect(adminPage.getByRole('heading', { name: 'Add Markdown reference', exact: true })).toBeVisible()
    await adminPage.getByLabel('Slug', { exact: true }).fill('approved-operation-standard')
    await adminPage.getByLabel('Title', { exact: true }).fill('Approved Operations Record Standard')
    await adminPage.locator('.reference-form select').first().selectOption('all')
    await adminPage.locator('.reference-form input[list="reference-categories"]')
      .fill('operations_standard')
    await adminPage.locator('.reference-form select').filter({
      has: adminPage.locator('option[value="approved"]'),
    }).selectOption('approved')
    await adminPage.locator('.reference-form textarea').fill(referenceText)
    const slugInput = adminPage.locator('.reference-form input').first()
    const categoryInput = adminPage.locator('.reference-form input[list="reference-categories"]')
    expect(await slugInput.evaluate((input) => (input as HTMLInputElement).checkValidity())).toBe(true)
    expect(await categoryInput.evaluate((input) => (input as HTMLInputElement).checkValidity())).toBe(true)
    const referenceResponsePromise = waitForApiResponse(
      adminPage,
      /^\/api\/references$/,
      'POST',
    )
    await adminPage.getByRole('button', { name: 'Add reference', exact: true }).click()
    const referenceResponse = await referenceResponsePromise
    const reference = await referenceResponse.json()
    expect(reference.approval_status).toBe('approved')
    expect(reference.version).toBe(1)
    expect(reference.markdown_content).toBe(referenceText)
    await expect(adminPage.getByText('Approved Operations Record Standard', { exact: true })).toBeVisible()
    checkResults.push('Admin created and approved the synthetic Markdown reference through the reference UI.')

    await adminPage.goto(`${frontendUrl}/onboarding`, { waitUntil: 'domcontentloaded' })
    await expect(adminPage.getByRole('heading', { name: 'Onboarding context', exact: true })).toBeVisible()
    await adminPage.getByRole('button', { name: 'New draft', exact: true }).click()
    await expect(adminPage.getByLabel('Company identity', { exact: true })).toBeVisible()
    await adminPage.getByLabel('Company identity', { exact: true }).fill('Phase 5.5 Operations Acceptance')
    await adminPage.getByLabel('Business description', { exact: true }).fill(
      'An isolated synthetic organization for operations review acceptance.',
    )
    await adminPage.getByLabel('Intended use of Kalai', { exact: true }).fill(
      'Review procurement and receiving records against approved source entries.',
    )
    await adminPage.getByLabel('Industry (optional)', { exact: true }).fill('Synthetic operations')
    await adminPage.getByLabel('Change summary', { exact: true }).fill('Create grounded Operations Review proposal.')
    const contextSavePromise = waitForApiResponse(
      adminPage,
      /\/api\/onboarding\/sessions\/[^/]+\/context$/,
      'PUT',
    )
    await adminPage.getByRole('button', { name: 'Save partial context', exact: true }).click()
    const contextResponse = await contextSavePromise
    const sessionId = new URL(contextResponse.url()).pathname.split('/')[4]
    expect(sessionId).toBeTruthy()
    checkResults.push('Admin created and saved a versioned onboarding draft through the UI.')

    const proposalPromise = waitForApiResponse(
      adminPage,
      /\/api\/onboarding\/sessions\/[^/]+\/proposal\/generate$/,
      'POST',
    )
    await adminPage.getByRole('button', { name: 'Generate DRAFT proposal', exact: true }).click()
    await adminPage.getByRole('button', { name: 'Confirm & Run', exact: true }).click()
    const proposalResponse = await proposalPromise
    const proposal = await proposalResponse.json()
    expect(proposal.status).toBe('draft')
    expect(proposal.entities.roles[0].name).toBe('Operations Reviewer')
    expect(proposal.entities.tasks[0].name).toBe('Operations Review')
    expect(proposal.entities.tasks[0].input_schema).toEqual(expect.arrayContaining([
      expect.objectContaining({ key: 'operations_review_report', type: 'long_text', required: true }),
    ]))
    checkResults.push('Admin opened the grounded DRAFT and reviewed the required role, responsibility, rubric, task, and knowledge entities.')

    const proposalCard = (section: string, title: string) => adminPage
      .getByRole('heading', { name: section, exact: true }).locator('..').locator('.content-panel')
      .filter({ has: adminPage.getByText(title, { exact: true }) })
    const roleCard = proposalCard('Proposed roles', 'Operations Reviewer')
    const responsibilityCard = proposalCard('Proposed responsibilities', 'Reconcile operations records')
    const taskCard = proposalCard('Proposed tasks', 'Operations Review')
    const knowledgeCard = proposalCard('Knowledge requirements', referenceText)
    const rubricCard = proposalCard('Proposed rubric criteria', 'Accuracy and traceability')

    const reviewCards = [
      { card: roleCard, type: 'role', id: proposal.entities.roles[0].entity_id },
      {
        card: responsibilityCard,
        type: 'responsibility',
        id: proposal.entities.responsibilities[0].entity_id,
      },
      { card: taskCard, type: 'task', id: proposal.entities.tasks[0].entity_id },
      {
        card: knowledgeCard,
        type: 'knowledge',
        id: proposal.entities.knowledge_requirements[0].entity_id,
      },
      { card: rubricCard, type: 'rubric', id: proposal.entities.rubric_criteria[0].key },
    ]
    for (const { card, type, id } of reviewCards) {
      await expect(card).toHaveCount(1)
      const reviewPromise = waitForApiResponse(
        adminPage,
        new RegExp(`/entities/${type}/${id}/review$`),
        'POST',
      )
      await card.getByRole('button', { name: 'Accept', exact: true }).click()
      await reviewPromise
    }
    checkResults.push('Admin accepted each proposed dependency entity.')

    const groundPromise = waitForApiResponse(
      adminPage,
      /\/api\/onboarding\/sessions\/[^/]+\/proposal\/[^/]+\/ground$/,
      'POST',
      30_000,
    )
    await adminPage.getByRole('button', { name: 'Ground proposal knowledge', exact: true }).click()
    await adminPage.getByRole('button', { name: 'Confirm & Run', exact: true }).click()
    const groundingResponse = await groundPromise
    const grounding = await groundingResponse.json()
    expect(grounding.status).toBe('current')
    expect(grounding.states.length).toBeGreaterThan(0)
    expect(grounding.states.some((item: {
      knowledge_requirement_id: string
      state: string
    }) => item.knowledge_requirement_id === 'knowledge-operations-standard' && item.state === 'grounded')).toBe(true)
    expect(grounding.states.every((item: { state: string }) => (
      item.state === 'grounded' || item.state === 'not_applicable'
    ))).toBe(true)
    await expect(adminPage.getByRole('region', { name: 'Knowledge grounding' })).toContainText('CURRENT')
    checkResults.push('Admin grounded the proposal against the exact approved reference snapshot.')

    const selectedIds = [
      proposal.entities.roles[0].entity_id,
      proposal.entities.responsibilities[0].entity_id,
      proposal.entities.tasks[0].entity_id,
      proposal.entities.knowledge_requirements[0].entity_id,
      proposal.entities.rubric_criteria[0].key,
    ].sort()
    for (const { card } of reviewCards) {
      await card.getByRole('checkbox', { name: 'Include in publication group' }).check()
    }
    const previewPromise = waitForApiResponse(
      adminPage,
      /\/api\/onboarding\/sessions\/[^/]+\/proposal\/[^/]+\/publication\/preview$/,
      'POST',
    )
    await adminPage.getByRole('button', { name: 'Preview publication readiness', exact: true }).click()
    const previewResponse = await previewPromise
    const preview = await previewResponse.json()
    expect(preview.ready).toBe(true)
    expect([...preview.selected_group].sort()).toEqual(selectedIds)
    await expect(adminPage.getByRole('region', { name: 'Publication readiness' })).toContainText('READY TO PUBLISH')
    checkResults.push('Readiness preview confirmed the complete selected dependency closure.')

    let publishRequestBody: Record<string, unknown> | undefined
    adminPage.on('request', (request) => {
      if (
        request.url().startsWith(apiUrl)
        && request.method() === 'POST'
        && /\/publish$/.test(new URL(request.url()).pathname)
      ) {
        publishRequestBody = request.postDataJSON() as Record<string, unknown>
      }
    })
    const publishPromise = waitForApiResponse(
      adminPage,
      /\/api\/onboarding\/sessions\/[^/]+\/proposal\/[^/]+\/publish$/,
      'POST',
    )
    await adminPage.getByRole('button', { name: 'Publish selected group', exact: true }).click()
    const publishResponse = await publishPromise
    const publication = await publishResponse.json()
    expect(publication.status).toBe('succeeded')
    expect([...(publishRequestBody?.selected_group as string[] || [])].sort()).toEqual(selectedIds)
    expect(publication.entity_mappings).toBeTruthy()
    expect(publication.exact_versions).toBeTruthy()
    const publicationOperationId = publication.id as string
    const publicationMappings = publication.entity_mappings as Record<string, Record<string, unknown>>
    expect(publicationMappings['role-operations-reviewer'].target_entity_id).toBeTruthy()
    expect(publicationMappings['responsibility-operations-review'].target_version).toBeTruthy()
    expect(publicationMappings['task-operations-review'].target_version).toBeTruthy()
    expect(publicationMappings['operations-review-accuracy'].target_version).toBeTruthy()
    await expect(adminPage.getByRole('region', { name: 'Publication outcome' })).toContainText(publicationOperationId)

    await adminPage.getByRole('button', { name: 'Reload publication history', exact: true }).click()
    await expect(adminPage.getByRole('region', { name: 'Publication history' })).toContainText(publicationOperationId)
    await adminPage.reload({ waitUntil: 'domcontentloaded' })
    await expect(adminPage.getByRole('region', { name: 'Publication history' })).toContainText(publicationOperationId)
    checkResults.push('Browser publication succeeded; exact mappings and operation history persisted after reload.')

    await adminPage.getByLabel('Recipient email', { exact: true }).fill(employeeEmail)
    await adminPage.locator('form').filter({
      has: adminPage.getByRole('button', { name: 'Create invitation', exact: true }),
    }).locator('select').selectOption('user')
    const invitationPromise = waitForApiResponse(adminPage, /^\/api\/invitations$/, 'POST')
    await adminPage.getByRole('button', { name: 'Create invitation', exact: true }).click()
    const invitation = await (await invitationPromise).json()
    expect(invitation.email).toBe(employeeEmail)
    expect(invitation.role).toBe('user')
    expect(invitation.invitation_token).toBeTruthy()

    await registrationPage.goto(`${frontendUrl}/login`, { waitUntil: 'domcontentloaded' })
    await registrationPage.getByRole('button', { name: 'Need an account?', exact: true }).click()
    await registrationPage.getByLabel('Username', { exact: true }).fill(employeeUsername)
    await registrationPage.getByLabel('Invitation token (existing company employees)', { exact: true })
      .fill(invitation.invitation_token)
    await registrationPage.getByLabel('Email', { exact: true }).fill(employeeEmail)
    await registrationPage.locator('.auth-card input[type="password"]').fill(employeePassword)
    const registrationPromise = waitForApiResponse(registrationPage, /^\/api\/auth\/register$/, 'POST')
    await registrationPage.getByRole('button', { name: 'Create account', exact: true }).click()
    const registrationResponse = await registrationPromise
    const registeredUser = await registrationResponse.json()
    expect(registeredUser.email).toBe(employeeEmail)
    expect(registeredUser.role).toBe('user')
    checkResults.push('Exactly one synthetic employee registered through the Admin invitation in a separate browser context.')

    await adminPage.goto(`${frontendUrl}/users`, { waitUntil: 'domcontentloaded' })
    await expect(adminPage.getByRole('heading', { name: 'User professional-role assignments', exact: true })).toBeVisible()
    const employeeRow = adminPage.locator('li').filter({ hasText: employeeEmail })
    await expect(employeeRow).toHaveCount(1)
    await employeeRow.getByRole('checkbox', { name: 'Operations Reviewer', exact: true }).check()
    const assignmentPromise = waitForApiResponse(
      adminPage,
      new RegExp(`/api/users/${registeredUser.id}/subroles$`),
      'PUT',
    )
    await employeeRow.getByRole('button', { name: 'Save subroles', exact: true }).click()
    const assignmentResponse = await assignmentPromise
    const assignment = await assignmentResponse.json()
    expect(assignment.role).toBe('user')
    expect(assignment.subroles).toEqual([publicationMappings['role-operations-reviewer'].target_entity_id])
    checkResults.push('Admin assigned only the published professional role through the existing User subroles screen.')

    employeeContext = await browser.newContext({ viewport: { width: 1280, height: 900 } })
    await guardContext(employeeContext, blockedRequests)
    await employeeContext.tracing.start({ screenshots: true, snapshots: true, sources: true })
    employeePage = await employeeContext.newPage()
    observeBrowserErrors(employeePage, pageErrors, checkResults, apiRequests)
    await signIn(employeePage, employeeEmail, employeePassword)
    await employeePage.goto(`${frontendUrl}/submit`, { waitUntil: 'domcontentloaded' })
    const submissionTitle = employeePage.locator('label').filter({
      has: employeePage.getByText('Submission title', { exact: true }),
    }).locator('input')
    await submissionTitle.fill('Operations review acceptance report')
    const submissionForm = employeePage.locator('form').filter({
      has: submissionTitle,
    })
    const taskId = String(publicationMappings['task-operations-review'].target_entity_id)
    const roleId = String(publicationMappings['role-operations-reviewer'].target_entity_id)
    expect(await submissionForm.locator('select').nth(0).selectOption(taskId)).toEqual([taskId])
    expect(await submissionForm.locator('select').nth(1).selectOption(roleId)).toEqual([roleId])
    const taskInputs = employeePage.getByRole('region', { name: 'Task inputs' })
    await expect(taskInputs.getByText('Operations review report (required)', { exact: false })).toBeVisible()
    const dynamicField = taskInputs.locator('textarea')
    await expect(dynamicField).toHaveCount(1)
    await dynamicField.fill(reportText)
    await employeePage.getByLabel('Text content', { exact: true }).fill(reportText)

    const submissionPromise = waitForApiResponse(employeePage, /^\/api\/submissions$/, 'POST')
    const reviewPromise = employeePage.waitForResponse((candidate) => (
      candidate.url().startsWith(apiUrl)
        && /\/api\/submissions\/\d+\/review$/.test(new URL(candidate.url()).pathname)
        && candidate.request().method() === 'POST'
    ))
    await employeePage.getByRole('button', { name: 'Submit work', exact: true }).click()
    const submissionResponse = await submissionPromise
    const submitted = await submissionResponse.json() as Record<string, unknown>
    expect(submissionResponse.status()).toBe(200)
    const reviewResponse = await reviewPromise
    expect(reviewResponse.status()).toBe(200)
    const evaluations = await reviewResponse.json()
    expect(evaluations).toHaveLength(1)
    const evaluationFromApi = evaluations[0]
    const submissionId = Number(submitted.id)
    const evaluationId = Number(evaluationFromApi.id)
    await expect(employeePage).toHaveURL(new RegExp(`/submissions/${submissionId}$`))
    await expect(employeePage.getByRole('heading', { name: /AI review · Operations Reviewer/ })).toBeVisible()
    const contract = JSON.parse(await readFile(new URL(
      '../../../backend/evaluation/phase55-operations-acceptance-v2.json', import.meta.url,
    ), 'utf8'))
    const responsibilityAssessment = employeePage.getByRole('region', { name: 'Professional responsibility assessment' })
    await expect(responsibilityAssessment).toContainText(contract.unverified_owner_claim_state)
    await expect(responsibilityAssessment).toContainText(contract.unverified_owner_claim_finding_type)

    const snapshotResponse = await employeePage.request.get(`${apiUrl}/__acceptance__/snapshot`, {
      headers: { 'X-Phase55-Test-Token': auditToken },
      timeout: 8_000,
    })
    expect(snapshotResponse.status()).toBe(200)
    const persisted = await snapshotResponse.json()
    expect(persisted.tenant_count).toBe(1)
    expect(persisted.employee.id).toBe(registeredUser.id)
    expect(persisted.employee.role).toBe('user')
    expect(persisted.employee.subroles).toEqual([publicationMappings['role-operations-reviewer'].target_entity_id])
    expect(persisted.publication.id).toBe(publicationOperationId)
    expect(persisted.publication.entity_mappings).toEqual(publication.entity_mappings)
    expect(persisted.role.id).toBe(publicationMappings['role-operations-reviewer'].target_entity_id)
    expect(persisted.task.id).toBe(publicationMappings['task-operations-review'].target_entity_id)
    expect(persisted.task.version).toBe(publicationMappings['task-operations-review'].target_version)
    expect(persisted.submission.task_version_id).toBe(persisted.task.version_id)
    expect(persisted.submission.id).toBe(submissionId)
    expect(persisted.submission.task_inputs).toEqual({ operations_review_report: reportText })
    expect(persisted.evaluation.id).toBe(evaluationId)
    expect(persisted.evaluation.task_input_snapshot).toEqual({ operations_review_report: reportText })
    expect(referenceText).toContain(contract.approved_excerpt)
    expect(persisted.task.input_schema.filter(
      (field: { required: boolean }) => field.required,
    ).map((field: { key: string }) => field.key)).toEqual(contract.required_input_keys)
    expect(persisted.evaluation.sufficiency_snapshot.state).toBe(contract.unverified_owner_claim_state)

    const needsById = new Map(
      persisted.evaluation.evaluation_context_snapshot.evidence_needs.map(
        (need: { id: string }) => [need.id, need],
      ),
    )
    const deliverableCoverage = persisted.evaluation.evaluation_context_snapshot.evidence_need_coverage
      .filter((item: { need_id: string }) => {
        const need = needsById.get(item.need_id) as { source_type?: string } | undefined
        return ['expected_deliverable', 'completion_expectation'].includes(need?.source_type || '')
      })
    expect(deliverableCoverage).toHaveLength(2)
    expect(deliverableCoverage.every((item: {
      submission_information_provided: boolean
      coverage_status: string
    }) => item.submission_information_provided && item.coverage_status !== 'missing_submission_information')).toBe(true)
    expect(persisted.evaluation.result.sufficiency.state).toBe(contract.unverified_owner_claim_state)
    expect(persisted.evaluation.result.sufficiency.issues.some(
      (issue: { state: string, responsibility_ids: string[] }) =>
        issue.state === contract.unverified_owner_claim_state && issue.responsibility_ids.length > 0,
    )).toBe(true)
    const unresolvedResponsibility = persisted.evaluation.result.guidance.find(
      (item: { semantic_support_state: string, responsibility_ids: string[] }) =>
        item.responsibility_ids.length > 0 && item.semantic_support_state === 'not_verified',
    )
    expect(unresolvedResponsibility).toBeTruthy()
    expect(unresolvedResponsibility.finding_type).toBe(contract.unverified_owner_claim_finding_type)
    const inconclusiveGuidance = persisted.evaluation.result.guidance.find(
      (item: { semantic_support_state: string }) => item.semantic_support_state === 'inconclusive',
    )
    expect(inconclusiveGuidance).toBeTruthy()
    expect(inconclusiveGuidance.finding_type).toBe(contract.unverified_owner_claim_finding_type)
    expect(persisted.references).toEqual(expect.arrayContaining([
      expect.objectContaining({ reference_id: reference.id, version: 1 }),
    ]))
    expect(persisted.provider_metrics.evaluation_review_calls).toBe(1)
    expect(persisted.provider_metrics.evaluation_semantic_calls).toBeGreaterThan(0)
    expect(persisted.provider_metrics.grounding_semantic_calls).toBeGreaterThan(0)
    const actualProviderInput = persisted.provider_metrics.evaluation_inputs[0]
    expect(actualProviderInput.submission_text).toBe(reportText)
    expect(actualProviderInput.context).toEqual(expect.any(Array))
    expect(JSON.stringify(actualProviderInput.context)).toContain('operations_review_report')
    checkResults.push('Browser, API, provider input, and database snapshots agree. The required report is present and the model’s separate owner claim remains unresolved.')

    await employeePage.reload({ waitUntil: 'domcontentloaded' })
    await expect(employeePage.getByRole('heading', { name: /AI review · Operations Reviewer/ })).toBeVisible()
    await expect(responsibilityAssessment).toContainText(contract.unverified_owner_claim_state)
    await expect(responsibilityAssessment).toContainText(contract.unverified_owner_claim_finding_type)
    await employeePage.goto(`${frontendUrl}/history`, { waitUntil: 'domcontentloaded' })
    await expect(employeePage.getByRole('link', { name: 'Operations review acceptance report' })).toBeVisible()
    await employeePage.reload({ waitUntil: 'domcontentloaded' })
    await expect(employeePage.getByRole('link', { name: 'Operations review acceptance report' })).toBeVisible()
    checkResults.push('Employee evaluation and submission history persisted after detail and history reloads.')

    expect(blockedRequests).toEqual([])
    expect(pageErrors).toEqual([])
    const result = {
      status: 'PASS',
      browser: 'Playwright Chromium headless',
      operationId: publicationOperationId,
      tenantId: persisted.tenant.id,
      adminId: persisted.admin.id,
      employeeId: persisted.employee.id,
      professionalRoleId: persisted.role.id,
      taskId: persisted.task.id,
      taskVersionId: persisted.task.version_id,
      responsibilityId: persisted.responsibility.id,
      responsibilityVersion: persisted.responsibility.version,
      rubricId: persisted.rubric.id,
      rubricVersion: persisted.rubric.version,
      referenceIdsAndVersions: persisted.references,
      submissionId,
      evaluationId,
      typedInputKeys: Object.keys(persisted.submission.task_inputs),
      deliverableSufficiency: deliverableCoverage.map((item: {
        coverage_status: string
        submission_information_provided: boolean
      }) => ({
        coverage_status: item.coverage_status,
        submission_information_provided: item.submission_information_provided,
      })),
      finalSufficiency: persisted.evaluation.result.sufficiency,
      inconclusiveSemanticGuidance: {
        finding_type: inconclusiveGuidance.finding_type,
        semantic_support_state: inconclusiveGuidance.semantic_support_state,
        locator_validation_state: inconclusiveGuidance.locator_validation_state,
      },
      providerCallCounts: {
        proposalGeneration: persisted.provider_metrics.proposal_generation_calls,
        groundingSemantic: persisted.provider_metrics.grounding_semantic_calls,
        evaluationReview: persisted.provider_metrics.evaluation_review_calls,
        evaluationSemantic: persisted.provider_metrics.evaluation_semantic_calls,
      },
      browserApiPublicationSelection: publishRequestBody?.selected_group,
      previewDependencyClosure: preview.selected_group,
      checks: checkResults,
      blockedExternalRequests: blockedRequests,
      browserConsoleErrors: pageErrors,
    }
    await writeFile(resultFile, JSON.stringify(result, null, 2), 'utf8')
    console.log(`PHASE55_BROWSER_RESULT ${JSON.stringify(result)}`)
  } catch (error) {
    const artifactDirectory = path.join(acceptanceRoot, 'failure-artifacts')
    await mkdir(artifactDirectory, { recursive: true })
    for (const [name, page] of [['admin', adminPage], ['employee-registration', registrationPage]] as const) {
      const screenshot = path.join(artifactDirectory, `${name}-failure.png`)
      await page.screenshot({ path: screenshot, fullPage: true }).catch(() => undefined)
      await testInfo.attach(`${name}-failure`, { path: screenshot, contentType: 'image/png' }).catch(() => undefined)
    }
    if (employeePage) {
      const screenshot = path.join(artifactDirectory, 'employee-evaluation-failure.png')
      await employeePage.screenshot({ path: screenshot, fullPage: true }).catch(() => undefined)
      await testInfo.attach('employee-evaluation-failure', { path: screenshot, contentType: 'image/png' }).catch(() => undefined)
    }
    for (const [index, context] of [...traceContexts, ...(employeeContext ? [employeeContext] : [])].entries()) {
      const trace = path.join(artifactDirectory, `browser-context-${index + 1}-trace.zip`)
      await context.tracing.stop({ path: trace }).catch(() => undefined)
      await testInfo.attach(`browser-context-${index + 1}-trace`, { path: trace, contentType: 'application/zip' }).catch(() => undefined)
    }
    console.error(`PHASE55_BROWSER_FAILURE ${JSON.stringify({
      message: error instanceof Error ? error.message : String(error),
      artifactDirectory,
      blockedRequests,
      pageErrors,
      apiRequests: apiRequests.slice(-30),
      adminPageText: await adminPage.locator('body').innerText().catch(() => ''),
      employeePageText: await employeePage?.locator('body').innerText().catch(() => ''),
    })}`)
    throw error
  } finally {
    await adminContext.close().catch(() => undefined)
    await registrationContext.close().catch(() => undefined)
    await employeeContext?.close().catch(() => undefined)
  }
})

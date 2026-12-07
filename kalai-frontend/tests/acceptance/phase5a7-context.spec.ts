import { expect, test, type Page } from '@playwright/test'

const frontendUrl = process.env.PHASE5A6_FRONTEND_URL as string
const apiUrl = process.env.PHASE5A6_API_URL as string

async function signIn(page: Page, email: string, password: string) {
  await page.goto(`${frontendUrl}/login`, { waitUntil: 'domcontentloaded' })
  await page.getByLabel('Email', { exact: true }).fill(email)
  await page.getByLabel('Password', { exact: true }).fill(password)
  await page.getByRole('button', { name: 'Sign in', exact: true }).click()
  await page.waitForURL(/\/dashboard$/, { timeout: 15_000 })
}

async function api(page: Page, path: string, method = 'GET', body?: Record<string, unknown>) {
  return page.evaluate(async ({ apiUrl, path, method, body }) => {
    const token = localStorage.getItem('kalai_token') || ''
    const tenantId = localStorage.getItem('kalai_tenant_id') || ''
    const headers: Record<string, string> = {
      Authorization: `Bearer ${token}`,
      'X-Tenant-ID': tenantId,
    }
    if (body) headers['Content-Type'] = 'application/json'
    const response = await fetch(`${apiUrl}${path}`, {
      method,
      headers,
      body: body ? JSON.stringify(body) : undefined,
    })
    const text = await response.text()
    return { status: response.status, body: text ? JSON.parse(text) : null }
  }, { apiUrl, path, method, body })
}

test('employee sees current upstream task context and cannot submit after permission revocation', async ({ browser }) => {
  const adminContext = await browser.newContext({ viewport: { width: 1440, height: 1000 } })
  const employeeContext = await browser.newContext({ viewport: { width: 1440, height: 1000 } })

  try {
    for (const context of [adminContext, employeeContext]) {
      await context.route('**/*', async (route) => {
        const origin = new URL(route.request().url()).origin
        if (origin === new URL(frontendUrl).origin || origin === new URL(apiUrl).origin) {
          await route.continue()
        } else {
          await route.abort('blockedbyclient')
        }
      })
    }

    const admin = await adminContext.newPage()
    await signIn(admin, 'phase55-admin@example.com', 'Phase55AcceptanceAdmin!2026')

    const role = await api(admin, '/api/professional-roles', 'POST', {
      name: 'Phase 5A7 Campaign Specialist',
      description: 'Prepares a synthetic campaign deliverable',
      responsibilities: 'Use current approved campaign context',
    })
    expect(role.status).toBe(201)
    const roleId = (role.body as Record<string, string>).id

    const invitation = await api(admin, '/api/invitations', 'POST', {
      email: 'phase5a7-context-employee@example.com',
      role: 'user',
      subroles: [roleId],
    })
    expect(invitation.status).toBe(200)
    const invitationToken = (invitation.body as Record<string, string>).invitation_token
    const registration = await admin.evaluate(async ({ apiUrl, token }) => {
      const response = await fetch(`${apiUrl}/api/auth/register`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          email: 'phase5a7-context-employee@example.com',
          username: 'phase5a7-context-employee',
          password: 'Phase5A7BrowserUser!2026',
          invitation_token: token,
        }),
      })
      const text = await response.text()
      return { status: response.status, body: text ? JSON.parse(text) : null }
    }, { apiUrl, token: invitationToken })
    expect(registration.status).toBe(200)
    const employeeId = (registration.body as Record<string, number>).id

    const accounting = await api(admin, '/api/organizational/departments', 'POST', { name: 'Phase 5A7 Accounting' })
    const marketing = await api(admin, '/api/organizational/departments', 'POST', { name: 'Phase 5A7 Marketing' })
    expect(accounting.status).toBe(201)
    expect(marketing.status).toBe(201)
    const accountingId = (accounting.body as Record<string, number>).id
    const marketingId = (marketing.body as Record<string, number>).id
    const membership = await api(
      admin,
      `/api/organizational/departments/${marketingId}/members`,
      'POST',
      { user_id: employeeId },
    )
    expect(membership.status).toBe(200)

    const reference = await api(admin, '/api/references', 'POST', {
      slug: 'phase5a7-approved-budget',
      title: 'Phase 5A7 Approved Budget',
      markdown_content: 'Synthetic approved upstream budget evidence.',
      subrole: roleId,
      category: 'brand_guidelines',
      approval_status: 'approved',
      department_id: accountingId,
    })
    expect(reference.status).toBe(200)
    const referenceId = (reference.body as Record<string, number>).id
    const referenceVersion = (reference.body as Record<string, number>).version
    const grant = await api(admin, `/api/references/${referenceId}/department-grants`, 'POST', {
      department_id: marketingId,
      operations: ['read', 'retrieve', 'evaluate'],
      allowed_roles: [roleId],
    })
    expect(grant.status).toBe(201)
    const grantId = (grant.body as Record<string, number>).id

    const handoff = await api(admin, '/api/organizational/handoffs', 'POST', {
      reference_id: referenceId,
      event_type: 'approved_budget_update',
      affected_operations: ['read', 'retrieve', 'evaluate'],
      verification_state: 'supported',
      currentness: 'current',
    })
    expect(handoff.status).toBe(201)
    expect((handoff.body as Record<string, unknown>[]).length).toBe(1)

    const task = await api(admin, '/api/task-definitions', 'POST', {
      scope: 'tenant',
      key: 'phase5a7-campaign-context',
    })
    expect(task.status).toBe(200)
    const taskId = (task.body as Record<string, string>).id
    const taskVersion = await api(admin, `/api/task-definitions/${taskId}/versions`, 'POST', {
      name: 'Prepare Campaign Communication',
      description: 'Prepare the assigned campaign communication.',
      input_schema: [],
      review_work_types: ['text'],
      professional_role_ids: [roleId],
      responsibilities: [],
      prerequisites: [{
        kind: 'reference_available',
        reference_id: referenceId,
        reason: 'Use the approved campaign budget.',
      }],
      references: [{
        reference_id: referenceId,
        reference_version: referenceVersion,
        is_required: true,
      }],
      rubrics: [],
      expected_deliverables: ['Campaign communication'],
      completion_expectations: ['Use approved current information.'],
    })
    expect(taskVersion.status).toBe(200)
    const taskVersionId = (taskVersion.body as Record<string, number>).id
    const published = await api(
      admin,
      `/api/task-definitions/${taskId}/versions/${taskVersionId}/publish`,
      'POST',
    )
    expect(published.status).toBe(200)

    const employee = await employeeContext.newPage()
    await signIn(employee, 'phase5a7-context-employee@example.com', 'Phase5A7BrowserUser!2026')
    await employee.goto(`${frontendUrl}/submit`, { waitUntil: 'domcontentloaded' })
    await employee.getByLabel('Task definition (optional)').selectOption(taskId)
    await expect(employee.getByText('Upstream context: Ready')).toBeVisible()
    const performingRole = employee.getByLabel('Performing professional role')
    await performingRole.selectOption(roleId)
    await expect(performingRole).toHaveValue(roleId)
    await expect(employee.getByText(/Phase 5A7 Approved Budget \(version 1\).*required/)).toBeVisible()
    await expect(employee.getByText(/approved_budget_update: Phase 5A7 Approved Budget/)).toBeVisible()

    const revoked = await api(
      admin,
      `/api/references/${referenceId}/department-grants/${grantId}`,
      'DELETE',
    )
    expect(revoked.status).toBe(200)
    const revokedContext = await api(
      employee,
      `/api/task-definitions/${taskId}/context`,
      'POST',
      {
        task_version_id: taskVersionId,
        professional_role_id: roleId,
        operation: 'retrieve',
      },
    )
    expect(revokedContext.status).toBe(200)
    const revokedContextBody = revokedContext.body as {
      readiness: string
      evidence: { source_id: number }[]
      requirements: { reason: string }[]
    }
    expect(revokedContextBody.readiness).not.toBe('ready')
    expect(revokedContextBody.evidence.some((item) => item.source_id === referenceId)).toBe(false)
    await employee.getByLabel('Submission title').fill('Campaign communication')
    await employee.getByLabel('Text content').fill('Current approved budget context was revoked.')
    await employee.getByRole('button', { name: 'Submit work', exact: true }).click()
    await expect(
      employee.locator('.error-box[role="alert"]').filter({
        hasText: revokedContextBody.requirements[0].reason,
      }),
    ).toBeVisible()
    await expect(employee).toHaveURL(`${frontendUrl}/submit`)
  } finally {
    await adminContext.close()
    await employeeContext.close()
  }
})

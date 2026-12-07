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

async function api(page: Page, requestPath: string, method = 'GET', body?: Record<string, unknown>) {
  return page.evaluate(async ({ apiUrl, requestPath, method, body }) => {
    const token = localStorage.getItem('kalai_token') || ''
    const tenantId = localStorage.getItem('kalai_tenant_id') || ''
    const headers: Record<string, string> = {
      Authorization: `Bearer ${token}`,
      'X-Tenant-ID': tenantId,
    }
    if (body) headers['Content-Type'] = 'application/json'
    const response = await fetch(`${apiUrl}${requestPath}`, {
      method,
      headers,
      body: body ? JSON.stringify(body) : undefined,
    })
    const text = await response.text()
    return { status: response.status, body: text ? JSON.parse(text) : null }
  }, { apiUrl, requestPath, method, body })
}

test('authorized employee receives handoff while unauthorized employee does not', async ({ browser }) => {
  const adminContext = await browser.newContext({ viewport: { width: 1440, height: 1000 } })
  const authorizedContext = await browser.newContext({ viewport: { width: 1440, height: 1000 } })
  const unauthorizedContext = await browser.newContext({ viewport: { width: 1440, height: 1000 } })

  try {
    for (const context of [adminContext, authorizedContext, unauthorizedContext]) {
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
      name: 'Phase 5A6 Marketing Reviewer',
      description: 'Synthetic notification reviewer',
      responsibilities: 'Review authorized marketing handoffs',
    })
    expect(role.status).toBe(201)
    const roleId = (role.body as Record<string, string>).id

    const invitation = await api(admin, '/api/invitations', 'POST', {
      email: 'phase5a6-authorized@example.com',
      role: 'user',
      subroles: [roleId],
    })
    expect(invitation.status).toBe(200)
    const authorizedToken = (invitation.body as Record<string, string>).invitation_token
    const authorizedRegistrationPage = await authorizedContext.newPage()
    await authorizedRegistrationPage.goto(`${frontendUrl}/login`, { waitUntil: 'domcontentloaded' })
    const registration = await authorizedRegistrationPage.evaluate(async ({ apiUrl, token }) => {
      const response = await fetch(`${apiUrl}/api/auth/register`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          email: 'phase5a6-authorized@example.com',
          username: 'phase5a6-authorized',
          password: 'Phase5A6BrowserUser!2026',
          invitation_token: token,
        }),
      })
      const text = await response.text()
      return { status: response.status, body: text ? JSON.parse(text) : null }
    }, { apiUrl, token: authorizedToken })
    expect(registration.status).toBe(200)
    const authorizedId = (registration.body as Record<string, number>).id

    const unauthorizedInvitation = await api(admin, '/api/invitations', 'POST', {
      email: 'phase5a6-unauthorized@example.com',
      role: 'user',
      subroles: [roleId],
    })
    expect(unauthorizedInvitation.status).toBe(200)
    const unauthorizedToken = (unauthorizedInvitation.body as Record<string, string>).invitation_token
    const unauthorizedRegistrationPage = await unauthorizedContext.newPage()
    await unauthorizedRegistrationPage.goto(`${frontendUrl}/login`, { waitUntil: 'domcontentloaded' })
    const unauthorizedRegistration = await unauthorizedRegistrationPage.evaluate(async ({ apiUrl, token }) => {
      const response = await fetch(`${apiUrl}/api/auth/register`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          email: 'phase5a6-unauthorized@example.com',
          username: 'phase5a6-unauthorized',
          password: 'Phase5A6BrowserUser!2026',
          invitation_token: token,
        }),
      })
      const text = await response.text()
      return { status: response.status, body: text ? JSON.parse(text) : null }
    }, { apiUrl, token: unauthorizedToken })
    expect(unauthorizedRegistration.status).toBe(200)

    const accounting = await api(admin, '/api/organizational/departments', 'POST', { name: 'Accounting' })
    const marketing = await api(admin, '/api/organizational/departments', 'POST', { name: 'Marketing' })
    expect(accounting.status).toBe(201)
    expect(marketing.status).toBe(201)
    const accountingId = (accounting.body as Record<string, number>).id
    const marketingId = (marketing.body as Record<string, number>).id

    const assigned = await api(
      admin,
      `/api/organizational/departments/${marketingId}/members`,
      'POST',
      { user_id: authorizedId },
    )
    expect(assigned.status).toBe(200)

    const reference = await api(admin, '/api/references', 'POST', {
      slug: 'phase5a6-approved-budget',
      title: 'Approved budget update',
      markdown_content: 'Synthetic approved budget update for Marketing.',
      subrole: roleId,
      category: 'brand_guidelines',
      approval_status: 'approved',
      department_id: accountingId,
    })
    expect(reference.status).toBe(200)
    const referenceId = (reference.body as Record<string, number>).id
    const grant = await api(admin, `/api/references/${referenceId}/department-grants`, 'POST', {
      department_id: marketingId,
      operations: ['read'],
      allowed_roles: [roleId],
    })
    expect(grant.status).toBe(201)

    const handoff = await api(admin, '/api/organizational/handoffs', 'POST', {
      reference_id: referenceId,
      event_type: 'approved_budget_update',
      affected_operations: ['read'],
      verification_state: 'supported',
      currentness: 'current',
    })
    expect(handoff.status).toBe(201)
    expect((handoff.body as Record<string, unknown>[]).length).toBe(1)

    const authorizedPage = await authorizedContext.newPage()
    await signIn(authorizedPage, 'phase5a6-authorized@example.com', 'Phase5A6BrowserUser!2026')
    const notifications = await api(authorizedPage, '/api/organizational/notifications')
    expect(notifications.status).toBe(200)
    expect((notifications.body as Record<string, unknown>[]).length).toBe(1)

    const unauthorizedPage = await unauthorizedContext.newPage()
    await signIn(unauthorizedPage, 'phase5a6-unauthorized@example.com', 'Phase5A6BrowserUser!2026')
    const unauthorizedNotifications = await api(unauthorizedPage, '/api/organizational/notifications')
    expect(unauthorizedNotifications.status).toBe(200)
    expect((unauthorizedNotifications.body as Record<string, unknown>[]).length).toBe(0)
  } finally {
    await adminContext.close()
    await authorizedContext.close()
    await unauthorizedContext.close()
  }
})

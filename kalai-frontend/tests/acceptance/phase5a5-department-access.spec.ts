import { expect, test, type Page } from '@playwright/test'
import { mkdir, writeFile } from 'node:fs/promises'
import path from 'node:path'

const frontendUrl = requiredEnv('PHASE5A5_FRONTEND_URL')
const apiUrl = requiredEnv('PHASE5A5_API_URL')
const resultFile = requiredEnv('PHASE5A5_RESULT_FILE')

function requiredEnv(key: string): string {
  const value = process.env[key]
  if (!value) throw new Error(`Missing required acceptance environment variable: ${key}`)
  return value
}

async function signIn(page: Page, email: string, password: string) {
  await page.goto(`${frontendUrl}/login`, { waitUntil: 'domcontentloaded' })
  await page.getByLabel('Email', { exact: true }).fill(email)
  await page.getByLabel('Password', { exact: true }).fill(password)
  await page.getByRole('button', { name: 'Sign in', exact: true }).click()
  await page.waitForURL(/\/dashboard$/, { timeout: 15_000 })
}

async function api(
  page: Page,
  requestPath: string,
  method = 'GET',
  body?: Record<string, unknown>,
) {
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
    return {
      status: response.status,
      body: text ? JSON.parse(text) as Record<string, unknown> | Record<string, unknown>[] : null,
    }
  }, { apiUrl, requestPath, method, body })
}

async function createDepartment(page: Page, name: string): Promise<number> {
  const response = await api(page, '/api/organizational/departments', 'POST', { name })
  expect(response.status).toBe(201)
  return (response.body as Record<string, number>).id
}

async function createRole(page: Page, name: string): Promise<string> {
  const response = await api(page, '/api/professional-roles', 'POST', {
    name,
    description: 'Synthetic browser acceptance role',
    responsibilities: 'Review synthetic test references',
  })
  expect(response.status).toBe(201)
  return String((response.body as Record<string, unknown>).id)
}

async function inviteEmployee(page: Page, email: string, roleId: string): Promise<number> {
  const invitation = await api(page, '/api/invitations', 'POST', {
    email,
    role: 'user',
    subroles: [roleId],
  })
  expect(invitation.status).toBe(200)
  const token = (invitation.body as Record<string, string>).invitation_token
  const registration = await page.evaluate(async ({ apiUrl, email, token }) => {
    const response = await fetch(`${apiUrl}/api/auth/register`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({
        email,
        username: email.split('@')[0],
        password: 'Phase5A5BrowserUser!2026',
        invitation_token: token,
      }),
    })
    const text = await response.text()
    return { status: response.status, body: text ? JSON.parse(text) as Record<string, unknown> : null }
  }, { apiUrl, email, token })
  expect(registration.status).toBe(200)
  return Number((registration.body as Record<string, number>).id)
}

async function createReference(
  page: Page,
  slug: string,
  title: string,
  roleId: string,
  departmentId: number,
  content: string,
): Promise<number> {
  const response = await api(page, '/api/references', 'POST', {
    slug,
    title,
    markdown_content: content,
    subrole: roleId,
    category: 'brand_guidelines',
    approval_status: 'approved',
    department_id: departmentId,
  })
  expect(response.status).toBe(200)
  return (response.body as Record<string, number>).id
}

test('authorized and unauthorized employees see only permitted company references', async ({ browser }) => {
  const contexts = [
    await browser.newContext({ viewport: { width: 1440, height: 1000 } }),
    await browser.newContext({ viewport: { width: 1440, height: 1000 } }),
  ]
  const [adminA, adminB] = await Promise.all(contexts.map((context) => context.newPage()))
  const failures: string[] = []

  try {
    for (const context of contexts) {
      await context.route('**/*', async (route) => {
        const url = route.request().url()
        const origin = new URL(url).origin
        if (
          url.startsWith('data:')
          || origin === new URL(frontendUrl).origin
          || origin === new URL(apiUrl).origin
        ) {
          await route.continue()
        } else {
          failures.push(`blocked external request: ${url}`)
          await route.abort('blockedbyclient')
        }
      })
    }

    await signIn(adminA, 'phase55-admin@example.com', 'Phase55AcceptanceAdmin!2026')
    await signIn(adminB, 'phase57-marketing-admin@example.com', 'Phase57AcceptanceAdmin!2026')

    const roleA = await createRole(adminA, 'Department Access Reviewer A')
    const roleB = await createRole(adminB, 'Department Access Reviewer B')
    const marketingA = await createDepartment(adminA, 'Marketing')
    const accountingA = await createDepartment(adminA, 'Accounting')
    const marketingB = await createDepartment(adminB, 'Marketing')
    const accountingB = await createDepartment(adminB, 'Accounting')
    const userAId = await inviteEmployee(adminA, 'phase5a5-authorized@example.com', roleA)
    const userBId = await inviteEmployee(adminB, 'phase5a5-company-b@example.com', roleB)

    const assigned = await api(
      adminA,
      `/api/organizational/departments/${marketingA}/members`,
      'POST',
      { user_id: userAId },
    )
    expect(assigned.status).toBe(200)
    const assignedB = await api(
      adminB,
      `/api/organizational/departments/${marketingB}/members`,
      'POST',
      { user_id: userBId },
    )
    expect(assignedB.status).toBe(200)

    const sharedA = await createReference(
      adminA,
      'phase5a5-shared-accounting',
      'Shared accounting budget guidance',
      roleA,
      accountingA,
      'Approved campaign budget guidance shared with Marketing A.',
    )
    const privateA = await createReference(
      adminA,
      'phase5a5-private-accounting',
      'Restricted accounting ledger',
      roleA,
      accountingA,
      'Company A restricted ledger sentinel: amber-heron-6284.',
    )
    const privateB = await createReference(
      adminB,
      'phase5a5-private-accounting',
      'Company B restricted ledger',
      roleB,
      accountingB,
      'Company B restricted ledger sentinel: silver-wren-9173.',
    )
    const grant = await api(adminA, `/api/references/${sharedA}/department-grants`, 'POST', {
      department_id: marketingA,
      operations: ['read'],
      allowed_roles: [roleA],
    })
    expect(grant.status).toBe(201)

    const employeeAContext = await browser.newContext({ viewport: { width: 1440, height: 1000 } })
    const employeeBContext = await browser.newContext({ viewport: { width: 1440, height: 1000 } })
    contexts.push(employeeAContext, employeeBContext)
    const employeeA = await employeeAContext.newPage()
    const employeeB = await employeeBContext.newPage()
    await signIn(employeeA, 'phase5a5-authorized@example.com', 'Phase5A5BrowserUser!2026')
    await signIn(employeeB, 'phase5a5-company-b@example.com', 'Phase5A5BrowserUser!2026')

    const visibleA = await api(employeeA, '/api/references')
    expect(visibleA.status).toBe(200)
    const referencesA = visibleA.body as Array<Record<string, unknown>>
    expect(referencesA.some((item) => item.id === sharedA)).toBe(true)
    expect(referencesA.some((item) => item.id === privateA)).toBe(false)
    expect(referencesA.some((item) => item.id === privateB)).toBe(false)
    expect(JSON.stringify(referencesA)).not.toContain('amber-heron-6284')

    const visibleB = await api(employeeB, '/api/references')
    expect(visibleB.status).toBe(200)
    const referencesB = visibleB.body as Array<Record<string, unknown>>
    expect(referencesB.some((item) => item.id === privateB)).toBe(false)
    const companyBTenantId = await adminB.evaluate(() => localStorage.getItem('kalai_tenant_id'))
    const crossCompany = await employeeA.evaluate(async ({ apiUrl, tenantId }) => {
      const token = localStorage.getItem('kalai_token') || ''
      const response = await fetch(`${apiUrl}/api/references`, {
        headers: {
          Authorization: `Bearer ${token}`,
          'X-Tenant-ID': tenantId,
        },
      })
      return response.status
    }, { apiUrl, tenantId: companyBTenantId || '' })
    expect(crossCompany).toBe(403)

    const unauthorizedEdit = await api(employeeA, `/api/references/${privateA}`, 'PUT', {
      title: 'Forbidden direct edit',
      markdown_content: 'This request must be denied.',
    })
    expect(unauthorizedEdit.status).toBe(403)
    expect(failures).toEqual([])
  } finally {
    await Promise.all(contexts.map((context) => context.close()))
  }

  await mkdir(path.dirname(resultFile), { recursive: true })
  await writeFile(resultFile, JSON.stringify({
    phase: '5A.5',
    authorizedIntraCompanyReference: 'visible',
    restrictedAndCrossCompanyReferences: 'not visible',
    directApiEdit: 'denied',
    externalRequestsBlocked: failures.length,
  }, null, 2))
})

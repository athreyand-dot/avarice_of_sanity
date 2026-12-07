import { useEffect, useState } from 'react'
import type { FormEvent } from 'react'
import { Button } from './components/ui/button'
import { Card, CardContent, CardHeader, CardTitle } from './components/ui/card'
import { Input } from './components/ui/input'

const scopes = [
  ['work:ingest', 'Ingest work and check readiness'],
  ['capabilities:read', 'Inspect application capabilities'],
  ['identity:resolve', 'Verify employee delegation'],
  ['readiness:validate', 'Check readiness'],
  ['guidance:advisory', 'Request advisory guidance'],
  ['guidance:review', 'Allow AI-assisted advisory guidance'],
  ['guidance:passive', 'Enable passive guidance from host work events'],
  ['guidance:passive-ai', 'Allow AI-assisted passive guidance'],
] as const

type Application = {
  id: string
  name: string
  description: string
  scopes: string[]
  disabled_at: string | null
}

type Credential = {
  id: string
  expires_at: string
  revoked_at: string | null
}

type Mapping = {
  id: string
  user_id: number
  subject: string
  revoked_at: string | null
}

type RequestApi = <T>(path: string, options?: RequestInit) => Promise<T>
const applicationsPath = '/api/external-applications'

function expiryTime(credential: Credential) {
  const value = credential.expires_at
  return Date.parse(/(?:Z|[+-]\d\d:\d\d)$/.test(value) ? value : `${value}Z`)
}

export function ExternalApplicationsPage({ request }: { request: RequestApi }) {
  const [applications, setApplications] = useState<Application[]>([])
  const [selected, setSelected] = useState('')
  const [name, setName] = useState('')
  const [description, setDescription] = useState('')
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  useEffect(() => {
    let current = true
    request<Application[]>(applicationsPath).then((items) => {
      if (current) setApplications(items)
    }).catch((cause: unknown) => {
      if (current) setError(cause instanceof Error ? cause.message : 'Could not load external applications')
    })
    return () => { current = false }
  }, [request])

  const application = applications.find((item) => item.id === selected)
  function updateApplication(updated: Application) {
    setApplications((items) => items.map((item) => item.id === updated.id ? updated : item))
  }

  async function create(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    setError('')
    setBusy(true)
    try {
      const created = await request<Application>(applicationsPath, {
        method: 'POST', body: JSON.stringify({ name, description }),
      })
      setApplications((items) => [...items, created])
      setSelected(created.id)
      setName('')
      setDescription('')
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : 'Could not register the application')
    } finally {
      setBusy(false)
    }
  }

  return (
    <section className="space-y-4">
      <h1>External applications</h1>
      {error && <p role="alert">{error}</p>}
      <Card>
        <CardHeader><CardTitle>Register an application</CardTitle></CardHeader>
        <CardContent>
          <form className="space-y-3" onSubmit={create}>
            <label className="block">Application name
              <Input required maxLength={120} value={name} onChange={(event) => setName(event.target.value)} />
            </label>
            <label className="block">Description
              <Input maxLength={2000} value={description} onChange={(event) => setDescription(event.target.value)} />
            </label>
            <Button disabled={busy || !name.trim()}>Register application</Button>
          </form>
        </CardContent>
      </Card>
      <label className="block">Registered applications
        <select className="ml-2 max-w-full" value={selected} onChange={(event) => setSelected(event.target.value)}>
          <option value="">Select an application</option>
          {applications.map((item) => <option value={item.id} key={item.id}>{item.name}</option>)}
        </select>
      </label>
      {application && <ApplicationSettings key={application.id} application={application} request={request} onChange={updateApplication} />}
    </section>
  )
}

function ApplicationSettings({ application, request, onChange }: {
  application: Application
  request: RequestApi
  onChange: (application: Application) => void
}) {
  const path = `${applicationsPath}/${application.id}`
  const [selectedScopes, setSelectedScopes] = useState(application.scopes)
  const [credentials, setCredentials] = useState<Credential[]>([])
  const [mappings, setMappings] = useState<Mapping[]>([])
  const [subject, setSubject] = useState('')
  const [userId, setUserId] = useState('')
  const [secret, setSecret] = useState('')
  const [checkedAt, setCheckedAt] = useState(() => Date.now())
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  useEffect(() => {
    let current = true
    Promise.all([request<Credential[]>(`${path}/credentials`), request<Mapping[]>(`${path}/mappings`)]).then(([keys, members]) => {
      if (current) {
        setCredentials(keys)
        setMappings(members)
        setCheckedAt(Date.now())
      }
    }).catch((cause: unknown) => {
      if (current) setError(cause instanceof Error ? cause.message : 'Could not load application settings')
    })
    return () => { current = false }
  }, [path, request])

  async function act(action: () => Promise<void>) {
    setBusy(true)
    setError('')
    setSecret('')
    try {
      await action()
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : 'Could not update the application')
    } finally {
      setCheckedAt(Date.now())
      setBusy(false)
    }
  }

  const active = credentials.find((item) => !item.revoked_at && expiryTime(item) > checkedAt)
  async function issue() {
    const endpoint = active ? `${path}/credentials/${active.id}/rotate` : `${path}/credentials`
    const { secret: issued, ...credential } = await request<Credential & { secret: string }>(endpoint, {
      method: 'POST', body: JSON.stringify({}),
    })
    setCredentials((keys) => [credential, ...keys.map((item) =>
      item.id === active?.id ? { ...item, revoked_at: new Date().toISOString() } : item,
    )])
    setSecret(issued)
  }

  return (
    <Card>
      <CardHeader><CardTitle>{application.name}</CardTitle></CardHeader>
      <CardContent className="space-y-5">
        {error && <p role="alert">{error}</p>}
        {application.description && <p>{application.description}</p>}
        <p>Status <strong>{application.disabled_at ? 'Disabled' : 'Active'}</strong></p>
        <p className="break-all">Application ID <code>{application.id}</code></p>
        <fieldset className="space-y-2" disabled={busy}>
          <legend className="font-semibold">Integration scopes</legend>
          {scopes.map(([scope, label]) => (
            <label key={scope} className="block">
              <input type="checkbox" className="mr-2" checked={selectedScopes.includes(scope)}
                onChange={(event) => setSelectedScopes((values) => event.target.checked
                  ? [...values, scope] : values.filter((item) => item !== scope))} />
              {label}
            </label>
          ))}
          <Button onClick={() => void act(async () => {
            onChange(await request<Application>(path, { method: 'PATCH', body: JSON.stringify({ scopes: selectedScopes }) }))
          })}>Save scopes</Button>
        </fieldset>
        <div className="space-y-2">
          <h2 className="font-semibold">Server credential</h2>
          <div className="flex flex-wrap gap-2">
            <Button disabled={busy || Boolean(application.disabled_at)} onClick={() => void act(issue)}>
              {active ? 'Rotate credential' : 'Issue credential'}
            </Button>
            {active && <Button variant="outline" disabled={busy} onClick={() => void act(async () => {
              await request<void>(`${path}/credentials/${active.id}`, { method: 'DELETE' })
              setCredentials((keys) => keys.map((key) => key.id === active.id ? { ...key, revoked_at: new Date().toISOString() } : key))
            })}>Revoke credential</Button>}
          </div>
          {secret && <div role="status" className="space-y-2">
            <p>Save this secret now. Kalai only shows it at issuance.</p>
            <label className="block">Issued secret<Input readOnly value={secret} autoComplete="off" spellCheck={false} /></label>
            <Button variant="outline" onClick={() => setSecret('')}>Hide issued secret</Button>
          </div>}
          {credentials.length > 0 && <ul aria-label="Credential history" className="space-y-1">
            {credentials.map((item) => <li key={item.id} className="break-all">
              <code>{item.id}</code> · {item.revoked_at ? 'Revoked' : expiryTime(item) <= checkedAt ? 'Expired' : 'Active'} · expires {new Date(expiryTime(item)).toLocaleDateString()}
            </li>)}
          </ul>}
        </div>
        <div className="space-y-2">
          <h2 className="font-semibold">Employee mappings</h2>
          <form className="space-y-2" onSubmit={(event) => {
            event.preventDefault()
            void act(async () => {
              const mapping = await request<Mapping>(`${path}/mappings`, {
                method: 'POST', body: JSON.stringify({ subject, user_id: Number(userId) }),
              })
              setMappings((items) => [mapping, ...items])
              setSubject('')
              setUserId('')
            })
          }}>
            <label className="block">Verified external subject
              <Input required maxLength={255} value={subject} onChange={(event) => setSubject(event.target.value)} />
            </label>
            <label className="block">Kalai user ID
              <Input type="number" required min={1} value={userId} onChange={(event) => setUserId(event.target.value)} />
            </label>
            <Button disabled={busy || Boolean(application.disabled_at)}>Add mapping</Button>
          </form>
          <ul aria-label="Employee mappings" className="space-y-2">
            {mappings.map((mapping) => <li key={mapping.id} className="break-all">
              {mapping.subject} · User {mapping.user_id} · <code>{mapping.id}</code>{' '}
              {mapping.revoked_at ? 'Revoked' : <Button variant="outline" disabled={busy} onClick={() => void act(async () => {
                await request<void>(`${path}/mappings/${mapping.id}`, { method: 'DELETE' })
                setMappings((items) => items.map((item) => item.id === mapping.id ? { ...item, revoked_at: new Date().toISOString() } : item))
              })}>Revoke mapping</Button>}
            </li>)}
          </ul>
        </div>
        <Button variant="outline" disabled={busy} onClick={() => void act(async () => {
          const enabled = Boolean(application.disabled_at)
          onChange(await request<Application>(path, { method: 'PATCH', body: JSON.stringify({ enabled }) }))
          setCredentials(await request<Credential[]>(`${path}/credentials`))
        })}>{application.disabled_at ? 'Enable application' : 'Disable application'}</Button>
      </CardContent>
    </Card>
  )
}

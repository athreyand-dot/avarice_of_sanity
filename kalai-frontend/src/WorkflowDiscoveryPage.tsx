import { useEffect, useState } from 'react'
import { Button } from './components/ui/button'
import { Input } from './components/ui/input'

const path = '/api/organizational/discovery'
const families = [
  ['roles', 'Professional roles'],
  ['responsibilities', 'Professional responsibilities'],
  ['tasks', 'Published tasks'],
  ['relationships', 'Explicit configuration relationships'],
] as const

type RequestApi = <T>(url: string, options?: RequestInit) => Promise<T>
type Family = typeof families[number][0]
type Policy = {
  version: number
  enabled: boolean
  families: Family[]
  audience: 'tenant_administrators' | 'tenant_administrators_and_mekanics'
  submitted_work_enabled: boolean
  employee_ids?: number[]
  notice_version: string | null
  notice_delivered: boolean
  retention_days: number | null
  advisory_enabled: boolean
  publication_handoff_enabled: boolean
  internal_links_enabled: boolean
}
type Checkpoint = { family: string; stage: string; operation_id: string }
type Run = {
  operation_id: string
  checkpoints: Checkpoint[]
  counts: { created: number; reused: number; invalidated: number }
  complete: boolean
}
type Observation = {
  id: string
  family: string
  source_locator: string
  authority: string
  capture_policy_version: number
  fact: Record<string, unknown>
}
type Notice = { enrolled: boolean; notice: string; notice_version: string | null; retention_days: number | null }
type WorkContext = {
  recognition: string
  coverage_complete: boolean
  candidates: { task_id: string; task_version_id: number; role_id: string; work_observation_ids: string[] }[]
  responsibilities: { responsibility_id: string; version_id: number }[]
  workflow: {
    stages: { id: string; kind: string; field?: string; optional?: boolean }[]
    edges: { from: string; to: string; relation: string }[]
    unresolved: string[]
  } | null
  verification: { state: string; clarification: {
    key: string; question: string; id: string | null; status: string | null
    answer?: { task_version_id: number; reference_id: number; reference_version: number; basis: string }
  } | null }
  advisory: { readiness: string; issues: { reason: string }[] } | null
}
type WorkPattern = {
  id: string
  revision: number
  verification_state: string
  task_id: string
  role_id: string
  modality: string
  observed_case_count: number
  coverage_limited: boolean
  review_modality_discrepancy: boolean
  task_observation_id: string
  work_observation_ids: string[]
}

export function WorkflowNoticePage({ request }: { request: RequestApi }) {
  const [notice, setNotice] = useState<Notice>()
  const [error, setError] = useState('')
  useEffect(() => {
    let active = true
    request<Notice>(`${path}/employee-notice`).then((value) => {
      if (active) setNotice(value)
    }).catch(() => {
      if (active) setError('Workflow discovery notice is unavailable.')
    })
    return () => { active = false }
  }, [request])
  return <section className="stack-panel">
    <h1>Workflow discovery notice</h1>
    {error && <p role="alert">{error}</p>}
    {notice && <>
      <p>{notice.notice}</p>
      <p>{notice.enrolled ? `Your work metadata is enrolled under notice ${notice.notice_version}. Retention is ${notice.retention_days} days from submission creation.` : 'Your work metadata is outside the current discovery enrollment.'}</p>
    </>}
    {!notice && !error && <p>Loading notice…</p>}
  </section>
}

export function WorkflowDiscoveryPage({ request }: { request: RequestApi }) {
  const [policy, setPolicy] = useState<Policy>()
  const [savedEnabled, setSavedEnabled] = useState(false)
  const [employeeIds, setEmployeeIds] = useState('')
  const [run, setRun] = useState<Run>()
  const [checkpoints, setCheckpoints] = useState<Checkpoint[]>([])
  const [observations, setObservations] = useState<Observation[]>([])
  const [patterns, setPatterns] = useState<WorkPattern[]>([])
  const [workContext, setWorkContext] = useState<WorkContext>()
  const [contextObservation, setContextObservation] = useState<string>()
  const [patternNext, setPatternNext] = useState<string | null>(null)
  const [next, setNext] = useState<string | null>(null)
  const [purgeNext, setPurgeNext] = useState<string | null>(null)
  const [feedback, setFeedback] = useState('')
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)

  useEffect(() => {
    let active = true
    request<Policy>(`${path}/policy`).then(async (value) => {
      if (!active) return
      setPolicy(value)
      setSavedEnabled(value.enabled)
      setEmployeeIds(value.employee_ids?.join(', ') ?? '')
      if (!value.enabled) return
      const status = await request<{ checkpoints: Checkpoint[] }>(`${path}/status`)
      if (active) setCheckpoints(status.checkpoints)
    }).catch((cause: unknown) => {
      if (active) setError(cause instanceof Error ? cause.message : 'Discovery policy is unavailable.')
    })
    return () => { active = false }
  }, [request])

  async function perform(action: () => Promise<void>) {
    setBusy(true)
    setError('')
    setFeedback('')
    try {
      await action()
    } catch (cause) {
      setObservations([])
      setNext(null)
      setPatterns([])
      setWorkContext(undefined)
      setPatternNext(null)
      setError(cause instanceof Error ? cause.message : 'Discovery operation failed.')
    } finally {
      setBusy(false)
    }
  }

  if (!policy) return <section><h1>Workflow evidence</h1><p role={error ? 'alert' : 'status'}>{error || 'Loading policy…'}</p></section>
  const current = policy
  const clarification = workContext?.verification.clarification
  const contextUrl = contextObservation ? `${path}/context/${encodeURIComponent(contextObservation)}` : undefined
  const patternAccess = current.employee_ids !== undefined && current.submitted_work_enabled && current.families.includes('tasks')
  const operation = checkpoints.find((checkpoint) => checkpoint.stage !== 'complete')?.operation_id

  function savePolicy() {
    void perform(async () => {
      const workEnabled = current.enabled && current.submitted_work_enabled
      const enrolled = workEnabled ? employeeIds.split(',').map((item) => Number(item.trim())) : []
      if (enrolled.some((item) => !Number.isSafeInteger(item) || item < 1)) {
        throw new Error('Enter comma-separated positive employee IDs.')
      }
      const updated = await request<Policy>(`${path}/policy`, {
        method: 'PUT',
        body: JSON.stringify({
          expected_version: current.version,
          enabled: current.enabled,
          families: current.families,
          audience: current.audience,
          submitted_work_enabled: workEnabled,
          employee_ids: enrolled,
          notice_version: workEnabled ? current.notice_version : null,
          notice_delivered: workEnabled && current.notice_delivered,
          retention_days: workEnabled ? current.retention_days : null,
          advisory_enabled: workEnabled && current.families.includes('tasks') && current.advisory_enabled,
          publication_handoff_enabled: workEnabled && current.families.includes('tasks') && current.publication_handoff_enabled,
          internal_links_enabled: workEnabled && current.families.includes('tasks') && current.internal_links_enabled,
        }),
      })
      if (updated.version !== current.version) {
        setCheckpoints([])
        setRun(undefined)
        setObservations([])
        setPatterns([])
        setWorkContext(undefined)
        setPatternNext(null)
        setNext(null)
        setPurgeNext(null)
      }
      setPolicy(updated)
      setSavedEnabled(updated.enabled)
      setEmployeeIds(updated.employee_ids?.join(', ') ?? '')
      setFeedback('Discovery policy saved.')
    })
  }

  function readObservations(cursor: string | null) {
    void perform(async () => {
      const result = await request<{ observations: Observation[]; next: string | null }>(
        `${path}/observations${cursor ? `?after=${encodeURIComponent(cursor)}` : ''}`,
      )
      setObservations(result.observations)
      setNext(result.next)
      if (!result.observations.length && !result.next) setFeedback('No current observations on this page.')
    })
  }

  function readPatterns(cursor: string | null) {
    void perform(async () => {
      const result = await request<{ patterns: WorkPattern[]; next: string | null }>(
        `${path}/patterns${cursor ? `?after=${encodeURIComponent(cursor)}` : ''}`,
      )
      setPatterns(result.patterns)
      setPatternNext(result.next)
      if (!result.patterns.length && !result.next) setFeedback('No current work patterns on this page.')
    })
  }

  return <section className="stack-panel">
    <h1>Workflow evidence</h1>
    <p>Discovery records authorized source facts. Recurring work patterns are available for administrative review.</p>
    <form onSubmit={(event) => { event.preventDefault(); savePolicy() }}>
      <fieldset disabled={busy}>
        <legend>Discovery policy · version {current.version}</legend>
        <label><input type="checkbox" checked={current.enabled} onChange={(event) => setPolicy({ ...current, enabled: event.target.checked })} /> Enable discovery</label>
        {families.map(([family, label]) => <div key={family}><label>
          <input type="checkbox" checked={current.families.includes(family)} onChange={(event) => setPolicy({
            ...current,
            families: event.target.checked ? [...current.families, family] : current.families.filter((item) => item !== family),
          })} /> {label}
        </label></div>)}
        <label>Discovery audience <select value={current.audience} onChange={(event) => setPolicy({
          ...current,
          audience: event.target.value === 'tenant_administrators' ? 'tenant_administrators' : 'tenant_administrators_and_mekanics',
        })}>
          <option value="tenant_administrators">Tenant administrators</option>
          <option value="tenant_administrators_and_mekanics">Tenant administrators and authorized Mekanics</option>
        </select></label>
        {current.employee_ids !== undefined && <div>
          <label><input type="checkbox" checked={current.enabled && current.submitted_work_enabled} disabled={!current.enabled} onChange={(event) => setPolicy({ ...current, submitted_work_enabled: event.target.checked })} /> Include separately authorized submitted-work metadata</label>
          {current.enabled && current.submitted_work_enabled && <>
            <label>Enrolled employee IDs <Input value={employeeIds} onChange={(event) => {
              setEmployeeIds(event.target.value)
              setPolicy({ ...current, notice_delivered: false })
            }} required /></label>
            <label>Delivered notice version <Input value={current.notice_version ?? ''} onChange={(event) => setPolicy({ ...current, notice_version: event.target.value, notice_delivered: false })} required /></label>
            <label>Approved retention in days <Input type="number" min={1} max={365} value={current.retention_days ?? ''} onChange={(event) => setPolicy({ ...current, retention_days: event.target.valueAsNumber || null })} required /></label>
            <label><input type="checkbox" checked={current.notice_delivered} onChange={(event) => setPolicy({ ...current, notice_delivered: event.target.checked })} required /> Each listed employee received the notice and is authorized for this purpose</label>
            {current.families.includes('tasks') && <div>
              <label><input type="checkbox" checked={current.advisory_enabled} onChange={(event) => setPolicy({ ...current, advisory_enabled: event.target.checked })} /> Enable administrator advisory checks</label>
              <label><input type="checkbox" checked={current.publication_handoff_enabled} onChange={(event) => setPolicy({ ...current, publication_handoff_enabled: event.target.checked })} /> Enable publication previews for explicitly reused tasks</label>
              <label><input type="checkbox" checked={current.internal_links_enabled} onChange={(event) => setPolicy({ ...current, internal_links_enabled: event.target.checked, notice_delivered: false })} /> Inspect exact file-input links between enrolled submissions</label>
            </div>}
          </>}
        </div>}
        <Button type="submit">Save discovery policy</Button>
      </fieldset>
    </form>
    <div>
      <Button disabled={busy || !savedEnabled} onClick={() => void perform(async () => {
        const result = await request<Run>(`${path}/run`, {
          method: 'POST', body: JSON.stringify(operation ? { operation_id: operation } : {}),
        })
        setRun(result)
        setCheckpoints(result.checkpoints)
        setObservations([])
        setPatterns([])
        setWorkContext(undefined)
        setPatternNext(null)
        setNext(null)
      })}>{operation ? 'Continue discovery' : 'Run discovery'}</Button>{' '}
      <Button disabled={busy || !savedEnabled} onClick={() => readObservations(null)}>View current observations</Button>{' '}
      {patternAccess &&
        <Button disabled={busy || !savedEnabled} onClick={() => readPatterns(null)}>View work patterns</Button>}{' '}
      {current.employee_ids !== undefined && <Button disabled={busy} onClick={() => void perform(async () => {
        const result = await request<{ complete: boolean; next: string | null }>(
          `${path}/purge-work${purgeNext ? `?after=${encodeURIComponent(purgeNext)}` : ''}`, { method: 'POST' },
        )
        setPurgeNext(result.next)
        setObservations([])
        setPatterns([])
        setWorkContext(undefined)
        setPatternNext(null)
        setNext(null)
        setFeedback(result.complete ? 'Submitted-work retention cleanup complete.' : 'A cleanup page finished. Continue cleanup to scan the next page.')
      })}>{purgeNext ? 'Continue retention cleanup' : 'Run retention cleanup'}</Button>}
    </div>
    {error && <p role="alert">{error}</p>}
    {feedback && <p role="status">{feedback}</p>}
    {run && <p role="status">{run.complete ? 'Discovery pass complete.' : 'Discovery pass in progress.'} Last batch recorded {run.counts.created} new, {run.counts.reused} reused and {run.counts.invalidated} invalidated observations.</p>}
    {checkpoints.length > 0 && <ul>{checkpoints.map((item) => <li key={item.family}>{item.family.replaceAll('_', ' ')} · {item.stage}</li>)}</ul>}
    {observations.map((observation) => <details key={observation.id}>
      <summary>{observation.source_locator}</summary>
      <p>{observation.authority.replaceAll('_', ' ')} · capture policy {observation.capture_policy_version}</p>
      <pre>{JSON.stringify(observation.fact, null, 2)}</pre>
      {patternAccess && observation.family === 'submitted_work' && <>
        <Button disabled={busy} onClick={() => void perform(async () => {
          setWorkContext(await request<WorkContext>(`${path}/context/${encodeURIComponent(observation.id)}`))
          setContextObservation(observation.id)
        })}>Inspect work context</Button>{' '}
        {current.advisory_enabled && <Button disabled={busy} onClick={() => void perform(async () => {
          setWorkContext(await request<WorkContext>(`${path}/context/${encodeURIComponent(observation.id)}/advisory`, { method: 'POST' }))
          setContextObservation(observation.id)
        })}>Check advisory readiness</Button>}{' '}
      </>}
      {patternAccess && observation.family === 'submitted_work' && observation.fact.task_id != null &&
        observation.fact.role_id != null && <Button disabled={busy} onClick={() => void perform(async () => {
        const pattern = await request<WorkPattern>(`${path}/patterns/${encodeURIComponent(observation.id)}`, {
          method: 'POST',
        })
        setPatterns([pattern])
        setPatternNext(null)
      })}>Assess recurrence</Button>}
    </details>)}
    {next && <Button disabled={busy} onClick={() => readObservations(next)}>Next observations</Button>}
    {patterns.map((pattern) => <article key={pattern.id}>
      <h2>{pattern.modality} work · {pattern.verification_state}</h2>
      <p>Task {pattern.task_id} · role {pattern.role_id} · assessment revision {pattern.revision}</p>
      <p>{pattern.observed_case_count} distinct {pattern.observed_case_count === 1 ? 'submission' : 'submissions'}
        {pattern.coverage_limited ? ' in the bounded assessment' : ''}</p>
      {pattern.review_modality_discrepancy && <p>The recorded modality differs from the published task review configuration.</p>}
      <details>
        <summary>Evidence observations</summary>
        <p>Published task · {pattern.task_observation_id}</p>
        <ul>{pattern.work_observation_ids.map((id) => <li key={id}>{id}</li>)}</ul>
      </details>
    </article>)}
    {workContext && <article>
      <h2>Work context · {workContext.recognition.replaceAll('_', ' ')}</h2>
      {!workContext.coverage_complete && <p>The bounded search did not verify all candidate evidence.</p>}
      {workContext.candidates.map((candidate) => <p key={candidate.task_id}>
        Task {candidate.task_id} · version {candidate.task_version_id} · {candidate.work_observation_ids.length} related submissions
      </p>)}
      {workContext.responsibilities.length > 0 && <ul>{workContext.responsibilities.map((item) =>
        <li key={item.responsibility_id}>Configured responsibility {item.responsibility_id} · version {item.version_id}</li>)}</ul>}
      {workContext.workflow && <details>
        <summary>Candidate workflow</summary>
        <ul>{workContext.workflow.stages.map((stage) => <li key={stage.id}>
          {stage.kind.replaceAll('_', ' ')} {stage.field}{stage.optional ? ' (optional)' : ''}
        </li>)}</ul>
        <ul>{workContext.workflow.edges.map((edge) => <li key={`${edge.from}:${edge.to}`}>{edge.relation.replaceAll('_', ' ')} · {edge.from} → {edge.to}</li>)}</ul>
      </details>}
      {clarification && contextUrl && <section>
        <p>{clarification.question}</p>
        {clarification.status && <p>Clarification · {clarification.status}</p>}
        {(!clarification.id || clarification.status === 'invalidated' || clarification.status === 'rejected') &&
          <Button disabled={busy} onClick={() => void perform(async () => {
            await request(`${contextUrl}/clarifications`, { method: 'POST' })
            setWorkContext(await request<WorkContext>(contextUrl))
          })}>{clarification.id ? 'Reopen clarification' : 'Open clarification'}</Button>}
        {clarification.status === 'pending' && workContext.candidates.length > 0 && <form onSubmit={(event) => {
          event.preventDefault()
          const data = new FormData(event.currentTarget)
          void perform(async () => {
            await request(`${contextUrl}/clarifications/${clarification.id}/answer`, {
              method: 'PUT', body: JSON.stringify({
                task_version_id: Number(data.get('task_version_id')), reference_id: Number(data.get('reference_id')),
                reference_version: Number(data.get('reference_version')), basis: data.get('basis'),
              }),
            })
            setWorkContext(await request<WorkContext>(contextUrl))
          })
        }}>
          <label>Published task version <select name="task_version_id">
            {workContext.candidates.map((candidate) => <option key={candidate.task_version_id} value={candidate.task_version_id}>
              {candidate.task_id} · version ID {candidate.task_version_id}
            </option>)}
          </select></label>
          <label>Approved reference ID <Input name="reference_id" type="number" min={1} required /></label>
          <label>Reference version <Input name="reference_version" type="number" min={1} required /></label>
          <label>Evidence basis <select name="basis"><option value="objective">Objective</option><option value="output">Output</option></select></label>
          <Button type="submit" disabled={busy}>Submit for independent review</Button>
        </form>}
        {clarification.status === 'answered' && clarification.answer && <>
          <p>Task version ID {clarification.answer.task_version_id} · approved reference {clarification.answer.reference_id}, version {clarification.answer.reference_version} · {clarification.answer.basis}</p>
          <p>Review the approved reference and confirm that it applies to this work. The answering administrator cannot review their own answer.</p>
          {(['approve', 'reject'] as const).map((decision) => <Button key={decision} disabled={busy} onClick={() => void perform(async () => {
            await request(`${contextUrl}/clarifications/${clarification.id}/review`, {
              method: 'POST', body: JSON.stringify({ decision }),
            })
            setWorkContext(await request<WorkContext>(contextUrl))
          })}>{decision === 'approve' ? 'Approve answer' : 'Reject answer'}</Button>)}
        </>}
      </section>}
      {workContext.advisory && <>
        <p>Advisory readiness · {workContext.advisory.readiness.replaceAll('_', ' ')}</p>
        <ul>{workContext.advisory.issues.map((issue) => <li key={issue.reason}>{issue.reason}</li>)}</ul>
      </>}
    </article>}
    {patternNext && <Button disabled={busy} onClick={() => readPatterns(patternNext)}>Next work patterns</Button>}
  </section>
}

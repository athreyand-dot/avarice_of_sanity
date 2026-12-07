import { useEffect, useState } from 'react'
import type { FormEvent } from 'react'
import { Button } from './components/ui/button'

type RequestApi = <T>(path: string, options?: RequestInit) => Promise<T>
type Policy = { revision: number; enabled: boolean; notice_version?: string; retention_days?: number; minimum_cases?: number; minimum_holdout?: number }
type Notice = { enrolled: boolean; retention_days: number | null }
type Feedback = { id: string; kind: string; submission_id: number; validation: string; reason: string | null; provenance: unknown }
type Candidate = { id: string; state: string; target: unknown; source_ids: string[] }
type Shadow = { id: string; passed: boolean; metrics: Record<string, number> }
type Pattern = { criterion_key: string; independent_cases: number; state: string }
type Version = { id: string; state: string; revision: number; source_current: boolean; shadow: Shadow }
type HostFeedback = { id: string; kind: string; work_id: string; work_revision: string; finding_id: string; task_definition_id: string | null }
type Page<T> = { items: T[]; next: string | null }
const root = '/api/learning'
const kinds = {
  reference_useful: 'Useful approved reference',
  reference_irrelevant: 'Irrelevant approved reference',
  employee_correction: 'Work correction',
  manager_correction: 'Recorded manager correction',
  evaluation_result: 'Formal evaluation result',
  revision: 'Recorded work revision',
  guidance_accepted: 'Explicitly accept evaluated guidance',
  guidance_rejected: 'Explicitly reject evaluated guidance',
  verified_outcome: 'Approved work outcome',
  clarification_reused: 'Approved clarification reused',
  workflow_correction: 'Validated workflow correction',
  guidance_preference: 'Guidance preference',
  retrieval_query_improved: 'Retrieval query improvement',
}
const post = (body: unknown): RequestInit => ({ method: 'POST', body: JSON.stringify(body) })

export function LearningPage({ request, administrator }: { request: RequestApi; administrator: boolean }) {
  const [policy, setPolicy] = useState<Policy>({ revision: 0, enabled: false })
  const [notice, setNotice] = useState<Notice>()
  const [feedback, setFeedback] = useState<Page<Feedback>>({ items: [], next: null })
  const [candidates, setCandidates] = useState<Page<Candidate>>({ items: [], next: null })
  const [versions, setVersions] = useState<Page<Version>>({ items: [], next: null })
  const [lastRun, setLastRun] = useState<Shadow>()
  const [recordedFeedback, setRecordedFeedback] = useState<string>()
  const [corrections, setCorrections] = useState<{ patterns: Pattern[]; coverage_limited: boolean }>()
  const [hostFeedback, setHostFeedback] = useState<Page<HostFeedback>>({ items: [], next: null })
  const [kind, setKind] = useState<keyof typeof kinds>('reference_useful')
  const [status, setStatus] = useState('')
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)
  const [purgeNext, setPurgeNext] = useState<string | null>(null)
  const [monitorNext, setMonitorNext] = useState<string | null>(null)

  useEffect(() => {
    let current = true
    request<Notice>(root + '/notice').then(value => { if (current) setNotice(value) })
      .catch((cause: Error) => { if (current) setError(cause.message) })
    if (administrator) {
      request<Policy>(root + '/policy').then(value => { if (current) setPolicy(value) })
        .catch((cause: Error) => { if (current) setError(cause.message) })
    }
    return () => { current = false }
  }, [request, administrator])

  async function perform(action: () => Promise<void>) {
    setError('')
    setStatus('')
    setBusy(true)
    try {
      await action()
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : 'Learning request failed.')
    } finally {
      setBusy(false)
    }
  }

  function submitFeedback(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    const data = new FormData(event.currentTarget)
    const body: Record<string, number | string> = { kind }
    for (const field of ['submission_id', 'revision_id', 'reference_id', 'reference_version', 'evaluation_id', 'manager_review_id']) {
      const value = data.get(field)
      if (value) body[field] = Number(value)
    }
    for (const field of ['clarification_id', 'workflow_variant_id', 'preference_key', 'query_fingerprint', 'adaptation_scope', 'adaptation_scope_id']) {
      const value = data.get(field)
      if (typeof value === 'string' && value.trim()) body[field] = value.trim()
    }
    void perform(async () => {
      const result = await request<{ id: string; reused: boolean }>(root + '/feedback', post(body))
      setRecordedFeedback(result.id)
      setStatus(result.reused ? 'This feedback was already recorded.' : 'Feedback recorded for review.')
    })
  }

  function submitPolicy(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    const data = new FormData(event.currentTarget)
    void perform(async () => {
      const result = await request<Policy>(root + '/policy', {
        ...post({
          expected_revision: policy.revision, enabled: data.has('enabled'), notice_delivered: data.has('notice_delivered'),
          notice_version: data.get('notice_version'), retention_days: Number(data.get('retention_days')),
          minimum_cases: Number(data.get('minimum_cases')), minimum_holdout: Number(data.get('minimum_holdout')),
        }),
        method: 'PUT',
      })
      setPolicy(result)
      setNotice(await request<Notice>(root + '/notice'))
      setFeedback({ items: [], next: null })
      setCandidates({ items: [], next: null })
      setVersions({ items: [], next: null })
      setStatus('Learning policy saved.')
    })
  }

  function readQueue<T>(name: string, setPage: (value: Page<T>) => void, after?: string) {
    return perform(async () => {
      setPage(await request<Page<T>>(root + '/' + name + (after ? '?after=' + encodeURIComponent(after) : '')))
    })
  }

  return <section className="card">
    <h1>Feedback and learning</h1>
    <p>Kalai stores feedback with its exact work version and supporting records. Independent review is required before feedback can change guidance.</p>
    {notice?.enrolled && <p>Feedback is available for your enrolled work. The current retention period is {notice.retention_days} days.</p>}
    {notice && !notice.enrolled && !administrator && <p>Feedback collection is unavailable for your account.</p>}
    {error && <p role="alert">{error}</p>}
    {status && <p role="status">{status}</p>}

    {administrator && <form key={policy.revision} onSubmit={submitPolicy}>
      <h2>Tenant policy</h2>
      <label><input name="enabled" type="checkbox" defaultChecked={policy.enabled} /> Enable feedback processing</label>
      <label>Delivered notice version <input name="notice_version" required maxLength={40} defaultValue={policy.notice_version} /></label>
      <label><input name="notice_delivered" type="checkbox" /> Confirm the feedback notice was delivered</label>
      <label>Retention days <input name="retention_days" type="number" required min={1} max={365} defaultValue={policy.retention_days} /></label>
      <label>Minimum independent work cases <input name="minimum_cases" type="number" min={2} max={25} required defaultValue={policy.minimum_cases} /></label>
      <label>Minimum independent holdout cases <input name="minimum_holdout" type="number" min={2} max={25} required defaultValue={policy.minimum_holdout} /></label>
      <Button type="submit" disabled={busy}>Save policy</Button>
    </form>}

    {(notice?.enrolled || administrator && policy.enabled) && <form onSubmit={submitFeedback}>
      <h2>Submit feedback</h2>
      <label>Feedback type <select value={kind} onChange={event => setKind(event.target.value as keyof typeof kinds)}>
        {Object.entries(kinds).map(([value, label]) => <option key={value} value={value}>{label}</option>)}
      </select></label>
      <label>Submission ID <input type="number" min={1} name="submission_id" required /></label>
      <label>Current revision ID <input type="number" min={1} name="revision_id" required={kind === 'revision'} /></label>
      {kind.startsWith('reference_') && <>
        <label>Reference ID <input type="number" min={1} name="reference_id" required /></label>
        <label>Reference version <input type="number" min={1} name="reference_version" required /></label>
      </>}
      <label>Evaluation ID <input type="number" min={1} name="evaluation_id" required={
        ['evaluation_result', 'manager_correction', 'verified_outcome', 'guidance_accepted', 'guidance_rejected'].includes(kind)
      } /></label>
      {(kind === 'manager_correction' || kind === 'verified_outcome') &&
        <label>Manager review ID <input type="number" min={1} name="manager_review_id" required /></label>}
      {kind === 'clarification_reused' &&
        <label>Clarification ID <input name="clarification_id" required maxLength={100} /></label>}
      {kind === 'workflow_correction' &&
        <label>Workflow variant ID <input name="workflow_variant_id" required maxLength={100} /></label>}
      {kind === 'guidance_preference' &&
        <label>Preference key <input name="preference_key" required maxLength={100} /></label>}
      {kind === 'retrieval_query_improved' &&
        <label>Query fingerprint <input name="query_fingerprint" required pattern="[0-9a-f]{64}" /></label>}
      <label>Adaptation scope <select name="adaptation_scope" defaultValue="">
        <option value="">Exact work scope</option>
        <option value="individual">Individual</option>
        <option value="task">Task</option>
        <option value="role">Role</option>
        <option value="department">Department</option>
        <option value="brand">Brand</option>
        <option value="product">Product</option>
        <option value="tenant">Tenant</option>
      </select></label>
      <label>Adaptation scope ID <input name="adaptation_scope_id" maxLength={100} /></label>
      <Button type="submit" disabled={busy}>Record feedback</Button>
    </form>}
    {recordedFeedback && <Button disabled={busy} onClick={() => void perform(async () => {
      await request(root + '/feedback/' + recordedFeedback, { method: 'DELETE' })
      setRecordedFeedback(undefined)
      setStatus('Your feedback was removed.')
    })}>Remove my last recorded feedback</Button>}

    {administrator && <>
      <h2>Review and retention</h2>
      <Button disabled={busy || !policy.enabled} onClick={() => void readQueue('feedback', setFeedback)}>Load feedback</Button>{' '}
      <Button disabled={busy || !policy.enabled} onClick={() => void readQueue('candidates', setCandidates)}>Load candidates</Button>{' '}
      <Button disabled={busy || !policy.enabled} onClick={() => void readQueue('versions', setVersions)}>Load versions</Button>{' '}
      <Button disabled={busy} onClick={() => void readQueue('host-feedback', setHostFeedback)}>Load host feedback</Button>{' '}
      <Button disabled={busy} onClick={() => void perform(async () => {
        const result = await request<{ suspended: number; next: string | null }>(
          root + '/monitor' + (monitorNext ? '?after=' + encodeURIComponent(monitorNext) : ''), { method: 'POST' },
        )
        setMonitorNext(result.next)
        setStatus(`${result.suspended} versions suspended in this monitoring page.`)
      })}>{monitorNext ? 'Check next versions' : 'Check active versions'}</Button>{' '}
      <Button disabled={busy} onClick={() => void perform(async () => {
        const result = await request<{ removed: number; next: string | null }>(
          root + '/purge' + (purgeNext ? '?after=' + encodeURIComponent(purgeNext) : ''), { method: 'POST' },
        )
        setPurgeNext(result.next)
        setStatus(`${result.removed} feedback records purged in this page.`)
        setFeedback({ items: [], next: null })
      })}>{purgeNext ? 'Continue feedback purge' : 'Purge ineligible feedback'}</Button>

      {feedback.items.map(row => <details key={row.id}>
        <summary>{kinds[row.kind as keyof typeof kinds]} for submission {row.submission_id} · {row.validation}</summary>
        <p>{row.id}</p>
        <p>{row.reason?.replaceAll('_', ' ')}</p>
        <pre>{JSON.stringify(row.provenance, null, 2)}</pre>
        {['confirm', 'reject', 'requires_clarification'].map(decision =>
          <Button key={decision} disabled={busy} onClick={() => void perform(async () => {
            const reviewed = await request<Feedback>(root + '/feedback/' + row.id + '/validate', post({ decision }))
            setFeedback({ ...feedback, items: feedback.items.map(item => item.id === reviewed.id ? reviewed : item) })
          })}>{decision.replaceAll('_', ' ')}</Button>)}
        {row.validation === 'eligible' && <Button disabled={busy} onClick={() => void perform(async () => {
          const candidate = await request<Candidate>(root + '/candidates', post({ feedback_id: row.id }))
          setCandidates({ items: [candidate], next: null })
        })}>Assess learning candidate</Button>}{' '}
        {row.kind === 'manager_correction' && row.validation === 'observed' &&
          <Button disabled={busy} onClick={() => void perform(async () => {
            setCorrections(await request<{ patterns: Pattern[]; coverage_limited: boolean }>(
              root + '/patterns/' + row.id, { method: 'POST' },
            ))
          })}>Inspect recurring corrections</Button>}{' '}
        <Button disabled={busy} onClick={() => void perform(async () => {
          await request(root + '/feedback/' + row.id, { method: 'DELETE' })
          setFeedback({ ...feedback, items: feedback.items.filter(item => item.id !== row.id) })
          setCandidates({ items: [], next: null })
          setVersions({ items: [], next: null })
          setStatus('Feedback and dependent learning removed.')
        })}>Delete feedback</Button>
      </details>)}
      {corrections && <>
        <h3>Observed correction patterns</h3>
        {corrections.coverage_limited && <p>The current evidence exceeds the assessment limit.</p>}
        <ul>{corrections.patterns.map(pattern => <li key={pattern.criterion_key}>
          {pattern.criterion_key} · {pattern.independent_cases} cases · {pattern.state.replaceAll('_', ' ')}
        </li>)}</ul>
      </>}
      {feedback.next && <Button disabled={busy} onClick={() => void readQueue('feedback', setFeedback, feedback.next || undefined)}>Next feedback</Button>}
      {hostFeedback.items.length > 0 && <>
        <h3>Trusted host feedback</h3>
        <ul>{hostFeedback.items.map(row => <li key={row.id}>
          {row.kind} · work {row.work_id} revision {row.work_revision} · finding {row.finding_id.slice(0, 12)}
        </li>)}</ul>
      </>}

      {candidates.items.map(row => <details key={row.id}>
        <summary>Reference candidate · {row.state}</summary>
        <pre>{JSON.stringify({ id: row.id, target: row.target, sources: row.source_ids }, null, 2)}</pre>
        <form onSubmit={event => {
          event.preventDefault()
          const data = new FormData(event.currentTarget)
          void perform(async () => {
            const feedback_ids = String(data.get('holdout')).split(/[\s,]+/).filter(Boolean)
            setLastRun(await request<Shadow>(root + '/candidates/' + row.id + '/submit-shadow', post({ feedback_ids })))
          })
        }}>
          <label>Independent holdout feedback IDs <input name="holdout" required /></label>
          <Button type="submit" disabled={busy}>Run shadow comparison</Button>
        </form>
        <form onSubmit={event => {
          event.preventDefault()
          const data = new FormData(event.currentTarget)
          const decision = String(data.get('decision'))
          const run = String(data.get('run_id') || '')
          void perform(async () => {
            await request(root + '/candidates/' + row.id + '/approve', post({
              decision, reason: data.get('reason'), ...(run ? { run_id: run } : {}),
            }))
            setCandidates(await request<Page<Candidate>>(root + '/candidates'))
            setVersions(await request<Page<Version>>(root + '/versions'))
            setStatus('Candidate decision recorded.')
          })
        }}>
          <label>Decision <select name="decision"><option value="approve">Approve</option><option value="reject">Reject</option>
            <option value="requires_clarification">Request clarification</option></select></label>
          <label>Reason <select name="reason"><option value="evidence_reviewed">Evidence reviewed</option>
            <option value="insufficient_evidence">Insufficient evidence</option>
            <option value="scope_correction_required">Scope correction required</option><option value="regression">Regression</option></select></label>
          <label>Passing shadow run ID <input name="run_id" /></label>
          <Button type="submit" disabled={busy}>Record decision</Button>
        </form>
      </details>)}
      {lastRun && <p role="status">Shadow run {lastRun.id} {lastRun.passed ? 'passed' : 'failed'}. Baseline {lastRun.metrics.baseline_hits} of {lastRun.metrics.case_count}, candidate {lastRun.metrics.candidate_hits} of {lastRun.metrics.case_count}.</p>}
      {candidates.next && <Button disabled={busy} onClick={() => void readQueue('candidates', setCandidates, candidates.next || undefined)}>Next candidates</Button>}

      {versions.items.map(row => <details key={row.id}>
        <summary>Learning version · {row.source_current ? row.state : 'evidence unavailable'}</summary>
        <p>{row.id} · revision {row.revision}</p>
        <pre>{JSON.stringify(row.shadow.metrics, null, 2)}</pre>
        <form onSubmit={event => {
          event.preventDefault()
          const data = new FormData(event.currentTarget)
          void perform(async () => {
            await request(root + '/versions/' + row.id + '/' + data.get('action'), post({
              expected_revision: row.revision, rollout_percent: Number(data.get('rollout')),
            }))
            setVersions(await request<Page<Version>>(root + '/versions'))
            setStatus('Version updated.')
          })
        }}>
          <label>Action <select name="action"><option value="activate">Activate</option><option value="suspend">Suspend</option>
            <option value="rollback">Restore prior version</option></select></label>
          <label>Rollout percent <input name="rollout" type="number" min={1} max={100} defaultValue={100} required /></label>
          <Button type="submit" disabled={busy}>Apply version action</Button>
        </form>
      </details>)}
      {versions.next && <Button disabled={busy} onClick={() => void readQueue('versions', setVersions, versions.next || undefined)}>Next versions</Button>}
    </>}
  </section>
}

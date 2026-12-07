import { randomUUID } from 'node:crypto'
import { setTimeout as sleep } from 'node:timers/promises'
import {
  GUIDANCE_PATH, GUIDANCE_RESULT_SCHEMA, GUIDANCE_SCHEMA,
  HOST_FEEDBACK_PATH, HOST_FEEDBACK_RESULT_SCHEMA, HOST_FEEDBACK_SCHEMA,
  INGESTION_PATH, MAX_ENVELOPE_BYTES, MAX_GUIDANCE_BYTES, RECEIPT_SCHEMA, WORK_SCHEMA,
  PASSIVE_PATH, PASSIVE_EVENT_SCHEMA, PASSIVE_RESULT_SCHEMA,
} from './generated.js'
import type {
  GuidanceRequest, GuidanceResult, HostFeedback, HostFeedbackResult,
  PassiveEvent, PassiveResult, ReadinessState, WorkEnvelope, WorkReceipt,
} from './generated.js'
import { matchesSchema } from './schema.js'

export type { ReadinessState, ReferenceVersion, WorkEnvelope, WorkIssue, WorkReceipt } from './generated.js'
export type { GuidanceEvidence, GuidanceFinding, GuidanceRequest, GuidanceResult } from './generated.js'
export type { HostFeedback, HostFeedbackResult, PassiveEvent, PassiveFinding, PassiveResult } from './generated.js'
export type WorkInput = Omit<WorkEnvelope, 'version'> & { version?: WorkEnvelope['version'] }
export type HostFeedbackInput = Omit<HostFeedback, 'version'> & { version?: HostFeedback['version'] }
export type ContextAttribute = NonNullable<WorkEnvelope['attributes']>[string]
export interface GuidanceOptions {
  delegation: string
  guidanceId?: string
  observedContext?: string
}

type WorkIdentity = Pick<WorkInput, 'work_id' | 'work_revision' | 'operation_id'>
export function isGuidanceCurrent(result: WorkIdentity, work: WorkIdentity): boolean {
  return result.work_id === work.work_id && result.work_revision === work.work_revision
    && result.operation_id === work.operation_id
}

export function isPassiveResultCurrent(result: PassiveResult, work: WorkIdentity, latestSequence: number): boolean {
  return result.status !== 'stale' && result.sequence === latestSequence && isGuidanceCurrent(result, work)
}

export type PassiveEventInput = Omit<PassiveEvent, 'version' | 'work'> & { work: WorkInput }

export interface WorkAdapter<HostWork> {
  toWork(hostWork: HostWork): WorkInput | Promise<WorkInput>
}

export interface KalaiClientOptions {
  baseUrl: string
  applicationCredential: string
  timeoutMs?: number
  maxAttempts?: number
  retryDelayMs?: number
  maxRetryDelayMs?: number
}

const advice = {
  invalid_configuration: 'Check the trusted server configuration.',
  invalid_delegation: 'Obtain a current Kalai delegation for the mapped employee.',
  invalid_payload: 'Check the v1 work envelope and its limits.',
  unsupported_version: 'Use the supported work contract version 1.',
  authentication: 'Check that the application and its current credential are active.',
  authorization: 'Check the application scope, employee mapping, session, and delegation.',
  resource_unavailable: 'Check current task and artifact access and the employee delegation.',
  conflict: 'Check the work revision, retry key, or artifact integrity. Use a new revision for changed work.',
  unsupported_content: 'Send text or reference an employee-authorized supported artifact.',
  content_too_large: 'Reduce work content to the supported limit.',
  rate_limited: 'Retry the same work after the service rate limit clears.',
  service_unavailable: 'Retry the same work once the service is available.',
  timeout: 'The submission may have reached Kalai. Retry the same work and revision.',
  network: 'Check connectivity and retry the same work and revision.',
  unsupported_response: 'Check the endpoint and API version before resubmitting.',
  rejected: 'Review the current integration contract and application configuration.',
} as const

export type KalaiErrorCategory = keyof typeof advice

const serverCodes = [
  'authentication_denied', 'authorization_denied', 'artifact_unavailable', 'artifact_too_large',
  'artifact_invalid', 'artifact_modality', 'task_unavailable', 'unsupported_file_field',
  'revision_conflict', 'unsupported_media_type', 'payload_too_large', 'invalid_envelope',
  'resource_unavailable', 'content_too_large', 'rate_limited', 'storage_unavailable', 'validation_failed',
  'receipt_unavailable', 'guidance_in_progress', 'stale_context',
  'event_conflict',
] as const
export type KalaiServerCode = typeof serverCodes[number]

export class KalaiError extends Error {
  readonly category: KalaiErrorCategory
  readonly status?: number
  readonly serverCode?: KalaiServerCode
  readonly retryAfterMs?: number

  constructor(category: KalaiErrorCategory, info: {
    status?: number
    serverCode?: KalaiServerCode
    retryAfterMs?: number
  } = {}) {
    super(advice[category])
    this.name = 'KalaiError'
    this.category = category
    this.status = info.status
    this.serverCode = info.serverCode
    this.retryAfterMs = info.retryAfterMs
  }
}

const retryableStatuses = new Set([429, 500, 502, 503, 504])
const applicationPattern = /^kalai_app_[0-9a-f-]{36}\.[A-Za-z0-9_-]{43}$/
const delegationPattern = /^kalai_delegate_[A-Za-z0-9_-]+\.[A-Za-z0-9_-]+\.[A-Za-z0-9_-]+$/
const maxResponseBytes = 512 * 1024

export interface KalaiMetrics {
  requests: number
  attempts: number
  succeeded: number
  failed: number
  validationFailures: number
  retries: number
  timeouts: number
  revisionConflicts: number
  receiptsReused: number
  durationMs: number
  readiness: Partial<Record<ReadinessState, number>>
}

function endpointFor(baseUrl: string): string {
  let url: URL
  try {
    url = new URL(baseUrl)
  } catch {
    throw new KalaiError('invalid_configuration')
  }
  const local = ['127.0.0.1', 'localhost', '[::1]'].includes(url.hostname)
  if (
    !(url.protocol === 'https:' || (url.protocol === 'http:' && local))
    || url.username || url.password || url.search || url.hash || url.pathname !== '/'
  ) {
    throw new KalaiError('invalid_configuration')
  }
  return url.origin
}

function checkedInteger(value: number, min: number, max: number): number {
  if (!Number.isInteger(value) || value < min || value > max) throw new KalaiError('invalid_configuration')
  return value
}

function serialize(work: WorkInput): { envelope: WorkEnvelope, body: string } {
  try {
    if (typeof work !== 'object' || work === null || Array.isArray(work)) throw new KalaiError('invalid_payload')
    if (work.version !== undefined && work.version !== '1') throw new KalaiError('unsupported_version')
    const envelope: WorkEnvelope = { ...work, version: '1', correlation_id: work.correlation_id ?? randomUUID() }
    if (!matchesSchema(envelope, WORK_SCHEMA) || (
      envelope.content_text != null && (envelope.artifact_id != null || envelope.modality !== 'text')
    )) throw new KalaiError('invalid_payload')
    const body = JSON.stringify(envelope)
    if (Buffer.byteLength(body) > MAX_ENVELOPE_BYTES) throw new KalaiError('content_too_large')
    return { envelope, body }
  } catch (error) {
    if (error instanceof KalaiError) throw error
    throw new KalaiError('invalid_payload')
  }
}

async function readJson(response: Response): Promise<unknown> {
  if (!/^application\/json(?:;|$)/i.test(response.headers.get('content-type') ?? '') || !response.body) {
    await response.body?.cancel()
    throw new KalaiError('unsupported_response', { status: response.status })
  }
  const reader = response.body.getReader()
  const decoder = new TextDecoder('utf-8', { fatal: true })
  let bytes = 0
  let text = ''
  try {
    while (true) {
      const chunk = await reader.read()
      if (chunk.done) break
      bytes += chunk.value.byteLength
      if (bytes > maxResponseBytes) {
        await reader.cancel()
        throw new KalaiError('unsupported_response', { status: response.status })
      }
      try {
        text += decoder.decode(chunk.value, { stream: true })
      } catch {
        await reader.cancel()
        throw new KalaiError('unsupported_response', { status: response.status })
      }
    }
    try {
      return JSON.parse(text + decoder.decode()) as unknown
    } catch {
      throw new KalaiError('unsupported_response', { status: response.status })
    }
  } finally {
    reader.releaseLock()
  }
}

function retryAfter(value: string | null): number | undefined {
  if (!value) return undefined
  const duration = /^\d+$/.test(value) ? Number(value) * 1000 : Date.parse(value) - Date.now()
  if (Number.isNaN(duration)) return undefined
  return Math.max(0, duration)
}

async function serverError(response: Response): Promise<KalaiError> {
  const status = response.status
  const payload = await readJson(response).catch((): unknown => undefined)
  const code = payload && typeof payload === 'object' && 'error' in payload ? payload.error : undefined
  const recognized = typeof code === 'string' && (serverCodes as readonly string[]).includes(code)
    ? code as KalaiServerCode : undefined
  const categories: Record<number, KalaiErrorCategory> = {
    401: 'authentication', 403: 'authorization', 404: 'resource_unavailable', 409: 'conflict',
    413: 'content_too_large', 415: 'unsupported_content', 422: 'invalid_payload', 429: 'rate_limited',
  }
  const category = recognized === 'artifact_modality' ? 'unsupported_content'
    : categories[status] ?? (retryableStatuses.has(status) ? 'service_unavailable' : 'rejected')
  return new KalaiError(category, {
    status, serverCode: recognized, retryAfterMs: retryAfter(response.headers.get('retry-after')),
  })
}

export class KalaiClient {
  #endpoint: string
  #authorization: string
  #timeoutMs: number
  #maxAttempts: number
  #retryDelayMs: number
  #maxRetryDelayMs: number
  #counts: KalaiMetrics = {
    requests: 0, attempts: 0, succeeded: 0, failed: 0, validationFailures: 0,
    retries: 0, timeouts: 0, revisionConflicts: 0, receiptsReused: 0, durationMs: 0, readiness: {},
  }

  constructor(options: KalaiClientOptions) {
    if (!options || typeof options.applicationCredential !== 'string'
      || options.applicationCredential.trim() !== options.applicationCredential
      || !applicationPattern.test(options.applicationCredential)) {
      throw new KalaiError('invalid_configuration')
    }
    this.#endpoint = endpointFor(options.baseUrl)
    this.#authorization = `Bearer ${options.applicationCredential}`
    this.#timeoutMs = checkedInteger(options.timeoutMs ?? 15000, 1, 120000)
    this.#maxAttempts = checkedInteger(options.maxAttempts ?? 3, 1, 5)
    this.#retryDelayMs = checkedInteger(options.retryDelayMs ?? 250, 0, 30000)
    this.#maxRetryDelayMs = checkedInteger(options.maxRetryDelayMs ?? 5000, this.#retryDelayMs, 30000)
  }

  static fromEnvironment(options: Omit<KalaiClientOptions, 'baseUrl' | 'applicationCredential'> = {}): KalaiClient {
    return new KalaiClient({
      ...options,
      baseUrl: process.env.KALAI_API_URL ?? '',
      applicationCredential: process.env.KALAI_APPLICATION_CREDENTIAL ?? '',
    })
  }

  metrics(): KalaiMetrics {
    return { ...this.#counts, readiness: { ...this.#counts.readiness } }
  }

  async ingestAdapted<T>(adapter: WorkAdapter<T>, hostWork: T, options: { delegation: string }): Promise<WorkReceipt> {
    let work: WorkInput
    try {
      work = await adapter.toWork(hostWork)
    } catch {
      this.#counts.requests++
      this.#counts.failed++
      this.#counts.validationFailures++
      throw new KalaiError('invalid_payload')
    }
    return this.ingest(work, options)
  }

  async ingest(work: WorkInput, options: { delegation: string }): Promise<WorkReceipt> {
    return this.#execute(options, true, () => {
      const { body, envelope } = serialize(work)
      return async (delegation) => {
        const { value, status } = await this.#send(INGESTION_PATH, body, delegation)
        if (!matchesSchema(value, RECEIPT_SCHEMA)) throw new KalaiError('unsupported_response', { status })
        const receipt = value as WorkReceipt
        if (
          receipt.work_id !== envelope.work_id || receipt.work_revision !== envelope.work_revision
          || receipt.operation_id !== envelope.operation_id || receipt.correlation_id !== envelope.correlation_id
          || receipt.idempotency !== (status === 201 ? 'created' : 'reused')
        ) throw new KalaiError('unsupported_response', { status })
        if (receipt.idempotency === 'reused') this.#counts.receiptsReused++
        return receipt
      }
    })
  }

  async checkReadiness(work: WorkInput, ingestionId: string, options: GuidanceOptions): Promise<GuidanceResult> {
    return this.#guidance(work, ingestionId, 'readiness', 'deterministic', options)
  }

  async requestGuidance(
    work: WorkInput, ingestionId: string, options: GuidanceOptions & { assistance?: 'deterministic' | 'ai' },
  ): Promise<GuidanceResult> {
    return this.#guidance(work, ingestionId, 'advisory', options?.assistance ?? 'deterministic', options)
  }

  async submitWorkEvent(event: PassiveEventInput, options: { delegation: string }): Promise<PassiveResult> {
    return this.#execute(options, true, () => {
      const { envelope } = serialize(event.work)
      const payload: PassiveEvent = { ...event, work: envelope, version: '1' }
      const body = JSON.stringify(payload)
      if (!matchesSchema(JSON.parse(body) as unknown, PASSIVE_EVENT_SCHEMA)
        || (payload.assistance === 'ai' && payload.kind !== 'checkpoint')
        || Boolean(payload.dismiss?.length) !== (payload.kind === 'dismiss')) {
        throw new KalaiError('invalid_payload')
      }
      if (Buffer.byteLength(body) > MAX_GUIDANCE_BYTES) throw new KalaiError('content_too_large')
      return async (delegation) => {
        const { value, status } = await this.#send(PASSIVE_PATH, body, delegation)
        if (status !== 200 || !matchesSchema(value, PASSIVE_RESULT_SCHEMA)) {
          throw new KalaiError('unsupported_response', { status })
        }
        const result = value as PassiveResult
        if (result.event_id !== payload.event_id || result.sequence !== payload.sequence
          || result.ingestion_id !== payload.ingestion_id.toLowerCase()
          || !isGuidanceCurrent(result, envelope) || result.correlation_id !== envelope.correlation_id) {
          throw new KalaiError('unsupported_response', { status })
        }
        return result
      }
    })
  }

  async submitHostFeedback(feedback: HostFeedbackInput, options: { delegation: string }): Promise<HostFeedbackResult> {
    return this.#execute(options, true, () => {
      if (typeof feedback !== 'object' || feedback === null || Array.isArray(feedback)) {
        throw new KalaiError('invalid_payload')
      }
      if (feedback.version !== undefined && feedback.version !== '1') {
        throw new KalaiError('unsupported_version')
      }
      const payload: HostFeedback = { ...feedback, version: '1' }
      const body = JSON.stringify(payload)
      if (!matchesSchema(JSON.parse(body) as unknown, HOST_FEEDBACK_SCHEMA)) {
        throw new KalaiError('invalid_payload')
      }
      if (Buffer.byteLength(body) > MAX_GUIDANCE_BYTES) throw new KalaiError('content_too_large')
      return async (delegation) => {
        const { value, status } = await this.#send(HOST_FEEDBACK_PATH, body, delegation)
        if (status !== 200 || !matchesSchema(value, HOST_FEEDBACK_RESULT_SCHEMA)) {
          throw new KalaiError('unsupported_response', { status })
        }
        const result = value as HostFeedbackResult
        if (result.kind !== payload.kind) throw new KalaiError('unsupported_response', { status })
        return result
      }
    })
  }

  async #guidance(
    work: WorkInput, ingestionId: string, mode: GuidanceRequest['mode'],
    assistance: NonNullable<GuidanceRequest['assistance']>, options: GuidanceOptions,
  ): Promise<GuidanceResult> {
    return this.#execute(options, assistance === 'deterministic', () => {
      const { envelope } = serialize(work)
      const payload: GuidanceRequest = {
        version: '1', work: envelope, ingestion_id: ingestionId, mode, assistance,
        guidance_id: options.guidanceId ?? randomUUID(), observed_context: options.observedContext,
      }
      const body = JSON.stringify(payload)
      if (!matchesSchema(JSON.parse(body) as unknown, GUIDANCE_SCHEMA)) throw new KalaiError('invalid_payload')
      if (Buffer.byteLength(body) > MAX_GUIDANCE_BYTES) throw new KalaiError('content_too_large')
      return async (delegation) => {
        const { value, status } = await this.#send(GUIDANCE_PATH, body, delegation)
        if (!matchesSchema(value, GUIDANCE_RESULT_SCHEMA)) throw new KalaiError('unsupported_response', { status })
        const result = value as GuidanceResult
        if (status !== 200 || result.guidance_id !== payload.guidance_id || result.ingestion_id !== ingestionId
          || !isGuidanceCurrent(result, envelope) || result.correlation_id !== envelope.correlation_id
          || result.assistance !== assistance || result.mode !== mode
        ) throw new KalaiError('unsupported_response', { status })
        return result
      }
    })
  }

  async #execute<T>(
    options: { delegation: string }, allowRetry: boolean, prepare: () => (delegation: string) => Promise<T>,
  ): Promise<T> {
    const started = performance.now()
    this.#counts.requests++
    try {
      const delegation = options?.delegation
      if (typeof delegation !== 'string' || delegation.length > 2048
        || delegation.trim() !== delegation || !delegationPattern.test(delegation)) {
        throw new KalaiError('invalid_delegation')
      }
      const send = prepare()
      for (let attempt = 1; ; attempt++) {
        try {
          const result = await send(delegation)
          this.#counts.succeeded++
          if (result && typeof result === 'object' && 'readiness' in result && result.readiness) {
            const state = result.readiness as ReadinessState
            this.#counts.readiness[state] = (this.#counts.readiness[state] ?? 0) + 1
          }
          return result
        } catch (error) {
          const failure = error as KalaiError
          const retryable = failure.category === 'network' || failure.category === 'timeout'
            || (failure.status !== undefined && retryableStatuses.has(failure.status))
          const backoff = Math.min(this.#maxRetryDelayMs, this.#retryDelayMs * 2 ** (attempt - 1))
          const delay = Math.max(backoff, failure.retryAfterMs ?? 0)
          if (!allowRetry || !retryable || attempt >= this.#maxAttempts || delay > this.#maxRetryDelayMs) throw failure
          this.#counts.retries++
          await sleep(delay)
        }
      }
    } catch (error) {
      this.#counts.failed++
      if (error instanceof KalaiError) {
        if (['invalid_payload', 'invalid_delegation', 'unsupported_version', 'unsupported_content', 'content_too_large'].includes(error.category)) {
          this.#counts.validationFailures++
        }
        if (error.serverCode === 'revision_conflict') this.#counts.revisionConflicts++
        throw error
      }
      throw new KalaiError('rejected')
    } finally {
      this.#counts.durationMs += performance.now() - started
    }
  }

  async #send(path: string, body: string, delegation: string): Promise<{ value: unknown, status: number }> {
    this.#counts.attempts++
    const signal = AbortSignal.timeout(this.#timeoutMs)
    try {
      const response = await fetch(new URL(path, this.#endpoint).href, {
        method: 'POST', redirect: 'manual', signal, body,
        headers: {
          Authorization: this.#authorization,
          'X-Kalai-Delegation': delegation,
          'Content-Type': 'application/json',
          Accept: 'application/json',
        },
      })
      if (response.status !== 200 && response.status !== 201) {
        if (response.status >= 300 && response.status < 400) {
          await response.body?.cancel()
          throw new KalaiError('unsupported_response', { status: response.status })
        }
        throw await serverError(response)
      }
      return { value: await readJson(response), status: response.status }
    } catch (error) {
      if (signal.aborted) {
        this.#counts.timeouts++
        if (error instanceof KalaiError && error.status !== undefined) throw error
        throw new KalaiError('timeout')
      }
      if (error instanceof KalaiError) throw error
      throw new KalaiError('network')
    }
  }
}

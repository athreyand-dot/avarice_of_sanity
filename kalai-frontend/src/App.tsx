import { useCallback, useEffect, useRef, useState } from 'react'
import { BrowserRouter, Link, NavLink, Navigate, Route, Routes, useLocation, useNavigate, useParams } from 'react-router-dom'
import { Badge } from './components/ui/badge'
import { Button } from './components/ui/button'
import { Card, CardContent, CardHeader, CardTitle } from './components/ui/card'
import { Input } from './components/ui/input'
import { ExternalApplicationsPage } from './ExternalApplicationsPage'
import { WorkflowDiscoveryPage, WorkflowNoticePage } from './WorkflowDiscoveryPage'
import { LearningPage } from './LearningPage'

type User = {
  id: number
  email: string
  username: string
  tenant_id: number
  role: string
  subroles: string[]
  has_tenant_membership: boolean
  is_active: boolean
}

type Tenant = {
  id: number
  name: string
  slug: string
  role?: 'user' | 'admin' | 'mekanic'
}

type Submission = {
  id: number
  user_id: number
  title: string
  work_type: string
  status: string
  content_text?: string | null
  file_id?: number | null
  task_definition_id?: string | null
  task_version_id?: number | null
  performing_role_id?: string | null
  task_inputs_json?: Record<string, unknown> | null
  task_validation?: TaskValidation | null
  metadata_json?: Record<string, unknown> | null
  created_at: string
}

type WorkType = 'text' | 'image' | 'video'
type SubmissionAttachment = {
  id: number
  filename: string
  content_type: string
  size_bytes: number
}

type CriterionFeedback = {
  criterion_key: string
  assessment: 'met' | 'partial' | 'needs_work' | 'not_assessable'
  feedback: string
  evidence: string[]
}

type ResponsibilityAssessment = {
  responsibility_id: string
  responsibility_version: number
  state: 'satisfied' | 'partially_satisfied' | 'not_satisfied' | 'not_applicable' | 'insufficient_evidence' | 'conflict_detected'
  reasoning_summary: string
  evidence: { source_type: 'submission_text' | 'visible_detail'; quote: string | null; visual_detail_id: string | null }[]
  supporting_references: { reference_id: number; version: number }[]
  missing_information: string[]
  actionable_guidance: string[]
}

type ResponsibilitySnapshot = {
  tenant_id: number
  professional_role_id: string
  professional_role_name: string
  context: Record<string, string>
  responsibilities: {
    id: string
    version: number
    title: string
    classification: string
    priority: number
    requirement_level: 'mandatory' | 'advisory'
    expected_outcomes: string[]
    applicable_conditions: string[]
    supporting_references: {
      reference_id: number
      version: number
      title: string | null
      category: string | null
      status: 'available' | 'stale' | 'unavailable' | 'unapproved' | 'context_mismatch'
    }[]
  }[]
}

type VisualEvidence = {
  id: string
  region: string
  detail: string
  validation_status?: 'supported' | 'indeterminate' | 'qualitative' | null
}

type Phase4GuidanceItem = {
  finding_type: 'evidence_supported' | 'suggestion' | 'unresolved' | 'conflicting_requirements'
  applicable_requirement: string
  finding: string
  submission_evidence: string[]
  supporting_reference_evidence: string[]
  supporting_reference_locators?: { reference_id: number; version: number; chunk_id: number; quote: string }[]
  evidence_validation_state: string
  locator_validation_state?: string
  semantic_support_state?: string
  explanation: string
  recommended_corrective_action: string
  missing_information: string[]
  uncertainty: string
  responsibility_ids: string[]
  rubric_criterion_ids: string[]
}

type Phase4SufficiencyIssue = {
  state: string
  reason: string
  next_action: string
  evidence_need_ids: string[]
  responsibility_ids: string[]
  rubric_criterion_ids: string[]
}

type Phase4Sufficiency = {
  state: string
  deterministic_checks: string[]
  inference_dependent_checks: string[]
  next_actions: string[]
  issues?: Phase4SufficiencyIssue[]
}

type HistoricalEvaluationContext = {
  evidence_validation_results?: { visual_grounding?: { notice?: string | null } }
  tenant_id?: number
  performing_role_id?: string | null
  performing_role_name?: string | null
  task_definition_id?: string | null
  task_version_id?: number | null
  task_version?: number | null
  task_name?: string
  rubric?: { rubric_version_id?: number; version?: string } | null
  retrieved_evidence?: {
    reference_id: number
    version: number
    title?: string | null
    chunk_ids?: number[]
  }[]
}

type Evaluation = {
  id: number
  submission_id: number
  revision_id: number | null
  subrole: string
  professional_role_name?: string | null
  professional_role_responsibilities?: string | null
  responsibility_snapshot?: ResponsibilitySnapshot | null
  evaluation_context_snapshot?: HistoricalEvaluationContext | null
  instrumentation_snapshot?: Record<string, unknown> | null
  rubric_version: string
  provider: string
  model: string
  result: {
    strengths: string[]
    mistakes: string[]
    improvements: string[]
    criteria: CriterionFeedback[]
    reference_ids: number[]
    responsibility_assessments: ResponsibilityAssessment[]
    responsibility_missing_evidence: string[]
    guidance?: Phase4GuidanceItem[]
    sufficiency?: Phase4Sufficiency
    context_contract_version?: string
    instrumentation?: Record<string, unknown>
  }
  visual_evidence: VisualEvidence[]
  patterns: string[]
  created_at: string
}

function unavailableMetric(reason: unknown) {
  if (typeof reason !== 'string' || reason.length === 0) return 'Unavailable'
  return `Unavailable (${reason.replaceAll('_', ' ')})`
}

function formatEvaluationMetric(
  metrics: Record<string, unknown>,
  key: string,
  unit: string,
  unavailableReason?: unknown,
) {
  const value = metrics[key]
  if (typeof value !== 'number' || !Number.isFinite(value)) {
    return unavailableMetric(unavailableReason)
  }
  return `${Number.isInteger(value) ? value : value.toFixed(1)}${unit}`
}

function EvaluationDiagnostics({ evaluation }: { evaluation: Evaluation }) {
  const metrics = evaluation.instrumentation_snapshot ?? evaluation.result.instrumentation ?? {}
  const context = evaluation.evaluation_context_snapshot
  const stageStatus = metrics.stage_status
  const usageUnavailableReason = metrics.usage_unavailable_reason
  const costUnavailableReason = metrics.estimated_cost_unavailable_reason

  return (
    <details className="evaluation-diagnostics">
      <summary>Historical context and performance</summary>
      <div className="feedback-sections">
        <p>
          Evaluation duration: {formatEvaluationMetric(metrics, 'end_to_end_ms', ' ms')}
          {' · Retrieval: '}{formatEvaluationMetric(metrics, 'retrieval_ms', ' ms')}
          {' · Inference calls: '}{formatEvaluationMetric(metrics, 'inference_call_count', '')}
        </p>
        <p>
          Input tokens: {formatEvaluationMetric(metrics, 'input_tokens', '', usageUnavailableReason)}
          {' · Output tokens: '}{formatEvaluationMetric(metrics, 'output_tokens', '', usageUnavailableReason)}
          {' · Estimated cost: '}{formatEvaluationMetric(metrics, 'estimated_cost', ' USD', costUnavailableReason)}
        </p>
        {context ? (
          <>
            <p>
              {context.task_name || 'Task evaluation'}
              {context.task_version === undefined ? '' : ` · task v${context.task_version}`}
              {context.performing_role_name ? ` · ${context.performing_role_name}` : ''}
              {context.performing_role_id ? ` (${context.performing_role_id})` : ''}
              {context.rubric?.version ? ` · rubric ${rubricVersionLabel(context.rubric.version)}` : ''}
            </p>
            {(context.retrieved_evidence || []).length > 0 ? (
              <ul>
                {context.retrieved_evidence?.map((reference) => (
                  <li key={`${reference.reference_id}-${reference.version}`}>
                    {reference.title || `Reference ${reference.reference_id}`}
                    {' · v'}{reference.version}
                    {reference.chunk_ids?.length
                      ? ` · chunks ${reference.chunk_ids.join(', ')}`
                      : ''}
                  </li>
                ))}
              </ul>
            ) : <p>No retrieved reference excerpts were supplied.</p>}
          </>
        ) : <p>Historical task context is unavailable for this legacy evaluation.</p>}
        {typeof stageStatus === 'object' && stageStatus !== null && (
          <p className="muted-copy">
            Stage status: {Object.entries(stageStatus)
              .map(([stage, value]) => {
                if (typeof value !== 'object' || value === null || !('status' in value)) return null
                return `${stage.replaceAll('_', ' ')}: ${String(value.status)}`
              })
              .filter((value): value is string => value !== null)
              .join(' · ')}
          </p>
        )}
      </div>
    </details>
  )
}

type Revision = {
  id: number
  submission_id: number
  revision_number: number
  status: string
  content_text: string | null
  file_id: number | null
  created_at: string
}

type Workflow = {
  submission: Submission
  subroles: string[]
  review_unavailable_reason?: string | null
  revisions: Revision[]
  evaluations: Evaluation[]
  copywriting_evaluations: CopywritingEvaluation[]
  patterns: string[]
}

type ReportFinding = { text: string; count: number }
type DailyReportModality = {
  submissions: number
  completed_reviews: number
  revisions: number
  strengths: ReportFinding[]
  mistakes: ReportFinding[]
  improvements: ReportFinding[]
  repeated_issues: {
    criterion_key: string
    criterion_name: string
    rubric_version_id: number
    affected_submissions: number
    work_type: 'text' | 'image'
  }[]
  improvement_trend: {
    compared_reviews: number
    improved: number
    unchanged: number
    declined: number
  }
}
type DailyReport = {
  date: string
  tenant_id: number
  scope: 'user' | 'tenant'
  subrole: string | null
  total_submissions: number
  completed_reviews: number
  total_revisions: number
  text: DailyReportModality
  image: DailyReportModality
}
type MonthlyReport = Omit<DailyReport, 'date'> & { month: string }

function reportSubroleOptions(user: User, roles: WorkSubrole[]) {
  const assigned = (Array.isArray(user.subroles) ? user.subroles : [])
    .filter((key): key is string => typeof key === 'string' && key !== 'unassigned')
  if (user.role === 'mekanic' || user.role === 'admin') {
    return [{ key: '', label: 'All roles' }, ...roles]
  }
  return assigned.map((key) => ({
    key,
    label: subroleLabel(key, roles),
  }))
}

function initialReportSubrole(user: User) {
  if (user.role === 'mekanic' || user.role === 'admin') return ''
  const assigned = Array.isArray(user.subroles) ? user.subroles : []
  return assigned.find((key) => typeof key === 'string' && key !== 'unassigned') || ''
}

type ReferenceDocument = {
  id: number
  tenant_id: number
  slug: string
  title: string
  markdown_content: string
  subrole: string
  category: CopywritingReferenceCategory
  brand: string | null
  task_type: CopywritingTaskType | null
  approval_status: 'pending' | 'approved' | 'rejected'
  version: number
}

type ResponsibilityReference = {
  reference_id: number
  title: string
  version: number
}

type ProfessionalResponsibility = {
  id: string
  professional_role_id: string
  tenant_id: number | null
  source_template_responsibility_id: string | null
  version: number
  title: string
  description: string
  classification: string
  priority: number
  requirement_level: 'mandatory' | 'advisory'
  expected_outcomes: string[]
  applicable_conditions: string[]
  supporting_references: ResponsibilityReference[]
  is_active: boolean
  created_at: string
}

type ProfessionalResponsibilityVersion = Omit<
  ProfessionalResponsibility,
  'id' | 'professional_role_id' | 'tenant_id' | 'source_template_responsibility_id'
>

type CopywritingTaskType = 'meta_ad' | 'social_caption' | 'video_script' | 'product_description'
type CopywritingReferenceCategory = string
type CopywritingEvidence = {
  source_type: 'submission' | 'creative_brief'
  submission_quote: string
  reference_id: number | null
  reference_quote: string | null
}
type CopywritingCriterion = {
  criterion_key: string
  name: string
  weight: number
  score: number
  weighted_points: number
  reasoning: string
  evidence: CopywritingEvidence[]
  suggestions: string[]
}
type CopywritingClaim = {
  submission_quote: string
  status: 'supported' | 'unsupported' | 'conflicting'
  critical: boolean
  reasoning: string
  evidence: CopywritingEvidence[]
  suggested_correction: string | null
}
type CopywritingEvaluation = {
  evaluation_id: number
  submission_id: number
  revision_id: number | null
  overall_score: number | null
  status: 'pass' | 'needs_revision' | 'insufficient_evidence'
  passing_threshold: number
  result: {
    criteria: CopywritingCriterion[]
    claims: CopywritingClaim[]
    references: { id: number; title: string; category: CopywritingReferenceCategory; version: number }[]
    reference_conflicts: { attribute: string; values: { value: string; evidence: { reference_id: number; quote: string }[] }[] }[]
    missing_references: string[]
    responsibility_assessments?: ResponsibilityAssessment[]
    responsibility_missing_evidence?: string[]
    guidance?: Phase4GuidanceItem[]
    sufficiency?: Phase4Sufficiency
    gates?: Record<string, boolean>
  }
  rubric_version: string
  provider: string
  model: string
  submission_timestamp: string
  evaluation_timestamp: string
  manager_review: {
    status: string
    final_approval_status: 'approved' | 'needs_revision' | 'rejected' | null
    reviewer_user_id: number | null
    review_comments?: string
    score_overrides?: { criterion_key: string; score: number; justification: string }[]
    feedback_corrections?: { criterion_key: string; corrected_feedback: string }[]
    overridden_total_score?: number | null
    reviewed_at?: string | null
  }
  responsibility_snapshot?: ResponsibilitySnapshot | null
}
type CopywritingPilotConfig = {
  employee_name: string
  employee_user_id: number | null
  subrole: string
  assigned_manager_subrole: string
  brand: string | null
  initial_task_type: CopywritingTaskType
  sample_size: number
  reviewer_user_id: number | null
  version: number
}
type CopywritingRubric = {
  version: string
  subrole: string
  passing_threshold: number
  mandatory_gates: Record<string, number | string>
  criteria: {
    key: string
    name: string
    guidance: string
    weight: number
    scoring_anchors: Record<string, string>
  }[]
}

type WorkSubmissionField = {
  key: string
  label: string
  type: 'text' | 'select' | 'textarea'
  required: boolean
  options?: { value: string; label: string }[]
}
type TaskInputType =
  | 'short_text'
  | 'long_text'
  | 'number'
  | 'boolean'
  | 'date'
  | 'single_select'
  | 'multi_select'
  | 'brand'
  | 'product'
  | 'file'
type TaskInputField = {
  key: string
  label: string
  description?: string
  type: TaskInputType
  required: boolean
  multiple?: boolean
  min_length?: number | null
  max_length?: number | null
  minimum?: number | null
  maximum?: number | null
  options?: { value: string; label: string }[]
}
type TaskValidation = {
  valid: boolean
  submission_ready?: boolean
  blocking_errors?: { kind: string; key: string | null; reason: string; next_action: string }[]
  errors: { kind: string; key: string | null; reason: string; next_action: string }[]
}
type TaskOperationContext = {
  readiness: 'ready' | 'partially_ready' | 'clarification_required' | 'conflicting_evidence'
  context_fingerprint: string
  task: {
    definition_id: string
    version_id: number
  }
  professional_role_id: string
  requirements: {
    requirement_id: string
    status: string
    reason?: string
    next_action?: string
  }[]
  evidence: {
    source_id: number
    source_version: number
    title: string
    required: boolean
  }[]
  departmental_changes: {
    handoff_id: string
    event_type: string
    source_department_name: string
    destination_department_name: string
    evidence_id: number
    evidence_version: number
    evidence_title: string
  }[]
  clarification_requirements: {
    requirement_id: string
    missing_information: string[]
    classification: string
  }[]
}
type TaskDraftContext = {
  submission_id: number
  task_definition_id: string
  task_version_id: number
  task_name: string
  task_version: number
  input_schema: TaskInputField[]
  review_work_types: ('text' | 'image')[]
  task_inputs: Record<string, unknown>
  validation: TaskValidation
}
type TaskDefinitionVersion = {
  id: number
  task_definition_id: string
  version: number
  name: string
  description: string
  input_schema: TaskInputField[]
  review_work_types: ('text' | 'image')[]
  professional_role_ids: string[]
  responsibilities: {
    professional_role_id: string
    responsibility_version_id: number | null
    template_responsibility_version_id: number | null
    unresolved?: boolean
  }[]
  prerequisites: Record<string, unknown>[]
  references: { reference_id: number; reference_version: number; is_required: boolean }[]
  rubrics: {
    professional_role_id: string
    work_type: 'text' | 'image'
    selection_mode: 'active' | 'pinned'
    rubric_version_id: number | null
  }[]
  expected_deliverables: string[]
  completion_expectations: string[]
  unresolved_responsibility_association_ids?: number[]
  is_published: boolean
  is_current: boolean
}
type TaskDefinition = {
  id: string
  tenant_id: number | null
  scope: 'tenant' | 'global'
  source_template_id: string | null
  key: string
  is_active: boolean
  current_version: TaskDefinitionVersion | null
  versions: TaskDefinitionVersion[]
}
type TaskConfigurationOptions = {
  scope: 'tenant' | 'global'
  roles: { id: string; name: string; scope: 'tenant' | 'global' }[]
  responsibilities: {
    professional_role_id: string
    responsibility_version_id: number
    responsibility_id: string
    title: string
    version: number
    requirement_level: string
  }[]
  references: { id: number; title: string; version: number; subrole: string; brand: string | null; task_type: string | null; category: string }[]
  products: { id: number; name: string; brand: string }[]
  brands: string[]
  rubrics: { id: number; version: string; work_type: 'text' | 'image'; professional_role_id: string; evaluation_type: string }[]
}
type WorkSubrole = {
  key: string
  label: string
  evaluator?: string
  submission_fields?: WorkSubmissionField[]
  description?: string
  responsibilities?: string
  scope?: 'global' | 'tenant'
  is_active?: boolean
  is_enabled?: boolean
  evaluator_type?: string
}

type AccountRole = 'user' | 'admin' | 'mekanic'
type ManagedUser = {
  id: number
  username: string
  email: string
  role: AccountRole
  subroles: string[]
}

const ACCOUNT_ROLE_OPTIONS: { key: AccountRole; label: string }[] = [
  { key: 'user', label: 'User' },
  { key: 'admin', label: 'Admin' },
  { key: 'mekanic', label: 'Mekanic' },
]

function rubricVersionLabel(version: string) {
  return version.replace(/^phase55-(?=\d+-[a-f0-9]{12}-)/, 'onboarding-')
}

function subroleLabel(key: string, roles: WorkSubrole[]) {
  return roles.find((role) => role.key === key)?.label || key
}

function useProfessionalRoles(token: string, selectedTenantId: string) {
  const [roles, setRoles] = useState<WorkSubrole[]>([])
  const [error, setError] = useState('')
  useEffect(() => {
    let active = true
    void apiFetch<WorkSubrole[]>('/api/subroles', {}, token)
      .then((data) => {
        if (active) {
          setRoles(data)
          setError('')
        }
      })
      .catch((cause: unknown) => {
        if (active) setError(cause instanceof Error ? cause.message : 'Unable to load professional roles')
      })
    return () => {
      active = false
    }
  }, [selectedTenantId, token])
  return { roles, error }
}

function roleLabel(role: string) {
  if (role === 'mekanic') return 'Mekanic'
  if (role === 'admin') return 'Admin'
  return 'User'
}

function roleSortRank(role: string) {
  if (role === 'mekanic') return 0
  if (role === 'admin') return 1
  return 2
}

function selectedWorkTypeLabels(submission: Submission): string {
  const workTypes = submission.metadata_json?.work_types
  if (!Array.isArray(workTypes)) return submission.work_type
  return workTypes
    .filter((workType): workType is WorkType => workType === 'text' || workType === 'image' || workType === 'video')
    .map((workType) => workType === 'image' ? 'Image' : workType === 'video' ? 'Video' : 'Text')
    .join(', ') || submission.work_type
}

function submissionAttachments(submission: Submission): SubmissionAttachment[] {
  const attachments = submission.metadata_json?.attachments
  if (!Array.isArray(attachments)) return []
  return attachments.filter((item): item is SubmissionAttachment =>
    Boolean(item)
    && typeof item === 'object'
    && 'id' in item && typeof item.id === 'number'
    && 'filename' in item && typeof item.filename === 'string'
    && 'content_type' in item && typeof item.content_type === 'string'
    && 'size_bytes' in item && typeof item.size_bytes === 'number',
  )
}

type UploadedWork = {
  filename: string
  content_type: string
  data: string
}

const API_BASE = import.meta.env.VITE_API_BASE || 'http://localhost:8000'
const MAX_UPLOAD_SIZE = 50 * 1024 * 1024
const MAX_ATTACHMENT_COUNT = 10
const AUTH_REQUEST_TIMEOUT_MS = 30_000

async function validateUploadFile(file: File): Promise<string | null> {
  const extension = file.name.split('.').pop()?.toLowerCase()
  const allowedTypes: Record<string, string[]> = {
    md: ['text/markdown', 'text/plain'],
    jpg: ['image/jpeg'],
    jpeg: ['image/jpeg'],
    png: ['image/png'],
  }
  if (!extension || !(extension in allowedTypes)) return 'Only .md, .jpg, .jpeg, and .png files are supported.'
  if (file.size === 0 || file.size > MAX_UPLOAD_SIZE) return 'File must be between 1 byte and 50 MB.'
  if (file.type && !allowedTypes[extension].includes(file.type.toLowerCase())) {
    return 'File content type does not match its extension.'
  }

  const bytes = new Uint8Array(await file.slice(0, 8).arrayBuffer())
  if (extension === 'md') {
    try {
      const text = new TextDecoder('utf-8', { fatal: true }).decode(await file.arrayBuffer())
      if (text.includes('\0')) return 'Markdown file contains invalid binary data.'
    } catch {
      return 'Markdown file must contain valid UTF-8 text.'
    }
  } else {
    const isPng = extension === 'png'
      && bytes.length === 8
      && bytes[0] === 0x89 && bytes[1] === 0x50 && bytes[2] === 0x4e && bytes[3] === 0x47
      && bytes[4] === 0x0d && bytes[5] === 0x0a && bytes[6] === 0x1a && bytes[7] === 0x0a
    const isJpeg = (extension === 'jpg' || extension === 'jpeg')
      && bytes[0] === 0xff && bytes[1] === 0xd8 && bytes[2] === 0xff
    if (!isPng && !isJpeg) return 'File signature does not match its extension.'
    try {
      const image = await createImageBitmap(file)
      image.close()
    } catch {
      return 'Image file is invalid or corrupted.'
    }
  }
  return null
}

async function validateAttachmentFile(file: File): Promise<string | null> {
  return validateUploadFile(file)
}

function uploadContentType(file: File): string {
  if (file.type) return file.type
  const extension = file.name.split('.').pop()?.toLowerCase()
  if (extension === 'md') return 'text/markdown'
  if (extension === 'png') return 'image/png'
  return 'image/jpeg'
}

function getStoredToken() {
  return localStorage.getItem('kalai_token') || ''
}

function getErrorMessage(body: unknown): string {
  if (typeof body === 'string') return body
  if (body && typeof body === 'object' && 'detail' in body) {
    const detail = body.detail
    if (typeof detail === 'string') return detail
    if (detail && typeof detail === 'object') {
      if ('validation' in detail && detail.validation && typeof detail.validation === 'object'
        && 'errors' in detail.validation && Array.isArray(detail.validation.errors)) {
        return detail.validation.errors.flatMap((item: unknown) => {
          if (item && typeof item === 'object' && 'reason' in item && typeof item.reason === 'string') {
            return [`${item.reason}${'next_action' in item && typeof item.next_action === 'string' ? ` ${item.next_action}` : ''}`]
          }
          return []
        }).join(' ')
      }
      if ('message' in detail && typeof detail.message === 'string') return detail.message
    }
    if (Array.isArray(detail)) {
      const messages = detail.flatMap((item: unknown) => {
        if (item && typeof item === 'object' && 'msg' in item && typeof item.msg === 'string') {
          return [item.msg]
        }
        return []
      })
      if (messages.length > 0) return messages.join('; ')
    }
  }
  return 'Request failed'
}

function apiFetch<T>(path: string, options: RequestInit = {}, token?: string): Promise<T> {
  const headers = new Headers(options.headers || {})
  if (!(options.body instanceof FormData)) headers.set('Content-Type', 'application/json')
  const tenantId = localStorage.getItem('kalai_tenant_id')
  if (tenantId) headers.set('X-Tenant-ID', tenantId)
  if (token) headers.set('Authorization', `Bearer ${token}`)
  return fetch(`${API_BASE}${path}`, { ...options, headers }).then(async (response) => {
    if (response.status === 204) {
      return undefined as T
    }
    const contentType = response.headers.get('content-type') || ''
    const body = contentType.includes('application/json') ? await response.json() : await response.text()
    if (!response.ok) {
      throw new Error(getErrorMessage(body))
    }
    return body as T
  })
}

function fetchPublicationHistory(
  sessionId: string,
  proposalId: string,
  token: string,
): Promise<Record<string, unknown>[]> {
  return apiFetch<Record<string, unknown>[]>(
    `/api/onboarding/sessions/${encodeURIComponent(sessionId)}/proposal/${encodeURIComponent(proposalId)}/publications`,
    {},
    token,
  )
}

async function uploadWorkFile(file: File, token: string, attachment = false): Promise<{ id: number }> {
  const validationError = attachment
    ? await validateAttachmentFile(file)
    : await validateUploadFile(file)
  if (validationError) throw new Error(validationError)
  const formData = new FormData()
  formData.append('file', new File([file], file.name, { type: uploadContentType(file) }))
  const headers: Record<string, string> = { Authorization: `Bearer ${token}` }
  const tenantId = localStorage.getItem('kalai_tenant_id')
  if (tenantId) headers['X-Tenant-ID'] = tenantId
  const response = await fetch(`${API_BASE}/api/files/upload`, { method: 'POST', headers, body: formData })
  const contentType = response.headers.get('content-type') || ''
  const body: unknown = contentType.includes('application/json') ? await response.json() : await response.text()
  if (!response.ok) throw new Error(getErrorMessage(body))
  if (!body || typeof body !== 'object' || !('id' in body) || typeof body.id !== 'number') {
    throw new Error('File upload returned an invalid response')
  }
  return { id: body.id }
}

function useAuthToken() {
  const [token, setToken] = useState<string>(() => getStoredToken())

  useEffect(() => {
    if (token) {
      localStorage.setItem('kalai_token', token)
    } else {
      localStorage.removeItem('kalai_token')
    }
  }, [token])

  return { token, setToken }
}

function HomeButton({
  isExpanded,
  sidebarWidth,
  onToggle,
}: {
  isExpanded: boolean
  sidebarWidth: number
  onToggle: () => void
}) {
  return (
    <button
      type="button"
      className={`home-button${isExpanded ? ' sidebar-expanded' : ''}`}
      style={{ '--sidebar-width': `${sidebarWidth}px` } as React.CSSProperties}
      aria-label={isExpanded ? 'Minimize dashboard navigation' : 'Maximize dashboard navigation'}
      aria-expanded={isExpanded}
      aria-controls="dashboard-sidebar"
      title={isExpanded ? 'Minimize dashboard navigation' : 'Maximize dashboard navigation'}
      onClick={onToggle}
    >
      <svg viewBox="0 0 24 24" width="22" height="22" fill="none" aria-hidden="true">
        <rect x="3" y="4" width="18" height="16" rx="2" stroke="currentColor" strokeWidth="2" />
        <path d="M9 4v16" stroke="currentColor" strokeWidth="2" />
      </svg>
    </button>
  )
}

function DashboardSidebar({
  user,
  onLogout,
  sidebarWidth,
  maximumWidth,
  onResize,
}: {
  user: User
  onLogout: () => void
  sidebarWidth: number
  maximumWidth: number
  onResize: (width: number) => void
}) {
  const minimumWidth = 180

  return (
    <aside
      id="dashboard-sidebar"
      className="sidebar"
      style={{ '--sidebar-width': `${sidebarWidth}px` } as React.CSSProperties}
    >
      <div className="sidebar-content">
        <div>
          <h2 className="brand-name">Kalai</h2>
          <Badge>{user.username}</Badge>
        </div>
        <nav className="nav-stack" aria-label="Main navigation">
          {APP_ROUTE_GROUPS.filter(({ role }) => canAccess(user.role, role)).map(({ role, routes }) => (
            <section className="nav-group" key={role} aria-labelledby={`navigation-${role}`}>
              <h3 id={`navigation-${role}`}>{roleLabel(role)}</h3>
              {routes.map(({ path, label }) => label && (
                <NavLink end key={path} to={path}>{label}</NavLink>
              ))}
            </section>
          ))}
        </nav>
        <Button variant="outline" onClick={onLogout}>Log out</Button>
      </div>
      <div
        className="sidebar-resizer"
        role="separator"
        aria-label="Resize navigation sidebar"
        aria-orientation="vertical"
        aria-valuemin={minimumWidth}
        aria-valuemax={maximumWidth}
        aria-valuenow={sidebarWidth}
        onPointerDown={(event) => {
          if (event.pointerType !== 'mouse') return
          event.currentTarget.setPointerCapture(event.pointerId)
          onResize(event.clientX)
        }}
        onPointerMove={(event) => {
          if (event.pointerType === 'mouse' && event.currentTarget.hasPointerCapture(event.pointerId)) {
            onResize(event.clientX)
          }
        }}
      />
    </aside>
  )
}

function DashboardAppShell({
  isAuthenticated,
  user,
  onLogout,
  children,
}: {
  isAuthenticated: boolean
  user: User | null
  onLogout: () => void
  children: React.ReactNode
}) {
  const [theme, setTheme] = useState(() => document.documentElement.dataset.theme === 'light' ? 'light' : 'dark')
  const [isExpanded, setIsExpanded] = useState(true)
  const [sidebarWidth, setSidebarWidth] = useState(250)
  const maximumWidth = Math.max(180, Math.min(480, window.innerWidth - 320))
  const resizeSidebar = (width: number) => {
    setSidebarWidth(Math.min(maximumWidth, Math.max(180, Math.round(width))))
  }
  const toggleTheme = () => {
    const nextTheme = theme === 'dark' ? 'light' : 'dark'
    document.documentElement.dataset.theme = nextTheme
    setTheme(nextTheme)
    localStorage.setItem('kalai_color_scheme', nextTheme)
  }

  return (
    <div className="app-shell">
      {isAuthenticated && user && (
        <>
          {isExpanded && (
            <DashboardSidebar
              user={user}
              onLogout={onLogout}
              sidebarWidth={sidebarWidth}
              maximumWidth={maximumWidth}
              onResize={resizeSidebar}
            />
          )}
          <HomeButton
            isExpanded={isExpanded}
            sidebarWidth={sidebarWidth}
            onToggle={() => setIsExpanded((expanded) => !expanded)}
          />
        </>
      )}
      <button
        type="button"
        className="theme-toggle"
        onClick={toggleTheme}
        aria-label={`Switch to ${theme === 'light' ? 'dark' : 'light'} mode`}
        title={`Switch to ${theme === 'light' ? 'dark' : 'light'} mode`}
      >
        {theme === 'light' ? (
          <svg viewBox="0 0 24 24" width="20" height="20" fill="none" aria-hidden="true">
            <path d="M20.2 15.1A8.5 8.5 0 0 1 8.9 3.8 8.5 8.5 0 1 0 20.2 15.1Z" stroke="currentColor" strokeWidth="2" strokeLinejoin="round" />
          </svg>
        ) : (
          <svg viewBox="0 0 24 24" width="20" height="20" fill="none" aria-hidden="true">
            <circle cx="12" cy="12" r="4" stroke="currentColor" strokeWidth="2" />
            <path d="M12 2v2M12 20v2M2 12h2M20 12h2M4.9 4.9l1.4 1.4M17.7 17.7l1.4 1.4M19.1 4.9l-1.4 1.4M6.3 17.7l-1.4 1.4" stroke="currentColor" strokeWidth="2" strokeLinecap="round" />
          </svg>
        )}
      </button>
      <div className="app-route-content">{children}</div>
    </div>
  )
}

function TenantSwitcher({
  token,
  user,
  selectedTenantId,
  onTenantChange,
  selectedReferenceSubroles,
  onReferenceSubrolesChange,
}: {
  token: string
  user: User
  selectedTenantId: string
  onTenantChange: (tenantId: string) => void
  selectedReferenceSubroles: string[] | null
  onReferenceSubrolesChange: (subroles: string[] | null) => void
}) {
  const location = useLocation()
  const [tenants, setTenants] = useState<Tenant[]>([])
  const [error, setError] = useState('')

  useEffect(() => {
    let active = true
    void apiFetch<Tenant[]>('/api/tenants', {}, token)
      .then((data) => {
        if (active) {
          setTenants([...data].sort((a, b) =>
            roleSortRank(a.role || 'user') - roleSortRank(b.role || 'user')
            || a.name.localeCompare(b.name, undefined, { sensitivity: 'base' })
          ))
          setError('')
        }
      })
      .catch((cause: unknown) => {
        if (active) setError(cause instanceof Error ? cause.message : 'Unable to load tenants')
      })
    return () => {
      active = false
    }
  }, [token, user.id, user.role])

  useEffect(() => {
    if (tenants.length === 0) return
    if (!tenants.some((tenant) => tenant.id === Number(selectedTenantId))) {
      const currentTenant = tenants.find((tenant) => tenant.id === user.tenant_id)
      onTenantChange(String((currentTenant || tenants[0]).id))
    }
  }, [onTenantChange, selectedTenantId, tenants, user.tenant_id])

  const isReferencePage = location.pathname === '/references'
  return (
    <div className={`tenant-switcher${isReferencePage ? ' reference-page-switcher' : ''}`}>
      {error ? (
        <span className="error-box" role="alert">{error}</span>
      ) : (
        <label>
          <span>Viewing account</span>
          <select
            value={selectedTenantId}
            onChange={(event) => onTenantChange(event.target.value)}
            disabled={tenants.length === 0}
          >
            {tenants.map((tenant) => (
              <option key={tenant.id} value={tenant.id}>{roleLabel(tenant.role || 'user')} · {tenant.name}</option>
            ))}
          </select>
        </label>
      )}
      {isReferencePage && (
        <ReferenceSubroleSwitcher
          token={token}
          selectedSubroles={selectedReferenceSubroles}
          onSubrolesChange={onReferenceSubrolesChange}
        />
      )}
    </div>
  )
}

function ReferenceSubroleSwitcher({
  token,
  selectedSubroles,
  onSubrolesChange,
}: {
  token: string
  selectedSubroles: string[] | null
  onSubrolesChange: (subroles: string[] | null) => void
}) {
  const [subroles, setSubroles] = useState<WorkSubrole[]>([])
  const [error, setError] = useState('')

  useEffect(() => {
    let active = true
    void apiFetch<WorkSubrole[]>('/api/subroles', {}, token)
      .then((data) => {
        if (active) {
          setSubroles(data)
          setError('')
        }
      })
      .catch((cause: unknown) => {
        if (active) setError(cause instanceof Error ? cause.message : 'Unable to load subroles')
      })
    return () => {
      active = false
    }
  }, [token])

  const selectedSummary = selectedSubroles === null || selectedSubroles.length === subroles.length
    ? 'All subroles'
    : selectedSubroles.length === 0
      ? 'No subroles'
      : selectedSubroles.map((key) => subroleLabel(key, subroles)).join(', ')

  return (
    <div className="reference-subrole-switcher">
      {error ? (
        <span className="error-box" role="alert">{error}</span>
      ) : (
        <details className="reference-subrole-dropdown">
          <summary className="reference-subrole-summary">
            <span>Filter work subroles</span>
            <span className="reference-subrole-selection">{selectedSummary}</span>
          </summary>
          <fieldset className="reference-subrole-options" disabled={subroles.length === 0}>
            <legend>Choose one or more subroles</legend>
            <label className="reference-subrole-option">
              <input
                type="checkbox"
                checked={selectedSubroles === null}
                onChange={() => onSubrolesChange(null)}
              />
              <span>All subroles</span>
            </label>
            {subroles.map((subrole) => (
              <label key={subrole.key} className="reference-subrole-option">
                <input
                  type="checkbox"
                  checked={selectedSubroles === null || selectedSubroles.includes(subrole.key)}
                  onChange={() => {
                    let next: string[]
                    if (selectedSubroles === null) {
                      next = subroles.filter((item) => item.key !== subrole.key).map((item) => item.key)
                    } else if (selectedSubroles.includes(subrole.key)) {
                      next = selectedSubroles.filter((key) => key !== subrole.key)
                    } else {
                      next = [...selectedSubroles, subrole.key]
                    }
                    onSubrolesChange(next.length === subroles.length ? null : next)
                  }}
                />
                <span>{subrole.label}</span>
              </label>
            ))}
          </fieldset>
        </details>
      )}
    </div>
  )
}

function AuthPage({ onLogin }: { onLogin: (token: string, user: User) => void }) {
  const [isRegister, setIsRegister] = useState(false)
  const [username, setUsername] = useState('')
  const [email, setEmail] = useState('')
  const [password, setPassword] = useState('')
  const [invitationToken, setInvitationToken] = useState('')
  const [error, setError] = useState('')
  const [loading, setLoading] = useState(false)

  const handleSubmit = async (event: React.FormEvent) => {
    event.preventDefault()
    setLoading(true)
    setError('')
    const controller = new AbortController()
    const timeoutId = window.setTimeout(() => controller.abort(), AUTH_REQUEST_TIMEOUT_MS)

    try {
      if (isRegister) {
        await apiFetch('/api/auth/register', {
          method: 'POST',
          body: JSON.stringify({
            email,
            username,
            password,
            ...(invitationToken.trim() ? { invitation_token: invitationToken.trim() } : {}),
          }),
          signal: controller.signal,
        })
      }
      const result = await apiFetch<{ access_token: string; user: User }>('/api/auth/login', {
        method: 'POST',
        body: JSON.stringify({ email, password }),
        signal: controller.signal,
      })
      onLogin(result.access_token, result.user)
    } catch (err) {
      setError(controller.signal.aborted
        ? 'The request timed out. Check that the backend is running and try again.'
        : err instanceof Error ? err.message : 'Unable to sign in')
    } finally {
      window.clearTimeout(timeoutId)
      setLoading(false)
    }
  }

  return (
    <div className="auth-shell">
      <Card className="auth-card">
        <CardHeader>
          <h1 className="brand-name">Kalai</h1>
        </CardHeader>
        <CardContent>
          <form onSubmit={handleSubmit} className="form-stack">
            {isRegister && (
              <label>
                <span>Username</span>
                <Input value={username} onChange={(e) => setUsername(e.target.value)} required />
              </label>
            )}
            {isRegister && (
              <label>
                <span>Invitation token (existing company employees)</span>
                <Input
                  value={invitationToken}
                  onChange={(event) => setInvitationToken(event.target.value)}
                  placeholder="Optional; leave blank for legacy account compatibility"
                />
              </label>
            )}
            <label>
              <span>Email</span>
              <Input type="email" value={email} onChange={(e) => setEmail(e.target.value)} required />
            </label>
            <label>
              <span>Password</span>
              <Input
                type="password"
                value={password}
                onChange={(e) => setPassword(e.target.value)}
                minLength={isRegister ? 8 : undefined}
                required
              />
              {isRegister && <small className="field-hint">Use at least 8 characters.</small>}
            </label>
            {error && <div className="error-box" role="alert">{error}</div>}
            <Button type="submit" disabled={loading}>
              {loading ? 'Please wait...' : isRegister ? 'Create account' : 'Sign in'}
            </Button>
            <Button
              type="button"
              variant="ghost"
              onClick={() => {
                setIsRegister((value) => !value)
                setError('')
              }}
            >
              {isRegister ? 'Back to login' : 'Need an account?'}
            </Button>
          </form>
        </CardContent>
      </Card>
    </div>
  )
}

type OnboardingSessionItem = {
  id: string
  tenant_id: number
  scope: string
  status: 'draft' | 'archived'
  context_version: number
  context: Record<string, unknown>
  created_at: string
  updated_at: string
}

type ClarificationRequirement = {
  id: string
  stable_identifier: string
  description: string
  reason: string
  affected_work: string
  classification: 'blocking' | 'advisory'
  resolution_state: string
  context_version: number
  conflicting_claim_ids?: string[]
}

type ClarificationQuestion = {
  id: string
  requirement_id: string
  context_version: number
  round_number: number
  question_text: string
  explanation: string
  affected_work: string
  classification: 'blocking' | 'advisory'
  response_type: 'short_text' | 'long_text' | 'boolean' | 'number' | 'date' | 'single_select' | 'multiple_select' | 'authorized_entity'
  response_options: string[]
  evidence: unknown[]
  status: string
}

type ConfigurationProposal = {
  id: string
  base_context_version: number
  proposal_version: number
  status: 'draft' | 'stale' | 'superseded' | 'archived'
  entities: {
    roles: Array<Record<string, unknown>>
    responsibilities: Array<Record<string, unknown>>
    tasks: Array<Record<string, unknown>>
    knowledge_requirements: Array<Record<string, unknown>>
    rubric_criteria: Array<Record<string, unknown>>
  }
  dependencies: Array<Record<string, unknown>>
  provenance: Record<string, unknown>
  sufficiency: Record<string, unknown>
  diagnostics: Record<string, unknown>
  provider: string | null
  model: string | null
  stale_at: string | null
  created_at: string
}

type OnboardingDocument = {
  id: string
  file_id: number
  reference_id: number | null
  reference_version: number | null
  filename: string
  modality: 'markdown' | 'jpeg' | 'png'
  content_hash: string
  extraction_status: string
  extraction: Record<string, unknown>
  approval_status: string
  updated_at: string
}

type GroundingResult = {
  id: string
  proposal_id: string
  proposal_version: number
  context_version: number
  grounding_fingerprint: string
  status: 'current' | 'stale' | 'superseded'
  states: Array<Record<string, unknown>>
  conflicts: Array<Record<string, unknown>>
  unresolved: Array<Record<string, unknown>>
  instrumentation: Record<string, unknown>
  source_snapshot: Record<string, unknown>
  created_at: string
}

function CompanyProvisioningPage({ token }: { token: string }) {
  const [companyName, setCompanyName] = useState('')
  const [companySlug, setCompanySlug] = useState('')
  const [founderUsername, setFounderUsername] = useState('')
  const [founderEmail, setFounderEmail] = useState('')
  const [founderPassword, setFounderPassword] = useState('')
  const [error, setError] = useState('')
  const [message, setMessage] = useState('')
  const [saving, setSaving] = useState(false)

  const provisionCompany = async (event: React.FormEvent) => {
    event.preventDefault()
    setError('')
    setMessage('')
    setSaving(true)
    try {
      await apiFetch(
        '/api/companies/provision',
        {
          method: 'POST',
          body: JSON.stringify({
            tenant_name: companyName,
            tenant_slug: companySlug,
            founder_username: founderUsername,
            founder_email: founderEmail,
            founder_password: founderPassword,
          }),
        },
        token,
      )
      setCompanyName('')
      setCompanySlug('')
      setFounderUsername('')
      setFounderEmail('')
      setFounderPassword('')
      setMessage('Company and first Admin provisioned.')
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : 'Unable to provision company')
    } finally {
      setSaving(false)
    }
  }

  return (
    <main className="content-panel full-width">
      {error && <div className="error-box" role="alert">{error}</div>}
      {message && <div className="success-box" role="status">{message}</div>}
      <Card>
        <CardHeader><CardTitle>Create a company with an approved founder</CardTitle></CardHeader>
        <CardContent>
          <form className="form-stack" onSubmit={provisionCompany}>
            <label><span>Company name</span><Input value={companyName} onChange={(event) => setCompanyName(event.target.value)} required /></label>
            <label><span>Tenant slug</span><Input value={companySlug} onChange={(event) => setCompanySlug(event.target.value.toLowerCase())} required /></label>
            <label><span>Founder username</span><Input value={founderUsername} onChange={(event) => setFounderUsername(event.target.value)} required /></label>
            <label><span>Founder email</span><Input type="email" value={founderEmail} onChange={(event) => setFounderEmail(event.target.value)} required /></label>
            <label><span>Founder password</span><Input type="password" value={founderPassword} onChange={(event) => setFounderPassword(event.target.value)} minLength={16} required /></label>
            <Button type="submit" disabled={saving}>Provision tenant and first Admin</Button>
          </form>
        </CardContent>
      </Card>
    </main>
  )
}

function OnboardingPage({
  token,
  selectedTenantId,
}: {
  token: string
  selectedTenantId: string
}) {
  const [sessions, setSessions] = useState<OnboardingSessionItem[]>([])
  const [selectedSessionId, setSelectedSessionId] = useState('')
  const [context, setContext] = useState<Record<string, any>>({})
  const [changeSummary, setChangeSummary] = useState('')
  const [error, setError] = useState('')
  const [message, setMessage] = useState('')
  const [inviteEmail, setInviteEmail] = useState('')
  const [inviteRole, setInviteRole] = useState<'user' | 'admin'>('user')
  const [issuedToken, setIssuedToken] = useState('')
  const [requirements, setRequirements] = useState<ClarificationRequirement[]>([])
  const [questions, setQuestions] = useState<ClarificationQuestion[]>([])
  const [sufficiency, setSufficiency] = useState<Record<string, unknown>>({})
  const [proposal, setProposal] = useState<ConfigurationProposal | null>(null)
  const [documents, setDocuments] = useState<OnboardingDocument[]>([])
  const [grounding, setGrounding] = useState<GroundingResult | null>(null)
  const [groundingHistory, setGroundingHistory] = useState<GroundingResult[]>([])
  const [publicationReadiness, setPublicationReadiness] = useState<Record<string, unknown> | null>(null)
  const [publicationOutcome, setPublicationOutcome] = useState<Record<string, unknown> | null>(null)
  const [publicationHistory, setPublicationHistory] = useState<Record<string, unknown>[]>([])
  const [publicationHistoryKey, setPublicationHistoryKey] = useState('')
  const [selectedPublicationEntities, setSelectedPublicationEntities] = useState<string[]>([])
  const [selectedDocumentFile, setSelectedDocumentFile] = useState<File | null>(null)
  const [answerValues, setAnswerValues] = useState<Record<string, unknown>>({})
  const [expansionId, setExpansionId] = useState('')
  const [expansionImpact, setExpansionImpact] = useState<Array<Record<string, unknown>>>([])
  const [expansionHistory, setExpansionHistory] = useState<Array<Record<string, unknown>>>([])
  const [orgInferences, setOrgInferences] = useState<Array<Record<string, unknown>>>([])
  const [orgRelationships, setOrgRelationships] = useState<Array<Record<string, unknown>>>([])
  const [pendingAiConfirm, setPendingAiConfirm] = useState<{
    operation: string
    label: string
    preview: {
      execution_mode: string
      provider_available: boolean
      provider_name: string
      model_name: string
      estimated_input_tokens: number
      estimated_output_tokens_range: [number, number]
      estimated_cost: number | null
      estimated_cost_unavailable_reason?: string
      requires_confirmation: boolean
      note: string
    }
    run: () => Promise<void>
  } | null>(null)
  const [aiUsageLog, setAiUsageLog] = useState<Array<{
    operation: string
    label: string
    executionMode: string
    providerCalls: number
    inputTokens: number | null
    outputTokens: number | null
    modelName: string
  }>>([])

  const loadSessions = async () => {
    setError('')
    try {
      const items = await apiFetch<OnboardingSessionItem[]>('/api/onboarding/sessions', {}, token)
      setSessions(items)
      if (!selectedSessionId && items.length > 0) setSelectedSessionId(items[0].id)
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : 'Unable to load onboarding sessions')
    }
  }

  useEffect(() => {
    if (!selectedTenantId) return
    apiFetch<OnboardingSessionItem[]>('/api/onboarding/sessions', {}, token)
      .then((items) => {
        setSessions(items)
        setSelectedSessionId((current) => current || items[0]?.id || '')
      })
      .catch((cause) => setError(cause instanceof Error ? cause.message : 'Unable to load onboarding sessions'))
  }, [token, selectedTenantId])

  useEffect(() => {
    if (!selectedSessionId) return
    apiFetch<OnboardingSessionItem>(`/api/onboarding/sessions/${encodeURIComponent(selectedSessionId)}`, {}, token)
      .then((item) => setContext(item.context || {}))
      .catch((cause) => setError(cause instanceof Error ? cause.message : 'Unable to load onboarding context'))
  }, [selectedSessionId, token])

  useEffect(() => {
    if (!selectedSessionId) return
    apiFetch<{
      requirements: ClarificationRequirement[]
      questions: ClarificationQuestion[]
      sufficiency: Record<string, unknown>
    }>(`/api/onboarding/sessions/${encodeURIComponent(selectedSessionId)}/clarification/questions`, {}, token)
      .then((data) => {
        setRequirements(data.requirements)
        setQuestions(data.questions)
        setSufficiency(data.sufficiency)
      })
      .catch((cause) => setError(cause instanceof Error ? cause.message : 'Unable to load clarification state'))
  }, [selectedSessionId, token])

  useEffect(() => {
    if (!selectedSessionId) return
    apiFetch<ConfigurationProposal>(`/api/onboarding/sessions/${encodeURIComponent(selectedSessionId)}/proposal`, {}, token)
      .then(setProposal)
      .catch((cause) => {
        if (cause instanceof Error && !cause.message.includes('No configuration proposal')) {
          setError(cause.message)
        }
      })
  }, [selectedSessionId, token])

  useEffect(() => {
    if (!selectedSessionId) return
    apiFetch<OnboardingDocument[]>(
      `/api/onboarding/sessions/${encodeURIComponent(selectedSessionId)}/documents`,
      {},
      token,
    )
      .then(setDocuments)
      .catch((cause) => setError(cause instanceof Error ? cause.message : 'Unable to load onboarding documents'))
    apiFetch<Array<Record<string, unknown>>>(
      `/api/organizational/inferences?session_id=${encodeURIComponent(selectedSessionId)}`,
      {},
      token,
    )
      .then(setOrgInferences)
      .catch(() => setOrgInferences([]))
    apiFetch<Array<Record<string, unknown>>>(
      `/api/organizational/relationships?session_id=${encodeURIComponent(selectedSessionId)}`,
      {},
      token,
    )
      .then(setOrgRelationships)
      .catch(() => setOrgRelationships([]))
  }, [selectedSessionId, token])

  useEffect(() => {
    if (!selectedSessionId || !proposal) {
      return
    }
    apiFetch<GroundingResult>(
      `/api/onboarding/sessions/${encodeURIComponent(selectedSessionId)}/proposal/${encodeURIComponent(proposal.id)}/grounding`,
      {},
      token,
    )
      .then((result) => setGrounding(result))
      .catch(() => setGrounding(null))
    apiFetch<GroundingResult[]>(
      `/api/onboarding/sessions/${encodeURIComponent(selectedSessionId)}/proposal/${encodeURIComponent(proposal.id)}/grounding/history`,
      {},
      token,
    )
      .then(setGroundingHistory)
      .catch(() => setGroundingHistory([]))
  }, [selectedSessionId, proposal, token])

  const proposalId = proposal?.id
  const reloadPublicationHistory = async () => {
    if (!selectedSessionId || !proposalId) return
    const history = await fetchPublicationHistory(selectedSessionId, proposalId, token)
    setPublicationHistory(history)
    setPublicationHistoryKey(`${selectedSessionId}:${proposalId}`)
  }

  useEffect(() => {
    if (!selectedSessionId || !proposalId) return
    let active = true
    void fetchPublicationHistory(selectedSessionId, proposalId, token).then((history) => {
      if (!active) return
      setPublicationHistory(history)
      setPublicationHistoryKey(`${selectedSessionId}:${proposalId}`)
    }).catch((cause: unknown) => {
      if (active) setError(cause instanceof Error ? cause.message : 'Unable to load publication history')
    })
    return () => {
      active = false
    }
  }, [selectedSessionId, proposalId, token])

  const visiblePublicationHistory = publicationHistoryKey === `${selectedSessionId}:${proposalId}`
    ? publicationHistory
    : []

  const createSession = async () => {
    setError('')
    setMessage('')
    try {
      const item = await apiFetch<OnboardingSessionItem>(
        '/api/onboarding/sessions',
        { method: 'POST', body: JSON.stringify({ scope: 'initial_company' }) },
        token,
      )
      setSelectedSessionId(item.id)
      setContext(item.context || {})
      setMessage('Onboarding draft created.')
      await loadSessions()
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : 'Unable to create onboarding session')
    }
  }

  const createExpansion = async () => {
    setError('')
    setMessage('')
    const objective = window.prompt('Expansion objective')
    if (!objective?.trim()) return
    const requestedChange = window.prompt('Describe the organizational change')
    if (!requestedChange?.trim()) return
    const affectedText = window.prompt('Affected organizational areas (comma-separated, optional)') || ''
    try {
      const item = await apiFetch<{ id: string; onboarding_session_id: string; impact_analysis: unknown[] }>(
        '/api/expansion/sessions',
        {
          method: 'POST',
          body: JSON.stringify({
            expansion_objective: objective,
            requested_change: requestedChange,
            affected_areas: affectedText.split(',').map((value) => value.trim()).filter(Boolean),
            supporting_documents: [],
          }),
        },
        token,
      )
      setSelectedSessionId(item.onboarding_session_id)
      setExpansionId(item.id)
      setExpansionImpact(item.impact_analysis as Array<Record<string, unknown>>)
      await loadSessions()
      setMessage(`Incremental expansion session ${item.id} created; existing context was reused.`)
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : 'Unable to create expansion session')
    }
  }

  const analyzeExpansionImpact = async () => {
    if (!expansionId) return
    setError('')
    setMessage('')
    try {
      const item = await apiFetch<{ impact_analysis: Array<Record<string, unknown>>; history: Array<Record<string, unknown>> }>(
        `/api/expansion/sessions/${encodeURIComponent(expansionId)}/impact/analyze`,
        { method: 'POST' },
        token,
      )
      setExpansionImpact(item.impact_analysis)
      setExpansionHistory(item.history)
      setMessage('Incremental change impact analyzed; no active configuration was modified.')
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : 'Unable to analyze expansion impact')
    }
  }

  const saveContext = async () => {
    setError('')
    setMessage('')
    if (!selectedSessionId) return
    try {
      const item = await apiFetch<OnboardingSessionItem>(
        `/api/onboarding/sessions/${encodeURIComponent(selectedSessionId)}/context`,
        {
          method: 'PUT',
          body: JSON.stringify({ context, change_summary: changeSummary }),
        },
        token,
      )
      setContext(item.context || {})
      setChangeSummary('')
      setMessage(`Draft saved as context version ${item.context_version}.`)
      await loadSessions()
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : 'Unable to save onboarding context')
    }
  }

  const archiveSession = async () => {
    if (!selectedSessionId) return
    setError('')
    setMessage('')
    try {
      await apiFetch(
        `/api/onboarding/sessions/${encodeURIComponent(selectedSessionId)}/archive`,
        { method: 'POST' },
        token,
      )
      setMessage('Onboarding draft archived.')
      await loadSessions()
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : 'Unable to archive onboarding session')
    }
  }

  const refreshClarifications = async () => {
    if (!selectedSessionId) return
    const data = await apiFetch<{
      requirements: ClarificationRequirement[]
      questions: ClarificationQuestion[]
      sufficiency: Record<string, unknown>
    }>(`/api/onboarding/sessions/${encodeURIComponent(selectedSessionId)}/clarification/questions`, {}, token)
    setRequirements(data.requirements)
    setQuestions(data.questions)
    setSufficiency(data.sufficiency)
  }

  const activeSession = sessions.find((item) => item.id === selectedSessionId)

  const recordAiUsage = (entry: {
    operation: string
    label: string
    executionMode: string
    providerCalls: number
    inputTokens: number | null
    outputTokens: number | null
    modelName?: string
  }) => {
    setAiUsageLog((current) => [
      ...current,
      {
        ...entry,
        modelName: entry.modelName || 'groq',
      },
    ])
  }

  const requestAiConfirmation = async (
    operation:
      | 'clarification_analyze'
      | 'clarification_generate'
      | 'org_inferences'
      | 'org_relationships'
      | 'proposal_generate'
      | 'proposal_ground',
    label: string,
    run: () => Promise<void>,
    proposalIdOverride?: string,
  ) => {
    if (!selectedSessionId) return
    setError('')
    setMessage('')
    try {
      const preview = await apiFetch<{
        execution_mode: string
        provider_available: boolean
        provider_name: string
        model_name: string
        estimated_input_tokens: number
        estimated_output_tokens_range: [number, number]
        estimated_cost: number | null
        estimated_cost_unavailable_reason?: string
        requires_confirmation: boolean
        note: string
      }>(
        `/api/onboarding/sessions/${encodeURIComponent(selectedSessionId)}/ai-cost-preview`,
        {
          method: 'POST',
          body: JSON.stringify({
            operation,
            context_version: activeSession?.context_version,
            ...(proposalIdOverride ? { proposal_id: proposalIdOverride } : {}),
          }),
        },
        token,
      )
      if (!preview.requires_confirmation) {
        await run()
        return
      }
      setPendingAiConfirm({ operation, label, preview, run })
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : 'Unable to preview AI execution cost')
    }
  }

  const refreshOrganizationalIntelligence = async () => {
    if (!selectedSessionId) return
    const [infs, rels] = await Promise.all([
      apiFetch<Array<Record<string, unknown>>>(
        `/api/organizational/inferences?session_id=${encodeURIComponent(selectedSessionId)}`,
        {},
        token,
      ),
      apiFetch<Array<Record<string, unknown>>>(
        `/api/organizational/relationships?session_id=${encodeURIComponent(selectedSessionId)}`,
        {},
        token,
      ),
    ])
    setOrgInferences(infs)
    setOrgRelationships(rels)
  }

  const runAnalyzeOrgInferences = async () => {
    if (!selectedSessionId) return
    setError('')
    setMessage('')
    try {
      const params = new URLSearchParams({ session_id: selectedSessionId })
      if (activeSession?.context_version) params.set('context_version', String(activeSession.context_version))
      const data = await apiFetch<{
        inferences: Array<Record<string, unknown>>
        candidate_count: number
        provider: { call_count: number; input_tokens?: number | null; output_tokens?: number | null; model_name?: string }
      }>(
        `/api/organizational/inferences/analyze?${params.toString()}`,
        { method: 'POST' },
        token,
      )
      await refreshOrganizationalIntelligence()
      recordAiUsage({
        operation: 'org_inferences',
        label: 'Organizational entity inference',
        executionMode: 'deterministic_with_ai_fallback',
        providerCalls: data.provider?.call_count ?? 0,
        inputTokens: data.provider?.input_tokens ?? null,
        outputTokens: data.provider?.output_tokens ?? null,
        modelName: data.provider?.model_name,
      })
      setMessage(`Organizational entity inference completed: ${data.candidate_count} candidate(s), provider calls: ${data.provider?.call_count ?? 0}.`)
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : 'Unable to analyze organizational entities')
    }
  }

  const runAnalyzeOrgRelationships = async () => {
    if (!selectedSessionId) return
    setError('')
    setMessage('')
    try {
      const params = new URLSearchParams({ session_id: selectedSessionId })
      if (activeSession?.context_version) params.set('context_version', String(activeSession.context_version))
      const data = await apiFetch<{
        relationships: Array<Record<string, unknown>>
        candidate_count: number
        provider: { call_count: number; input_tokens?: number | null; output_tokens?: number | null; model_name?: string }
      }>(
        `/api/organizational/relationships/analyze?${params.toString()}`,
        { method: 'POST' },
        token,
      )
      await refreshOrganizationalIntelligence()
      recordAiUsage({
        operation: 'org_relationships',
        label: 'Organizational relationship inference',
        executionMode: 'deterministic_with_ai_fallback',
        providerCalls: data.provider?.call_count ?? 0,
        inputTokens: data.provider?.input_tokens ?? null,
        outputTokens: data.provider?.output_tokens ?? null,
        modelName: data.provider?.model_name,
      })
      setMessage(`Organizational relationship inference completed: ${data.candidate_count} candidate(s), provider calls: ${data.provider?.call_count ?? 0}.`)
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : 'Unable to analyze organizational relationships')
    }
  }

  const reviewOrgRelationship = async (relationshipId: string, decision: 'reject' | 'archive') => {
    setError('')
    setMessage('')
    try {
      await apiFetch(
        `/api/organizational/relationships/${encodeURIComponent(relationshipId)}/review?decision=${encodeURIComponent(decision)}`,
        { method: 'POST' },
        token,
      )
      await refreshOrganizationalIntelligence()
      setMessage(`Candidate relationship marked ${decision === 'reject' ? 'rejected' : 'archived'}.`)
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : 'Unable to review organizational relationship')
    }
  }

  const analyzeClarifications = async () => {
    if (!selectedSessionId) return
    await requestAiConfirmation('clarification_analyze', 'Clarification gap analysis', async () => {
      setError('')
      setMessage('')
      try {
        const data = await apiFetch<{ requirements: ClarificationRequirement[]; sufficiency: Record<string, unknown> }>(
          `/api/onboarding/sessions/${encodeURIComponent(selectedSessionId)}/clarification/analyze`,
          { method: 'POST' },
          token,
        )
        setRequirements(data.requirements)
        setSufficiency(data.sufficiency)
        await refreshClarifications()
        recordAiUsage({
          operation: 'clarification_analyze',
          label: 'Clarification gap analysis',
          executionMode: 'deterministic_with_ai_fallback',
          providerCalls: 0,
          inputTokens: null,
          outputTokens: null,
        })
        setMessage('Clarification gaps analyzed.')
      } catch (cause) {
        setError(cause instanceof Error ? cause.message : 'Unable to analyze clarification gaps')
      }
    })
  }

  const generateClarifications = async () => {
    if (!selectedSessionId) return
    await requestAiConfirmation('clarification_generate', 'Generate clarification round', async () => {
      setError('')
      setMessage('')
      try {
        const data = await apiFetch<{
          questions: ClarificationQuestion[]
          sufficiency: Record<string, unknown>
          termination_reason: string | null
          provider: { available: boolean; call_count: number; input_tokens?: number | null; output_tokens?: number | null }
        }>(
          `/api/onboarding/sessions/${encodeURIComponent(selectedSessionId)}/clarification/generate`,
          { method: 'POST', body: JSON.stringify({}) },
          token,
        )
        setQuestions((current) => {
          const merged = new Map(current.map((item) => [item.id, item]))
          data.questions.forEach((item) => merged.set(item.id, item))
          return Array.from(merged.values())
        })
        setSufficiency(data.sufficiency)
        recordAiUsage({
          operation: 'clarification_generate',
          label: 'Clarification question generation',
          executionMode: 'ai_primary',
          providerCalls: data.provider?.call_count ?? 0,
          inputTokens: data.provider?.input_tokens ?? null,
          outputTokens: data.provider?.output_tokens ?? null,
        })
        setMessage(
          data.termination_reason
            ? `Clarification generation stopped: ${data.termination_reason}.`
            : `Clarification round completed; provider calls: ${data.provider?.call_count || 0}.`,
        )
        await refreshClarifications()
      } catch (cause) {
        setError(cause instanceof Error ? cause.message : 'Unable to generate clarification questions')
      }
    })
  }

  const answerQuestion = async (question: ClarificationQuestion) => {
    setError('')
    setMessage('')
    try {
      await apiFetch(
        `/api/onboarding/sessions/${encodeURIComponent(selectedSessionId)}/clarification/questions/${encodeURIComponent(question.id)}/answer`,
        {
          method: 'POST',
          body: JSON.stringify({
            context_version: question.context_version,
            response_value: answerValues[question.id],
            status: 'answered',
          }),
        },
        token,
      )
      setMessage('Clarification answer saved.')
      await refreshClarifications()
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : 'Unable to answer clarification question')
    }
  }

  const deferQuestion = async (question: ClarificationQuestion) => {
    setError('')
    setMessage('')
    const justification = window.prompt('Why should this question be deferred?')
    if (!justification?.trim()) return
    try {
      await apiFetch(
        `/api/onboarding/sessions/${encodeURIComponent(selectedSessionId)}/clarification/questions/${encodeURIComponent(question.id)}/defer`,
        { method: 'POST', body: JSON.stringify({ context_version: question.context_version, justification }) },
        token,
      )
      setMessage('Clarification question deferred.')
      await refreshClarifications()
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : 'Unable to defer clarification question')
    }
  }

  const notApplicableQuestion = async (question: ClarificationQuestion) => {
    setError('')
    setMessage('')
    const justification = window.prompt('Why is this question not applicable?')
    if (!justification?.trim()) return
    try {
      await apiFetch(
        `/api/onboarding/sessions/${encodeURIComponent(selectedSessionId)}/clarification/questions/${encodeURIComponent(question.id)}/not-applicable`,
        { method: 'POST', body: JSON.stringify({ context_version: question.context_version, justification }) },
        token,
      )
      setMessage('Clarification question marked not applicable.')
      await refreshClarifications()
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : 'Unable to mark clarification question not applicable')
    }
  }

  const generateProposal = async () => {
    if (!selectedSessionId) return
    await requestAiConfirmation('proposal_generate', 'Generate DRAFT configuration proposal', async () => {
      setError('')
      setMessage('')
      try {
        const result = await apiFetch<ConfigurationProposal | Record<string, unknown>>(
          `/api/onboarding/sessions/${encodeURIComponent(selectedSessionId)}/proposal/generate`,
          { method: 'POST', body: JSON.stringify({}) },
          token,
        )
        if ('id' in result) {
          const created = result as ConfigurationProposal
          setProposal(created)
          if (expansionId) {
            await apiFetch(
              `/api/expansion/sessions/${encodeURIComponent(expansionId)}/proposal/${encodeURIComponent(created.id)}/bind`,
              { method: 'POST' },
              token,
            )
          }
          const diag = (created as unknown as { diagnostics?: Record<string, unknown>; model?: string }).diagnostics || {}
          recordAiUsage({
            operation: 'proposal_generate',
            label: 'Configuration proposal generation',
            executionMode: 'ai_primary',
            providerCalls: 1,
            inputTokens: typeof diag.input_tokens === 'number' ? diag.input_tokens : null,
            outputTokens: typeof diag.output_tokens === 'number' ? diag.output_tokens : null,
            modelName: typeof (created as unknown as { model?: string }).model === 'string'
              ? (created as unknown as { model?: string }).model
              : undefined,
          })
          setMessage(`Draft configuration proposal v${created.proposal_version} generated.`)
        } else {
          setProposal(null)
          setMessage(`Proposal generation unavailable: ${String(result.reason || 'provider unavailable')}.`)
        }
      } catch (cause) {
        setError(cause instanceof Error ? cause.message : 'Unable to generate configuration proposal')
      }
    })
  }

  const archiveProposal = async () => {
    if (!selectedSessionId || !proposal) return
    setError('')
    setMessage('')
    try {
      const result = await apiFetch<ConfigurationProposal>(
        `/api/onboarding/sessions/${encodeURIComponent(selectedSessionId)}/proposal/${encodeURIComponent(proposal.id)}/archive`,
        { method: 'POST' },
        token,
      )
      setProposal(result)
      setMessage('Configuration proposal archived.')
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : 'Unable to archive configuration proposal')
    }
  }

  const refreshDocuments = async () => {
    if (!selectedSessionId) return
    const items = await apiFetch<OnboardingDocument[]>(
      `/api/onboarding/sessions/${encodeURIComponent(selectedSessionId)}/documents`,
      {},
      token,
    )
    setDocuments(items)
  }

  const uploadDocument = async () => {
    if (!selectedSessionId || !selectedDocumentFile) return
    setError('')
    setMessage('')
    try {
      const form = new FormData()
      form.append('file', selectedDocumentFile)
      await apiFetch(
        `/api/onboarding/sessions/${encodeURIComponent(selectedSessionId)}/documents/upload`,
        { method: 'POST', body: form },
        token,
      )
      setSelectedDocumentFile(null)
      setMessage('Organizational document uploaded; it remains non-authoritative until reference approval.')
      await refreshDocuments()
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : 'Unable to upload organizational document')
    }
  }

  const extractDocument = async (document: OnboardingDocument) => {
    setError('')
    setMessage('')
    try {
      await apiFetch(
        `/api/onboarding/sessions/${encodeURIComponent(selectedSessionId)}/documents/${encodeURIComponent(document.id)}/extract`,
        { method: 'POST' },
        token,
      )
      setMessage('Document processing completed or recorded as image/not applicable.')
      await refreshDocuments()
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : 'Unable to process organizational document')
    }
  }

  const groundProposal = async () => {
    if (!selectedSessionId || !proposal) return
    await requestAiConfirmation(
      'proposal_ground',
      'Ground proposal knowledge',
      async () => {
        setError('')
        setMessage('')
        try {
          const result = await apiFetch<GroundingResult>(
            `/api/onboarding/sessions/${encodeURIComponent(selectedSessionId)}/proposal/${encodeURIComponent(proposal.id)}/ground`,
            { method: 'POST', body: JSON.stringify({}) },
            token,
          )
          setGrounding(result)
          const inst = (result as unknown as { instrumentation?: Record<string, unknown> }).instrumentation || {}
          recordAiUsage({
            operation: 'proposal_ground',
            label: 'Proposal knowledge grounding',
            executionMode: 'deterministic_with_ai_fallback',
            providerCalls: typeof inst.provider_call_count === 'number' ? inst.provider_call_count : 0,
            inputTokens: typeof inst.input_tokens === 'number' ? inst.input_tokens : null,
            outputTokens: typeof inst.output_tokens === 'number' ? inst.output_tokens : null,
            modelName: typeof inst.model_name === 'string' ? inst.model_name : undefined,
          })
          setMessage(`Knowledge grounding completed; state: ${result.status}.`)
          const history = await apiFetch<GroundingResult[]>(
            `/api/onboarding/sessions/${encodeURIComponent(selectedSessionId)}/proposal/${encodeURIComponent(proposal.id)}/grounding/history`,
            {},
            token,
          )
          setGroundingHistory(history)
        } catch (cause) {
          setError(cause instanceof Error ? cause.message : 'Unable to ground proposal knowledge')
        }
      },
      proposal.id,
    )
  }

  const reviewProposalEntity = async (
    entityType: 'role' | 'responsibility' | 'task' | 'rubric' | 'knowledge',
    entityId: string,
    decision: 'accepted' | 'rejected' | 'requires_clarification',
  ) => {
    if (!selectedSessionId || !proposal) return
    setError('')
    setMessage('')
    try {
      await apiFetch(
        `/api/onboarding/sessions/${encodeURIComponent(selectedSessionId)}/proposal/${encodeURIComponent(proposal.id)}/entities/${entityType}/${encodeURIComponent(entityId)}/review`,
        {
          method: 'POST',
          body: JSON.stringify({ decision, comments: '', proposal_version: proposal.proposal_version }),
        },
        token,
      )
      setMessage(`${entityType} ${entityId} marked ${decision}.`)
      setPublicationReadiness(null)
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : 'Unable to review proposed entity')
    }
  }

  const previewPublication = async () => {
    if (!selectedSessionId || !proposal) return
    setError('')
    setMessage('')
    try {
      const result = await apiFetch<Record<string, unknown>>(
        `/api/onboarding/sessions/${encodeURIComponent(selectedSessionId)}/proposal/${encodeURIComponent(proposal.id)}/publication/preview`,
        {
          method: 'POST',
          body: JSON.stringify({
            selected_group: selectedPublicationEntities,
            proposal_version: proposal.proposal_version,
          }),
        },
        token,
      )
      setPublicationReadiness(result)
      setMessage(result.ready ? 'Selected configuration group is ready to publish.' : 'Selected configuration group has blockers.')
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : 'Unable to preview publication readiness')
    }
  }

  const setPublicationEntityIncluded = (entityId: string, included: boolean) => {
    setSelectedPublicationEntities((current) => included
      ? current.includes(entityId) ? current : [...current, entityId]
      : current.filter((id) => id !== entityId))
    setPublicationReadiness(null)
    setPublicationOutcome(null)
  }

  const publishProposal = async () => {
    if (!publicationReadiness?.ready) {
      setError('Preview publication readiness successfully before publishing.')
      return
    }
    const publicationClosure = Array.isArray(publicationReadiness?.selected_group)
      ? (publicationReadiness.selected_group as unknown[])
          .map((entityId) => String(entityId))
          .filter((entityId) => entityId.length > 0)
      : selectedPublicationEntities
    if (!selectedSessionId || !proposal || publicationClosure.length === 0) return
    setError('')
    setMessage('')
    try {
      const result = await apiFetch<Record<string, unknown>>(
        `/api/onboarding/sessions/${encodeURIComponent(selectedSessionId)}/proposal/${encodeURIComponent(proposal.id)}/publish`,
        {
          method: 'POST',
          body: JSON.stringify({
            idempotency_key: `phase55-${proposal.id}-${publicationClosure.slice().sort().join(',')}`,
            selected_group: publicationClosure,
            proposal_version: proposal.proposal_version,
          }),
        },
        token,
      )
      setPublicationOutcome(result)
      await reloadPublicationHistory()
      setMessage(`Publication result: ${String(result.status)}.`)
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : 'Unable to publish configuration group')
    }
  }

  const selectedSession = sessions.find((item) => item.id === selectedSessionId) || null
  const computedPublicationClosure = Array.isArray(publicationReadiness?.selected_group)
    ? publicationReadiness.selected_group.map((entityId) => String(entityId))
    : []
  const addedPublicationDependencies = computedPublicationClosure.filter(
    (entityId) => !selectedPublicationEntities.includes(entityId),
  )

  return (
    <main className="content-panel">
      {error && <div className="error-box" role="alert">{error}</div>}
      {message && <div className="success-box" role="status">{message}</div>}

      <Card>
        <CardHeader><CardTitle>Existing-company invitation</CardTitle></CardHeader>
        <CardContent>
          <form className="form-stack" onSubmit={async (event) => {
            event.preventDefault()
            setError('')
            setIssuedToken('')
            try {
              const result = await apiFetch<{ invitation_token: string }>(
                '/api/invitations',
                {
                  method: 'POST',
                  body: JSON.stringify({ email: inviteEmail, role: inviteRole, subroles: ['unassigned'], expires_in_hours: 72 }),
                },
                token,
              )
              setIssuedToken(result.invitation_token)
              setMessage('Single-use invitation created.')
            } catch (cause) {
              setError(cause instanceof Error ? cause.message : 'Unable to create invitation')
            }
          }}>
            <label><span>Recipient email</span><Input type="email" value={inviteEmail} onChange={(event) => setInviteEmail(event.target.value)} required /></label>
            <label>
              <span>Tenant role</span>
              <select className="select-input" value={inviteRole} onChange={(event) => setInviteRole(event.target.value as 'user' | 'admin')}>
                <option value="user">User</option>
                <option value="admin">Admin</option>
              </select>
            </label>
            <Button type="submit">Create invitation</Button>
            {issuedToken && <small className="field-hint">One-time token: {issuedToken}</small>}
          </form>
        </CardContent>
      </Card>

      <Card>
        <CardHeader><CardTitle>Onboarding context</CardTitle></CardHeader>
        <CardContent className="form-stack">
          <div className="button-row">
            <Button type="button" onClick={createSession}>New draft</Button>
            <Button type="button" variant="outline" onClick={createExpansion}>New incremental expansion</Button>
            <Button type="button" variant="outline" onClick={archiveSession} disabled={!selectedSessionId || selectedSession?.status === 'archived'}>Archive draft</Button>
          </div>
          {expansionId && (
            <section className="form-stack" aria-label="Incremental expansion">
              <small className="field-hint">Expansion session: {expansionId}</small>
              <Button type="button" variant="outline" onClick={analyzeExpansionImpact}>Analyze incremental impact</Button>
              {expansionImpact.length > 0 && (
                <div className="content-panel">
                  <strong>Existing and proposed impact</strong>
                  {expansionImpact.map((item, index) => (
                    <p key={index} className="muted-copy">
                      {String(item.entity_type)} · {String(item.disposition)} · {String(item.proposed_change)}
                    </p>
                  ))}
                </div>
              )}
              {expansionHistory.length > 0 && (
                <small className="field-hint">
                  Expansion history: {expansionHistory.map((item) => String(item.operation)).join(', ')}
                </small>
              )}
            </section>
          )}
          {sessions.length > 0 && (
            <label>
              <span>Draft</span>
              <select className="select-input" value={selectedSessionId} onChange={(event) => setSelectedSessionId(event.target.value)}>
                {sessions.map((item) => (
                  <option key={item.id} value={item.id}>v{item.context_version} - {item.scope} - {item.status}</option>
                ))}
              </select>
            </label>
          )}
          {selectedSessionId && (
            <>
              <label><span>Company identity</span><Input value={String(context.company_identity || '')} onChange={(event) => setContext((current) => ({ ...current, company_identity: event.target.value }))} /></label>
              <label><span>Business description</span><textarea className="textarea-input" value={String(context.business_description || '')} onChange={(event) => setContext((current) => ({ ...current, business_description: event.target.value }))} /></label>
              <label><span>Intended use of Kalai</span><textarea className="textarea-input" value={String(context.intended_use || '')} onChange={(event) => setContext((current) => ({ ...current, intended_use: event.target.value }))} /></label>
              <label><span>Industry (optional)</span><Input value={String(context.industry || '')} onChange={(event) => setContext((current) => ({ ...current, industry: event.target.value }))} /></label>
              <label><span>Change summary</span><Input value={changeSummary} onChange={(event) => setChangeSummary(event.target.value)} /></label>
              <Button type="button" onClick={saveContext}>Save partial context</Button>
            </>
          )}
        </CardContent>
      </Card>

      {selectedSessionId && (
        <Card>
          <CardHeader><CardTitle>Organizational knowledge documents</CardTitle></CardHeader>
          <CardContent className="form-stack">
            <label>
              <span>Markdown, JPEG or PNG document</span>
              <Input type="file" accept=".md,.jpg,.jpeg,.png" onChange={(event) => setSelectedDocumentFile(event.target.files?.[0] || null)} />
            </label>
            <Button type="button" onClick={uploadDocument} disabled={!selectedDocumentFile}>Upload document</Button>
            {documents.length === 0 ? (
              <p className="muted-copy">No organizational documents are associated with this draft.</p>
            ) : documents.map((document) => (
              <div className="content-panel" key={document.id}>
                <strong>{document.filename}</strong>
                <p className="muted-copy">
                  {document.modality} · Uploaded artifact · Approval: {document.approval_status} · Extraction: {document.extraction_status}
                </p>
                {document.modality === 'markdown' && (
                  <Button type="button" variant="outline" onClick={() => void extractDocument(document)}>
                    Request bounded extraction
                  </Button>
                )}
                {Array.isArray(document.extraction.claims) && (
                  <div className="form-stack">
                    <small className="field-hint">Extracted claims are separate from approved organizational facts.</small>
                    {(document.extraction.claims as Array<Record<string, unknown>>).slice(0, 20).map((claim, index) => (
                      <blockquote key={index}>{String(claim.exact_excerpt || claim.claim_content || '')}</blockquote>
                    ))}
                  </div>
                )}
              </div>
            ))}
          </CardContent>
        </Card>
      )}

      {selectedSessionId && pendingAiConfirm && (
        <Card>
          <CardHeader><CardTitle>Confirm AI-Powered Onboarding Operation</CardTitle></CardHeader>
          <CardContent className="form-stack">
            <p><strong>Operation:</strong> {pendingAiConfirm.label}</p>
            <p className="field-hint">
              Mode: <strong>{pendingAiConfirm.preview.execution_mode === 'ai_primary' ? 'AI-powered' : 'Deterministic-first with AI fallback'}</strong>
              {' · '}Provider: <strong>{pendingAiConfirm.preview.provider_name}</strong>
              {' · '}Model: <strong>{pendingAiConfirm.preview.model_name}</strong>
            </p>
            <p className="field-hint">
              Estimated input tokens: <strong>~{pendingAiConfirm.preview.estimated_input_tokens}</strong>
              {' · '}Estimated output range: <strong>{pendingAiConfirm.preview.estimated_output_tokens_range[0]}–{pendingAiConfirm.preview.estimated_output_tokens_range[1]}</strong> tokens
            </p>
            <p className="field-hint">
              Estimated USD cost: <strong>Unavailable</strong> ({pendingAiConfirm.preview.estimated_cost_unavailable_reason || 'reliable_model_pricing_unavailable'})
            </p>
            <p className="muted-copy">{pendingAiConfirm.preview.note}</p>
            <div className="button-row">
              <Button
                type="button"
                onClick={async () => {
                  const action = pendingAiConfirm.run
                  setPendingAiConfirm(null)
                  await action()
                }}
              >
                Confirm & Run
              </Button>
              <Button type="button" variant="outline" onClick={() => setPendingAiConfirm(null)}>
                Cancel
              </Button>
            </div>
          </CardContent>
        </Card>
      )}

      {selectedSessionId && (
        <Card>
          <CardHeader><CardTitle>Onboarding AI Usage & Cost Summary</CardTitle></CardHeader>
          <CardContent className="form-stack">
            <p className="field-hint">
              Deterministic operations (context save, markdown claim extraction, entity review, publication preview/publish) incur <strong>0</strong> AI calls.
              Cumulative AI calls this session: <strong>{aiUsageLog.reduce((sum, item) => sum + item.providerCalls, 0)}</strong>
              {' · '}Input tokens: <strong>{aiUsageLog.reduce((sum, item) => sum + (item.inputTokens || 0), 0)}</strong>
              {' · '}Output tokens: <strong>{aiUsageLog.reduce((sum, item) => sum + (item.outputTokens || 0), 0)}</strong>
              {' · '}USD cost: <strong>Unavailable (no verified model pricing)</strong>
            </p>
            {aiUsageLog.length > 0 && (
              <div className="form-stack">
                {aiUsageLog.map((entry, idx) => (
                  <p className="field-hint" key={`${entry.operation}-${idx}`}>
                    {entry.label} ({entry.executionMode === 'ai_primary' ? 'AI' : 'Deterministic + AI fallback'}) — calls: {entry.providerCalls}, in: {entry.inputTokens ?? 'n/a'}, out: {entry.outputTokens ?? 'n/a'}
                  </p>
                ))}
              </div>
            )}
          </CardContent>
        </Card>
      )}

      {selectedSessionId && (
        <Card>
          <CardHeader><CardTitle>Organizational Inference & Relationships</CardTitle></CardHeader>
          <CardContent className="form-stack">
            <p className="muted-copy">
              Inferred entities and relationships remain non-authoritative contextual candidates until reviewed and published.
            </p>
            <div className="button-row">
              <Button
                type="button"
                variant="outline"
                onClick={() => requestAiConfirmation('org_inferences', 'Organizational entity inference', runAnalyzeOrgInferences)}
              >
                Analyze org entities
              </Button>
              <Button
                type="button"
                variant="outline"
                onClick={() => requestAiConfirmation('org_relationships', 'Organizational relationship inference', runAnalyzeOrgRelationships)}
              >
                Analyze org relationships
              </Button>
            </div>
            {orgInferences.length > 0 && (
              <section className="form-stack" aria-label="Organizational entity inferences">
                <h3>Inferred Entities ({orgInferences.length})</h3>
                {orgInferences.map((item) => (
                  <div className="content-panel" key={String(item.id)}>
                    <strong>{String(item.display_name || item.canonical_entity_key)} ({String(item.entity_type)})</strong>
                    <small className="field-hint">
                      Origin: {String(item.origin)} · Verification: {String(item.verification_state)} · Authority: {String(item.operational_authority)}
                    </small>
                  </div>
                ))}
              </section>
            )}
            {orgRelationships.length > 0 && (
              <section className="form-stack" aria-label="Organizational relationship inferences">
                <h3>Inferred Relationships ({orgRelationships.length})</h3>
                {orgRelationships.map((item) => (
                  <div className="content-panel form-stack" key={String(item.id)}>
                    <strong>
                      {String(item.subject_name)} → {String(item.relationship_type)} → {String(item.target_name)}
                    </strong>
                    <small className="field-hint">
                      State: {String(item.activation_state)} · Verification: {String(item.verification_state)} · Authority: {String(item.operational_authority)}
                    </small>
                    {String(item.activation_state) === 'candidate' && (
                      <div className="button-row">
                        <Button type="button" variant="outline" onClick={() => reviewOrgRelationship(String(item.id), 'reject')}>
                          Reject
                        </Button>
                        <Button type="button" variant="outline" onClick={() => reviewOrgRelationship(String(item.id), 'archive')}>
                          Archive
                        </Button>
                      </div>
                    )}
                  </div>
                ))}
              </section>
            )}
          </CardContent>
        </Card>
      )}

      {selectedSessionId && (
        <Card>
          <CardHeader><CardTitle>Clarifications</CardTitle></CardHeader>
          <CardContent className="form-stack">
            <div className="button-row">
              <Button type="button" variant="outline" onClick={analyzeClarifications}>Analyze gaps</Button>
              <Button type="button" onClick={generateClarifications}>Generate clarification round</Button>
            </div>
            <p className="field-hint">
              Context sufficiency: <strong>{String(sufficiency.state || 'not_analyzed')}</strong>
            </p>
            {requirements.length > 0 && (
              <section className="form-stack" aria-label="Clarification requirements">
                <h3>Requirements</h3>
                {requirements.map((requirement) => (
                  <div className="content-panel" key={requirement.id}>
                    <strong>{requirement.classification === 'blocking' ? 'Blocking' : 'Advisory'}: {requirement.description}</strong>
                    <p className="muted-copy">{requirement.reason}</p>
                    <small className="field-hint">Affected work: {requirement.affected_work}</small>
                    <small className="field-hint">Status: {requirement.resolution_state}</small>
                  </div>
                ))}
              </section>
            )}
            {questions.length > 0 && (
              <section className="form-stack" aria-label="Clarification questions">
                <h3>Questions</h3>
                {questions.map((question) => (
                  <div className="content-panel form-stack" key={question.id}>
                    <strong>{question.question_text}</strong>
                    <p className="muted-copy">{question.explanation}</p>
                    <small className="field-hint">Affected work: {question.affected_work}</small>
                    <small className="field-hint">Round {question.round_number} · Context v{question.context_version} · {question.status}</small>
                    {question.status === 'open' && (
                      <>
                        {question.response_type === 'boolean' && (
                          <label>
                            <span>Answer</span>
                            <select
                              className="select-input"
                              value={answerValues[question.id] === undefined ? '' : String(answerValues[question.id])}
                              onChange={(event) => setAnswerValues((current) => ({ ...current, [question.id]: event.target.value === 'true' }))}
                            >
                              <option value="">Select...</option>
                              <option value="true">Yes</option>
                              <option value="false">No</option>
                            </select>
                          </label>
                        )}
                        {question.response_type === 'single_select' && (
                          <label>
                            <span>Answer</span>
                            <select
                              className="select-input"
                              value={String(answerValues[question.id] || '')}
                              onChange={(event) => setAnswerValues((current) => ({ ...current, [question.id]: event.target.value }))}
                            >
                              <option value="">Select...</option>
                              {(question.response_options || []).map((option) => <option key={option} value={option}>{option}</option>)}
                            </select>
                          </label>
                        )}
                        {['short_text', 'long_text', 'number', 'date', 'authorized_entity'].includes(question.response_type) && (
                          <label>
                            <span>Answer</span>
                            {question.response_type === 'long_text'
                              ? <textarea className="textarea-input" value={String(answerValues[question.id] || '')} onChange={(event) => setAnswerValues((current) => ({ ...current, [question.id]: event.target.value }))} />
                              : <Input
                                  type={question.response_type === 'number' ? 'number' : question.response_type === 'date' ? 'date' : 'text'}
                                  value={String(answerValues[question.id] || '')}
                                  onChange={(event) => setAnswerValues((current) => ({
                                    ...current,
                                    [question.id]: question.response_type === 'number' ? Number(event.target.value) : event.target.value,
                                  }))}
                                />}
                          </label>
                        )}
                        {question.response_type === 'multiple_select' && (
                          <label>
                            <span>Answer (comma-separated)</span>
                            <Input
                              value={Array.isArray(answerValues[question.id]) ? (answerValues[question.id] as string[]).join(', ') : String(answerValues[question.id] || '')}
                              onChange={(event) => setAnswerValues((current) => ({ ...current, [question.id]: event.target.value.split(',').map((value) => value.trim()).filter(Boolean) }))}
                            />
                          </label>
                        )}
                        <div className="button-row">
                          <Button type="button" onClick={() => answerQuestion(question)}>Save answer</Button>
                          <Button type="button" variant="outline" onClick={() => deferQuestion(question)}>Defer</Button>
                          {question.classification !== 'blocking' && (
                            <Button type="button" variant="outline" onClick={() => notApplicableQuestion(question)}>Not applicable</Button>
                          )}
                        </div>
                      </>
                    )}
                  </div>
                ))}
              </section>
            )}
            {Array.isArray((sufficiency.issues as unknown[])) && (sufficiency.issues as unknown[]).length > 0 && (
              <section>
                <h3>Sufficiency issues</h3>
                {(sufficiency.issues as Array<{ state: string; reason: string }>).map((issue, index) => (
                  <p className="muted-copy" key={`${issue.state}-${index}`}>{issue.state}: {issue.reason}</p>
                ))}
              </section>
            )}
          </CardContent>
        </Card>
      )}
      {selectedSessionId && (
        <Card>
          <CardHeader><CardTitle>Configuration Proposals</CardTitle></CardHeader>
          <CardContent className="form-stack">
            <div className="button-row">
              <Button type="button" onClick={generateProposal}>Generate DRAFT proposal</Button>
              {proposal && proposal.status !== 'archived' && (
                <Button type="button" variant="outline" onClick={archiveProposal}>Archive proposal</Button>
              )}
            </div>
            {proposal ? (
              <>
                <p className="field-hint">
                  Proposal v{proposal.proposal_version} · Context v{proposal.base_context_version} · <strong>{proposal.status.toUpperCase()}</strong>
                </p>
                <p className="muted-copy">
                  Sufficiency: {String(proposal.sufficiency.state || 'unknown')} — proposals remain draft and are not active configuration.
                </p>
                <div className="button-row">
                  <Button type="button" variant="outline" onClick={groundProposal}>Ground proposal knowledge</Button>
                  <Button type="button" variant="outline" onClick={previewPublication}>Preview publication readiness</Button>
                  <Button
                    type="button"
                    disabled={!publicationReadiness?.ready || selectedPublicationEntities.length === 0}
                    onClick={publishProposal}
                  >
                    Publish selected group
                  </Button>
                </div>
                {publicationReadiness && (
                  <section className="form-stack" aria-label="Publication readiness">
                    <h3>Publication readiness</h3>
                    <p className={publicationReadiness.ready ? 'field-hint' : 'error-message'}>
                      {publicationReadiness.ready ? 'READY TO PUBLISH' : 'BLOCKED'}
                    </p>
                    <p className="muted-copy">
                      Computed dependency closure: {computedPublicationClosure.length > 0
                        ? computedPublicationClosure.join(', ')
                        : 'No entities selected'}
                    </p>
                    {addedPublicationDependencies.length > 0 && (
                      <p className="field-hint">
                        Required dependencies included by the server: {addedPublicationDependencies.join(', ')}
                      </p>
                    )}
                    {Array.isArray(publicationReadiness.blocking_reasons) && publicationReadiness.blocking_reasons.map((reason, index) => (
                      <p className="error-message" key={index}>{String((reason as Record<string, unknown>).reason)}</p>
                    ))}
                  </section>
                )}
                {publicationOutcome && (
                  <section className="form-stack" aria-label="Publication outcome">
                    <h3>Publication outcome</h3>
                    <pre className="code-block">{JSON.stringify(publicationOutcome, null, 2)}</pre>
                  </section>
                )}
                <section className="form-stack" aria-label="Publication history">
                  <div className="button-row">
                    <h3>Publication history</h3>
                    <Button type="button" variant="outline" onClick={() => {
                      void reloadPublicationHistory().catch((cause: unknown) => {
                        setError(cause instanceof Error ? cause.message : 'Unable to load publication history')
                      })
                    }}>
                      Reload publication history
                    </Button>
                  </div>
                  {visiblePublicationHistory.length === 0 ? (
                    <p className="muted-copy">No publication operations have been recorded for this proposal.</p>
                  ) : visiblePublicationHistory.map((operation, index) => (
                    <pre className="code-block" key={String(operation.id || index)}>
                      {JSON.stringify(operation, null, 2)}
                    </pre>
                  ))}
                </section>
                {grounding && (
                  <section className="form-stack" aria-label="Knowledge grounding">
                    <h3>Requirement-level knowledge grounding</h3>
                    <p className="field-hint">
                      Grounding v{proposal.proposal_version} · Context v{grounding.context_version} · <strong>{grounding.status.toUpperCase()}</strong>
                    </p>
                    {(grounding.states as Array<Record<string, unknown>>).map((state, index) => (
                      <div className="content-panel" key={String(state.knowledge_requirement_id || index)}>
                        <strong>{String(state.knowledge_requirement_id)}: {String(state.state)}</strong>
                        <p className="muted-copy">{String(state.reason)}</p>
                        <small className="field-hint">Action: {String(state.recommended_resolution_action)}</small>
                        {Array.isArray(state.relevant_source_excerpts) && (state.relevant_source_excerpts as unknown[]).length > 0 && (
                          <blockquote>{(state.relevant_source_excerpts as string[]).join('\n\n')}</blockquote>
                        )}
                      </div>
                    ))}
                    {(grounding.conflicts as Array<Record<string, unknown>>).length > 0 && (
                      <div className="error-box">
                        <strong>Conflicting organizational knowledge</strong>
                        {(grounding.conflicts as Array<Record<string, unknown>>).map((conflict, index) => (
                          <p key={index}>{String(conflict.explanation)}</p>
                        ))}
                      </div>
                    )}
                    {groundingHistory.length > 1 && (
                      <small className="field-hint">Historical grounding operations: {groundingHistory.length}; previous results remain readable.</small>
                    )}
                  </section>
                )}
                {proposal.entities.roles.length > 0 && (
                  <section>
                    <h3>Proposed roles</h3>
                    {proposal.entities.roles.map((role) => (
                      <div className="content-panel" key={String(role.entity_id)}>
                        <strong>{String(role.name)}</strong>
                        <p className="muted-copy">{String(role.description)}</p>
                        <small className="field-hint">Match: {String(role.match_type)}</small>
                        <label className="field-row">
                          <input
                            type="checkbox"
                            checked={selectedPublicationEntities.includes(String(role.entity_id))}
                            onChange={(event) => setPublicationEntityIncluded(String(role.entity_id), event.target.checked)}
                          />
                          Include in publication group
                        </label>
                        <div className="button-row">
                          <Button type="button" variant="outline" onClick={() => reviewProposalEntity('role', String(role.entity_id), 'accepted')}>Accept</Button>
                          <Button type="button" variant="outline" onClick={() => reviewProposalEntity('role', String(role.entity_id), 'rejected')}>Reject</Button>
                          <Button type="button" variant="outline" onClick={() => reviewProposalEntity('role', String(role.entity_id), 'requires_clarification')}>Require clarification</Button>
                        </div>
                      </div>
                    ))}
                  </section>
                )}
                {proposal.entities.responsibilities.length > 0 && (
                  <section>
                    <h3>Proposed responsibilities</h3>
                    {proposal.entities.responsibilities.map((responsibility) => (
                      <div className="content-panel" key={String(responsibility.entity_id)}>
                        <strong>{String(responsibility.title)}</strong>
                        <p className="muted-copy">{String(responsibility.description)}</p>
                        <small className="field-hint">Level: {String(responsibility.requirement_level)}</small>
                        <label className="field-row">
                          <input
                            type="checkbox"
                            checked={selectedPublicationEntities.includes(String(responsibility.entity_id))}
                            onChange={(event) => setPublicationEntityIncluded(String(responsibility.entity_id), event.target.checked)}
                          />
                          Include in publication group
                        </label>
                        <div className="button-row">
                          <Button type="button" variant="outline" onClick={() => reviewProposalEntity('responsibility', String(responsibility.entity_id), 'accepted')}>Accept</Button>
                          <Button type="button" variant="outline" onClick={() => reviewProposalEntity('responsibility', String(responsibility.entity_id), 'rejected')}>Reject</Button>
                          <Button type="button" variant="outline" onClick={() => reviewProposalEntity('responsibility', String(responsibility.entity_id), 'requires_clarification')}>Require clarification</Button>
                        </div>
                      </div>
                    ))}
                  </section>
                )}
                {proposal.entities.tasks.length > 0 && (
                  <section>
                    <h3>Proposed tasks</h3>
                    {proposal.entities.tasks.map((task) => (
                      <div className="content-panel" key={String(task.entity_id)}>
                        <strong>{String(task.name)}</strong>
                        <p className="muted-copy">{String(task.description)}</p>
                        <small className="field-hint">
                          Fields: {(task.input_schema as Array<Record<string, unknown>> | undefined)?.length || 0}
                        </small>
                        <label className="field-row">
                          <input
                            type="checkbox"
                            checked={selectedPublicationEntities.includes(String(task.entity_id))}
                            onChange={(event) => setPublicationEntityIncluded(String(task.entity_id), event.target.checked)}
                          />
                          Include in publication group
                        </label>
                        <div className="button-row">
                          <Button type="button" variant="outline" onClick={() => reviewProposalEntity('task', String(task.entity_id), 'accepted')}>Accept</Button>
                          <Button type="button" variant="outline" onClick={() => reviewProposalEntity('task', String(task.entity_id), 'rejected')}>Reject</Button>
                          <Button type="button" variant="outline" onClick={() => reviewProposalEntity('task', String(task.entity_id), 'requires_clarification')}>Require clarification</Button>
                        </div>
                      </div>
                    ))}
                  </section>
                )}
                {proposal.entities.knowledge_requirements.length > 0 && (
                  <section>
                    <h3>Knowledge requirements</h3>
                    {proposal.entities.knowledge_requirements.map((knowledge) => (
                      <div className="content-panel" key={String(knowledge.entity_id)}>
                        <strong>{String(knowledge.required_information)}</strong>
                        <p className="muted-copy">{String(knowledge.reason)}</p>
                        <small className="field-hint">
                          {knowledge.missing_knowledge ? 'Missing knowledge' : 'Existing knowledge'} · {String(knowledge.classification)}
                        </small>
                        <label className="field-row">
                          <input
                            type="checkbox"
                            checked={selectedPublicationEntities.includes(String(knowledge.entity_id))}
                            onChange={(event) => setPublicationEntityIncluded(String(knowledge.entity_id), event.target.checked)}
                          />
                          Include in publication group
                        </label>
                        <div className="button-row">
                          <Button type="button" variant="outline" onClick={() => reviewProposalEntity('knowledge', String(knowledge.entity_id), 'accepted')}>Accept</Button>
                          <Button type="button" variant="outline" onClick={() => reviewProposalEntity('knowledge', String(knowledge.entity_id), 'rejected')}>Reject</Button>
                          <Button type="button" variant="outline" onClick={() => reviewProposalEntity('knowledge', String(knowledge.entity_id), 'requires_clarification')}>Require clarification</Button>
                        </div>
                      </div>
                    ))}
                  </section>
                )}
                {proposal.entities.rubric_criteria.length > 0 && (
                  <section>
                    <h3>Proposed rubric criteria</h3>
                    {proposal.entities.rubric_criteria.map((criterion) => (
                      <div className="content-panel" key={String(criterion.key)}>
                        <strong>{String(criterion.title)}</strong>
                        <p className="muted-copy">{String(criterion.description)}</p>
                        <small className="field-hint">Provisional weight: {String(criterion.provisional_weight)}%</small>
                        <label className="field-row">
                          <input
                            type="checkbox"
                            checked={selectedPublicationEntities.includes(String(criterion.key))}
                            onChange={(event) => setPublicationEntityIncluded(String(criterion.key), event.target.checked)}
                          />
                          Include in publication group
                        </label>
                        <div className="button-row">
                          <Button type="button" variant="outline" onClick={() => reviewProposalEntity('rubric', String(criterion.key), 'accepted')}>Accept</Button>
                          <Button type="button" variant="outline" onClick={() => reviewProposalEntity('rubric', String(criterion.key), 'rejected')}>Reject</Button>
                          <Button type="button" variant="outline" onClick={() => reviewProposalEntity('rubric', String(criterion.key), 'requires_clarification')}>Require clarification</Button>
                        </div>
                      </div>
                    ))}
                  </section>
                )}
                {proposal.dependencies.length > 0 && (
                  <section>
                    <h3>Dependencies</h3>
                    {proposal.dependencies.map((dependency, index) => (
                      <p className="muted-copy" key={index}>
                        {String(dependency.source)} → {String(dependency.target)} ({String(dependency.kind)})
                      </p>
                    ))}
                  </section>
                )}
                {Array.isArray(proposal.sufficiency.issues) && proposal.sufficiency.issues.length > 0 && (
                  <section>
                    <h3>Unresolved proposal issues</h3>
                    {(proposal.sufficiency.issues as Array<Record<string, unknown>>).map((issue, index) => (
                      <p className="muted-copy" key={index}>{String(issue.state)}: {String(issue.reason)}</p>
                    ))}
                  </section>
                )}
              </>
            ) : (
              <p className="muted-copy">No configuration proposal has been generated for this draft.</p>
            )}
          </CardContent>
        </Card>
      )}
    </main>
  )
}

function ProtectedRoute({ token, user, role, children }: {
  token: string
  user: User | null
  role: AccountRole
  children: React.ReactNode
}) {
  if (!token) {
    return <Navigate to="/login" replace />
  }
  if (!user) {
    return <main className="content-panel full-width"><p role="status">Restoring session...</p></main>
  }
  if (!canAccess(user.role, role)) {
    return <Navigate to="/dashboard" replace />
  }
  return <>{children}</>
}

function DashboardPage({
  token,
  user,
  selectedTenantId,
}: {
  token: string
  user: User
  selectedTenantId: string
}) {
  const [submissions, setSubmissions] = useState<Submission[]>([])
  const [isLoading, setIsLoading] = useState(true)
  const [loadError, setLoadError] = useState('')

  useEffect(() => {
    apiFetch<Submission[]>('/api/submissions', {}, token)
      .then(setSubmissions)
      .catch((error: unknown) => setLoadError(error instanceof Error ? error.message : 'Unable to load submissions'))
      .finally(() => setIsLoading(false))
  }, [selectedTenantId, token])

  return (
    <div className="dashboard-shell">
      <main className="content-panel">
        <div className="stats-grid">
          <Card>
            <CardHeader><CardTitle>Submissions</CardTitle></CardHeader>
            <CardContent><div className="metric-value">{submissions.length}</div></CardContent>
          </Card>
          <Card>
            <CardHeader><CardTitle>Role</CardTitle></CardHeader>
            <CardContent><div className="metric-value">{roleLabel(user.role)}</div></CardContent>
          </Card>
          <Card>
            <CardHeader><CardTitle>Status</CardTitle></CardHeader>
            <CardContent><div className="metric-value">Secure</div></CardContent>
          </Card>
        </div>

        <Card className="list-card">
          <CardHeader>
            <CardTitle>Recent work</CardTitle>
          </CardHeader>
          <CardContent>
            {loadError && <div className="error-box" role="alert">{loadError}</div>}
            {isLoading ? (
              <p>Loading submissions...</p>
            ) : !loadError && submissions.length === 0 ? (
              <p>No submissions yet. Create your first entry.</p>
            ) : !loadError && (
              <ul className="submission-list">
                {submissions.map((submission) => (
                  <li key={submission.id}>
                    <div>
                      <strong>
                        <Link to={submission.metadata_json?.workflow === 'copywriting'
                          ? `/copywriting/submissions/${submission.id}`
                          : `/submissions/${submission.id}`}
                        >
                          {submission.title}
                        </Link>
                      </strong>
                      <p>{selectedWorkTypeLabels(submission)}</p>
                    </div>
                    <Badge>{submission.status}</Badge>
                  </li>
                ))}
              </ul>
            )}
          </CardContent>
        </Card>
      </main>
    </div>
  )
}

function TaskDefinitionsPage({
  token,
  selectedTenantId,
  user,
}: {
  token: string
  selectedTenantId: string
  user: User
}) {
  const [scope, setScope] = useState<'tenant' | 'global'>('tenant')
  const [definitions, setDefinitions] = useState<TaskDefinition[]>([])
  const [options, setOptions] = useState<TaskConfigurationOptions | null>(null)
  const [loading, setLoading] = useState(true)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const [message, setMessage] = useState('')
  const [editingDefinitionId, setEditingDefinitionId] = useState('')
  const [editingVersionId, setEditingVersionId] = useState<number | null>(null)
  const [key, setKey] = useState('')
  const [name, setName] = useState('')
  const [description, setDescription] = useState('')
  const [inputFields, setInputFields] = useState<TaskInputField[]>([])
  const [professionalRoleIds, setProfessionalRoleIds] = useState<string[]>([])
  const [reviewWorkTypes, setReviewWorkTypes] = useState<('text' | 'image')[]>(['text'])
  const [referenceSelections, setReferenceSelections] = useState<Record<number, boolean>>({})
  const [responsibilityLinks, setResponsibilityLinks] = useState<{
    roleId: string
    versionId: number | null
    templateVersionId: number | null
  }[]>([])
  const [rubricSelections, setRubricSelections] = useState<Record<string, string>>({})
  const [deliverablesText, setDeliverablesText] = useState('')
  const [expectationsText, setExpectationsText] = useState('')
  const [newFieldKey, setNewFieldKey] = useState('')
  const [newFieldLabel, setNewFieldLabel] = useState('')
  const [newFieldDescription, setNewFieldDescription] = useState('')
  const [newFieldType, setNewFieldType] = useState<TaskInputType>('short_text')
  const [newFieldRequired, setNewFieldRequired] = useState(false)
  const [newFieldMultiple, setNewFieldMultiple] = useState(false)
  const [newFieldOptions, setNewFieldOptions] = useState('')
  const [newFieldMin, setNewFieldMin] = useState('')
  const [newFieldMax, setNewFieldMax] = useState('')

  const loadData = useCallback(() => {
    void Promise.all([
      apiFetch<TaskDefinition[]>('/api/task-definitions', {}, token),
      apiFetch<TaskConfigurationOptions>(`/api/task-definitions/options?scope=${scope}`, {}, token),
    ]).then(([taskDefinitions, configurationOptions]) => {
      setDefinitions(taskDefinitions)
      setOptions(configurationOptions)
    }).catch((cause: unknown) => {
      setError(cause instanceof Error ? cause.message : 'Unable to load task definitions')
    }).finally(() => setLoading(false))
  }, [scope, token])

  useEffect(() => {
    loadData()
  }, [loadData, selectedTenantId])

  const clearEditor = () => {
    setEditingDefinitionId('')
    setEditingVersionId(null)
    setKey('')
    setName('')
    setDescription('')
    setInputFields([])
    setProfessionalRoleIds([])
    setReviewWorkTypes(['text'])
    setReferenceSelections({})
    setResponsibilityLinks([])
    setRubricSelections({})
    setDeliverablesText('')
    setExpectationsText('')
  }

  const beginEditing = (definition: TaskDefinition, version: TaskDefinitionVersion, asNewVersion: boolean) => {
    setEditingDefinitionId(definition.id)
    setEditingVersionId(asNewVersion ? null : version.is_published ? null : version.id)
    setKey(definition.key)
    setName(version.name)
    setDescription(version.description)
    setInputFields(version.input_schema)
    setProfessionalRoleIds(version.professional_role_ids)
    setReviewWorkTypes(version.review_work_types)
    setReferenceSelections(Object.fromEntries(
      version.references.map((reference) => [reference.reference_id, reference.is_required]),
    ))
    setResponsibilityLinks(version.responsibilities.map((item) => ({
      roleId: item.professional_role_id,
      versionId: item.responsibility_version_id ?? (
        scope === 'global' ? item.template_responsibility_version_id : null
      ),
      templateVersionId: item.template_responsibility_version_id,
    })))
    setRubricSelections(Object.fromEntries(version.rubrics.map((rubric) => [
      `${rubric.professional_role_id}:${rubric.work_type}`,
      rubric.selection_mode === 'pinned' ? String(rubric.rubric_version_id) : 'active',
    ])))
    setDeliverablesText(version.expected_deliverables.join('\n'))
    setExpectationsText(version.completion_expectations.join('\n'))
    setError('')
    setMessage('')
  }

  const addInputField = (event: React.FormEvent) => {
    event.preventDefault()
    if (!newFieldKey.trim() || !newFieldLabel.trim()) {
      setError('Provide a field key and label.')
      return
    }
    if (inputFields.some((field) => field.key === newFieldKey.trim())) {
      setError('Task input keys must be unique.')
      return
    }
    const field: TaskInputField = {
      key: newFieldKey.trim(),
      label: newFieldLabel.trim(),
      description: newFieldDescription.trim(),
      type: newFieldType,
      required: newFieldRequired,
    }
    if (newFieldType === 'file') field.multiple = newFieldMultiple
    if (newFieldType === 'short_text' || newFieldType === 'long_text') {
      if (newFieldMin) field.min_length = Number(newFieldMin)
      if (newFieldMax) field.max_length = Number(newFieldMax)
    }
    if (newFieldType === 'number') {
      if (newFieldMin) field.minimum = Number(newFieldMin)
      if (newFieldMax) field.maximum = Number(newFieldMax)
    }
    if (newFieldType === 'single_select' || newFieldType === 'multi_select') {
      const values = newFieldOptions.split(',').map((item) => item.trim()).filter(Boolean)
      if (values.length === 0) {
        setError('Selection fields require at least one comma-separated option.')
        return
      }
      field.options = values.map((value) => ({ value, label: value }))
    }
    setInputFields((current) => [...current, field])
    setNewFieldKey('')
    setNewFieldLabel('')
    setNewFieldDescription('')
    setNewFieldRequired(false)
    setNewFieldMultiple(false)
    setNewFieldOptions('')
    setNewFieldMin('')
    setNewFieldMax('')
    setError('')
  }

  const toggleRole = (roleId: string) => {
    setProfessionalRoleIds((current) => current.includes(roleId)
      ? current.filter((value) => value !== roleId)
      : [...current, roleId])
  }

  const toggleReviewType = (type: 'text' | 'image') => {
    setReviewWorkTypes((current) => current.includes(type)
      ? current.filter((value) => value !== type)
      : [...current, type])
  }

  const saveDefinition = async (event: React.FormEvent) => {
    event.preventDefault()
    setBusy(true)
    setError('')
    setMessage('')
    try {
      if (professionalRoleIds.length === 0 || reviewWorkTypes.length === 0) {
        throw new Error('Choose at least one professional role and review modality.')
      }
      const definition = editingDefinitionId
        ? { id: editingDefinitionId }
        : await apiFetch<TaskDefinition>('/api/task-definitions', {
          method: 'POST',
          body: JSON.stringify({ scope, key }),
        }, token)
      setEditingDefinitionId(definition.id)
      const references = (options?.references || [])
        .filter((reference) => Object.prototype.hasOwnProperty.call(referenceSelections, reference.id))
        .map((reference) => ({
          reference_id: reference.id,
          reference_version: reference.version,
          is_required: referenceSelections[reference.id],
        }))
      const responsibilities = responsibilityLinks.map((item) => ({
        professional_role_id: item.roleId,
        ...(scope === 'global'
          ? { template_responsibility_version_id: item.versionId }
          : {
            responsibility_version_id: item.versionId,
            ...(item.templateVersionId ? { template_responsibility_version_id: item.templateVersionId } : {}),
          }),
      }))
      const rubrics = Object.entries(rubricSelections).flatMap(([keyValue, selection]) => {
        if (!selection) return []
        const [professional_role_id, work_type] = keyValue.split(':')
        return [{
          professional_role_id,
          work_type,
          selection_mode: selection === 'active' ? 'active' : 'pinned',
          rubric_version_id: selection === 'active' ? null : Number(selection),
        }]
      })
      const versionPayload = {
        name,
        description,
        input_schema: inputFields,
        review_work_types: reviewWorkTypes,
        professional_role_ids: professionalRoleIds,
        responsibilities,
        prerequisites: inputFields.flatMap((field) => [
          ...(field.required ? [{
            kind: 'required_field',
            field_key: field.key,
            reason: `${field.label} is required.`,
            next_action: `Provide ${field.label}.`,
          }] : []),
          ...(field.required && field.type === 'file' ? [{
            kind: 'supporting_artifact',
            field_key: field.key,
            reason: `${field.label} is required.`,
            next_action: `Attach ${field.label}.`,
          }] : []),
          ...(field.required && (field.type === 'brand' || field.type === 'product') ? [{
            kind: 'entity_association',
            field_key: field.key,
            reason: `${field.label} must resolve to a tenant-owned entity.`,
            next_action: `Choose a valid ${field.label}.`,
          }] : []),
        ]),
        references,
        rubrics,
        expected_deliverables: deliverablesText.split('\n').map((item) => item.trim()).filter(Boolean),
        completion_expectations: expectationsText.split('\n').map((item) => item.trim()).filter(Boolean),
      }
      const version = editingVersionId !== null
        ? await apiFetch<TaskDefinitionVersion>(
          `/api/task-definitions/${definition.id}/versions/${editingVersionId}`,
          { method: 'PUT', body: JSON.stringify(versionPayload) },
          token,
        )
        : await apiFetch<TaskDefinitionVersion>(
          `/api/task-definitions/${definition.id}/versions`,
          { method: 'POST', body: JSON.stringify(versionPayload) },
          token,
        )
      await apiFetch<TaskDefinitionVersion>(
        `/api/task-definitions/${definition.id}/versions/${version.id}/publish`,
        { method: 'POST' },
        token,
      )
      setMessage(`Published ${name} version ${version.version}.`)
      clearEditor()
      loadData()
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : 'Unable to save task definition')
    } finally {
      setBusy(false)
    }
  }

  const instantiateTemplate = async (definition: TaskDefinition) => {
    setBusy(true)
    setError('')
    setMessage('')
    try {
      const created = await apiFetch<TaskDefinition & { unresolved_responsibility_template_versions?: number[] }>(
        `/api/task-definitions/${definition.id}/instantiate`,
        { method: 'POST' },
        token,
      )
      setMessage(created.unresolved_responsibility_template_versions?.length
        ? `Tenant copy created. Resolve ${created.unresolved_responsibility_template_versions.length} responsibility association(s) before publishing.`
        : `Tenant copy of ${definition.key} created as a draft.`)
      loadData()
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : 'Unable to instantiate task template')
    } finally {
      setBusy(false)
    }
  }

  const archiveDefinition = async (definition: TaskDefinition) => {
    setBusy(true)
    setError('')
    try {
      await apiFetch<TaskDefinition>(
        `/api/task-definitions/${definition.id}/archive`,
        { method: 'POST' },
        token,
      )
      setMessage(`Archived ${definition.key}.`)
      loadData()
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : 'Unable to archive task definition')
    } finally {
      setBusy(false)
    }
  }

  const managerResponsibilities = (roleId: string) => (options?.responsibilities || [])
    .filter((item) => item.professional_role_id === roleId)

  return (
    <div className="content-panel full-width">
      <Card>
        <CardContent className="form-stack pt-6">
          {user.role === 'mekanic' && (
            <label>
              <span>Definition scope</span>
              <select className="select-input" value={scope} onChange={(event) => {
                clearEditor()
                setError('')
                setScope(event.target.value as 'tenant' | 'global')
              }}>
                <option value="tenant">Selected tenant</option>
                <option value="global">Global task template</option>
              </select>
            </label>
          )}
          {error && <div className="error-box" role="alert">{error}</div>}
          {message && <p role="status">{message}</p>}
          {loading ? <p role="status">Loading task definitions...</p> : (
            <ul className="submission-list">
              {definitions.map((definition) => {
                const draft = definition.versions.find((item) => !item.is_published)
                return (
                  <li key={definition.id}>
                    <div>
                      <strong>{definition.current_version?.name || definition.key}</strong>
                      <p>{definition.scope} · {definition.current_version
                        ? `version ${definition.current_version.version}`
                        : draft ? `draft version ${draft.version}` : 'no published version'}</p>
                      {draft?.unresolved_responsibility_association_ids?.length ? (
                        <p className="field-hint">Unresolved responsibility associations must be mapped before publication.</p>
                      ) : null}
                    </div>
                    <div className="submission-actions">
                      {user.role === 'mekanic' && definition.scope === 'global' && definition.is_active && (
                        <Button type="button" variant="outline" disabled={busy} onClick={() => void instantiateTemplate(definition)}>
                          Copy to tenant
                        </Button>
                      )}
                      {draft && (
                        <Button type="button" variant="outline" disabled={busy} onClick={() => beginEditing(definition, draft, false)}>
                          Configure draft
                        </Button>
                      )}
                      {definition.current_version && (
                        <Button type="button" variant="outline" disabled={busy} onClick={() => beginEditing(definition, definition.current_version!, true)}>
                          New version
                        </Button>
                      )}
                      {definition.scope === scope && definition.is_active && (
                        <Button type="button" variant="outline" disabled={busy} onClick={() => void archiveDefinition(definition)}>
                          Archive
                        </Button>
                      )}
                    </div>
                  </li>
                )
              })}
            </ul>
          )}
        </CardContent>
      </Card>
      {options && (
        <Card>
          <CardHeader><CardTitle>{editingDefinitionId ? 'Configure task version' : 'Create task definition'}</CardTitle></CardHeader>
          <CardContent>
            <form className="form-stack" onSubmit={(event) => void saveDefinition(event)}>
              {!editingDefinitionId && (
                <label><span>Stable task key</span><Input value={key} onChange={(event) => setKey(event.target.value)} required maxLength={100} /></label>
              )}
              <label><span>Task name</span><Input value={name} onChange={(event) => setName(event.target.value)} required maxLength={160} /></label>
              <label><span>Description</span><textarea className="text-area" rows={3} value={description} onChange={(event) => setDescription(event.target.value)} maxLength={4000} /></label>
              <fieldset className="work-type-picker">
                <legend>Review modality (not task identity)</legend>
                {(['text', 'image'] as const).map((type) => (
                  <label key={type} className="work-type-option">
                    <input type="checkbox" checked={reviewWorkTypes.includes(type)} onChange={() => toggleReviewType(type)} />
                    <span>{type === 'text' ? 'Text' : 'Image'}</span>
                  </label>
                ))}
              </fieldset>
              <fieldset className="form-stack">
                <legend>Eligible professional roles</legend>
                {options.roles.map((role) => (
                  <label key={role.id} className="checkbox-row">
                    <input type="checkbox" checked={professionalRoleIds.includes(role.id)} onChange={() => toggleRole(role.id)} />
                    <span>{role.name}</span>
                  </label>
                ))}
              </fieldset>
              <section className="form-stack">
                <h3>Input schema</h3>
                {inputFields.map((field) => (
                  <div className="submission-actions" key={field.key}>
                    <span>
                      {field.label} · {field.key} · {field.type}{field.required ? ' · required' : ''}
                      {field.description ? ` · ${field.description}` : ''}
                    </span>
                    <Button type="button" variant="outline" onClick={() => setInputFields((current) => current.filter((item) => item.key !== field.key))}>Remove</Button>
                  </div>
                ))}
                <div className="form-grid">
                  <label><span>Key</span><Input value={newFieldKey} onChange={(event) => setNewFieldKey(event.target.value)} maxLength={64} /></label>
                  <label><span>Label</span><Input value={newFieldLabel} onChange={(event) => setNewFieldLabel(event.target.value)} maxLength={160} /></label>
                  <label><span>Description (optional)</span><Input value={newFieldDescription} onChange={(event) => setNewFieldDescription(event.target.value)} maxLength={1000} /></label>
                  <label><span>Type</span>
                    <select className="select-input" value={newFieldType} onChange={(event) => setNewFieldType(event.target.value as TaskInputType)}>
                      <option value="short_text">Short text</option><option value="long_text">Long text</option>
                      <option value="number">Number</option><option value="boolean">Boolean</option><option value="date">Date</option>
                      <option value="single_select">Single selection</option><option value="multi_select">Multiple selection</option>
                      <option value="brand">Brand</option><option value="product">Product</option><option value="file">File</option>
                    </select>
                  </label>
                </div>
                {(newFieldType === 'single_select' || newFieldType === 'multi_select') && (
                  <label><span>Options (comma-separated)</span><Input value={newFieldOptions} onChange={(event) => setNewFieldOptions(event.target.value)} /></label>
                )}
                {(newFieldType === 'short_text' || newFieldType === 'long_text' || newFieldType === 'number') && (
                  <div className="form-grid">
                    <label><span>{newFieldType === 'number' ? 'Minimum' : 'Minimum length'}</span><Input type="number" value={newFieldMin} onChange={(event) => setNewFieldMin(event.target.value)} /></label>
                    <label><span>{newFieldType === 'number' ? 'Maximum' : 'Maximum length'}</span><Input type="number" value={newFieldMax} onChange={(event) => setNewFieldMax(event.target.value)} /></label>
                  </div>
                )}
                {newFieldType === 'file' && (
                  <label className="checkbox-row"><input type="checkbox" checked={newFieldMultiple} onChange={(event) => setNewFieldMultiple(event.target.checked)} /><span>Allow multiple files</span></label>
                )}
                <label className="checkbox-row"><input type="checkbox" checked={newFieldRequired} onChange={(event) => setNewFieldRequired(event.target.checked)} /><span>Required input</span></label>
                <Button type="button" variant="outline" onClick={addInputField}>Add input field</Button>
              </section>
              <section className="form-stack">
                <h3>Applicable professional responsibilities</h3>
                {responsibilityLinks.map((link, index) => (
                  <div className="form-grid" key={`${link.roleId}-${link.templateVersionId || index}`}>
                    <span>{options.roles.find((role) => role.id === link.roleId)?.name || link.roleId}{link.templateVersionId ? ` · template v${link.templateVersionId}` : ''}</span>
                    <select
                      className="select-input"
                      value={link.versionId ?? ''}
                      onChange={(event) => setResponsibilityLinks((current) => current.map((item, itemIndex) => (
                        itemIndex === index ? { ...item, versionId: event.target.value ? Number(event.target.value) : null } : item
                      )))}
                    >
                      <option value="">Select a responsibility version</option>
                      {managerResponsibilities(link.roleId).map((responsibility) => (
                        <option key={responsibility.responsibility_version_id} value={responsibility.responsibility_version_id}>
                          {responsibility.title} · v{responsibility.version}
                        </option>
                      ))}
                    </select>
                    <Button type="button" variant="outline" onClick={() => setResponsibilityLinks((current) => current.filter((_item, itemIndex) => itemIndex !== index))}>Remove</Button>
                  </div>
                ))}
                {professionalRoleIds.map((roleId) => (
                  <Button key={roleId} type="button" variant="outline" disabled={!managerResponsibilities(roleId).length} onClick={() => setResponsibilityLinks((current) => [
                    ...current,
                    { roleId, versionId: null, templateVersionId: null },
                  ])}>
                    Add responsibility for {options.roles.find((role) => role.id === roleId)?.name || roleId}
                  </Button>
                ))}
              </section>
              {scope === 'tenant' && (
                <section className="form-stack">
                  <h3>Approved supporting references</h3>
                  {options.references.map((reference) => (
                    <label key={reference.id} className="checkbox-row">
                      <input
                        type="checkbox"
                        checked={Object.prototype.hasOwnProperty.call(referenceSelections, reference.id)}
                        onChange={(event) => setReferenceSelections((current) => {
                          const next = { ...current }
                          if (event.target.checked) next[reference.id] = true
                          else delete next[reference.id]
                          return next
                        })}
                      />
                      <span>{reference.title} · v{reference.version}</span>
                      {Object.prototype.hasOwnProperty.call(referenceSelections, reference.id) && (
                        <span><input type="checkbox" checked={referenceSelections[reference.id]} onChange={(event) => setReferenceSelections((current) => ({ ...current, [reference.id]: event.target.checked }))} /> Required</span>
                      )}
                    </label>
                  ))}
                </section>
              )}
              {professionalRoleIds.length > 0 && (
                <section className="form-stack">
                  <h3>Rubric selection (existing general rubric versions)</h3>
                  {professionalRoleIds.flatMap((roleId) => reviewWorkTypes.map((workType) => {
                    const keyValue = `${roleId}:${workType}`
                    const eligibleRubrics = options.rubrics.filter((rubric) =>
                      rubric.professional_role_id === roleId && rubric.work_type === workType,
                    )
                    return (
                      <label key={keyValue}>
                        <span>{options.roles.find((role) => role.id === roleId)?.name || roleId} · {workType}</span>
                        <select className="select-input" value={rubricSelections[keyValue] || ''} onChange={(event) => setRubricSelections((current) => ({ ...current, [keyValue]: event.target.value }))}>
                          <option value="">Use active rubric selector</option>
                          <option value="active">Pin active selector behavior</option>
                          {eligibleRubrics.map((rubric) => <option key={rubric.id} value={rubric.id}>Pin {rubricVersionLabel(rubric.version)}</option>)}
                        </select>
                      </label>
                    )
                  }))}
                </section>
              )}
              <label><span>Expected deliverables (one per line)</span><textarea className="text-area" rows={3} value={deliverablesText} onChange={(event) => setDeliverablesText(event.target.value)} /></label>
              <label><span>Completion expectations (descriptive; not deterministic gates)</span><textarea className="text-area" rows={3} value={expectationsText} onChange={(event) => setExpectationsText(event.target.value)} /></label>
              <div className="submission-actions">
                <Button disabled={busy || loading}>{busy ? 'Publishing...' : editingVersionId ? 'Update and publish draft' : 'Publish task version'}</Button>
                <Button type="button" variant="outline" disabled={busy} onClick={clearEditor}>Clear</Button>
              </div>
            </form>
          </CardContent>
        </Card>
      )}
    </div>
  )
}

function SubmitWorkPage({ token, selectedTenantId, user }: { token: string; selectedTenantId: string; user: User }) {
  const navigate = useNavigate()
  const attachmentInputRef = useRef<HTMLInputElement>(null)
  const [title, setTitle] = useState('')
  const [titleProductId, setTitleProductId] = useState('')
  const [workType, setWorkType] = useState<'text' | 'image'>('text')
  const [workTypes, setWorkTypes] = useState<WorkType[]>(['text'])
  const [contentText, setContentText] = useState('')
  const [file, setFile] = useState<File | null>(null)
  const [attachmentFiles, setAttachmentFiles] = useState<File[]>([])
  const [managerRoles, setManagerRoles] = useState<WorkSubrole[]>([])
  const [taskDefinitions, setTaskDefinitions] = useState<TaskDefinition[]>([])
  const [catalog, setCatalog] = useState<{ id: number; name: string; brand: string }[] | null>(null)
  const [catalogError, setCatalogError] = useState('')
  const [taskLoadError, setTaskLoadError] = useState('')
  const [selectedTaskId, setSelectedTaskId] = useState('')
  const [performingRoleId, setPerformingRoleId] = useState('')
  const [enteredTaskInputs, setTaskInputValues] = useState<Record<string, unknown>>({})
  const [taskValidation, setTaskValidation] = useState<TaskValidation | null>(null)
  const [loadedTaskOperationContext, setLoadedTaskOperationContext] = useState<TaskOperationContext | null>(null)
  const [taskOperationContextErrorState, setTaskOperationContextErrorState] = useState<{
    key: string
    message: string
  } | null>(null)
  const [saveAsDraft, setSaveAsDraft] = useState(false)
  const [selectedManagerRole, setSelectedManagerRole] = useState('')
  const [managerRoleError, setManagerRoleError] = useState('')
  const [assignedResponsibilities, setAssignedResponsibilities] = useState<{ roleId: string; items: ProfessionalResponsibility[] }[]>([])
  const [responsibilityLoadedKey, setResponsibilityLoadedKey] = useState('')
  const [responsibilityErrorMessage, setResponsibilityErrorMessage] = useState('')
  const [responsibilityErrorKey, setResponsibilityErrorKey] = useState('')
  const [copywritingContext, setCopywritingContext] = useState<Record<string, string>>({})
  const [contextDefaultsError, setContextDefaultsError] = useState('')
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')

  useEffect(() => {
    let active = true
    void apiFetch<TaskDefinition[]>('/api/task-definitions', {}, token).then((definitions) => {
      if (!active) return
      setTaskDefinitions(definitions)
      setTaskLoadError('')
    }).catch((cause: unknown) => {
      if (active) setTaskLoadError(cause instanceof Error ? cause.message : 'Unable to load task definitions')
    })
    void apiFetch<{ id: number; name: string; brand: string }[]>('/api/products', {}, token).then((products) => {
      if (!active) return
      setCatalog(products)
      setCatalogError('')
    }).catch(() => {
      if (active) setCatalogError('The product catalog could not be loaded. Product matches will be checked when you submit.')
    })
    return () => {
      active = false
    }
  }, [selectedTenantId, token])

  const taskProducts = catalog ?? []
  const catalogLoading = catalog === null && !catalogError
  const selectedTask = taskDefinitions.find((definition) => definition.id === selectedTaskId) || null
  const selectedTaskVersion = selectedTask?.current_version || null
  const taskFields = selectedTaskVersion?.input_schema || []
  const taskProductFields = taskFields.filter((field) => field.type === 'product')
  const taskBrandFields = taskFields.filter((field) => field.type === 'brand')
  const taskProductField = taskProductFields.length === 1 ? taskProductFields[0] : undefined
  const taskBrandField = taskBrandFields.length === 1 ? taskBrandFields[0] : undefined
  const normalizedTitle = title.trim().toLowerCase()
  const titleProducts = normalizedTitle && (!selectedTaskVersion || taskProductField)
    ? taskProducts.filter((product) => product.name.trim().toLowerCase() === normalizedTitle)
    : []
  const explicitProductId = taskProductField ? enteredTaskInputs[taskProductField.key] : titleProductId
  const selectedProduct = explicitProductId
    ? taskProducts.find((product) => String(product.id) === String(explicitProductId))
    : titleProducts.length === 1 ? titleProducts[0] : undefined
  const taskInputValues = { ...enteredTaskInputs }
  if (taskProductField && selectedProduct) {
    taskInputValues[taskProductField.key] = selectedProduct.id
    if (taskBrandField && !taskInputValues[taskBrandField.key]) {
      taskInputValues[taskBrandField.key] = selectedProduct.brand
    }
  }
  const taskAssignedRoles = selectedTaskVersion?.professional_role_ids.filter(
    (roleId) => user.subroles.includes(roleId),
  ) || []
  const taskOperationContextRequestKey = selectedTask && selectedTaskVersion && performingRoleId
    ? `${selectedTenantId}:${selectedTask.id}:${selectedTaskVersion.id}:${performingRoleId}`
    : ''
  const taskOperationContext = loadedTaskOperationContext
    && loadedTaskOperationContext.task.definition_id === selectedTask?.id
    && loadedTaskOperationContext.task.version_id === selectedTaskVersion?.id
    && loadedTaskOperationContext.professional_role_id === performingRoleId
    ? loadedTaskOperationContext
    : null
  const taskOperationContextError = taskOperationContextErrorState?.key === taskOperationContextRequestKey
    ? taskOperationContextErrorState.message
    : ''
  const taskOperationContextLoading = Boolean(
    taskOperationContextRequestKey && !taskOperationContext && !taskOperationContextError,
  )

  useEffect(() => {
    let active = true
    if (!selectedTask || !selectedTaskVersion || !performingRoleId) {
      return
    }
    void apiFetch<TaskOperationContext>(
      `/api/task-definitions/${encodeURIComponent(selectedTask.id)}/context`,
      {
        method: 'POST',
        body: JSON.stringify({
          task_version_id: selectedTaskVersion.id,
          professional_role_id: performingRoleId,
          operation: 'retrieve',
        }),
      },
      token,
    )
      .then((context) => {
        if (active) {
          setLoadedTaskOperationContext(context)
          setTaskOperationContextErrorState(null)
        }
      })
      .catch((cause: unknown) => {
        if (active) {
          setTaskOperationContextErrorState({
            key: taskOperationContextRequestKey,
            message: cause instanceof Error ? cause.message : 'Unable to load current task context',
          })
        }
      })
    return () => {
      active = false
    }
  }, [performingRoleId, selectedTask, selectedTaskVersion, taskOperationContextRequestKey, token])

  useEffect(() => {
    let active = true
    void apiFetch<WorkSubrole[]>('/api/subroles', {}, token)
      .then((roles) => {
        if (!active) return
        setManagerRoles(roles)
        setSelectedManagerRole((current) => (
          roles.some((role) => role.key === current)
            ? current
            : roles.find((role) => role.key === 'copywriter')?.key || roles[0]?.key || ''
        ))
        setManagerRoleError('')
        const copywritingRole = roles.find((role) => role.evaluator === 'copywriting')
        if (!copywritingRole || !user.subroles.includes(copywritingRole.key)) return
        void Promise.all([
          apiFetch<CopywritingPilotConfig>('/api/copywriting/pilot-config', {}, token),
          apiFetch<ReferenceDocument[]>('/api/references?approval_status=approved', {}, token),
        ]).then(([config, references]) => {
          if (!active) return
          const preferredReference = references.find(
          (reference) => reference.category === 'brand_guidelines' && reference.brand && reference.brand !== '*',
          ) || references.find((reference) => reference.brand && reference.brand !== '*')
          setCopywritingContext((current) => ({
            ...current,
            brand: current.brand || config.brand || preferredReference?.brand || '',
            task_type: current.task_type || config.initial_task_type
              || references.find((reference) => reference.task_type)?.task_type || '',
          }))
          setContextDefaultsError('')
        }).catch((cause: unknown) => {
          if (active) {
            setContextDefaultsError(cause instanceof Error
              ? `Unable to load Copywriting defaults: ${cause.message}. Enter the required context below.`
              : 'Unable to load Copywriting defaults. Enter the required context below.')
          }
        })
      })
      .catch((cause: unknown) => {
        if (active) setManagerRoleError(cause instanceof Error ? cause.message : 'Unable to load manager roles')
      })
    return () => {
      active = false
    }
  }, [selectedTenantId, token, user.subroles])

  const copywritingFields = managerRoles
    .filter((role) => user.subroles.includes(role.key))
    .flatMap((role) => role.submission_fields || [])
    .filter((field, index, fields) => fields.findIndex((candidate) => candidate.key === field.key) === index)
  const assignedWorkSubroles = user.subroles.filter((subrole) => subrole !== 'unassigned')
  const requiresCopywritingContext = !selectedTaskVersion && workType === 'text' && copywritingFields.length > 0
  const copywritingReviewContext = selectedProduct
    ? { ...copywritingContext, brand: selectedProduct.brand }
    : copywritingContext
  const assignedResponsibilityKey = `${selectedTenantId}:${assignedWorkSubroles.join(',')}`
  const responsibilityError = responsibilityErrorKey === assignedResponsibilityKey ? responsibilityErrorMessage : ''
  const responsibilityLoading = Boolean(selectedTenantId && assignedWorkSubroles.length > 0
    && responsibilityLoadedKey !== assignedResponsibilityKey
    && !responsibilityError)

  useEffect(() => {
    let active = true
    const roleIds = user.subroles.filter((subrole) => subrole !== 'unassigned')
    const requestKey = `${selectedTenantId}:${roleIds.join(',')}`
    if (!selectedTenantId || roleIds.length === 0) return
    void Promise.all(roleIds.map(async (roleId) => ({
      roleId,
      items: await apiFetch<ProfessionalResponsibility[]>(
        `/api/professional-roles/${encodeURIComponent(roleId)}/responsibilities`,
        {},
        token,
      ),
    })))
      .then((items) => {
        if (active) {
          setAssignedResponsibilities(items)
          setResponsibilityLoadedKey(requestKey)
          setResponsibilityErrorKey('')
        }
      })
      .catch((cause: unknown) => {
        if (active) {
          setResponsibilityErrorMessage(cause instanceof Error ? cause.message : 'Unable to load assigned responsibilities')
          setResponsibilityErrorKey(requestKey)
        }
      })
    return () => {
      active = false
    }
  }, [selectedTenantId, token, user.subroles])

  const toggleWorkType = (selectedType: WorkType) => {
    const next = workTypes.includes(selectedType)
      ? workTypes.filter((type) => type !== selectedType)
      : [...workTypes, selectedType]
    setWorkTypes(next)
    if (selectedType !== 'video') {
      if (next.includes(selectedType)) {
        setWorkType(selectedType)
        setFile(null)
      } else if (workType === selectedType) {
        const fallback = next.find((type): type is 'text' | 'image' => type === 'text' || type === 'image')
        if (fallback) {
          setWorkType(fallback)
          setFile(null)
        }
      }
    }
  }

  const addAttachmentFiles = async (files: File[]) => {
    const newFiles = files.filter((selected) => !attachmentFiles.some(
      (current) => current.name === selected.name
        && current.size === selected.size
        && current.lastModified === selected.lastModified,
    ))
    if (attachmentFiles.length + newFiles.length > MAX_ATTACHMENT_COUNT) {
      setError(`Attach no more than ${MAX_ATTACHMENT_COUNT} files.`)
      return
    }
    for (const selected of newFiles) {
      const validationError = await validateAttachmentFile(selected)
      if (validationError) {
        setError(`${selected.name}: ${validationError}`)
        return
      }
    }
    setAttachmentFiles((current) => [...current, ...newFiles])
    setError('')
  }

  const handleSubmit = async (event: React.FormEvent) => {
    event.preventDefault()
    if (catalogLoading) return
    setError('')
    if (titleProducts.length > 1 && !selectedProduct) {
      setError('More than one product matches the submission title. Select the intended product.')
      return
    }
    if (!workTypes.some((type) => type === 'text' || type === 'image')) {
      setError('Select Text or Image as the review type. Video is currently available as an additional label only.')
      return
    }
    if (!user.has_tenant_membership) {
      setError('You are not a member of the selected tenant and cannot submit work there. Switch to a tenant where you are a member or ask an administrator to add you.')
      return
    }
    if (!selectedTaskVersion && !managerRoles.some((role) => role.key === selectedManagerRole)) {
      setError('Choose a valid manager role before submitting work.')
      return
    }
    if (selectedTaskVersion && !taskAssignedRoles.includes(performingRoleId)) {
      setError('Choose one professional role assigned to you and eligible for this task.')
      return
    }
    if (workType === 'image' && !file) {
      setError('Choose a JPEG or PNG image to submit.')
      return
    }
    if (requiresCopywritingContext) {
      const missingField = copywritingFields.find(
        (field) => field.required && !copywritingReviewContext[field.key]?.trim(),
      )
      if (missingField) {
        setError(`Provide ${missingField.label.replace(/\s*\(optional\)\s*$/, '')} to review this Copywriting work.`)
        return
      }
    }
    if (workType === 'image' && file && !['jpg', 'jpeg', 'png'].includes(file.name.split('.').pop()?.toLowerCase() || '')) {
      setError('Image submissions must be JPEG or PNG files.')
      return
    }

    setBusy(true)
    try {
      if (selectedTaskVersion && selectedTask) {
        const context = await apiFetch<TaskOperationContext>(
          `/api/task-definitions/${encodeURIComponent(selectedTask.id)}/context`,
          {
            method: 'POST',
            body: JSON.stringify({
              task_version_id: selectedTaskVersion.id,
              professional_role_id: performingRoleId,
              operation: 'retrieve',
            }),
          },
          token,
        )
        setLoadedTaskOperationContext(context)
        setTaskOperationContextErrorState(null)
        if (!saveAsDraft && context.readiness !== 'ready') {
          const blockers = context.requirements
            .filter((item) => item.status !== 'resolved')
            .map((item) => [item.reason, item.next_action].filter(Boolean).join(' '))
          setError(
            blockers.join(' ')
            || 'Resolve the current task context requirements before submitting this work.',
          )
          return
        }
      }

      let fileId: number | null = null
      if (file) {
        const formData = new FormData()
        formData.append('file', new File([file], file.name, { type: uploadContentType(file) }))
        const upload = await fetch(`${API_BASE}/api/files/upload`, {
          method: 'POST',
          headers: { ...(localStorage.getItem('kalai_tenant_id') ? { 'X-Tenant-ID': localStorage.getItem('kalai_tenant_id')! } : {}), Authorization: `Bearer ${token}` },
          body: formData,
        })
        const details = await upload.json()
        if (!upload.ok) throw new Error(details.detail || 'File upload failed')
        fileId = details.id
      }
      const attachmentUploads: { id: number }[] = []
      for (const attachment of attachmentFiles) {
        attachmentUploads.push(await uploadWorkFile(attachment, token, true))
      }

      if (selectedTaskVersion && selectedTask) {
        const validation = await apiFetch<TaskValidation>(`/api/task-definitions/${encodeURIComponent(selectedTask.id)}/validate`, {
          method: 'POST',
          body: JSON.stringify({
            task_version_id: selectedTaskVersion.id,
            professional_role_id: performingRoleId,
            work_type: workType,
            input_values: taskInputValues,
            primary_file_id: fileId,
          }),
        }, token)
        setTaskValidation(validation)
        if (validation.blocking_errors?.length) {
          setError(validation.blocking_errors.map((item) => `${item.reason} ${item.next_action}`).join(' '))
          return
        }
        if (!saveAsDraft && !validation.submission_ready) {
          setError(validation.errors.map((item) => `${item.reason} ${item.next_action}`).join(' ') || 'Complete all required task inputs before submitting for review.')
          return
        }
      }

      const payload = {
        title,
        work_type: workType,
        work_types: workTypes,
        content_text: contentText || null,
        file_id: fileId,
        attachment_file_ids: attachmentUploads.map((uploaded) => uploaded.id),
        ...(!selectedTaskVersion ? { manager_role: selectedManagerRole } : {}),
        ...(!selectedTaskVersion && selectedProduct ? { product_id: selectedProduct.id } : {}),
        ...(requiresCopywritingContext
          ? {
            role_context: copywritingReviewContext,
            reference_versions: {},
          }
          : {}),
        ...(selectedTaskVersion && selectedTask
          ? {
            task_definition_id: selectedTask.id,
            task_version_id: selectedTaskVersion.id,
            performing_role_id: performingRoleId,
            task_inputs: taskInputValues,
            save_as_draft: saveAsDraft,
          }
          : {}),
      }
      const created = await apiFetch<Submission>('/api/submissions', {
        method: 'POST',
        body: JSON.stringify(payload),
      }, token)
      if (assignedWorkSubroles.length === 0 || saveAsDraft) {
        navigate(`/submissions/${created.id}`)
        return
      }
      try {
        await apiFetch<unknown[]>(`/api/submissions/${created.id}/review`, { method: 'POST' }, token)
      } catch (cause) {
        navigate(`/submissions/${created.id}`, {
          state: {
            automaticReviewError: cause instanceof Error ? cause.message : 'Unable to complete the automatic AI review',
          },
        })
        return
      }
      navigate(`/submissions/${created.id}`)
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Unable to create submission')
    } finally {
      setBusy(false)
    }
  }

  return (
    <div className="content-panel full-width">
      <Card>
        <CardContent className="pt-6">
          <form onSubmit={handleSubmit} className="form-stack">
            <label>
              <span>Submission title</span>
              <Input value={title} onChange={(event) => {
                setTitle(event.target.value)
                setTitleProductId('')
              }} maxLength={200} required />
              {(!selectedTaskVersion || taskProductField) && (
                <small className="field-hint">Use the exact catalog name or item code to link a product and its brand.</small>
              )}
            </label>
            {catalogError && <p className="field-hint" role="status">{catalogError}</p>}
            {selectedProduct && (
              <p className="field-hint" role="status">Product for review: {selectedProduct.name} ({selectedProduct.brand})</p>
            )}
            {titleProducts.length > 1 && !selectedTaskVersion && (
              <label>
                <span>Matching catalog product</span>
                <select className="select-input" value={titleProductId} onChange={(event) => setTitleProductId(event.target.value)} required>
                  <option value="">Choose the intended product</option>
                  {titleProducts.map((product) => (
                    <option key={product.id} value={product.id}>{product.name} ({product.brand}, ID {product.id})</option>
                  ))}
                </select>
              </label>
            )}
            {titleProducts.length > 1 && taskProductField && !selectedProduct && (
              <p className="field-hint" role="status">Multiple catalog products match this title. Choose the intended product in Task inputs.</p>
            )}
            <label>
              <span>Task definition (optional)</span>
              <select
                className="select-input"
                value={selectedTaskId}
                onChange={(event) => {
                  const nextTaskId = event.target.value
                  const nextTask = taskDefinitions.find((definition) => definition.id === nextTaskId)
                  const nextVersion = nextTask?.current_version
                  setSelectedTaskId(nextTaskId)
                  setTaskValidation(null)
                  setTaskInputValues({})
                  setFile(null)
                  if (nextVersion) {
                    const eligibleRoles = nextVersion.professional_role_ids.filter((roleId) => user.subroles.includes(roleId))
                    const nextWorkType = nextVersion.review_work_types.includes(workType)
                      ? workType
                      : nextVersion.review_work_types[0] || 'text'
                    setPerformingRoleId(eligibleRoles[0] || '')
                    setWorkType(nextWorkType)
                    setWorkTypes([nextWorkType])
                  } else {
                    setPerformingRoleId('')
                    setWorkType('text')
                    setWorkTypes(['text'])
                  }
                }}
              >
                <option value="">General submission (legacy)</option>
                {taskDefinitions
                  .filter((definition) => definition.is_active && definition.current_version?.is_published)
                  .map((definition) => (
                    <option key={definition.id} value={definition.id}>{definition.current_version?.name}</option>
                  ))}
              </select>
              {taskLoadError && <small className="field-hint" role="status">{taskLoadError}</small>}
            </label>
            {selectedTaskVersion && (
              <>
                <p className="muted-copy">{selectedTaskVersion.description}</p>
                {selectedTaskVersion.expected_deliverables.length > 0 && (
                  <p className="field-hint">Expected deliverables: {selectedTaskVersion.expected_deliverables.join('; ')}</p>
                )}
                {selectedTaskVersion.completion_expectations.length > 0 && (
                  <p className="field-hint">Completion expectations: {selectedTaskVersion.completion_expectations.join('; ')}</p>
                )}
                <label>
                  <span>Performing professional role</span>
                  <select
                    className="select-input"
                    value={performingRoleId}
                    onChange={(event) => setPerformingRoleId(event.target.value)}
                    required
                  >
                    <option value="">Select an assigned eligible role</option>
                    {taskAssignedRoles.map((roleId) => (
                      <option key={roleId} value={roleId}>
                        {managerRoles.find((role) => role.key === roleId)?.label || roleId}
                      </option>
                    ))}
                  </select>
                </label>
                {taskOperationContextLoading && (
                  <p className="field-hint" role="status">Checking current task requirements and authorized updates…</p>
                )}
                {taskOperationContextError && (
                  <div className="error-box" role="alert">
                    Unable to verify current task context: {taskOperationContextError}
                    {' '}It will be checked again before submission.
                  </div>
                )}
                {taskOperationContext && (
                  <section className="form-stack" aria-label="Upstream context readiness" aria-live="polite">
                    <h3>
                      Upstream context: {
                        taskOperationContext.readiness === 'ready'
                          ? 'Ready'
                          : taskOperationContext.readiness === 'partially_ready'
                            ? 'Partially ready'
                            : taskOperationContext.readiness === 'conflicting_evidence'
                              ? 'Conflicting evidence'
                              : 'Clarification required'
                      }
                    </h3>
                    {taskOperationContext.evidence.length > 0 && (
                      <div>
                        <strong>Verified requirements</strong>
                        <ul>
                          {taskOperationContext.evidence.map((item) => (
                            <li key={`${item.source_id}:${item.source_version}`}>
                              {item.title} (version {item.source_version})
                              {item.required ? ' — required' : ' — optional'}
                            </li>
                          ))}
                        </ul>
                      </div>
                    )}
                    {taskOperationContext.departmental_changes.length > 0 && (
                      <div>
                        <strong>Relevant authorized updates</strong>
                        <ul>
                          {taskOperationContext.departmental_changes.map((item) => (
                            <li key={item.handoff_id}>
                              {item.event_type}: {item.evidence_title} (version {item.evidence_version})
                              {' '}from {item.source_department_name} to {item.destination_department_name}
                            </li>
                          ))}
                        </ul>
                      </div>
                    )}
                    {taskOperationContext.requirements.some((item) => item.status !== 'resolved') && (
                      <div role="alert">
                        <strong>Unresolved task requirements</strong>
                        <ul>
                          {taskOperationContext.requirements
                            .filter((item) => item.status !== 'resolved')
                            .map((item) => (
                              <li key={item.requirement_id}>
                                {[item.reason, item.next_action].filter(Boolean).join(' ')}
                              </li>
                            ))}
                        </ul>
                      </div>
                    )}
                    {taskOperationContext.clarification_requirements.length > 0 && (
                      <div>
                        <strong>Clarification needed</strong>
                        <ul>
                          {taskOperationContext.clarification_requirements.map((item) => (
                            <li key={item.requirement_id}>
                              {item.missing_information.join(', ') || 'Additional upstream information'}
                            </li>
                          ))}
                        </ul>
                      </div>
                    )}
                    <small className="field-hint">
                      Context revision: {taskOperationContext.context_fingerprint.slice(0, 16)}
                      {' '}— permissions are rechecked before submission.
                    </small>
                  </section>
                )}
                {taskFields.length > 0 && (
                  <section className="form-stack" aria-label="Task inputs">
                    <h3>Task inputs</h3>
                    {taskFields.map((field) => {
                      const value = taskInputValues[field.key]
                      const brands = [...new Set(taskProducts.map((product) => product.brand).filter(Boolean))]
                      const updateValue = (nextValue: unknown) => setTaskInputValues((current) => ({
                        ...current,
                        [field.key]: nextValue,
                      }))
                      return (
                        <label key={field.key}>
                          <span>{field.label}{field.required ? ' (required)' : ' (optional)'}</span>
                          {field.description && <small>{field.description}</small>}
                          {field.type === 'long_text' ? (
                            <textarea
                              className="text-area"
                              rows={4}
                              maxLength={field.max_length || 5000}
                              value={typeof value === 'string' ? value : ''}
                              onChange={(event) => updateValue(event.target.value)}
                            />
                          ) : field.type === 'boolean' ? (
                            <input
                              type="checkbox"
                              checked={value === true}
                              onChange={(event) => updateValue(event.target.checked)}
                            />
                          ) : field.type === 'single_select' ? (
                            <select className="select-input" value={typeof value === 'string' ? value : ''} onChange={(event) => updateValue(event.target.value)}>
                              <option value="">Select an option</option>
                              {(field.options || []).map((option) => <option key={option.value} value={option.value}>{option.label}</option>)}
                            </select>
                          ) : field.type === 'multi_select' ? (
                            <select
                              className="select-input"
                              multiple
                              value={Array.isArray(value) ? value.filter((item): item is string => typeof item === 'string') : []}
                              onChange={(event) => updateValue(Array.from(event.target.selectedOptions, (option) => option.value))}
                            >
                              {(field.options || []).map((option) => <option key={option.value} value={option.value}>{option.label}</option>)}
                            </select>
                          ) : field.type === 'brand' ? (
                            <select className="select-input" value={typeof value === 'string' ? value : ''} onChange={(event) => updateValue(event.target.value)}>
                              <option value="">Select a product brand</option>
                              {brands.map((brand) => <option key={brand} value={brand}>{brand}</option>)}
                            </select>
                          ) : field.type === 'product' ? (
                            <select className="select-input" value={value == null ? '' : String(value)} onChange={(event) => updateValue(event.target.value ? Number(event.target.value) : '')}>
                              <option value="">Select a product</option>
                              {taskProducts.map((product) => (
                                <option key={product.id} value={product.id}>
                                  {product.name} ({product.brand}{titleProducts.length > 1 && titleProducts.includes(product) ? `, ID ${product.id}` : ''})
                                </option>
                              ))}
                            </select>
                          ) : field.type === 'file' ? (
                            <Input
                              type="file"
                              accept=".md,.txt,.jpg,.jpeg,.png,text/markdown,text/plain,image/jpeg,image/png"
                              multiple={field.multiple}
                              onChange={async (event) => {
                                const selectedFiles = Array.from(event.target.files || [])
                                if (selectedFiles.length === 0) {
                                  updateValue(field.multiple ? [] : '')
                                  return
                                }
                                setBusy(true)
                                try {
                                  const uploads = await Promise.all(selectedFiles.map((selectedFile) => uploadWorkFile(selectedFile, token, true)))
                                  updateValue(field.multiple ? uploads.map((upload) => upload.id) : uploads[0].id)
                                  setError('')
                                } catch (cause) {
                                  setError(cause instanceof Error ? cause.message : 'Unable to upload task artifact')
                                } finally {
                                  setBusy(false)
                                }
                              }}
                            />
                          ) : field.type === 'number' ? (
                            <Input
                              type="number"
                              min={field.minimum ?? undefined}
                              max={field.maximum ?? undefined}
                              value={typeof value === 'number' ? value : ''}
                              onChange={(event) => updateValue(event.target.value === '' ? '' : Number(event.target.value))}
                            />
                          ) : field.type === 'date' ? (
                            <Input type="date" value={typeof value === 'string' ? value : ''} onChange={(event) => updateValue(event.target.value)} />
                          ) : (
                            <Input
                              maxLength={field.max_length || 500}
                              value={typeof value === 'string' ? value : ''}
                              onChange={(event) => updateValue(event.target.value)}
                            />
                          )}
                        </label>
                      )
                    })}
                  </section>
                )}
              </>
            )}
            {selectedTaskVersion ? (
              <fieldset className="work-type-picker">
                <legend>Review type</legend>
                {selectedTaskVersion.review_work_types.map((type) => (
                  <label key={type} className="work-type-option">
                    <input type="radio" name="task-review-type" checked={workType === type} onChange={() => {
                      setWorkType(type)
                      setWorkTypes([type])
                      setFile(null)
                    }} />
                    <span>{type === 'text' ? 'Text' : 'Image'}</span>
                  </label>
                ))}
              </fieldset>
            ) : (
              <fieldset className="work-type-picker">
                <legend>Work type</legend>
                {(['text', 'image', 'video'] as const).map((type) => (
                <label key={type} className="work-type-option">
                  <input
                    type="checkbox"
                    checked={workTypes.includes(type)}
                    onChange={() => toggleWorkType(type)}
                  />
                  <span>{type === 'text' ? 'Text' : type === 'image' ? 'Image' : 'Video'}</span>
                </label>
              ))}
              <small className="field-hint">You can select multiple labels. The last selected Text or Image determines the content and AI review format; Video is an additional label only.</small>
              </fieldset>
            )}
            {!selectedTaskVersion && <label>
              <span>Manager Role (saved as metadata only)</span>
              <select
                value={selectedManagerRole}
                onChange={(event) => setSelectedManagerRole(event.target.value)}
                className="select-input"
                required
                disabled={managerRoles.length === 0}
              >
                {managerRoles.map((role) => <option key={role.key} value={role.key}>{role.label}</option>)}
              </select>
              {managerRoleError && <small className="field-hint">{managerRoleError}</small>}
              <small className="field-hint">
                {!user.has_tenant_membership
                  ? 'You are not a member of the selected tenant. Switch to a tenant where you are a member or ask an administrator to add you before submitting work.'
                  : assignedWorkSubroles.length > 0
                  ? `AI review uses your assigned work subroles: ${assignedWorkSubroles.map((key) => subroleLabel(key, managerRoles)).join(', ')}. This Manager Role selection does not change them.`
                  : 'No work subroles are assigned to your account in this tenant. Your work can be saved as a draft, but AI review will not run until a Mekanic or Admin assigns one.'}
              </small>
            </label>}
            {assignedWorkSubroles.length > 0 && (
              <section className="form-stack" aria-label="Assigned professional responsibilities">
                <h3>Your assigned professional responsibilities</h3>
                {responsibilityLoading && responsibilityLoadedKey !== assignedResponsibilityKey && (
                  <p role="status">Loading responsibilities for this tenant...</p>
                )}
                {responsibilityError && <div className="error-box" role="alert">{responsibilityError}</div>}
                {responsibilityLoadedKey === assignedResponsibilityKey && assignedResponsibilities.map((group) => {
                  const role = managerRoles.find((item) => item.key === group.roleId)
                  const activeItems = group.items.filter((item) => item.is_active)
                  return (
                    <details key={group.roleId}>
                      <summary>{role?.label || group.roleId}</summary>
                      {activeItems.length === 0 ? <p>No active responsibilities are configured.</p> : (
                        <ul>
                          {activeItems.map((item) => (
                            <li key={item.id}>
                              <strong>{item.title}</strong> · {item.requirement_level} · priority {item.priority}
                              {item.description && <p>{item.description}</p>}
                              {item.expected_outcomes.length > 0 && <p>Expected outcomes: {item.expected_outcomes.join('; ')}</p>}
                              {item.applicable_conditions.length > 0 && <p>Applicable conditions: {item.applicable_conditions.join('; ')}</p>}
                              {item.supporting_references.length > 0 && (
                                <p>Approved references: {item.supporting_references.map((reference) => `${reference.title} v${reference.version}`).join(', ')}</p>
                              )}
                            </li>
                          ))}
                        </ul>
                      )}
                    </details>
                  )
                })}
              </section>
            )}
            {workType === 'text' && (
              <label>
                <span>Text content</span>
                <textarea value={contentText} onChange={(e) => setContentText(e.target.value)} className="text-area" rows={7} required />
              </label>
            )}
            {requiresCopywritingContext && (
              <section className="form-stack" aria-label="Copywriting review context">
                <h3>Copywriting review context</h3>
                <p className="muted-copy">These details are used only for the Copywriter review. Defaults come from account settings and approved references; missing information is not inferred.</p>
                {contextDefaultsError && <p className="field-hint" role="status">{contextDefaultsError}</p>}
                {copywritingFields.map((field) => (
                  <label key={field.key}>
                    <span>{field.label}</span>
                    {field.type === 'select' ? (
                      <select
                        className="select-input"
                        value={copywritingReviewContext[field.key] || ''}
                        onChange={(event) => setCopywritingContext((current) => ({ ...current, [field.key]: event.target.value }))}
                        required={field.required}
                      >
                        <option value="">Select {field.label.toLowerCase()}</option>
                        {(field.options || []).map((option) => (
                          <option key={option.value} value={option.value}>{option.label}</option>
                        ))}
                      </select>
                    ) : field.type === 'textarea' ? (
                      <textarea
                        className="text-area"
                        rows={4}
                        value={copywritingReviewContext[field.key] || ''}
                        onChange={(event) => setCopywritingContext((current) => ({ ...current, [field.key]: event.target.value }))}
                        required={field.required}
                      />
                    ) : (
                      <Input
                        value={copywritingReviewContext[field.key] || ''}
                        readOnly={field.key === 'brand' && Boolean(selectedProduct)}
                        onChange={(event) => setCopywritingContext((current) => ({ ...current, [field.key]: event.target.value }))}
                        required={field.required}
                      />
                    )}
                  </label>
                ))}
              </section>
            )}
            {workType === 'image' && (
              <label>
                <span>Upload JPEG or PNG image</span>
                <Input
                  type="file"
                  accept=".jpg,.jpeg,.png,image/jpeg,image/png"
                  required
                  onChange={async (e) => {
                    const selected = e.target.files?.[0] || null
                    setFile(null)
                    if (!selected) return
                    const validationError = await validateUploadFile(selected)
                    if (validationError) setError(validationError)
                    else {
                      setError('')
                      setFile(selected)
                    }
                  }}
                />
              </label>
            )}
            <section className="attachment-picker" aria-label="Additional attachments">
              <div className="attachment-picker-actions">
                <Button
                  type="button"
                  variant="outline"
                  className="attachment-add-button"
                  aria-label="Attach files, images, or videos"
                  onClick={() => attachmentInputRef.current?.click()}
                  disabled={busy || attachmentFiles.length >= MAX_ATTACHMENT_COUNT}
                >
                  <svg aria-hidden="true" viewBox="0 0 24 24" fill="none">
                    <path d="M12 5v14M5 12h14" stroke="currentColor" strokeWidth="2" strokeLinecap="round" />
                  </svg>
                  <span>Attach files</span>
                </Button>
                <small className="field-hint">Add up to {MAX_ATTACHMENT_COUNT} Markdown or JPEG/PNG image files (50 MB each).</small>
              </div>
              <input
                ref={attachmentInputRef}
                className="visually-hidden-file-input"
                type="file"
                multiple
                accept=".md,.jpg,.jpeg,.png,text/markdown,image/jpeg,image/png"
                aria-label="Choose supplemental attachments"
                onChange={(event) => {
                  const selectedFiles = Array.from(event.currentTarget.files || [])
                  event.currentTarget.value = ''
                  void addAttachmentFiles(selectedFiles)
                }}
              />
              {attachmentFiles.length > 0 && (
                <ul className="attachment-file-list">
                  {attachmentFiles.map((attachment, index) => (
                    <li key={`${attachment.name}-${attachment.size}-${attachment.lastModified}-${index}`}>
                      <span>{attachment.name}</span>
                      <button
                        type="button"
                        aria-label={`Remove ${attachment.name}`}
                        disabled={busy}
                        onClick={() => setAttachmentFiles((current) => current.filter((_, fileIndex) => fileIndex !== index))}
                      >
                        ×
                      </button>
                    </li>
                  ))}
                </ul>
              )}
            </section>
            {selectedTaskVersion && (
              <>
                <label className="work-type-option">
                  <input type="checkbox" checked={saveAsDraft} onChange={(event) => setSaveAsDraft(event.target.checked)} />
                  <span>Save as draft without starting review</span>
                </label>
                {taskValidation && taskValidation.errors.length > 0 && (
                  <section className="error-box" aria-label="Task validation results">
                    <strong>{taskValidation.submission_ready ? 'Task validation findings' : 'Missing task requirements'}</strong>
                    <ul>
                      {taskValidation.errors.map((item, index) => (
                        <li key={`${item.kind}-${item.key || 'task-input'}-${index}`}>
                          {item.reason} {item.next_action}
                        </li>
                      ))}
                    </ul>
                  </section>
                )}
              </>
            )}
            {error && <div className="error-box" role="alert">{error}</div>}
            <Button type="submit" disabled={busy || catalogLoading || managerRoles.length === 0 || !user.has_tenant_membership}>
              {busy ? 'Saving submission...' : catalogLoading ? 'Loading product catalog...' : saveAsDraft ? 'Save draft' : 'Submit work'}
            </Button>
          </form>
        </CardContent>
      </Card>
    </div>
  )
}

function HistoryPage({ token, selectedTenantId }: { token: string; selectedTenantId: string }) {
  const [items, setItems] = useState<Submission[]>([])
  const [loading, setLoading] = useState(true)
  const [loadError, setLoadError] = useState('')

  useEffect(() => {
    apiFetch<Submission[]>('/api/submissions', {}, token)
      .then(setItems)
      .catch((error: unknown) => setLoadError(error instanceof Error ? error.message : 'Unable to load history'))
      .finally(() => setLoading(false))
  }, [selectedTenantId, token])

  return (
    <div className="content-panel full-width">
      <Card>
        <CardContent className="pt-6">
          {loadError && <div className="error-box" role="alert">{loadError}</div>}
          {loading ? (
            <p>Loading history...</p>
          ) : !loadError && items.length === 0 ? (
            <p>No submissions found.</p>
          ) : !loadError && (
            <ul className="submission-list">
              {items.map((item) => (
                <li key={item.id}>
                  <div>
                    <strong>
                      <Link
                        to={item.metadata_json?.workflow === 'copywriting'
                          ? `/copywriting/submissions/${item.id}`
                          : `/submissions/${item.id}`}
                      >
                        {item.title}
                      </Link>
                    </strong>
                  <p>{selectedWorkTypeLabels(item)}</p>
                </div>
              <div className="submission-actions">
                <Badge>{item.status}</Badge>
                <Link to={item.metadata_json?.workflow === 'copywriting'
                  ? `/copywriting/submissions/${item.id}`
                  : `/submissions/${item.id}`}>Open</Link>
                </div>
                </li>
              ))}
            </ul>
          )}
        </CardContent>
      </Card>
    </div>
  )
}

function ResponsibilityAssessmentOutput({
  snapshot,
  assessments,
  missingEvidence,
  visualEvidence,
  guidanceItems,
  sufficiency,
}: {
  snapshot?: ResponsibilitySnapshot | null
  assessments: ResponsibilityAssessment[]
  missingEvidence: string[]
  visualEvidence: VisualEvidence[]
  guidanceItems?: Phase4GuidanceItem[]
  sufficiency?: Phase4Sufficiency
}) {
  if (assessments.length === 0 && missingEvidence.length === 0 && (guidanceItems || []).length === 0) return null
  const responsibilityById = new Map(
    (snapshot?.responsibilities || []).map((responsibility) => [responsibility.id, responsibility]),
  )
  const titleFor = (assessment: ResponsibilityAssessment) => (
    responsibilityById.get(assessment.responsibility_id)?.title
      || assessment.responsibility_id
  )
  const evidenceFor = (assessment: ResponsibilityAssessment) => assessment.evidence.map((item, index) => {
    if (item.source_type === 'submission_text' && item.quote) {
      return <li key={`${assessment.responsibility_id}-quote-${index}`}><q>{item.quote}</q></li>
    }
    const detail = visualEvidence.find((candidate) => candidate.id === item.visual_detail_id)
    return (
      <li key={`${assessment.responsibility_id}-detail-${index}`}>
        <strong>{item.visual_detail_id}</strong>{detail ? ` · ${detail.detail}` : ''}
      </li>
    )
  })
  const referencesFor = (assessment: ResponsibilityAssessment) => assessment.supporting_references.map((reference) => {
    const title = responsibilityById.get(assessment.responsibility_id)?.supporting_references.find(
      (candidate) => candidate.reference_id === reference.reference_id && candidate.version === reference.version,
    )?.title
    return `${title || `Reference ${reference.reference_id}`} (v${reference.version})`
  })
  const conflicts = assessments.filter((assessment) => assessment.state === 'conflict_detected')
  const findings = assessments.filter((assessment) => assessment.state !== 'conflict_detected')
  const guidance = assessments.filter((assessment) => assessment.actionable_guidance.length > 0)
  const assessmentGaps = assessments.flatMap((assessment) => assessment.missing_information.map(
    (item) => `${titleFor(assessment)}: ${item}`,
  ))
  return (
    <section className="responsibility-assessment-output" aria-label="Professional responsibility assessment">
      {sufficiency && (
        <section>
          <h4>Evaluation sufficiency</h4>
          <p><strong>{sufficiency.state.replaceAll('_', ' ')}</strong></p>
          {sufficiency.next_actions.length > 0 && (
            <ul>{sufficiency.next_actions.map((item) => <li key={item}>{item}</li>)}</ul>
          )}
          {(sufficiency.issues || []).length > 0 && (
            <ul>
              {sufficiency.issues?.map((issue, index) => (
                <li key={`${issue.state}-${index}`}>
                  <strong>{issue.state.replaceAll('_', ' ')}</strong>: {issue.reason}
                  {issue.next_action && <p><strong>Next step:</strong> {issue.next_action}</p>}
                  {(issue.evidence_need_ids.length > 0
                    || issue.responsibility_ids.length > 0
                    || issue.rubric_criterion_ids.length > 0) && (
                    <p className="muted-copy">
                      Affects: {[
                        ...issue.evidence_need_ids,
                        ...issue.responsibility_ids,
                        ...issue.rubric_criterion_ids,
                      ].join(', ')}
                    </p>
                  )}
                </li>
              ))}
            </ul>
          )}
        </section>
      )}
      {(guidanceItems || []).length > 0 && (
        <section>
          <h4>Universal guidance</h4>
          {guidanceItems?.map((item, index) => (
            <div className="evidence-item" key={`${item.finding_type}-${item.applicable_requirement}-${index}`}>
              <strong>{item.finding_type.replaceAll('_', ' ')}</strong>
              <p>{item.finding}</p>
              {item.explanation && <p className="muted-copy">{item.explanation}</p>}
              {item.supporting_reference_locators && item.supporting_reference_locators.length > 0 && (
                <ul>
                  {item.supporting_reference_locators.map((locator, locatorIndex) => (
                    <li key={`${locator.reference_id}-${locator.version}-${locator.chunk_id}-${locatorIndex}`}>
                      Reference {locator.reference_id} v{locator.version}, chunk {locator.chunk_id}: "{locator.quote}"
                    </li>
                  ))}
                </ul>
              )}
              {item.recommended_corrective_action && <p><strong>Recommended action:</strong> {item.recommended_corrective_action}</p>}
              {item.uncertainty && <p className="muted-copy">Uncertainty: {item.uncertainty}</p>}
              <p className="muted-copy">Locator validity: {(item.locator_validation_state || item.evidence_validation_state || 'not provided').replaceAll('_', ' ')}</p>
              <p className="muted-copy">Semantic support: {(item.semantic_support_state || 'not verified').replaceAll('_', ' ')}</p>
            </div>
          ))}
        </section>
      )}
      {findings.length > 0 && (
        <section>
          <h4>Compliance findings</h4>
          {findings.map((assessment) => (
            <div className="evidence-item" key={`${assessment.responsibility_id}-${assessment.responsibility_version}`}>
              <strong>{titleFor(assessment)} · {assessment.state.replaceAll('_', ' ')}</strong>
              <p>{assessment.reasoning_summary}</p>
              {assessment.evidence.length > 0 && <ul>{evidenceFor(assessment)}</ul>}
              {referencesFor(assessment).length > 0 && (
                <p className="muted-copy">Supporting reference sources: {referencesFor(assessment).join(', ')}</p>
              )}
            </div>
          ))}
        </section>
      )}
      {conflicts.length > 0 && (
        <section>
          <h4>Conflicting requirements</h4>
          {conflicts.map((assessment) => (
            <div className="error-box" key={`${assessment.responsibility_id}-${assessment.responsibility_version}`}>
              <strong>{titleFor(assessment)}</strong>
              <p>{assessment.reasoning_summary}</p>
              {assessment.evidence.length > 0 && <ul>{evidenceFor(assessment)}</ul>}
              {referencesFor(assessment).length > 0 && (
                <p>Conflicting sources: {referencesFor(assessment).join(', ')}</p>
              )}
            </div>
          ))}
        </section>
      )}
      {(missingEvidence.length > 0 || assessmentGaps.length > 0) && (
        <section>
          <h4>Missing evidence</h4>
          <ul>
            {[...new Set([...missingEvidence, ...assessmentGaps])].map((item) => <li key={item}>{item}</li>)}
          </ul>
        </section>
      )}
      {guidance.length > 0 && (
        <section>
          <h4>Recommended corrective actions</h4>
          {guidance.map((assessment) => (
            <div className="evidence-item" key={`${assessment.responsibility_id}-${assessment.responsibility_version}`}>
              <strong>{titleFor(assessment)}</strong>
              <ul>{assessment.actionable_guidance.map((item, index) => (
                <li key={`${assessment.responsibility_id}-guidance-${index}`}>{item}</li>
              ))}</ul>
            </div>
          ))}
        </section>
      )}
    </section>
  )
}

function ReviewPage({
  token,
  selectedTenantId,
  user,
}: {
  token: string
  selectedTenantId: string
  user: User
}) {
  const { roles: professionalRoles, error: roleLoadError } = useProfessionalRoles(token, selectedTenantId)
  const location = useLocation()
  const { submissionId } = useParams()
  const navigationState = location.state
  const automaticReviewError = navigationState && typeof navigationState === 'object'
    && 'automaticReviewError' in navigationState
    && typeof navigationState.automaticReviewError === 'string'
    ? navigationState.automaticReviewError
    : ''
  const [workflow, setWorkflow] = useState<Workflow | null>(null)
  const [revisionText, setRevisionText] = useState('')
  const [revisionFile, setRevisionFile] = useState<File | null>(null)
  const [taskDraft, setTaskDraft] = useState<TaskDraftContext | null>(null)
  const [taskDraftValues, setTaskDraftValues] = useState<Record<string, unknown>>({})
  const [taskDraftProducts, setTaskDraftProducts] = useState<{ id: number; name: string; brand: string }[]>([])
  const [taskDraftPrimaryFile, setTaskDraftPrimaryFile] = useState<File | null>(null)
  const [taskDraftError, setTaskDraftError] = useState<{ submissionId: number; message: string } | null>(null)
  const [mekanicReviewSubrole, setMekanicReviewSubrole] = useState('')
  const [loading, setLoading] = useState(true)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')

  const loadWorkflow = async () => {
    if (!submissionId) return
    const data = await apiFetch<Workflow>(`/api/submissions/${submissionId}/workflow`, {}, token)
    setWorkflow(data)
  }

  useEffect(() => {
    let active = true
    if (!submissionId) return
    void apiFetch<Workflow>(`/api/submissions/${submissionId}/workflow`, {}, token)
      .then((data) => {
        if (active) {
          setWorkflow(data)
          setRevisionText(data.submission.content_text || '')
          const assignedSubrole = data.subroles.find((key) => professionalRoles.some((item) => item.key === key))
          const metadataSubrole = data.submission.metadata_json?.subrole
          const suggestedSubrole = typeof metadataSubrole === 'string'
            && professionalRoles.some((item) => item.key === metadataSubrole)
            ? metadataSubrole
            : ''
          setMekanicReviewSubrole(assignedSubrole || suggestedSubrole)
        }
      })
      .catch((cause: unknown) => {
        if (active) setError(cause instanceof Error ? cause.message : 'Unable to load this submission')
      })
      .finally(() => {
        if (active) setLoading(false)
      })
    return () => {
      active = false
    }
  }, [professionalRoles, selectedTenantId, submissionId, token])

  const isOwnerTaskDraft = Boolean(
    workflow?.submission.status === 'draft'
      && workflow.submission.task_definition_id
      && workflow.submission.user_id === user.id,
  )

  useEffect(() => {
    let active = true
    if (!isOwnerTaskDraft || !submissionId) return
    void Promise.all([
      apiFetch<TaskDraftContext>(`/api/submissions/${submissionId}/task-inputs`, {}, token),
      apiFetch<{ id: number; name: string; brand: string }[]>('/api/products', {}, token),
    ])
      .then(([context, products]) => {
        if (!active) return
        setTaskDraft(context)
        setTaskDraftValues(context.task_inputs)
        setTaskDraftProducts(products)
        setTaskDraftError(null)
      })
      .catch((cause: unknown) => {
        if (active) {
          setTaskDraftError({
            submissionId: Number(submissionId),
            message: cause instanceof Error ? cause.message : 'Unable to load editable task inputs',
          })
        }
      })
    return () => {
      active = false
    }
  }, [isOwnerTaskDraft, selectedTenantId, submissionId, token])

  const createAndReviewRevision = async (event: React.FormEvent) => {
    event.preventDefault()
    if (!submissionId) return
    setBusy(true)
    setError('')
    try {
      let revisionPayload: { content_text?: string; file_id?: number }
      if (workflow?.submission.work_type === 'image') {
        if (!revisionFile) throw new Error('Choose a JPEG or PNG image for the revision.')
        const uploaded = await uploadWorkFile(revisionFile, token)
        revisionPayload = { file_id: uploaded.id }
      } else {
        revisionPayload = { content_text: revisionText }
      }
      const revision = await apiFetch<Revision>(`/api/submissions/${submissionId}/revisions`, {
        method: 'POST',
        body: JSON.stringify(revisionPayload),
      }, token)
      await apiFetch<unknown[]>(
        `/api/submissions/${submissionId}/revisions/${revision.id}/review`,
        { method: 'POST' },
        token,
      )
      await loadWorkflow()
      setRevisionFile(null)
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : 'Unable to review this revision')
      await loadWorkflow().catch(() => undefined)
    } finally {
      setBusy(false)
    }
  }

  const finalize = async (revisionId: number | null) => {
    if (!submissionId) return
    setBusy(true)
    setError('')
    try {
      await apiFetch<Submission>(`/api/submissions/${submissionId}/finalize`, {
        method: 'POST',
        body: JSON.stringify({ revision_id: revisionId }),
      }, token)
      await loadWorkflow()
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : 'Unable to finalize this submission')
    } finally {
      setBusy(false)
    }
  }

  const runSubmissionReview = async () => {
    if (!submissionId) return
    setBusy(true)
    setError('')
    try {
      await apiFetch<unknown[]>(`/api/submissions/${submissionId}/review`, { method: 'POST' }, token)
      await loadWorkflow()
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : 'Unable to review this submission')
    } finally {
      setBusy(false)
    }
  }

  const uploadTaskInputFiles = async (field: TaskInputField, files: File[]) => {
    if (files.length === 0) return
    setBusy(true)
    setTaskDraftError(null)
    try {
      const uploads = await Promise.all(files.map((file) => uploadWorkFile(file, token, true)))
      setTaskDraftValues((current) => {
        const existing = current[field.key]
        return {
          ...current,
          [field.key]: field.multiple
            ? [
              ...(Array.isArray(existing)
                ? existing.filter((item: unknown): item is number => typeof item === 'number')
                : []),
              ...uploads.map((upload) => upload.id),
            ]
            : uploads[0].id,
        }
      })
    } catch (cause) {
      setTaskDraftError({
        submissionId: workflow?.submission.id || 0,
        message: cause instanceof Error ? cause.message : 'Unable to upload task artifact',
      })
    } finally {
      setBusy(false)
    }
  }

  const saveTaskDraft = async (event: React.FormEvent) => {
    event.preventDefault()
    if (!submissionId || !taskDraft || taskDraft.submission_id !== Number(submissionId)) return
    setBusy(true)
    setError('')
    setTaskDraftError(null)
    try {
      const payload: { task_inputs: Record<string, unknown>; file_id?: number } = {
        task_inputs: taskDraftValues,
      }
      if (taskDraftPrimaryFile) {
        payload.file_id = (await uploadWorkFile(taskDraftPrimaryFile, token)).id
      }
      const updated = await apiFetch<TaskDraftContext>(`/api/submissions/${submissionId}/task-inputs`, {
        method: 'PUT',
        body: JSON.stringify(payload),
      }, token)
      setTaskDraft(updated)
      setTaskDraftValues(updated.task_inputs)
      setTaskDraftPrimaryFile(null)
      await loadWorkflow()
    } catch (cause) {
      setTaskDraftError({
        submissionId: Number(submissionId),
        message: cause instanceof Error ? cause.message : 'Unable to save task inputs',
      })
    } finally {
      setBusy(false)
    }
  }

  const runMekanicReview = async () => {
    if (!submissionId) return
    setBusy(true)
    setError('')
    try {
      await apiFetch<unknown[]>(`/api/submissions/${submissionId}/mekanic-review`, {
        method: 'POST',
        body: JSON.stringify({ subrole: mekanicReviewSubrole }),
      }, token)
      await loadWorkflow()
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : 'Unable to run AI review as Mekanic')
    } finally {
      setBusy(false)
    }
  }

  if (!submissionId) return <main className="content-panel full-width"><div className="error-box" role="alert">Submission not found</div><Link to="/history">Back to history</Link></main>
  if (loading) return <main className="content-panel full-width"><p>Loading review...</p></main>
  if (!workflow) {
    return <main className="content-panel full-width"><div className="error-box" role="alert">{error || 'Submission not found'}</div><Link to="/history">Back to history</Link></main>
  }

  const { submission } = workflow
  const copywritingInput = submission.metadata_json?.role_context
  const copywritingContext = !submission.task_definition_id
    && copywritingInput && typeof copywritingInput === 'object'
    ? copywritingInput as Record<string, unknown>
    : null
  const reviewUnavailableReason = typeof workflow.review_unavailable_reason === 'string'
    && workflow.review_unavailable_reason.trim()
    ? workflow.review_unavailable_reason
    : null
  const canReview = ['text', 'image'].includes(submission.work_type)
    && submission.status !== 'final'
    && reviewUnavailableReason === null
  const hasLoadedTaskDraft = taskDraft?.submission_id === submission.id
  const taskDraftReady = !isOwnerTaskDraft || Boolean(
    taskDraft && taskDraft.submission_id === submission.id && taskDraft.validation.valid,
  )
  const isMekanic = user.role === 'mekanic'
  const hasCompletedReview = (revisionId: number | null) =>
    workflow.evaluations.some((evaluation) => evaluation.revision_id === revisionId)
    || workflow.copywriting_evaluations.some((evaluation) => evaluation.revision_id === revisionId)

  return (
    <main className="content-panel full-width">
      <Link to="/history">← Back to history</Link>
      <div className="submission-actions">
        <strong>{submission.title}</strong>
        <Badge>{submission.status}</Badge>
      </div>
      {error && <div className="error-box" role="alert">{error}</div>}
      {roleLoadError && <div className="error-box" role="alert">{roleLoadError}</div>}
      {submission.file_id !== null && submission.file_id !== undefined && (
        <UploadedWorkPreview token={token} fileId={submission.file_id} selectedTenantId={selectedTenantId} />
      )}
      {submissionAttachments(submission).length > 0 && (
        <Card>
          <CardHeader><CardTitle>Additional attachments</CardTitle></CardHeader>
          <CardContent>
            <ul className="submission-attachments">
              {submissionAttachments(submission).map((attachment) => (
                <li key={attachment.id}>
                  <span>{attachment.filename}</span>
                  <small>{attachment.content_type} · {(attachment.size_bytes / (1024 * 1024)).toFixed(2)} MB</small>
                </li>
              ))}
            </ul>
          </CardContent>
        </Card>
      )}
      {workflow.patterns.length > 0 && (
        <Card>
          <CardHeader><CardTitle>Patterns from your review history</CardTitle></CardHeader>
          <CardContent><ul>{workflow.patterns.map((pattern) => <li key={pattern}>{pattern}</li>)}</ul></CardContent>
        </Card>
      )}
      {!['text', 'image'].includes(submission.work_type) ? (
        <Card><CardContent><p>This submission type is not supported for AI review.</p></CardContent></Card>
      ) : (
        <>
          <Card>
            <CardHeader><CardTitle>{submission.status === 'final' ? 'Final output' : submission.work_type === 'image' ? 'Submitted image' : 'Submitted text'}</CardTitle></CardHeader>
            <CardContent>
              {submission.work_type === 'text' && <pre className="submission-text">{submission.content_text || 'No text content was provided.'}</pre>}
              {submission.task_definition_id && (
                <section aria-label="Dynamic task context">
                  <h3>Dynamic task context</h3>
                  <dl className="detail-list">
                    <div><dt>Task definition</dt><dd>{submission.task_definition_id}</dd></div>
                    <div><dt>Task version</dt><dd>{submission.task_version_id}</dd></div>
                    <div><dt>Performing role</dt><dd>{submission.performing_role_id}</dd></div>
                  </dl>
                  <pre className="submission-text">{JSON.stringify(submission.task_inputs_json || {}, null, 2)}</pre>
                  {isOwnerTaskDraft && (
                    taskDraft && hasLoadedTaskDraft ? (
                      <form className="form-stack" onSubmit={saveTaskDraft} aria-label="Edit task inputs">
                        <h3>Edit draft task inputs · {taskDraft.task_name} v{taskDraft.task_version}</h3>
                        {taskDraft.input_schema.map((field) => {
                          const value = taskDraftValues[field.key]
                          const brands = [...new Set(taskDraftProducts.map((product) => product.brand).filter(Boolean))]
                          const updateValue = (nextValue: unknown) => setTaskDraftValues((current) => ({
                            ...current,
                            [field.key]: nextValue,
                          }))
                          return (
                            <label key={field.key}>
                              <span>{field.label}{field.required ? ' (required)' : ' (optional)'}</span>
                              {field.type === 'long_text' ? (
                                <textarea
                                  className="text-area"
                                  rows={4}
                                  maxLength={field.max_length || 5000}
                                  value={typeof value === 'string' ? value : ''}
                                  onChange={(event) => updateValue(event.target.value)}
                                />
                              ) : field.type === 'boolean' ? (
                                <input
                                  type="checkbox"
                                  checked={value === true}
                                  onChange={(event) => updateValue(event.target.checked)}
                                />
                              ) : field.type === 'single_select' ? (
                                <select
                                  className="select-input"
                                  value={typeof value === 'string' ? value : ''}
                                  onChange={(event) => updateValue(event.target.value)}
                                >
                                  <option value="">Select an option</option>
                                  {(field.options || []).map((option) => (
                                    <option key={option.value} value={option.value}>{option.label}</option>
                                  ))}
                                </select>
                              ) : field.type === 'multi_select' ? (
                                <select
                                  className="select-input"
                                  multiple
                                  value={Array.isArray(value) ? value.filter((item): item is string => typeof item === 'string') : []}
                                  onChange={(event) => updateValue(Array.from(event.target.selectedOptions, (option) => option.value))}
                                >
                                  {(field.options || []).map((option) => (
                                    <option key={option.value} value={option.value}>{option.label}</option>
                                  ))}
                                </select>
                              ) : field.type === 'brand' ? (
                                <select
                                  className="select-input"
                                  value={typeof value === 'string' ? value : ''}
                                  onChange={(event) => updateValue(event.target.value)}
                                >
                                  <option value="">Select a product brand</option>
                                  {brands.map((brand) => <option key={brand} value={brand}>{brand}</option>)}
                                </select>
                              ) : field.type === 'product' ? (
                                <select
                                  className="select-input"
                                  value={value == null ? '' : String(value)}
                                  onChange={(event) => updateValue(event.target.value ? Number(event.target.value) : '')}
                                >
                                  <option value="">Select a product</option>
                                  {taskDraftProducts.map((product) => (
                                    <option key={product.id} value={product.id}>{product.name} ({product.brand})</option>
                                  ))}
                                </select>
                              ) : field.type === 'file' ? (
                                <>
                                  {(typeof value === 'number' || Array.isArray(value)) && (
                                    <small className="field-hint">
                                      Existing artifact IDs: {Array.isArray(value) ? value.join(', ') : value}
                                    </small>
                                  )}
                                  <Input
                                    type="file"
                                    accept=".md,.txt,.jpg,.jpeg,.png,text/markdown,text/plain,image/jpeg,image/png"
                                    multiple={field.multiple}
                                    disabled={busy}
                                    onChange={(event) => void uploadTaskInputFiles(field, Array.from(event.target.files || []))}
                                  />
                                </>
                              ) : field.type === 'number' ? (
                                <Input
                                  type="number"
                                  min={field.minimum ?? undefined}
                                  max={field.maximum ?? undefined}
                                  value={typeof value === 'number' ? value : ''}
                                  onChange={(event) => updateValue(event.target.value === '' ? '' : Number(event.target.value))}
                                />
                              ) : field.type === 'date' ? (
                                <Input
                                  type="date"
                                  value={typeof value === 'string' ? value : ''}
                                  onChange={(event) => updateValue(event.target.value)}
                                />
                              ) : (
                                <Input
                                  maxLength={field.max_length || 500}
                                  value={typeof value === 'string' ? value : ''}
                                  onChange={(event) => updateValue(event.target.value)}
                                />
                              )}
                            </label>
                          )
                        })}
                        {submission.work_type === 'image' && (
                          <label>
                            <span>Primary image for review (JPEG or PNG)</span>
                            {submission.file_id !== null && submission.file_id !== undefined && (
                              <small className="field-hint">Current image file ID: {submission.file_id}</small>
                            )}
                            <Input
                              type="file"
                              accept=".jpg,.jpeg,.png,image/jpeg,image/png"
                              disabled={busy}
                              onChange={(event) => setTaskDraftPrimaryFile(event.target.files?.[0] || null)}
                            />
                          </label>
                        )}
                        {taskDraft.validation.errors.length > 0 && (
                          <ul className="field-hint" aria-label="Task prerequisites">
                            {taskDraft.validation.errors.map((item, index) => (
                              <li key={`${item.kind}-${item.key}-${index}`}>{item.reason} {item.next_action}</li>
                            ))}
                          </ul>
                        )}
                        {taskDraftError?.submissionId === submission.id && (
                          <div className="error-box" role="alert">{taskDraftError.message}</div>
                        )}
                        <Button type="submit" disabled={busy}>
                          {busy ? 'Saving...' : 'Save draft inputs'}
                        </Button>
                      </form>
                    ) : (
                      <p className="muted-copy" role="status">
                        {taskDraftError?.submissionId === submission.id
                          ? taskDraftError.message
                          : 'Loading editable task inputs...'}
                      </p>
                    )
                  )}
                </section>
              )}
              {copywritingContext && (
                <section>
                  <h3>Copywriting review context</h3>
                  <dl className="detail-list">
                    {(['brand', 'task_type', 'platform', 'target_audience', 'task_objective', 'creative_brief'] as const)
                      .filter((key) => typeof copywritingContext[key] === 'string' && copywritingContext[key])
                      .map((key) => (
                        <div key={key}>
                          <dt>{key.replaceAll('_', ' ')}</dt>
                          <dd>{String(copywritingContext[key])}</dd>
                        </div>
                      ))}
                  </dl>
                </section>
              )}
              {canReview && (
                <div className="button-row">
                  {!hasCompletedReview(null) && (
                    <Button type="button" disabled={busy || !taskDraftReady} onClick={() => void runSubmissionReview()}>
                      {busy ? 'Reviewing...' : isMekanic ? 'Run standard AI review' : 'Run AI review'}
                    </Button>
                  )}
                  {isOwnerTaskDraft && !taskDraftReady && (
                    <p className="muted-copy" role="status">Complete and save the pinned task prerequisites before requesting review.</p>
                  )}
                  {hasCompletedReview(null) && (
                    <Button variant="outline" disabled={busy} onClick={() => void finalize(null)}>Finalize original text</Button>
                  )}
                </div>
              )}
              {reviewUnavailableReason && (
                <p className="muted-copy" role="status">{reviewUnavailableReason}</p>
              )}
              {isMekanic && ['text', 'image'].includes(submission.work_type) && (
                <div className="mekanic-review-actions">
                  <label>
                    <span>Review subrole</span>
                    <select
                      className="select-input"
                      value={mekanicReviewSubrole}
                      onChange={(event) => setMekanicReviewSubrole(event.target.value)}
                      disabled={busy}
                    >
                      <option value="" disabled>Choose a subrole</option>
                      {professionalRoles.map((item) => (
                        <option key={item.key} value={item.key}>{item.label}</option>
                      ))}
                    </select>
                  </label>
                  <Button type="button" disabled={busy || !mekanicReviewSubrole} onClick={() => void runMekanicReview()}>
                    {busy ? 'Reviewing...' : 'Run AI Review as Mekanic'}
                  </Button>
                  <p className="muted-copy">
                    Uses this tenant&apos;s rubric and approved references. This action does not change submission ownership, status, content, or revisions.
                  </p>
                </div>
              )}
              {automaticReviewError && !hasCompletedReview(null) && <div className="error-box" role="alert">Work was saved, but automatic AI review failed: {automaticReviewError}</div>}
            </CardContent>
          </Card>
          {(workflow.evaluations.length > 0 || workflow.copywriting_evaluations.length > 0) && (
            <section className="review-grid" aria-label="Completed AI reviews">
              {workflow.evaluations.map((evaluation) => (
                <Card key={evaluation.id}>
                  <CardHeader>
                    <CardTitle>AI review · {evaluation.professional_role_name || subroleLabel(evaluation.subrole, professionalRoles)} · {evaluation.revision_id === null ? 'Original' : `Revision ${workflow.revisions.find((item) => item.id === evaluation.revision_id)?.revision_number || ''}`}</CardTitle>
                    <p className="muted-copy">Rubric {rubricVersionLabel(evaluation.rubric_version)} · {evaluation.provider} · {evaluation.model}</p>
                  </CardHeader>
                  <CardContent className="feedback-sections">
                    {evaluation.evaluation_context_snapshot?.evidence_validation_results?.visual_grounding?.notice && (
                      <p>{evaluation.evaluation_context_snapshot.evidence_validation_results.visual_grounding.notice}</p>
                    )}
                    <section><h4>Strengths</h4><ul>{evaluation.result.strengths.map((item, index) => <li key={`${index}-${item}`}>{item}</li>)}</ul></section>
                    <section><h4>Mistakes</h4>{evaluation.result.mistakes.length ? <ul>{evaluation.result.mistakes.map((item, index) => <li key={`${index}-${item}`}>{item}</li>)}</ul> : <p>No clear mistakes were identified.</p>}</section>
                    <section><h4>Improvements</h4><ul>{evaluation.result.improvements.map((item, index) => <li key={`${index}-${item}`}>{item}</li>)}</ul></section>
                    <section>
                      <h4>Evidence by criterion</h4>
                      {evaluation.result.criteria.map((criterion) => (
                        <div className="evidence-item" key={criterion.criterion_key}>
                          <strong>{criterion.criterion_key.replaceAll('_', ' ')} · {criterion.assessment.replace('_', ' ')}</strong>
                          <p>{criterion.feedback}</p>
                          <ul>{criterion.evidence.map((quote, index) => (
                            <li key={`${index}-${quote}`}>
                              <q>{quote}</q>
                              {evaluation.visual_evidence.some((item) => item.detail === quote && item.validation_status === 'indeterminate')
                                && ' (could not verify locally)'}
                            </li>
                          ))}</ul>
                        </div>
                      ))}
                    </section>
                    {evaluation.visual_evidence.length > 0 && (
                      <section>
                        <h4>Visible image details</h4>
                        <ul>{evaluation.visual_evidence.map((item) => <li key={item.id}><strong>{item.id} · {item.region.replaceAll('_', ' ')}</strong>: {item.detail}{item.validation_status === 'supported' && ' (checked against the image)'}{item.validation_status === 'indeterminate' && ' (could not verify locally)'}</li>)}</ul>
                      </section>
                    )}
                    {evaluation.result.reference_ids.length > 0 && (
                      <p className="muted-copy">Reference documents used: {evaluation.result.reference_ids.join(', ')}</p>
                    )}
                    <ResponsibilityAssessmentOutput
                      snapshot={evaluation.responsibility_snapshot}
                      assessments={evaluation.result.responsibility_assessments}
                      missingEvidence={evaluation.result.responsibility_missing_evidence}
                      visualEvidence={evaluation.visual_evidence}
                      guidanceItems={evaluation.result.guidance}
                      sufficiency={evaluation.result.sufficiency}
                    />
                    <EvaluationDiagnostics evaluation={evaluation} />
                  </CardContent>
                </Card>
              ))}
              {workflow.copywriting_evaluations.map((evaluation) => (
                <Card key={evaluation.evaluation_id}>
                  <CardHeader>
                    <CardTitle>
                      Copywriting AI review · {evaluation.revision_id === null
                        ? 'Original'
                        : `Revision ${workflow.revisions.find((item) => item.id === evaluation.revision_id)?.revision_number || ''}`}
                    </CardTitle>
                    <p className="muted-copy">
                      {evaluation.status.replaceAll('_', ' ')}
                      {evaluation.overall_score === null ? '' : ` · ${evaluation.overall_score}/100`}
                      {' · Rubric '}{rubricVersionLabel(evaluation.rubric_version)}
                    </p>
                  </CardHeader>
                  <CardContent className="feedback-sections">
                    {evaluation.result.missing_references.length > 0 && (
                      <section>
                        <h4>Missing information or references</h4>
                        <ul>{evaluation.result.missing_references.map((item) => (
                          <li key={item}>{item.replace(/^context:/, 'Required context: ').replaceAll('_', ' ')}</li>
                        ))}</ul>
                      </section>
                    )}
                    {evaluation.result.criteria.length > 0 && (
                      <section>
                        <h4>Criteria</h4>
                        {evaluation.result.criteria.map((criterion) => (
                          <div className="evidence-item" key={criterion.criterion_key}>
                            <strong>{criterion.name} · {criterion.score}/5</strong>
                            <p>{criterion.reasoning}</p>
                            {criterion.evidence.length > 0 && (
                              <ul>{criterion.evidence.map((item, index) => (
                                <li key={`${index}-${item.submission_quote}`}><q>{item.submission_quote}</q></li>
                              ))}</ul>
                            )}
                            {criterion.suggestions.length > 0 && <ul>{criterion.suggestions.map((item, index) => <li key={`${index}-${item}`}>{item}</li>)}</ul>}
                          </div>
                        ))}
                      </section>
                    )}
                    {evaluation.result.claims.length > 0 && (
                      <section>
                        <h4>Product claims</h4>
                        <ul>{evaluation.result.claims.map((claim, index) => (
                          <li key={`${index}-${claim.submission_quote}`}>
                            <q>{claim.submission_quote}</q> · {claim.status}
                            {claim.reasoning ? ` — ${claim.reasoning}` : ''}
                          </li>
                        ))}</ul>
                      </section>
                    )}
                    {evaluation.result.references.length > 0 && (
                      <p className="muted-copy">
                        Approved references: {evaluation.result.references.map((reference) => `${reference.title} (v${reference.version})`).join(', ')}
                      </p>
                    )}
                    <ResponsibilityAssessmentOutput
                      snapshot={evaluation.responsibility_snapshot}
                      assessments={evaluation.result.responsibility_assessments || []}
                      missingEvidence={evaluation.result.responsibility_missing_evidence || []}
                      visualEvidence={[]}
                      guidanceItems={evaluation.result.guidance}
                      sufficiency={evaluation.result.sufficiency}
                    />
                  </CardContent>
                </Card>
              ))}
            </section>
          )}
          {workflow.revisions.map((revision) => (
            <Card key={revision.id}>
              <CardHeader><CardTitle>Revision {revision.revision_number} · {revision.status}</CardTitle></CardHeader>
              <CardContent>
                {submission.work_type === 'text' && <pre className="submission-text">{revision.content_text}</pre>}
                {submission.work_type === 'image' && revision.file_id !== null && revision.file_id !== undefined && (
                  <UploadedWorkPreview token={token} fileId={revision.file_id} selectedTenantId={selectedTenantId} />
                )}
                {canReview && (
                  <div className="button-row">
                    {revision.status === 'draft' && (
                      <p className="muted-copy">AI review runs automatically when a revision is submitted.</p>
                    )}
                    {revision.status === 'reviewed' && hasCompletedReview(revision.id) && (
                      <Button disabled={busy} onClick={() => void finalize(revision.id)}>Finalize this revision</Button>
                    )}
                  </div>
                )}
              </CardContent>
            </Card>
          ))}
          {canReview && (
            <Card>
              <CardHeader><CardTitle>{submission.work_type === 'image' ? 'Revise your image' : 'Revise your text'}</CardTitle></CardHeader>
              <CardContent>
                <form onSubmit={createAndReviewRevision} className="form-stack">
                  {submission.work_type === 'image' ? (
                    <label>
                      <span>Updated image (JPEG or PNG)</span>
                      <input type="file" accept=".jpg,.jpeg,.png,image/jpeg,image/png" onChange={(event) => setRevisionFile(event.target.files?.[0] || null)} required />
                    </label>
                  ) : (
                    <label>
                      <span>Updated text</span>
                      <textarea className="text-area" rows={9} value={revisionText} onChange={(event) => setRevisionText(event.target.value)} required />
                    </label>
                  )}
                  <Button disabled={busy || (submission.work_type === 'image' ? !revisionFile : !revisionText.trim())}>{busy ? 'Saving and reviewing...' : 'Save revision and review'}</Button>
                </form>
              </CardContent>
            </Card>
          )}
        </>
      )}
    </main>
  )
}

function UploadedWorkPreview({
  token,
  fileId,
  selectedTenantId,
}: {
  token: string
  fileId: number
  selectedTenantId: string
}) {
  const [preview, setPreview] = useState<{
    fileId: number
    tenantId: string
    filename: string
    imageUrl: string
    textContent: string
    error: string
  } | null>(null)

  useEffect(() => {
    let active = true
    let objectUrl = ''

    void apiFetch<UploadedWork>(`/api/files/${fileId}`, {}, token)
      .then((file) => {
        const bytes = new Uint8Array(file.data.length / 2)
        for (let index = 0; index < bytes.length; index += 1) {
          bytes[index] = Number.parseInt(file.data.slice(index * 2, index * 2 + 2), 16)
        }
        if (file.content_type.startsWith('image/')) {
          objectUrl = URL.createObjectURL(new Blob([bytes], { type: file.content_type }))
        }
        if (!active) {
          if (objectUrl) URL.revokeObjectURL(objectUrl)
          return
        }
        setPreview({
          fileId,
          tenantId: selectedTenantId,
          filename: file.filename,
          imageUrl: objectUrl,
          textContent: file.content_type.startsWith('image/') ? '' : new TextDecoder().decode(bytes),
          error: '',
        })
      })
      .catch((cause: unknown) => {
        if (active) {
          setPreview({
            fileId,
            tenantId: selectedTenantId,
            filename: '',
            imageUrl: '',
            textContent: '',
            error: cause instanceof Error ? cause.message : 'Unable to load uploaded work',
          })
        }
      })

    return () => {
      active = false
      if (objectUrl) URL.revokeObjectURL(objectUrl)
    }
  }, [fileId, selectedTenantId, token])

  const currentPreview = preview?.fileId === fileId && preview.tenantId === selectedTenantId
    ? preview
    : null

  return (
    <Card>
      <CardHeader><CardTitle>Uploaded work</CardTitle></CardHeader>
      <CardContent>
        {currentPreview?.error ? <div className="error-box" role="alert">{currentPreview.error}</div> : !currentPreview?.filename ? (
          <p>Loading uploaded file...</p>
        ) : currentPreview.imageUrl ? (
          <img className="uploaded-work-image" src={currentPreview.imageUrl} alt={currentPreview.filename} />
        ) : (
          <div>
            <p>{currentPreview.filename}</p>
            <pre className="submission-text">{currentPreview.textContent}</pre>
          </div>
        )}
      </CardContent>
    </Card>
  )
}

function CopywritingPilotPage({
  token,
  selectedTenantId,
  user,
}: {
  token: string
  selectedTenantId: string
  user: User
}) {
  const { roles: professionalRoles, error: roleLoadError } = useProfessionalRoles(token, selectedTenantId)
  const { submissionId } = useParams()
  const isManager = user.role === 'mekanic' || user.role === 'admin'
  const [pilotConfig, setPilotConfig] = useState<CopywritingPilotConfig | null>(null)
  const [rubric, setRubric] = useState<CopywritingRubric | null>(null)
  const [rubricVersion, setRubricVersion] = useState('')
  const [brand, setBrand] = useState('')
  const [taskType, setTaskType] = useState<CopywritingTaskType>('meta_ad')
  const [platform, setPlatform] = useState('')
  const [audience, setAudience] = useState('')
  const [objective, setObjective] = useState('')
  const [brief, setBrief] = useState('')
  const [submission, setSubmission] = useState<Submission | null>(null)
  const [evaluation, setEvaluation] = useState<CopywritingEvaluation | null>(null)
  const [acceptAi, setAcceptAi] = useState(true)
  const [finalApproval, setFinalApproval] = useState<'approved' | 'needs_revision' | 'rejected'>('needs_revision')
  const [reviewComments, setReviewComments] = useState('')
  const [scoreOverrides, setScoreOverrides] = useState<Record<string, { score: string; justification: string }>>({})
  const [feedbackCorrections, setFeedbackCorrections] = useState<Record<string, string>>({})
  const [loadedSubmissionId, setLoadedSubmissionId] = useState<string | null>(null)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const [message, setMessage] = useState('')
  const taskTypeLabels: Record<CopywritingTaskType, string> = {
    meta_ad: 'Meta Ad',
    social_caption: 'Social Caption',
    video_script: 'Video Script',
    product_description: 'Product Description',
  }

  useEffect(() => {
    let active = true
    void apiFetch<CopywritingPilotConfig>('/api/copywriting/pilot-config', {}, token)
      .then(async (config) => {
        const currentRubric = await apiFetch<CopywritingRubric>(
          `/api/copywriting/rubric?subrole=${encodeURIComponent(config.subrole)}`,
          {},
          token,
        )
        if (!active) return
        setPilotConfig(config)
        setRubric(currentRubric)
        setBrand((current) => current || config.brand || '')
        if (!submissionId) {
          setTaskType(config.initial_task_type)
        }
      })
      .catch((cause: unknown) => {
        if (active) setError(cause instanceof Error ? cause.message : 'Unable to load copywriting pilot settings')
      })
    return () => {
      active = false
    }
  }, [selectedTenantId, submissionId, token])

  useEffect(() => {
    if (!submissionId) return
    let active = true
    void apiFetch<{
      submission: Submission
      context: {
        brand: string
        task_type: CopywritingTaskType
        platform: string
        target_audience: string
        task_objective: string
        creative_brief: string
        subrole: string
      }
      evaluations: CopywritingEvaluation[]
    }>(`/api/copywriting/submissions/${submissionId}/workflow`, {}, token)
      .then((workflow) => {
        if (!active) return
        setSubmission(workflow.submission)
        setEvaluation(workflow.evaluations[0] || null)
        setBrand(workflow.context.brand)
        setTaskType(workflow.context.task_type)
        setPlatform(workflow.context.platform)
        setAudience(workflow.context.target_audience)
        setObjective(workflow.context.task_objective)
        setBrief(workflow.context.creative_brief)
        setLoadedSubmissionId(submissionId)
      })
      .catch((cause: unknown) => {
        if (active) {
          setError(cause instanceof Error ? cause.message : 'Unable to load this copywriting submission')
          setLoadedSubmissionId(submissionId)
        }
      })
    return () => {
      active = false
    }
  }, [selectedTenantId, submissionId, token])

  const savePilotConfig = async (event: React.FormEvent) => {
    event.preventDefault()
    if (!pilotConfig) return
    setError('')
    setMessage('')
    try {
      const updated = await apiFetch<CopywritingPilotConfig>('/api/copywriting/pilot-config', {
        method: 'PUT',
        body: JSON.stringify({
          employee_name: pilotConfig.employee_name,
          employee_user_id: pilotConfig.employee_user_id,
          subrole: pilotConfig.subrole,
          assigned_manager_subrole: pilotConfig.assigned_manager_subrole,
          brand: pilotConfig.brand || null,
          initial_task_type: pilotConfig.initial_task_type,
          sample_size: pilotConfig.sample_size,
          reviewer_user_id: pilotConfig.reviewer_user_id,
        }),
      }, token)
      setPilotConfig(updated)
      setBrand(updated.brand || '')
      setTaskType(updated.initial_task_type)
      setRubric(await apiFetch<CopywritingRubric>(
        `/api/copywriting/rubric?subrole=${encodeURIComponent(updated.subrole)}`,
        {},
        token,
      ))
      setMessage(`Pilot configuration saved as version ${updated.version}.`)
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : 'Unable to save pilot configuration')
    }
  }

  const saveRubricVersion = async (event: React.FormEvent) => {
    event.preventDefault()
    if (!rubric) return
    setError('')
    setMessage('')
    try {
      const result = await apiFetch<CopywritingRubric>('/api/copywriting/rubric/versions', {
        method: 'POST',
        body: JSON.stringify({
          version: rubricVersion.trim(),
          subrole: rubric.subrole,
          passing_threshold: rubric.passing_threshold,
          mandatory_gates: rubric.mandatory_gates,
          criteria: rubric.criteria,
        }),
      }, token)
      setRubric(result)
      setRubricVersion('')
      setMessage(`Copywriting rubric ${rubricVersionLabel(result.version)} is active.`)
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : 'Unable to save rubric version')
    }
  }

  const requestEvaluation = async () => {
    if (!submission) return
    setError('')
    setBusy(true)
    try {
      setEvaluation(await apiFetch<CopywritingEvaluation>(
        `/api/copywriting/submissions/${submission.id}/evaluate`,
        { method: 'POST' },
        token,
      ))
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : 'Unable to evaluate this copy')
    } finally {
      setBusy(false)
    }
  }

  const saveManagerReview = async (event: React.FormEvent) => {
    event.preventDefault()
    if (!evaluation) return
    setError('')
    setMessage('')
    const overrides = Object.entries(scoreOverrides)
      .filter(([, value]) => value.score !== '')
      .map(([criterion_key, value]) => ({
        criterion_key,
        score: Number(value.score),
        justification: value.justification,
      }))
    const corrections = Object.entries(feedbackCorrections)
      .filter(([, value]) => value.trim())
      .map(([criterion_key, corrected_feedback]) => ({ criterion_key, corrected_feedback }))
    if (overrides.some((item) => !item.justification.trim())) {
      setError('Add a justification for every overridden score.')
      return
    }
    setBusy(true)
    try {
      const updated = await apiFetch<CopywritingEvaluation>(
        `/api/copywriting/evaluations/${evaluation.evaluation_id}/manager-review`,
        {
          method: 'POST',
          body: JSON.stringify({
            accept_ai_evaluation: acceptAi,
            score_overrides: overrides,
            feedback_corrections: corrections,
            review_comments: reviewComments,
            final_approval_status: finalApproval,
          }),
        },
        token,
      )
      setEvaluation(updated)
      setMessage('Manager review saved. The original AI evaluation remains unchanged.')
      setScoreOverrides({})
      setFeedbackCorrections({})
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : 'Unable to save manager review')
    } finally {
      setBusy(false)
    }
  }

  const referenceTitle = (referenceId: number) => {
    const reference = evaluation?.result.references.find((item) => item.id === referenceId)
    return reference ? `${reference.title} · v${reference.version}` : `Reference ${referenceId}`
  }

  if (submissionId && loadedSubmissionId !== submissionId) {
    return <main className="content-panel full-width"><p>Loading copywriting evaluation...</p></main>
  }

  return (
    <main className="content-panel full-width">
      {rubric && <div><Badge>Rubric {rubricVersionLabel(rubric.version)}</Badge></div>}
      {error && <div className="error-box" role="alert">{error}</div>}
      {roleLoadError && <div className="error-box" role="alert">{roleLoadError}</div>}
      {message && <div className="success-box" role="status">{message}</div>}

      {isManager && pilotConfig && (
        <Card>
          <CardHeader><CardTitle>Pilot configuration · v{pilotConfig.version}</CardTitle></CardHeader>
          <CardContent>
            <p className="muted-copy">
              Initial pilot: {pilotConfig.employee_name} — {pilotConfig.subrole === 'copywriter' ? 'Marketing Copywriter' : subroleLabel(pilotConfig.subrole, professionalRoles)}, {pilotConfig.sample_size} submissions.
            </p>
            <form onSubmit={savePilotConfig} className="form-stack">
              <label><span>Employee</span><Input value={pilotConfig.employee_name} onChange={(event) => setPilotConfig({ ...pilotConfig, employee_name: event.target.value })} required /></label>
              <label>
                <span>Subrole</span>
                <select className="select-input" value={pilotConfig.subrole} onChange={(event) => setPilotConfig({ ...pilotConfig, subrole: event.target.value })}>
                  {professionalRoles.filter((item) => item.evaluator === 'copywriting').map((item) => <option key={item.key} value={item.key}>{item.label}</option>)}
                </select>
              </label>
              <label>
                <span>Assigned manager subrole</span>
                <select className="select-input" value={pilotConfig.assigned_manager_subrole} onChange={(event) => setPilotConfig({ ...pilotConfig, assigned_manager_subrole: event.target.value })}>
                  {professionalRoles.map((item) => <option key={item.key} value={item.key}>{item.label}</option>)}
                </select>
              </label>
              <label><span>Brand Name</span><Input value={pilotConfig.brand || ''} onChange={(event) => setPilotConfig({ ...pilotConfig, brand: event.target.value || null })} /></label>
              <Button>Save pilot configuration</Button>
            </form>
          </CardContent>
        </Card>
      )}

      {isManager && rubric && (
        <Card>
          <CardHeader><CardTitle>Weighted rubric · {rubricVersionLabel(rubric.version)} · pass at {rubric.passing_threshold}/100</CardTitle></CardHeader>
          <CardContent>
            <form onSubmit={saveRubricVersion} className="form-stack">
              <label><span>New rubric version</span><Input value={rubricVersion} onChange={(event) => setRubricVersion(event.target.value)} required maxLength={50} /></label>
              <label><span>Passing threshold (mandatory factual ≥4/5 and brief ≥3/5 gates remain)</span><Input type="number" min="0" max="100" value={rubric.passing_threshold} onChange={(event) => setRubric({ ...rubric, passing_threshold: Number(event.target.value) })} required /></label>
              {rubric.criteria.map((criterion, index) => (
                <details key={criterion.key}>
                  <summary>{criterion.name} · {criterion.weight}%</summary>
                  <label><span>Weight (%)</span><Input type="number" min="0" max="100" value={criterion.weight} onChange={(event) => setRubric({ ...rubric, criteria: rubric.criteria.map((item, itemIndex) => itemIndex === index ? { ...item, weight: Number(event.target.value) } : item) })} /></label>
                  <label><span>Guidance</span><textarea className="text-area" rows={2} value={criterion.guidance} onChange={(event) => setRubric({ ...rubric, criteria: rubric.criteria.map((item, itemIndex) => itemIndex === index ? { ...item, guidance: event.target.value } : item) })} /></label>
                  {Object.entries(criterion.scoring_anchors).sort(([left], [right]) => Number(left) - Number(right)).map(([score, anchor]) => (
                    <label key={score}><span>Score {score} anchor</span><Input value={anchor} onChange={(event) => setRubric({ ...rubric, criteria: rubric.criteria.map((item, itemIndex) => itemIndex === index ? { ...item, scoring_anchors: { ...item.scoring_anchors, [score]: event.target.value } } : item) })} /></label>
                  ))}
                </details>
              ))}
              <p className="muted-copy">Weights must total 100%. The default weights are 15/20/20/15/10/10/10.</p>
              <Button disabled={!rubricVersion.trim() || rubric.criteria.reduce((sum, item) => sum + item.weight, 0) !== 100}>Save new rubric version</Button>
            </form>
          </CardContent>
        </Card>
      )}

      {submissionId && submission && (
        <>
          <Card>
            <CardHeader><CardTitle>Submission</CardTitle></CardHeader>
            <CardContent>
              <p><strong>{submission.title}</strong> · {brand} · {taskTypeLabels[taskType]} · {platform}</p>
              <p>Audience: {audience}</p><p>Objective: {objective}</p><p>Brief: {brief}</p>
              <pre className="submission-text">{submission.content_text || 'No text content was provided.'}</pre>
              {!evaluation && <Button disabled={busy} onClick={() => void requestEvaluation()}>{busy ? 'Reviewing...' : 'Run evaluation'}</Button>}
            </CardContent>
          </Card>
          {evaluation && (
            <Card>
              <CardHeader>
                <CardTitle>Evaluation output</CardTitle>
                <p className="muted-copy">Rubric {rubricVersionLabel(evaluation.rubric_version)} · submitted {new Date(evaluation.submission_timestamp).toLocaleString()} · evaluated {new Date(evaluation.evaluation_timestamp).toLocaleString()}</p>
              </CardHeader>
              <CardContent>
                <div className="stats-grid">
                  <div><span>Overall score</span><strong>{evaluation.overall_score === null ? '—' : `${evaluation.overall_score}/100`}</strong></div>
                  <div><span>Result</span><strong>{evaluation.status === 'pass' ? 'Pass' : evaluation.status === 'needs_revision' ? 'Needs Revision' : 'Insufficient Evidence'}</strong></div>
                  <div><span>Manager review</span><strong>{evaluation.manager_review.final_approval_status || 'Pending'}</strong></div>
                </div>
                {evaluation.result.missing_references.length > 0 && <p className="error-box">Insufficient evidence: {evaluation.result.missing_references.join(', ')}</p>}
                <p>Pass threshold: {evaluation.passing_threshold}/100 · provider: {evaluation.provider} · manager status: {evaluation.manager_review.status}</p>
                {evaluation.result.criteria.map((criterion) => (
                  <section key={criterion.criterion_key} className="feedback-section">
                    <h3>{criterion.name}: {criterion.score}/5 · {criterion.weight}% ({criterion.weighted_points} points)</h3>
                    <p>{criterion.reasoning}</p>
                    <strong>Evidence</strong>
                    <ul>{criterion.evidence.map((item, index) => (
                      <li key={`${criterion.criterion_key}-${index}`}>
                        “{item.submission_quote}” ({item.source_type === 'creative_brief' ? 'Creative brief' : 'Submission'})
                        {item.reference_id !== null && <> · {referenceTitle(item.reference_id)}: “{item.reference_quote}”</>}
                      </li>
                    ))}</ul>
                    <strong>Suggested improvements</strong><ul>{criterion.suggestions.map((suggestion) => <li key={suggestion}>{suggestion}</li>)}</ul>
                  </section>
                ))}
                {evaluation.result.claims.length > 0 && (
                  <section className="feedback-section">
                    <h3>Claims requiring attention</h3>
                    {evaluation.result.claims.map((claim, index) => (
                      <div key={`${claim.submission_quote}-${index}`}>
                        <p><strong>{claim.status}{claim.critical ? ' · critical' : ''}:</strong> “{claim.submission_quote}”</p>
                        <p>{claim.reasoning}</p>
                        {claim.suggested_correction && <p>Suggested correction: {claim.suggested_correction}</p>}
                        {claim.evidence.filter((item) => item.reference_id !== null).map((item, itemIndex) => (
                          <p key={itemIndex}>{referenceTitle(item.reference_id!)}: “{item.reference_quote}”</p>
                        ))}
                      </div>
                    ))}
                  </section>
                )}
                {evaluation.result.reference_conflicts.length > 0 && (
                  <section className="feedback-section">
                    <h3>Conflicting references</h3>
                    {evaluation.result.reference_conflicts.map((conflict) => (
                      <div key={conflict.attribute}>
                        <strong>{conflict.attribute}</strong>
                        <ul>{conflict.values.map((value) => <li key={value.value}>{value.value} — {value.evidence.map((entry) => referenceTitle(entry.reference_id)).join(', ')}</li>)}</ul>
                      </div>
                    ))}
                  </section>
                )}
                <section className="feedback-section">
                  <h3>Supporting references</h3>
                  {evaluation.result.references.length === 0 ? <p>No approved references were retrieved.</p> : (
                    <ul>{evaluation.result.references.map((reference) => <li key={`${reference.id}-${reference.version}`}>{reference.title} · {reference.category} · v{reference.version}</li>)}</ul>
                  )}
                </section>
                {evaluation.manager_review.status === 'reviewed' && (
                  <section className="feedback-section">
                    <h3>Human review · {evaluation.manager_review.final_approval_status}</h3>
                    {evaluation.manager_review.overridden_total_score !== null && evaluation.manager_review.overridden_total_score !== undefined && <p>Manager-adjusted score: {evaluation.manager_review.overridden_total_score}/100</p>}
                    {evaluation.manager_review.review_comments && <p>{evaluation.manager_review.review_comments}</p>}
                    {evaluation.manager_review.score_overrides?.map((item) => <p key={item.criterion_key}>{item.criterion_key}: {item.score}/5 — {item.justification}</p>)}
                    {evaluation.manager_review.feedback_corrections?.map((item) => <p key={item.criterion_key}>Corrected {item.criterion_key} feedback: {item.corrected_feedback}</p>)}
                  </section>
                )}
                {isManager && (
                  <form onSubmit={saveManagerReview} className="form-stack feedback-section">
                    <h3>Manager review</h3>
                    <label className="checkbox-row"><input type="checkbox" checked={acceptAi} onChange={(event) => setAcceptAi(event.target.checked)} /> Accept AI evaluation</label>
                    {evaluation.result.criteria.map((criterion) => (
                      <div key={criterion.criterion_key}>
                        <p><strong>{criterion.name}</strong> · AI score {criterion.score}/5</p>
                        <label><span>Override score (optional)</span><Input type="number" min="0" max="5" value={scoreOverrides[criterion.criterion_key]?.score || ''} onChange={(event) => setScoreOverrides({ ...scoreOverrides, [criterion.criterion_key]: { score: event.target.value, justification: scoreOverrides[criterion.criterion_key]?.justification || '' } })} /></label>
                        {scoreOverrides[criterion.criterion_key]?.score !== undefined && scoreOverrides[criterion.criterion_key]?.score !== '' && (
                          <label><span>Override justification</span><Input value={scoreOverrides[criterion.criterion_key]?.justification || ''} onChange={(event) => setScoreOverrides({ ...scoreOverrides, [criterion.criterion_key]: { score: scoreOverrides[criterion.criterion_key]?.score || '', justification: event.target.value } })} required /></label>
                        )}
                        <label><span>Correct AI feedback (optional)</span><textarea className="text-area" rows={2} value={feedbackCorrections[criterion.criterion_key] || ''} onChange={(event) => setFeedbackCorrections({ ...feedbackCorrections, [criterion.criterion_key]: event.target.value })} /></label>
                      </div>
                    ))}
                    <label><span>Review comments</span><textarea className="text-area" rows={3} value={reviewComments} onChange={(event) => setReviewComments(event.target.value)} /></label>
                    <label>
                      <span>Final approval status</span>
                      <select className="select-input" value={finalApproval} onChange={(event) => setFinalApproval(event.target.value as typeof finalApproval)}>
                        <option value="approved">Approved</option>
                        <option value="needs_revision">Needs Revision</option>
                        <option value="rejected">Rejected</option>
                      </select>
                    </label>
                    <Button disabled={busy}>{busy ? 'Saving review...' : 'Save manager review'}</Button>
                  </form>
                )}
              </CardContent>
            </Card>
          )}
        </>
      )}
    </main>
  )
}

function ReferencesPage({
  token,
  selectedTenantId,
  selectedSubroles,
  user,
}: {
  token: string
  selectedTenantId: string
  selectedSubroles: string[] | null
  user: User
}) {
  const [documents, setDocuments] = useState<ReferenceDocument[]>([])
  const [tenantNames, setTenantNames] = useState<Record<number, string>>({})
  const [subroles, setSubroles] = useState<WorkSubrole[]>([])
  const [slug, setSlug] = useState('')
  const [title, setTitle] = useState('')
  const [markdown, setMarkdown] = useState('')
  const [subrole, setSubrole] = useState('copywriter')
  const [category, setCategory] = useState<CopywritingReferenceCategory>('brand_guidelines')
  const [brand, setBrand] = useState('')
  const [taskType, setTaskType] = useState<CopywritingTaskType | ''>('')
  const [approvalStatus, setApprovalStatus] = useState<'pending' | 'approved' | 'rejected'>('pending')
  const [editingId, setEditingId] = useState<number | null>(null)
  const [error, setError] = useState('')
  const [referenceScope, setReferenceScope] = useState<'tenant' | 'global'>('tenant')

  const refresh = async () => {
    const scope = user.role === 'mekanic' ? referenceScope : 'tenant'
    setDocuments(await apiFetch<ReferenceDocument[]>(`/api/references?scope=${scope}`, {}, token))
  }

  useEffect(() => {
    let active = true
    const scope = user.role === 'mekanic' ? referenceScope : 'tenant'
    void Promise.all([
      apiFetch<ReferenceDocument[]>(`/api/references?scope=${scope}`, {}, token),
      apiFetch<WorkSubrole[]>('/api/subroles', {}, token),
      apiFetch<Tenant[]>('/api/tenants', {}, token),
    ])
      .then(([data, roleOptions, tenants]) => {
        if (active) {
          setDocuments(data)
          setSubroles(roleOptions)
          setTenantNames(Object.fromEntries(tenants.map((tenant) => [tenant.id, tenant.name])))
        }
      })
      .catch((cause: unknown) => {
        if (active) setError(cause instanceof Error ? cause.message : 'Unable to load references')
      })
    return () => {
      active = false
    }
  }, [referenceScope, selectedTenantId, token, user.role])

  const save = async (event: React.FormEvent) => {
    event.preventDefault()
    setError('')
    try {
      const path = editingId === null ? '/api/references' : `/api/references/${editingId}`
      const method = editingId === null ? 'POST' : 'PUT'
      await apiFetch(path, {
        method,
        body: JSON.stringify(editingId === null
          ? {
            slug,
            title,
            markdown_content: markdown,
            subrole,
            category,
            brand: brand || null,
            task_type: taskType || null,
            approval_status: approvalStatus,
          }
          : {
            title,
            markdown_content: markdown,
            subrole,
            category,
            brand: brand || null,
            task_type: taskType || null,
            approval_status: approvalStatus,
          }),
      }, token)
      setEditingId(null)
      setSlug('')
      setTitle('')
      setMarkdown('')
      setSubrole('copywriter')
      setCategory('brand_guidelines')
      setBrand('')
      setTaskType('')
      setApprovalStatus('pending')
      await refresh()
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : 'Unable to save reference')
    }
  }

  const edit = (document: ReferenceDocument) => {
    setEditingId(document.id)
    setSlug(document.slug)
    setTitle(document.title)
    setMarkdown(document.markdown_content)
    setSubrole(document.subrole)
    setCategory(document.category)
    setBrand(document.brand || '')
    setTaskType(document.task_type || '')
    setApprovalStatus(document.approval_status)
  }

  const remove = async (id: number) => {
    setError('')
    try {
      await apiFetch(`/api/references/${id}`, { method: 'DELETE' }, token)
      await refresh()
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : 'Unable to delete reference')
    }
  }

  const visibleDocuments = selectedSubroles === null
    ? documents
    : documents.filter((document) => document.subrole === 'all' || selectedSubroles.includes(document.subrole))

  return (
    <main className="content-panel full-width">
      <Card>
        <CardContent className="form-stack pt-6">
          {user.role === 'mekanic' && (
            <div className="submission-actions">
              <Button
                size="sm"
                variant={referenceScope === 'tenant' ? 'default' : 'outline'}
                onClick={() => setReferenceScope('tenant')}
              >
                Tenant mode
              </Button>
              <Button
                size="sm"
                variant={referenceScope === 'global' ? 'default' : 'outline'}
                onClick={() => setReferenceScope('global')}
              >
                Global mode
              </Button>
            </div>
          )}
          {error && <div className="error-box" role="alert">{error}</div>}
          <ul className="submission-list">
            {visibleDocuments.map((document) => (
              <li key={document.id}>
                <div>
                  <strong>{document.title}</strong>
                  <p>{tenantNames[document.tenant_id] || `Tenant ${document.tenant_id}`} · {document.slug} · {document.category} · {document.brand || 'All brands'} · {document.approval_status} · {document.subrole === 'all' ? 'All roles' : subroleLabel(document.subrole, subroles)} · version {document.version}</p>
                </div>
                {referenceScope === 'tenant' && document.tenant_id === Number(selectedTenantId) && (user.role === 'mekanic' || user.role === 'admin') ? (
                  <div className="submission-actions">
                    <Button size="sm" variant="outline" onClick={() => edit(document)}>Edit</Button>
                    <Button size="sm" variant="ghost" onClick={() => void remove(document.id)}>Remove</Button>
                  </div>
                ) : (
                  <p className="muted-copy">Select this tenant to manage</p>
                )}
              </li>
            ))}
          </ul>
          {visibleDocuments.length === 0 && <p>No references are assigned to the selected subroles.</p>}
          {referenceScope === 'tenant' && <form onSubmit={save} className="form-stack reference-form">
            <h3>{editingId === null ? 'Add Markdown reference' : `Edit ${slug}`}</h3>
            {editingId === null && <label><span>Slug</span><Input value={slug} onChange={(event) => setSlug(event.target.value)} required pattern={'[a-z0-9][a-z0-9_\\x2d]*'} /></label>}
            <label><span>Title</span><Input value={title} onChange={(event) => setTitle(event.target.value)} required maxLength={200} /></label>
            <label>
              <span>Available to</span>
              <select value={subrole} onChange={(event) => setSubrole(event.target.value)} className="select-input">
                <option value="all">All subroles</option>
                {subroles.map((item) => <option key={item.key} value={item.key}>{item.label}</option>)}
              </select>
            </label>
            <label>
              <span>Reference category</span>
              <Input value={category} onChange={(event) => setCategory(event.target.value)} required minLength={1} maxLength={40} pattern={'[a-z0-9][a-z0-9_\\x2d]*'} list="reference-categories" />
              <datalist id="reference-categories">
                {['brand_guidelines', 'product_truth', 'creative_brief', 'approved_copy', 'manager_feedback', 'platform_guidelines', ...new Set(documents.map((document) => document.category))].map((item) => <option key={item} value={item} />)}
              </datalist>
              <small className="field-hint">Use a short lowercase category slug, such as quality_standards.</small>
            </label>
            <label><span>Brand (blank applies to all)</span><Input value={brand} onChange={(event) => setBrand(event.target.value)} maxLength={120} /></label>
            <label>
              <span>Task type (optional)</span>
              <select value={taskType} onChange={(event) => setTaskType(event.target.value as CopywritingTaskType | '')} className="select-input">
                <option value="">All task types</option>
                <option value="meta_ad">Meta Ad</option>
                <option value="social_caption">Social Caption</option>
                <option value="video_script">Video Script</option>
                <option value="product_description">Product Description</option>
              </select>
            </label>
            <label>
              <span>Approval status</span>
              <select value={approvalStatus} onChange={(event) => setApprovalStatus(event.target.value as typeof approvalStatus)} className="select-input">
                <option value="pending">Pending</option>
                <option value="approved">Approved</option>
                <option value="rejected">Rejected</option>
              </select>
            </label>
            <label><span>Markdown content</span><textarea className="text-area" rows={8} value={markdown} onChange={(event) => setMarkdown(event.target.value)} required maxLength={20000} /></label>
            <div className="button-row">
              <Button>{editingId === null ? 'Add reference' : 'Save changes'}</Button>
              {editingId !== null && <Button type="button" variant="outline" onClick={() => { setEditingId(null); setSlug(''); setTitle(''); setMarkdown(''); setSubrole('copywriter'); setCategory('brand_guidelines'); setBrand(''); setTaskType(''); setApprovalStatus('pending') }}>Cancel edit</Button>}
            </div>
          </form>}
        </CardContent>
      </Card>
    </main>
  )
}

function DailyReportModalitySection({
  title,
  data,
  comparisonPeriod = 'previous day',
}: {
  title: string
  data: DailyReportModality
  comparisonPeriod?: string
}) {
  return (
    <Card>
      <CardHeader><CardTitle>{title} results</CardTitle></CardHeader>
      <CardContent className="report-content">
        <div className="report-metrics">
          <div><span>Submissions</span><strong>{data.submissions}</strong></div>
          <div><span>Completed reviews</span><strong>{data.completed_reviews}</strong></div>
          <div><span>Revisions</span><strong>{data.revisions}</strong></div>
        </div>
        <ReportFindingTable title="Strengths" findings={data.strengths} />
        <ReportFindingTable title="Mistakes" findings={data.mistakes} />
        <ReportFindingTable title="Actionable improvements" findings={data.improvements} />
        <section>
          <h4>Repeated issues</h4>
          {data.repeated_issues.length === 0 ? <p>No repeated issues in this date range.</p> : (
            <div className="report-table-wrap">
              <table className="report-table">
                <thead><tr><th>Rubric criterion</th><th>Affected submissions</th></tr></thead>
                <tbody>{data.repeated_issues.map((item) => (
                  <tr key={`${item.rubric_version_id}-${item.criterion_key}-${item.criterion_name}`}>
                    <td>{item.criterion_name} (rubric v{item.rubric_version_id})</td><td>{item.affected_submissions}</td>
                  </tr>
                ))}</tbody>
              </table>
            </div>
          )}
        </section>
        <section>
          <h4>Improvement trend vs. {comparisonPeriod}</h4>
          <div className="report-trend">
            <span>Compared: {data.improvement_trend.compared_reviews}</span>
            <span>Improved: {data.improvement_trend.improved}</span>
            <span>Unchanged: {data.improvement_trend.unchanged}</span>
            <span>Declined: {data.improvement_trend.declined}</span>
          </div>
        </section>
      </CardContent>
    </Card>
  )
}

function ReportFindingTable({ title, findings }: { title: string; findings: ReportFinding[] }) {
  return (
    <section>
      <h4>{title}</h4>
      {findings.length === 0 ? <p>No {title.toLowerCase()} recorded.</p> : (
        <div className="report-table-wrap">
          <table className="report-table">
            <thead><tr><th>Feedback from completed reviews</th><th>Occurrences</th></tr></thead>
            <tbody>{findings.map((item) => (
              <tr key={item.text}><td>{item.text}</td><td>{item.count}</td></tr>
            ))}</tbody>
          </table>
        </div>
      )}
    </section>
  )
}

function DailyReportsPage({ token, selectedTenantId, user }: { token: string; selectedTenantId: string; user: User }) {
  const { roles: professionalRoles, error: roleLoadError } = useProfessionalRoles(token, selectedTenantId)
  const [reportDate, setReportDate] = useState(() => new Date().toISOString().slice(0, 10))
  const [subrole, setSubrole] = useState(() => initialReportSubrole(user))
  const [loaded, setLoaded] = useState<{ key: string; report: DailyReport | null; error: string } | null>(null)
  const requestKey = `${selectedTenantId}:${reportDate}:${subrole}`

  useEffect(() => {
    let active = true
    const subroleQuery = subrole ? `&subrole=${encodeURIComponent(subrole)}` : ''
    void apiFetch<DailyReport>(`/api/reports/daily?date=${encodeURIComponent(reportDate)}${subroleQuery}`, {}, token)
      .then((data) => {
        if (active) setLoaded({ key: requestKey, report: data, error: '' })
      })
      .catch((cause: unknown) => {
        if (active) {
          setLoaded({
            key: requestKey,
            report: null,
            error: cause instanceof Error ? cause.message : 'Unable to load daily report',
          })
        }
      })
    return () => {
      active = false
    }
  }, [reportDate, requestKey, subrole, token])
  const loading = loaded?.key !== requestKey
  const report = loaded?.key === requestKey ? loaded.report : null
  const error = loaded?.key === requestKey ? loaded.error : ''

  return (
    <main className="content-panel full-width">
      <label className="report-date">
        <span>Report date (UTC)</span>
        <Input type="date" value={reportDate} onChange={(event) => setReportDate(event.target.value)} />
      </label>
      <label className="report-date">
        <span>Subrole</span>
        <select value={subrole} onChange={(event) => setSubrole(event.target.value)} className="select-input">
          {reportSubroleOptions(user, professionalRoles).map((item) => <option key={item.key || 'all'} value={item.key}>{item.label}</option>)}
        </select>
      </label>
      {roleLoadError && <div className="error-box" role="alert">{roleLoadError}</div>}
      {loading && <p>Loading report...</p>}
      {error && <div className="error-box" role="alert">{error}</div>}
      {report && !loading && (
        <>
          <div><Badge>{report.scope === 'tenant' ? 'Tenant view' : 'Your view'}</Badge></div>
          <div className="stats-grid">
            <Card><CardHeader><CardTitle>Submissions</CardTitle></CardHeader><CardContent><div className="metric-value">{report.total_submissions}</div></CardContent></Card>
            <Card><CardHeader><CardTitle>Completed reviews</CardTitle></CardHeader><CardContent><div className="metric-value">{report.completed_reviews}</div></CardContent></Card>
            <Card><CardHeader><CardTitle>Revisions</CardTitle></CardHeader><CardContent><div className="metric-value">{report.total_revisions}</div></CardContent></Card>
          </div>
          <DailyReportModalitySection title="Text" data={report.text} />
          <DailyReportModalitySection title="Image" data={report.image} />
        </>
      )}
    </main>
  )
}

function MonthlyReportsPage({ token, selectedTenantId, user }: { token: string; selectedTenantId: string; user: User }) {
  const { roles: professionalRoles, error: roleLoadError } = useProfessionalRoles(token, selectedTenantId)
  const [month, setMonth] = useState(() => new Date().toISOString().slice(0, 7))
  const [subrole, setSubrole] = useState(() => initialReportSubrole(user))
  const [loaded, setLoaded] = useState<{ key: string; report: MonthlyReport | null; error: string } | null>(null)
  const requestKey = `${selectedTenantId}:${month}:${subrole}`

  useEffect(() => {
    let active = true
    const subroleQuery = subrole ? `&subrole=${encodeURIComponent(subrole)}` : ''
    void apiFetch<MonthlyReport>(`/api/reports/monthly?month=${encodeURIComponent(month)}${subroleQuery}`, {}, token)
      .then((data) => {
        if (active) setLoaded({ key: requestKey, report: data, error: '' })
      })
      .catch((cause: unknown) => {
        if (active) {
          setLoaded({
            key: requestKey,
            report: null,
            error: cause instanceof Error ? cause.message : 'Unable to load monthly report',
          })
        }
      })
    return () => {
      active = false
    }
  }, [month, requestKey, subrole, token])
  const loading = loaded?.key !== requestKey
  const report = loaded?.key === requestKey ? loaded.report : null
  const error = loaded?.key === requestKey ? loaded.error : ''

  return (
    <main className="content-panel full-width">
      <label className="report-date">
        <span>Report month (UTC)</span>
        <Input type="month" value={month} onChange={(event) => setMonth(event.target.value)} />
      </label>
      <label className="report-date">
        <span>Subrole</span>
        <select value={subrole} onChange={(event) => setSubrole(event.target.value)} className="select-input">
          {reportSubroleOptions(user, professionalRoles).map((item) => <option key={item.key || 'all'} value={item.key}>{item.label}</option>)}
        </select>
      </label>
      {roleLoadError && <div className="error-box" role="alert">{roleLoadError}</div>}
      {loading && <p>Loading report...</p>}
      {error && <div className="error-box" role="alert">{error}</div>}
      {report && !loading && (
        <>
          <div><Badge>{report.scope === 'tenant' ? 'Tenant view' : 'Your view'}</Badge></div>
          <div className="stats-grid">
            <Card><CardHeader><CardTitle>Submissions</CardTitle></CardHeader><CardContent><div className="metric-value">{report.total_submissions}</div></CardContent></Card>
            <Card><CardHeader><CardTitle>Completed reviews</CardTitle></CardHeader><CardContent><div className="metric-value">{report.completed_reviews}</div></CardContent></Card>
            <Card><CardHeader><CardTitle>Revisions</CardTitle></CardHeader><CardContent><div className="metric-value">{report.total_revisions}</div></CardContent></Card>
          </div>
          <DailyReportModalitySection title="Text" data={report.text} comparisonPeriod="previous month" />
          <DailyReportModalitySection title="Image" data={report.image} comparisonPeriod="previous month" />
        </>
      )}
    </main>
  )
}

type ResponsibilityDraft = {
  title: string
  description: string
  classification: string
  priority: string
  requirementLevel: 'mandatory' | 'advisory'
  expectedOutcomes: string
  applicableConditions: string
  referenceIds: number[]
}

function emptyResponsibilityDraft(): ResponsibilityDraft {
  return {
    title: '',
    description: '',
    classification: 'general',
    priority: '50',
    requirementLevel: 'advisory',
    expectedOutcomes: '',
    applicableConditions: '',
    referenceIds: [],
  }
}

function ProfessionalResponsibilitiesPanel({
  token,
  selectedTenantId,
  roles,
  canManageGlobal,
}: {
  token: string
  selectedTenantId: string
  roles: WorkSubrole[]
  canManageGlobal: boolean
}) {
  const [scope, setScope] = useState<'tenant' | 'global'>('tenant')
  const [selectedRoleId, setSelectedRoleId] = useState('')
  const [responsibilities, setResponsibilities] = useState<ProfessionalResponsibility[]>([])
  const [references, setReferences] = useState<ReferenceDocument[]>([])
  const [loadedKey, setLoadedKey] = useState('')
  const [refreshKey, setRefreshKey] = useState(0)
  const [saving, setSaving] = useState(false)
  const [error, setError] = useState('')
  const [status, setStatus] = useState('')
  const [editingId, setEditingId] = useState('')
  const [draft, setDraft] = useState<ResponsibilityDraft>(emptyResponsibilityDraft)
  const [historyResponsibilityId, setHistoryResponsibilityId] = useState('')
  const [history, setHistory] = useState<ProfessionalResponsibilityVersion[]>([])
  const [historyLoadedKey, setHistoryLoadedKey] = useState('')

  const availableRoles = roles.filter((role) => scope === 'global'
    ? role.scope === 'global'
    : true)
  const effectiveRoleId = availableRoles.some((role) => role.key === selectedRoleId)
    ? selectedRoleId
    : availableRoles[0]?.key || ''
  const selectedRole = availableRoles.find((role) => role.key === effectiveRoleId)
  const requestKey = `${selectedTenantId}:${scope}:${effectiveRoleId}`
  const responsibilityPath = scope === 'global'
    ? `/api/professional-role-templates/${encodeURIComponent(effectiveRoleId)}/responsibilities`
    : `/api/professional-roles/${encodeURIComponent(effectiveRoleId)}/responsibilities`
  const loading = Boolean(selectedRole && loadedKey !== requestKey && !error)
  const historyRequestKey = `${requestKey}:${historyResponsibilityId}`
  const historyLoading = Boolean(
    historyResponsibilityId
    && loadedKey === requestKey
    && historyLoadedKey !== historyRequestKey
    && !error,
  )

  useEffect(() => {
    if (!selectedRole) return

    let active = true
    const query = '?include_archived=true'
    const referenceRequest = scope === 'global'
      ? Promise.resolve([] as ReferenceDocument[])
      : apiFetch<ReferenceDocument[]>('/api/references?approval_status=approved', {}, token)
    void Promise.all([
      apiFetch<ProfessionalResponsibility[]>(`${responsibilityPath}${query}`, {}, token),
      referenceRequest,
    ])
      .then(([items, approvedReferences]) => {
        if (!active) return
        setResponsibilities(items)
        setReferences(approvedReferences.filter((reference) => (
          reference.subrole === selectedRole.key || reference.subrole === 'all'
        )))
        setLoadedKey(requestKey)
      })
      .catch((cause: unknown) => {
        if (active) setError(cause instanceof Error ? cause.message : 'Unable to load responsibilities')
      })
    return () => {
      active = false
    }
  }, [requestKey, refreshKey, responsibilityPath, scope, selectedRole, token])

  useEffect(() => {
    if (!historyResponsibilityId || loadedKey !== requestKey) {
      return
    }
    let active = true
    void apiFetch<ProfessionalResponsibilityVersion[]>(
      `${responsibilityPath}/${encodeURIComponent(historyResponsibilityId)}/versions`,
      {},
      token,
    )
      .then((items) => {
        if (active) {
          setHistory(items)
          setHistoryLoadedKey(historyRequestKey)
        }
      })
      .catch((cause: unknown) => {
        if (active) setError(cause instanceof Error ? cause.message : 'Unable to load responsibility history')
      })
    return () => {
      active = false
    }
  }, [historyRequestKey, historyResponsibilityId, loadedKey, requestKey, responsibilityPath, token])

  const beginEdit = (responsibility: ProfessionalResponsibility) => {
    setEditingId(responsibility.id)
    setDraft({
      title: responsibility.title,
      description: responsibility.description,
      classification: responsibility.classification,
      priority: String(responsibility.priority),
      requirementLevel: responsibility.requirement_level,
      expectedOutcomes: responsibility.expected_outcomes.join('\n'),
      applicableConditions: responsibility.applicable_conditions.join('\n'),
      referenceIds: responsibility.supporting_references
        .filter((reference) => references.some((candidate) => (
          candidate.id === reference.reference_id && candidate.version === reference.version
        )))
        .map((reference) => reference.reference_id),
    })
    setError('')
    setStatus('')
  }

  const saveResponsibility = async (event: React.FormEvent) => {
    event.preventDefault()
    setError('')
    setStatus('')
    if (!selectedRole) return
    const selectedReferences = references.filter((reference) => draft.referenceIds.includes(reference.id))
    if (selectedReferences.length !== draft.referenceIds.length) {
      setError('One or more selected references are no longer available. Refresh and select approved references again.')
      return
    }
    const payload = {
      title: draft.title.trim(),
      description: draft.description.trim(),
      classification: draft.classification.trim(),
      priority: Number(draft.priority),
      requirement_level: draft.requirementLevel,
      expected_outcomes: draft.expectedOutcomes.split(/\r?\n/).map((value) => value.trim()).filter(Boolean),
      applicable_conditions: draft.applicableConditions.split(/\r?\n/).map((value) => value.trim()).filter(Boolean),
      supporting_references: selectedReferences.map((reference) => ({
        reference_id: reference.id,
        version: reference.version,
      })),
      is_active: editingId
        ? responsibilities.find((responsibility) => responsibility.id === editingId)?.is_active ?? true
        : true,
    }
    setSaving(true)
    try {
      const path = editingId
        ? `${responsibilityPath}/${encodeURIComponent(editingId)}`
        : responsibilityPath
      await apiFetch<ProfessionalResponsibility>(path, {
        method: editingId ? 'PUT' : 'POST',
        body: JSON.stringify(payload),
      }, token)
      setStatus(editingId ? 'Responsibility updated and a new version recorded.' : 'Responsibility created.')
      setEditingId('')
      setDraft(emptyResponsibilityDraft())
      setHistoryResponsibilityId('')
      setLoadedKey('')
      setRefreshKey((current) => current + 1)
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : 'Unable to save responsibility')
    } finally {
      setSaving(false)
    }
  }

  const archiveResponsibility = async (responsibility: ProfessionalResponsibility) => {
    setError('')
    setStatus('')
    setSaving(true)
    try {
      await apiFetch<ProfessionalResponsibility>(
        `${responsibilityPath}/${encodeURIComponent(responsibility.id)}`,
        { method: 'DELETE' },
        token,
      )
      setStatus(`Archived "${responsibility.title}".`)
      if (editingId === responsibility.id) {
        setEditingId('')
        setDraft(emptyResponsibilityDraft())
      }
      setHistoryResponsibilityId('')
      setLoadedKey('')
      setRefreshKey((current) => current + 1)
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : 'Unable to archive responsibility')
    } finally {
      setSaving(false)
    }
  }

  const showHistory = (responsibilityId: string) => {
    setHistoryResponsibilityId((current) => current === responsibilityId ? '' : responsibilityId)
    setError('')
  }

  const visibleResponsibilities = loadedKey === requestKey
    ? [...responsibilities].sort((a, b) => b.priority - a.priority || a.title.localeCompare(b.title))
    : []

  return (
    <Card>
      <CardHeader>
        <CardTitle>Professional responsibilities</CardTitle>
        {canManageGlobal && (
          <label>
            <span>Configuration scope</span>
            <select className="text-input" value={scope} onChange={(event) => {
              setScope(event.target.value === 'global' ? 'global' : 'tenant')
              setSelectedRoleId('')
              setLoadedKey('')
              setEditingId('')
              setDraft(emptyResponsibilityDraft())
              setHistoryResponsibilityId('')
              setError('')
              setStatus('')
            }}>
              <option value="tenant">Selected tenant configuration</option>
              <option value="global">Global responsibility templates</option>
            </select>
          </label>
        )}
      </CardHeader>
      <CardContent>
        {availableRoles.length > 0 ? (
          <label>
            <span>Professional role</span>
            <select className="text-input" value={effectiveRoleId} onChange={(event) => {
              setSelectedRoleId(event.target.value)
              setLoadedKey('')
              setEditingId('')
              setDraft(emptyResponsibilityDraft())
              setHistoryResponsibilityId('')
              setError('')
              setStatus('')
            }}>
              {availableRoles.map((role) => (
                <option key={role.key} value={role.key}>
                  {role.label}{scope === 'global' ? ' — global template' : role.scope === 'global' ? ' — tenant copy' : ' — tenant role'}
                </option>
              ))}
            </select>
          </label>
        ) : (
          <p>{scope === 'global' ? 'No active global professional role templates are available.' : 'No professional roles are configured for this tenant.'}</p>
        )}
        {error && <div className="error-box" role="alert">{error}</div>}
        {status && <div className="success-box" role="status">{status}</div>}
        {loading && <p role="status">Loading responsibilities and approved references...</p>}
        {!loading && selectedRole && loadedKey === requestKey && (
          <>
            <div className="submission-actions">
              <Button type="button" onClick={() => {
                setEditingId('')
                setDraft(emptyResponsibilityDraft())
                setError('')
                setStatus('')
              }}>Add responsibility</Button>
            </div>
            {visibleResponsibilities.length === 0 ? (
              <p>No responsibilities are configured for this role yet.</p>
            ) : (
              <ul className="submission-list">
                {visibleResponsibilities.map((responsibility) => (
                  <li key={responsibility.id}>
                    <div>
                      <strong>{responsibility.title}</strong>
                      <p>
                        v{responsibility.version} · {responsibility.classification} · Priority {responsibility.priority} · {responsibility.requirement_level}
                        {responsibility.is_active ? ' · Active' : ' · Archived'}
                      </p>
                      {responsibility.description && <p>{responsibility.description}</p>}
                      {responsibility.expected_outcomes.length > 0 && (
                        <p>Expected outcomes: {responsibility.expected_outcomes.join('; ')}</p>
                      )}
                      {responsibility.applicable_conditions.length > 0 && (
                        <p>Conditions: {responsibility.applicable_conditions.join('; ')}</p>
                      )}
                      {responsibility.supporting_references.length > 0 && (
                        <p>Approved references: {responsibility.supporting_references.map((reference) => `${reference.title} v${reference.version}`).join(', ')}</p>
                      )}
                      {responsibility.source_template_responsibility_id && (
                        <p className="muted-copy">Independent tenant copy of a global responsibility template.</p>
                      )}
                    </div>
                    <div className="submission-actions">
                      <Button type="button" size="sm" variant="outline" onClick={() => beginEdit(responsibility)}>Edit</Button>
                      <Button type="button" size="sm" variant="outline" onClick={() => showHistory(responsibility.id)}>
                        {historyResponsibilityId === responsibility.id ? 'Hide history' : 'Version history'}
                      </Button>
                      {responsibility.is_active && (
                        <Button type="button" size="sm" variant="ghost" disabled={saving} onClick={() => void archiveResponsibility(responsibility)}>
                          Archive
                        </Button>
                      )}
                    </div>
                  </li>
                ))}
              </ul>
            )}
            {historyResponsibilityId && (
              <section aria-label="Responsibility version history">
                <h3>Version history</h3>
                {historyLoading && <p role="status">Loading version history...</p>}
                {historyLoadedKey === `${requestKey}:${historyResponsibilityId}` && history.length === 0 && (
                  <p>No version history is available.</p>
                )}
                {historyLoadedKey === `${requestKey}:${historyResponsibilityId}` && history.length > 0 && (
                  <ol className="submission-list">
                    {history.map((version) => (
                      <li key={version.version}>
                        <div>
                          <strong>Version {version.version}{version.is_active ? ' · Active' : ' · Archived'}</strong>
                          <p>{version.title} · {version.classification} · Priority {version.priority} · {version.requirement_level}</p>
                          {version.description && <p>{version.description}</p>}
                          {version.supporting_references.length > 0 && (
                            <p>References: {version.supporting_references.map((reference) => `${reference.title} v${reference.version}`).join(', ')}</p>
                          )}
                        </div>
                      </li>
                    ))}
                  </ol>
                )}
              </section>
            )}
            <form onSubmit={saveResponsibility} className="form-stack">
              <h3>{editingId ? 'Edit responsibility' : 'Create responsibility'}</h3>
              <label>
                <span>Title</span>
                <Input value={draft.title} onChange={(event) => setDraft((current) => ({ ...current, title: event.target.value }))} required maxLength={160} />
              </label>
              <label>
                <span>Description</span>
                <textarea className="text-area" rows={3} value={draft.description} onChange={(event) => setDraft((current) => ({ ...current, description: event.target.value }))} maxLength={5000} />
              </label>
              <div className="form-grid">
                <label>
                  <span>Classification</span>
                  <Input value={draft.classification} onChange={(event) => setDraft((current) => ({ ...current, classification: event.target.value }))} required maxLength={80} />
                </label>
                <label>
                  <span>Priority (0–100)</span>
                  <Input type="number" value={draft.priority} onChange={(event) => setDraft((current) => ({ ...current, priority: event.target.value }))} min={0} max={100} required />
                </label>
                <label>
                  <span>Behavior</span>
                  <select className="text-input" value={draft.requirementLevel} onChange={(event) => setDraft((current) => ({ ...current, requirementLevel: event.target.value === 'mandatory' ? 'mandatory' : 'advisory' }))}>
                    <option value="mandatory">Mandatory evaluation guidance</option>
                    <option value="advisory">Advisory guidance</option>
                  </select>
                </label>
              </div>
              <label>
                <span>Expected outcomes (one per line)</span>
                <textarea className="text-area" rows={3} value={draft.expectedOutcomes} onChange={(event) => setDraft((current) => ({ ...current, expectedOutcomes: event.target.value }))} />
              </label>
              <label>
                <span>Applicable conditions (one per line)</span>
                <textarea className="text-area" rows={3} value={draft.applicableConditions} onChange={(event) => setDraft((current) => ({ ...current, applicableConditions: event.target.value }))} />
              </label>
              {scope === 'tenant' && (
                <fieldset className="form-stack">
                  <legend>Approved supporting references</legend>
                  {references.length === 0 ? (
                    <p>No approved references are available for this role in the selected tenant.</p>
                  ) : references.map((reference) => (
                    <label className="reference-subrole-option" key={reference.id}>
                      <input
                        type="checkbox"
                        checked={draft.referenceIds.includes(reference.id)}
                        onChange={(event) => setDraft((current) => ({
                          ...current,
                          referenceIds: event.target.checked
                            ? [...current.referenceIds, reference.id]
                            : current.referenceIds.filter((referenceId) => referenceId !== reference.id),
                        }))}
                      />
                      <span>{reference.title} · v{reference.version}</span>
                    </label>
                  ))}
                </fieldset>
              )}
              <div className="submission-actions">
                <Button type="submit" disabled={saving}>
                  {saving ? 'Saving...' : editingId ? 'Save new version' : 'Create responsibility'}
                </Button>
                {editingId && (
                  <Button type="button" variant="ghost" onClick={() => {
                    setEditingId('')
                    setDraft(emptyResponsibilityDraft())
                  }}>Cancel editing</Button>
                )}
              </div>
            </form>
          </>
        )}
      </CardContent>
    </Card>
  )
}

function SystemAccessPage({
  token,
  onRoleChange,
}: {
  token: string
  onRoleChange: (memberId: number) => void
}) {
  const [users, setUsers] = useState<ManagedUser[] | null>(null)
  const [roleAssignments, setRoleAssignments] = useState<Record<number, AccountRole>>({})
  const [roleSavingId, setRoleSavingId] = useState<number | null>(null)
  const [error, setError] = useState('')
  const [status, setStatus] = useState('')

  useEffect(() => {
    let active = true
    void apiFetch<ManagedUser[]>('/api/users', {}, token)
      .then((members) => {
        if (active) setUsers(members)
      })
      .catch((cause: unknown) => {
        if (active) setError(cause instanceof Error ? cause.message : 'Unable to load users')
      })
    return () => {
      active = false
    }
  }, [token])

  const saveRole = async (member: ManagedUser) => {
    setError('')
    setStatus('')
    setRoleSavingId(member.id)
    try {
      const updated = await apiFetch<ManagedUser>(`/api/users/${member.id}/role`, {
        method: 'PUT',
        body: JSON.stringify({ role: roleAssignments[member.id] || member.role }),
      }, token)
      setUsers((current) => current?.map((item) => item.id === updated.id ? updated : item) ?? null)
      setRoleAssignments((current) => ({ ...current, [updated.id]: updated.role }))
      setStatus(`Saved account role for ${member.username}.`)
      onRoleChange(member.id)
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : 'Unable to save account role')
    } finally {
      setRoleSavingId(null)
    }
  }

  return (
    <main className="content-panel full-width">
      <Card>
        <CardHeader><CardTitle>Tenant member account roles</CardTitle></CardHeader>
        <CardContent>
          {error && <div className="error-box" role="alert">{error}</div>}
          {status && <div className="success-box" role="status">{status}</div>}
          {users === null && !error && <p role="status">Loading tenant members...</p>}
          {users?.length === 0 && <p>No tenant members are available.</p>}
          {users && users.length > 0 && (
            <ul className="submission-list">
              {users.map((member) => (
                <li key={member.id}>
                  <div><strong>{member.username}</strong><p>{member.email}</p></div>
                  <div className="submission-actions">
                    <label className="report-date">
                      <span>Account role</span>
                      <select
                        className="select-input"
                        value={roleAssignments[member.id] || member.role}
                        disabled={roleSavingId === member.id}
                        onChange={(event) => {
                          const selected = ACCOUNT_ROLE_OPTIONS.find((option) => option.key === event.target.value)
                          if (selected) {
                            setRoleAssignments((current) => ({
                              ...current,
                              [member.id]: selected.key,
                            }))
                          }
                        }}
                      >
                        {ACCOUNT_ROLE_OPTIONS.map((option) => (
                          <option key={option.key} value={option.key}>{option.label}</option>
                        ))}
                      </select>
                    </label>
                    <Button size="sm" onClick={() => void saveRole(member)} disabled={roleSavingId !== null || (roleAssignments[member.id] || member.role) === member.role}>
                      {roleSavingId === member.id ? 'Saving role...' : 'Save account role'}
                    </Button>
                  </div>
                </li>
              ))}
            </ul>
          )}
        </CardContent>
      </Card>
    </main>
  )
}

function UserSubrolesPage({
  token,
  selectedTenantId,
  canManageGlobal,
}: {
  token: string
  selectedTenantId: string
  canManageGlobal: boolean
}) {
  const [users, setUsers] = useState<ManagedUser[]>([])
  const [subroles, setSubroles] = useState<WorkSubrole[]>([])
  const [professionalRoles, setProfessionalRoles] = useState<WorkSubrole[]>([])
  const [assignments, setAssignments] = useState<Record<number, string[]>>({})
  const [roleName, setRoleName] = useState('')
  const [roleDescription, setRoleDescription] = useState('')
  const [editingProfessionalRoleId, setEditingProfessionalRoleId] = useState('')
  const [professionalRoleEditMode, setProfessionalRoleEditMode] = useState<'tenant' | 'global' | ''>('')
  const [roleEnabled, setRoleEnabled] = useState(true)
  const [savingId, setSavingId] = useState<number | null>(null)
  const [professionalRoleSaving, setProfessionalRoleSaving] = useState(false)
  const [error, setError] = useState('')
  const [status, setStatus] = useState('')

  useEffect(() => {
    let active = true
    void Promise.all([
      apiFetch<ManagedUser[]>('/api/users', {}, token),
      apiFetch<WorkSubrole[]>('/api/subroles', {}, token),
      apiFetch<WorkSubrole[]>('/api/professional-roles', {}, token),
    ])
      .then(([members, roleOptions, configuredRoles]) => {
        if (active) {
          setUsers(members)
          setSubroles(roleOptions)
          setProfessionalRoles(configuredRoles)
          setAssignments(Object.fromEntries(members.map((member) => [member.id, member.subroles.filter((key) => key !== 'unassigned')])))
        }
      })
      .catch((cause: unknown) => {
        if (active) setError(cause instanceof Error ? cause.message : 'Unable to load users')
      })
    return () => {
      active = false
    }
  }, [selectedTenantId, token])

  const reloadProfessionalRoles = async () => {
    const [configuredRoles, activeRoles] = await Promise.all([
      apiFetch<WorkSubrole[]>('/api/professional-roles', {}, token),
      apiFetch<WorkSubrole[]>('/api/subroles', {}, token),
    ])
    setProfessionalRoles(configuredRoles)
    setSubroles(activeRoles)
  }

  const clearProfessionalRoleForm = () => {
    setEditingProfessionalRoleId('')
    setProfessionalRoleEditMode('')
    setRoleName('')
    setRoleDescription('')
    setRoleEnabled(true)
  }

  const editProfessionalRole = (role: WorkSubrole, mode: 'tenant' | 'global' = 'tenant') => {
    setEditingProfessionalRoleId(role.key)
    setProfessionalRoleEditMode(mode)
    setRoleName(role.label)
    setRoleDescription(role.description || '')
    setRoleEnabled(role.is_enabled !== false)
  }

  const saveProfessionalRole = async (event: React.FormEvent) => {
    event.preventDefault()
    setError('')
    setStatus('')
    setProfessionalRoleSaving(true)
    try {
      const selectedRole = professionalRoles.find((role) => role.key === editingProfessionalRoleId)
      const payload = selectedRole?.scope === 'global' && professionalRoleEditMode === 'global'
        ? { name: roleName, description: roleDescription }
        : selectedRole?.scope === 'global'
          ? { is_enabled: roleEnabled }
          : { name: roleName, description: roleDescription }
      const path = selectedRole
        ? selectedRole.scope === 'global' && professionalRoleEditMode === 'global'
          ? `/api/professional-role-templates/${selectedRole.key}`
          : `/api/professional-roles/${selectedRole.key}`
        : '/api/professional-roles'
      await apiFetch(path, {
        method: selectedRole ? 'PUT' : 'POST',
        body: JSON.stringify(payload),
      }, token)
      await reloadProfessionalRoles()
      setStatus(selectedRole
        ? professionalRoleEditMode === 'global' ? `Saved global template ${selectedRole.label}.` : `Saved ${selectedRole.label}.`
        : `Created ${roleName}.`)
      clearProfessionalRoleForm()
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : 'Unable to save professional role')
    } finally {
      setProfessionalRoleSaving(false)
    }
  }

  const createGlobalProfessionalRole = async () => {
    setError('')
    setStatus('')
    if (!roleName.trim()) {
      setError('Enter a role name before creating the global template.')
      return
    }
    setProfessionalRoleSaving(true)
    try {
      await apiFetch('/api/professional-role-templates', {
        method: 'POST',
        body: JSON.stringify({
          name: roleName,
          description: roleDescription,
        }),
      }, token)
      await reloadProfessionalRoles()
      setStatus(`Created global template ${roleName}.`)
      clearProfessionalRoleForm()
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : 'Unable to create global role template')
    } finally {
      setProfessionalRoleSaving(false)
    }
  }

  const archiveProfessionalRole = async (role: WorkSubrole, archiveGlobal = false) => {
    setError('')
    setStatus('')
    setProfessionalRoleSaving(true)
    try {
      const path = role.scope === 'global' && archiveGlobal && canManageGlobal
        ? `/api/professional-role-templates/${role.key}`
        : `/api/professional-roles/${role.key}`
      await apiFetch(path, { method: 'DELETE' }, token)
      await reloadProfessionalRoles()
      if (editingProfessionalRoleId === role.key) clearProfessionalRoleForm()
      setStatus(role.scope === 'global' && !archiveGlobal
        ? `${role.label} was disabled for this tenant.`
        : `Archived ${role.label}.`)
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : 'Unable to archive professional role')
    } finally {
      setProfessionalRoleSaving(false)
    }
  }

  const save = async (member: ManagedUser) => {
    setError('')
    setStatus('')
    setSavingId(member.id)
    try {
      const selected = assignments[member.id] || []
      const updated = await apiFetch<ManagedUser>(`/api/users/${member.id}/subroles`, {
        method: 'PUT',
        body: JSON.stringify({ subroles: selected.length > 0 ? selected : ['unassigned'] }),
      }, token)
      setUsers((current) => current.map((item) => item.id === updated.id ? updated : item))
      setStatus(`Saved subroles for ${member.username}.`)
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : 'Unable to save subroles')
    } finally {
      setSavingId(null)
    }
  }

  return (
    <main className="content-panel full-width">
      <Card>
        <CardContent className="pt-6">
          {professionalRoles.length === 0 ? <p>No professional roles are configured.</p> : (
            <ul className="submission-list">
              {professionalRoles.map((role) => (
                <li key={role.key}>
                  <div>
                    <strong>{role.label}</strong>
                    <p>{role.scope === 'global' ? 'Global template' : 'Tenant role'} · {role.is_enabled === false ? 'Disabled for this tenant' : 'Enabled'}{role.description ? ` · ${role.description}` : ''}</p>
                  </div>
                  <div className="submission-actions">
                    <Button size="sm" variant="outline" onClick={() => editProfessionalRole(role, 'tenant')}>Configure for tenant</Button>
                    {role.scope === 'global' && canManageGlobal && (
                      <>
                        <Button size="sm" variant="outline" onClick={() => editProfessionalRole(role, 'global')}>Edit global template</Button>
                        <Button size="sm" variant="ghost" disabled={professionalRoleSaving} onClick={() => void archiveProfessionalRole(role, true)}>Archive globally</Button>
                      </>
                    )}
                    {role.scope === 'global' && (
                      <Button size="sm" variant="ghost" disabled={professionalRoleSaving} onClick={() => void archiveProfessionalRole(role)}>
                        Disable for tenant
                      </Button>
                    )}
                    {role.scope === 'tenant' && (
                      <Button size="sm" variant="ghost" disabled={professionalRoleSaving} onClick={() => void archiveProfessionalRole(role)}>Archive</Button>
                    )}
                  </div>
                </li>
              ))}
            </ul>
          )}
          <form onSubmit={saveProfessionalRole} className="form-stack">
            <h3>{editingProfessionalRoleId ? 'Edit professional role' : 'Create tenant professional role'}</h3>
            <label>
              <span>Role name</span>
              <Input value={roleName} onChange={(event) => setRoleName(event.target.value)} required maxLength={120} disabled={professionalRoleEditMode === 'tenant' && professionalRoles.find((role) => role.key === editingProfessionalRoleId)?.scope === 'global'} />
            </label>
            <label>
              <span>Description</span>
              <Input value={roleDescription} onChange={(event) => setRoleDescription(event.target.value)} maxLength={2000} disabled={professionalRoleEditMode === 'tenant' && professionalRoles.find((role) => role.key === editingProfessionalRoleId)?.scope === 'global'} />
            </label>
            {professionalRoleEditMode === 'tenant' && professionalRoles.find((role) => role.key === editingProfessionalRoleId)?.scope === 'global' && (
              <label className="reference-subrole-option">
                <input type="checkbox" checked={roleEnabled} onChange={(event) => setRoleEnabled(event.target.checked)} />
                <span>Enable this template for the selected tenant</span>
              </label>
            )}
            <div className="submission-actions">
              <Button type="submit" disabled={professionalRoleSaving}>
                {professionalRoleSaving ? 'Saving...' : editingProfessionalRoleId ? 'Save role configuration' : 'Create tenant role'}
              </Button>
              {!editingProfessionalRoleId && canManageGlobal && (
                <Button type="button" variant="outline" disabled={professionalRoleSaving} onClick={() => void createGlobalProfessionalRole()}>
                  Create global template
                </Button>
              )}
              {editingProfessionalRoleId && (
                <Button type="button" variant="ghost" disabled={professionalRoleSaving} onClick={clearProfessionalRoleForm}>Cancel editing</Button>
              )}
            </div>
          </form>
        </CardContent>
      </Card>
      <ProfessionalResponsibilitiesPanel
        key={selectedTenantId}
        token={token}
        selectedTenantId={selectedTenantId}
        roles={professionalRoles}
        canManageGlobal={canManageGlobal}
      />
      <Card>
        <CardHeader><CardTitle>User professional-role assignments</CardTitle></CardHeader>
        <CardContent>
          {error && <div className="error-box" role="alert">{error}</div>}
          {status && <div className="success-box">{status}</div>}
          {users.length === 0 ? <p>No tenant members are available.</p> : (
            <ul className="submission-list">
              {users.map((member) => (
                <li key={member.id}>
                  <div>
                    <strong>{member.username}</strong>
                    <p>{member.email} · Account role: {ACCOUNT_ROLE_OPTIONS.find((option) => option.key === member.role)?.label || member.role}</p>
                    {member.role === 'user' ? (
                      <fieldset className="subrole-assignment-picker">
                        <legend>Assigned professional roles (select one or more)</legend>
                        <div className="subrole-assignment-options">
                          {subroles.map((item) => (
                            <label key={item.key} className="subrole-assignment-option">
                              <input
                                type="checkbox"
                                checked={(assignments[member.id] || []).includes(item.key)}
                                disabled={savingId === member.id}
                                onChange={() => {
                                  setAssignments((current) => {
                                    const selected = current[member.id] || []
                                    const next = selected.includes(item.key)
                                      ? selected.filter((key) => key !== item.key)
                                      : [...selected, item.key]
                                    return { ...current, [member.id]: next }
                                  })
                                }}
                              />
                              <span>{item.label}</span>
                            </label>
                          ))}
                        </div>
                        <small className="field-hint">Click checkboxes to select or clear roles, then choose Save assignment. No selections means Unassigned.</small>
                      </fieldset>
                    ) : (
                      <p className="muted-copy">Work subrole assignment is available for User accounts.</p>
                    )}
                  </div>
                  {member.role === 'user' && <div className="submission-actions">
                    <Button size="sm" onClick={() => void save(member)} disabled={savingId === member.id}>
                      {savingId === member.id ? 'Saving...' : 'Save subroles'}
                    </Button>
                  </div>}
                </li>
              ))}
            </ul>
          )}
        </CardContent>
      </Card>
    </main>
  )
}

type RubricCriterion = { key: string; name: string; guidance: string }
type RubricSummaryEntry = {
  kind: 'general-text' | 'general-image' | 'copywriting'
  subrole: string
  version: string
  criteria: RubricCriterion[]
}

function RubricPage({ token, selectedTenantId }: { token: string; selectedTenantId: string }) {
  const [subroles, setSubroles] = useState<WorkSubrole[]>([])
  const [subrole, setSubrole] = useState('')
  const [workType, setWorkType] = useState<'text' | 'image'>('text')
  const [version, setVersion] = useState('')
  const [activeVersion, setActiveVersion] = useState('')
  const [activeSubrole, setActiveSubrole] = useState('all')
  const [criteria, setCriteria] = useState<RubricCriterion[]>([])
  const [rubricSummary, setRubricSummary] = useState<RubricSummaryEntry[]>([])
  const [error, setError] = useState('')
  const [status, setStatus] = useState('')

  useEffect(() => {
    void apiFetch<WorkSubrole[]>('/api/subroles', {}, token)
      .then((roles) => {
        setSubroles(roles)
        setSubrole((current) => roles.some((role) => role.key === current) ? current : roles[0]?.key || '')
      })
      .catch((cause: unknown) => setError(cause instanceof Error ? cause.message : 'Unable to load subroles'))
  }, [token])

  useEffect(() => {
    let active = true
    const loadSummary = async () => {
      const requests: Array<Promise<RubricSummaryEntry | null>> = []
      const readRubric = <T,>(path: string) => apiFetch<T>(path, {}, token).catch((cause: unknown) => {
        if (cause instanceof Error && cause.message === 'No active rubric is configured for this subrole') {
          return null
        }
        throw cause
      })

      for (const role of subroles) {
        const key = role.key
        requests.push(
          readRubric<{ version: string; subrole: string; criteria: RubricCriterion[] }>(`/api/rubric?work_type=text&subrole=${encodeURIComponent(key)}`)
            .then((rubric): RubricSummaryEntry | null => rubric ? ({
              kind: 'general-text',
              subrole: rubric.subrole || key,
              version: rubric.version,
              criteria: rubric.criteria,
            }) : null),
        )
        requests.push(
          readRubric<{ version: string; subrole: string; criteria: RubricCriterion[] }>(`/api/rubric?work_type=image&subrole=${encodeURIComponent(key)}`)
            .then((rubric): RubricSummaryEntry | null => rubric ? ({
              kind: 'general-image',
              subrole: rubric.subrole || key,
              version: rubric.version,
              criteria: rubric.criteria,
            }) : null),
        )

        if (role.evaluator === 'copywriting') {
          requests.push(
            apiFetch<{ version: string; subrole: string; criteria: RubricCriterion[] }>(`/api/copywriting/rubric?subrole=${encodeURIComponent(role.key)}`, {}, token)
              .then((rubric): RubricSummaryEntry | null => ({
                kind: 'copywriting',
                subrole: rubric.subrole || role.key,
                version: rubric.version,
                criteria: rubric.criteria,
              })),
          )
        }
      }

      const entries = await Promise.all(requests)
      if (active) {
        setRubricSummary(entries.filter((entry): entry is RubricSummaryEntry => Boolean(entry)))
      }
    }

    void loadSummary().catch((cause: unknown) => {
      if (active) setError(cause instanceof Error ? cause.message : 'Unable to load rubric summary')
    })
    return () => {
      active = false
    }
  }, [selectedTenantId, subroles, token])

  useEffect(() => {
    let active = true
    void apiFetch<{ version: string; subrole: string; criteria: RubricCriterion[] }>(
      `/api/rubric?work_type=${workType}&subrole=${subrole}`,
      {},
      token,
    )
      .then((rubric) => {
        if (active) {
          setActiveVersion(rubric.version)
          setActiveSubrole(rubric.subrole)
          setVersion('')
          setCriteria(rubric.criteria)
          setError('')
          setStatus('')
        }
      })
      .catch((cause: unknown) => {
        if (!active) return
        if (cause instanceof Error && cause.message === 'No active rubric is configured for this subrole') {
          setActiveVersion('')
          setActiveSubrole(subrole)
          setVersion('')
          setCriteria([])
          setError('')
          setStatus(`No ${subroleLabel(subrole, subroles)} ${workType} rubric exists yet. Create one below; this role will not inherit another role's rubric.`)
          return
        }
        setError(cause instanceof Error ? cause.message : 'Unable to load rubric')
      })
    return () => {
      active = false
    }
  }, [selectedTenantId, subrole, subroles, token, workType])

  const updateCriterion = (index: number, field: keyof RubricCriterion, value: string) => {
    setCriteria((current) => current.map((criterion, currentIndex) =>
      currentIndex === index ? { ...criterion, [field]: value } : criterion))
  }

  const save = async (event: React.FormEvent) => {
    event.preventDefault()
    setError('')
    setStatus('')
    try {
      const rubric = await apiFetch<{ version: string; subrole: string; criteria: RubricCriterion[] }>('/api/rubric/versions', {
        method: 'POST',
        body: JSON.stringify({ version: version.trim(), work_type: workType, subrole, criteria }),
      }, token)
      setActiveVersion(rubric.version)
      setActiveSubrole(rubric.subrole)
      setVersion('')
      setCriteria(rubric.criteria)
      setRubricSummary((current) => [
        ...current.filter((item) => item.kind !== `general-${workType}` || item.subrole !== rubric.subrole),
        {
          kind: workType === 'text' ? 'general-text' : 'general-image',
          subrole: rubric.subrole,
          version: rubric.version,
          criteria: rubric.criteria,
        },
      ])
      setStatus(`${subroleLabel(subrole, subroles)} ${workType} rubric ${rubricVersionLabel(rubric.version)} is active.`)
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : 'Unable to save rubric')
    }
  }

  const summaryRows = [...rubricSummary].sort((left, right) => {
    if (left.subrole === right.subrole) return left.kind.localeCompare(right.kind)
    return left.subrole.localeCompare(right.subrole)
  })

  return (
    <main className="content-panel full-width">
      <Card>
        <CardContent className="pt-6">
          <div className="form-stack">
            <label>
              <span>User subrole</span>
              <select value={subrole} onChange={(event) => { setError(''); setStatus(''); setSubrole(event.target.value) }} className="select-input">
                {subroles.map((item) => <option key={item.key} value={item.key}>{item.label}</option>)}
              </select>
            </label>
            <label>
              <span>Work type</span>
              <select value={workType} onChange={(event) => { setError(''); setStatus(''); setWorkType(event.target.value as 'text' | 'image') }} className="select-input">
                <option value="text">Text</option>
                <option value="image">Image</option>
              </select>
            </label>
          </div>
          <p>Current active version: <strong>{activeVersion ? rubricVersionLabel(activeVersion) : 'None configured'}</strong> · {activeSubrole === 'all' ? 'shared baseline' : subroleLabel(activeSubrole, subroles)}</p>
          {summaryRows.length > 0 && (
            <section className="form-stack">
              <h3>All active rubrics</h3>
              <ul className="submission-list">
                {summaryRows.map((item) => (
                  <li key={`${item.kind}-${item.subrole}`}>
                    <div>
                      <strong>{item.kind === 'copywriting' ? 'Copywriting' : item.kind === 'general-text' ? 'General text' : 'General image'}</strong>
                      <p>
                        {item.subrole === 'all' ? 'Shared baseline' : subroleLabel(item.subrole, subroles)}
                        {' · '}v{rubricVersionLabel(item.version)}
                        {' · '}{item.criteria.length} criteria
                      </p>
                    </div>
                    <div className="submission-actions">
                      <small>{item.criteria.map((criterion) => criterion.name).join(', ') || 'No criteria'}</small>
                    </div>
                  </li>
                ))}
              </ul>
            </section>
          )}
          {error && <div className="error-box" role="alert">{error}</div>}
          {status && <div className="success-box">{status}</div>}
          <form onSubmit={save} className="form-stack">
            <label><span>New rubric version</span><Input value={version} onChange={(event) => setVersion(event.target.value)} required maxLength={50} /></label>
            {criteria.map((criterion, index) => (
              <div className="rubric-criterion" key={`${index}-${criterion.key}`}>
                <label><span>Criterion key</span><Input value={criterion.key} onChange={(event) => updateCriterion(index, 'key', event.target.value)} required pattern={'[a-z0-9][a-z0-9_\\x2d]+'} /></label>
                <label><span>Name</span><Input value={criterion.name} onChange={(event) => updateCriterion(index, 'name', event.target.value)} required maxLength={100} /></label>
                <label><span>Guidance</span><textarea className="text-area" rows={2} value={criterion.guidance} onChange={(event) => updateCriterion(index, 'guidance', event.target.value)} required maxLength={500} /></label>
                <Button type="button" size="sm" variant="ghost" onClick={() => setCriteria((current) => current.filter((_, currentIndex) => currentIndex !== index))}>Remove criterion</Button>
              </div>
            ))}
            <div className="button-row">
              <Button type="button" variant="outline" disabled={criteria.length >= 12} onClick={() => setCriteria((current) => [...current, { key: '', name: '', guidance: '' }])}>Add criterion</Button>
              <Button disabled={criteria.length === 0}>Save new version</Button>
            </div>
          </form>
        </CardContent>
      </Card>
    </main>
  )
}

type PageContext = {
  token: string
  user: User
  selectedTenantId: string
  selectedReferenceSubroles: string[] | null
  integrationApi: <T>(path: string, options?: RequestInit) => Promise<T>
  onRoleChange: (memberId: number) => void
}

type AppRoute = {
  path: string
  label?: string
  render: (context: PageContext) => React.ReactNode
}

function canAccess(role: string, minimumRole: AccountRole) {
  return minimumRole === 'user' || role === 'mekanic' || (minimumRole === 'admin' && role === 'admin')
}

const APP_ROUTE_GROUPS: { role: AccountRole; routes: AppRoute[] }[] = [
  {
    role: 'user',
    routes: [
      { path: '/dashboard', label: 'Dashboard', render: (props) => <DashboardPage {...props} /> },
      { path: '/submit', label: 'Submit work', render: (props) => <SubmitWorkPage key={props.selectedTenantId} {...props} /> },
      { path: '/history', label: 'History', render: (props) => <HistoryPage {...props} /> },
      { path: '/reports', label: 'Daily reports', render: (props) => <DailyReportsPage {...props} /> },
      { path: '/monthly-reports', label: 'Monthly reports', render: (props) => <MonthlyReportsPage {...props} /> },
      {
        path: '/workflow-discovery-notice', label: 'Discovery notice',
        render: ({ selectedTenantId, integrationApi }) => <WorkflowNoticePage key={selectedTenantId} request={integrationApi} />,
      },
      {
        path: '/learning', label: 'Feedback and learning',
        render: ({ selectedTenantId, integrationApi, user }) => (
          <LearningPage key={selectedTenantId} request={integrationApi} administrator={canAccess(user.role, 'admin')} />
        ),
      },
      { path: '/copywriting', render: (props) => <CopywritingPilotPage {...props} /> },
      { path: '/copywriting/submissions/:submissionId', render: (props) => <CopywritingPilotPage {...props} /> },
      { path: '/submissions/:submissionId', render: (props) => <ReviewPage {...props} /> },
    ],
  },
  {
    role: 'admin',
    routes: [
      { path: '/onboarding', label: 'Company onboarding', render: (props) => <OnboardingPage {...props} /> },
      { path: '/task-definitions', label: 'Task definitions', render: (props) => <TaskDefinitionsPage {...props} /> },
      {
        path: '/users', label: 'User subroles',
        render: ({ token, selectedTenantId, user }) => (
          <UserSubrolesPage key={selectedTenantId} token={token} selectedTenantId={selectedTenantId} canManageGlobal={canAccess(user.role, 'mekanic')} />
        ),
      },
      {
        path: '/external-applications', label: 'External applications',
        render: ({ selectedTenantId, integrationApi }) => <ExternalApplicationsPage key={selectedTenantId} request={integrationApi} />,
      },
      {
        path: '/workflow-discovery', label: 'Workflow evidence',
        render: ({ selectedTenantId, integrationApi }) => <WorkflowDiscoveryPage key={selectedTenantId} request={integrationApi} />,
      },
      { path: '/rubric', label: 'Rubric settings', render: (props) => <RubricPage {...props} /> },
      {
        path: '/references', label: 'Reference library',
        render: ({ selectedReferenceSubroles, ...props }) => <ReferencesPage selectedSubroles={selectedReferenceSubroles} {...props} />,
      },
    ],
  },
  {
    role: 'mekanic',
    routes: [
      {
        path: '/company-provisioning', label: 'Company provisioning',
        render: ({ token }) => <CompanyProvisioningPage token={token} />,
      },
      {
        path: '/system-access', label: 'System access',
        render: ({ token, selectedTenantId, onRoleChange }) => <SystemAccessPage key={selectedTenantId} token={token} onRoleChange={onRoleChange} />,
      },
    ],
  },
]

function App() {
  const { token, setToken } = useAuthToken()
  const integrationApi = useCallback(<T,>(path: string, options?: RequestInit) => apiFetch<T>(path, options, token), [token])
  const [user, setUser] = useState<User | null>(null)
  const [authorizedTenantId, setAuthorizedTenantId] = useState<string | null>(null)
  const [roleRevision, setRoleRevision] = useState(0)
  const [selectedReferenceSubroles, setSelectedReferenceSubroles] = useState<string[] | null>(null)
  const [selectedTenantId, setSelectedTenantId] = useState(
    () => localStorage.getItem('kalai_tenant_id') || '',
  )
  const activeUser = authorizedTenantId === selectedTenantId ? user : null
  useEffect(() => {
    if (selectedTenantId) localStorage.setItem('kalai_tenant_id', selectedTenantId)
    else localStorage.removeItem('kalai_tenant_id')
  }, [selectedTenantId])

  useEffect(() => {
    if (!token) return
    let active = true
    void apiFetch<User>('/api/me', {}, token)
      .then((data) => {
        if (active) {
          setUser(data)
          setAuthorizedTenantId(selectedTenantId)
        }
      })
      .catch(() => {
        if (active) {
          if (selectedTenantId) {
            localStorage.removeItem('kalai_tenant_id')
            setSelectedTenantId('')
          } else {
            setToken('')
            setUser(null)
          }
        }
      })
    return () => {
      active = false
    }
  }, [token, selectedTenantId, roleRevision, setToken])

  const handleLogin = (newToken: string, newUser: User) => {
    setToken(newToken)
    setUser(newUser)
    const tenantId = String(newUser.tenant_id)
    setAuthorizedTenantId(tenantId)
    if (tenantId) localStorage.setItem('kalai_tenant_id', tenantId)
    else localStorage.removeItem('kalai_tenant_id')
    setSelectedTenantId(tenantId)
  }

  const handleTenantChange = (tenantId: string) => {
    localStorage.setItem('kalai_tenant_id', tenantId)
    setSelectedTenantId(tenantId)
  }

  const refreshOwnRole = (memberId: number) => {
    if (memberId === activeUser?.id) {
      setAuthorizedTenantId(null)
      setRoleRevision((revision) => revision + 1)
    }
  }

  const handleLogout = async () => {
    try {
      await apiFetch('/api/auth/logout', { method: 'POST' }, token)
      setToken('')
      setUser(null)
      setSelectedTenantId('')
    } catch (error) {
      window.alert(error instanceof Error ? error.message : 'Unable to revoke this session')
    }
  }

  return (
    <BrowserRouter>
      <DashboardAppShell
        isAuthenticated={Boolean(token && activeUser)}
        user={activeUser}
        onLogout={handleLogout}
      >
        <Routes>
          <Route
            path="/login"
            element={token ? <Navigate to="/dashboard" replace /> : <AuthPage onLogin={handleLogin} />}
          />
          {APP_ROUTE_GROUPS.flatMap(({ role, routes }) => routes.map(({ path, render }) => (
            <Route
              key={path}
              path={path}
              element={
                <ProtectedRoute token={token} user={activeUser} role={role}>
                  {activeUser && render({
                    token,
                    user: activeUser,
                    selectedTenantId,
                    selectedReferenceSubroles,
                    integrationApi,
                    onRoleChange: refreshOwnRole,
                  })}
                </ProtectedRoute>
              }
            />
          )))}
          <Route path="*" element={<Navigate to={token ? '/dashboard' : '/login'} replace />} />
        </Routes>
      </DashboardAppShell>
      {token && user && (
        <TenantSwitcher
          token={token}
          user={user}
          selectedTenantId={selectedTenantId}
          onTenantChange={handleTenantChange}
          selectedReferenceSubroles={selectedReferenceSubroles}
          onReferenceSubrolesChange={setSelectedReferenceSubroles}
        />
      )}
    </BrowserRouter>
  )
}

export default App

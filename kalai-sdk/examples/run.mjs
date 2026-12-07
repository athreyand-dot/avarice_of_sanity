import { isGuidanceCurrent, isPassiveResultCurrent, KalaiClient, KalaiError } from '@kalai/integration-sdk'
import { accountingAdapter, manufacturingAdapter, marketingAdapter } from './adapters.mjs'

const scenario = process.argv[2]
const action = process.argv[3] ?? 'ingest'
const shared = {
  operation: process.env.KALAI_OPERATION ?? scenario,
  taskId: process.env.KALAI_TASK_ID,
}
const id = process.env.KALAI_WORK_ID ?? 'demo-001'
const revision = process.env.KALAI_WORK_REVISION ?? 'r1'
const examples = {
  marketing: [marketingAdapter, {
    ...shared, campaignRecord: id, copyVersion: revision,
    draft: process.env.KALAI_DEMO_COPY ?? 'Synthetic launch copy.',
    audience: 'Existing customers', objective: 'Announce the new ordering window',
  }],
  manufacturing: [manufacturingAdapter, {
    ...shared, inspectionId: id, reportRevision: revision, observations: 'Packaging seams were inspected.',
    lot: 'LOT-11', stage: 'packaging',
    gaugeReading: process.env.KALAI_DEMO_GAUGE === undefined ? undefined : Number(process.env.KALAI_DEMO_GAUGE),
    artifactId: process.env.KALAI_ARTIFACT_ID === undefined ? undefined : Number(process.env.KALAI_ARTIFACT_ID),
  }],
  accounting: [accountingAdapter, {
    ...shared, entryId: id, amendment: revision, description: 'Synthetic travel expense.',
    period: '2026-12', category: 'travel',
    amount: process.env.KALAI_DEMO_AMOUNT === undefined ? undefined : Number(process.env.KALAI_DEMO_AMOUNT),
  }],
}

if (!Object.hasOwn(examples, scenario) || !['ingest', 'readiness', 'guidance', 'ai-guidance', 'event'].includes(action)) {
  process.stderr.write('Select marketing, manufacturing, or accounting, followed by ingest, readiness, guidance, ai-guidance, or event.\n')
  process.exitCode = 2
} else {
  try {
    const client = KalaiClient.fromEnvironment()
    const [adapter, hostWork] = examples[scenario]
    const work = await adapter.toWork(hostWork)
    const options = {
      delegation: process.env.KALAI_EMPLOYEE_DELEGATION ?? '',
      observedContext: process.env.KALAI_OBSERVED_CONTEXT,
    }
    if (action === 'ingest') {
      const receipt = await client.ingest(work, options)
      process.stdout.write(JSON.stringify({
        ingestion_id: receipt.ingestion_id, disposition: receipt.idempotency,
        readiness: receipt.readiness, issues: receipt.issues,
      }, null, 2) + '\n')
    } else if (action === 'event') {
      const receiptId = process.env.KALAI_INGESTION_ID ?? (await client.ingest(work, options)).ingestion_id
      const sequence = Number(process.env.KALAI_EVENT_SEQUENCE)
      const event = await client.submitWorkEvent({
        work, ingestion_id: receiptId, sequence,
        event_id: process.env.KALAI_EVENT_ID ?? `host-${sequence}`,
        kind: process.env.KALAI_EVENT_KIND ?? 'saved',
        assistance: process.env.KALAI_EVENT_ASSISTANCE ?? 'deterministic',
        dismiss: process.env.KALAI_DISMISS_FINDINGS?.split(','),
      }, options)
      const activeWork = { ...work, work_revision: process.env.KALAI_ACTIVE_REVISION ?? revision }
      const activeSequence = Number(process.env.KALAI_ACTIVE_SEQUENCE ?? sequence)
      const displayed = isPassiveResultCurrent(event, activeWork, activeSequence)
        ? event : { status: 'stale', reason: event.reason, work_revision: event.work_revision }
      process.stdout.write(JSON.stringify(displayed, null, 2) + '\n')
    } else {
      const receiptId = process.env.KALAI_INGESTION_ID ?? (await client.ingest(work, options)).ingestion_id
      const guidance = action === 'readiness'
        ? await client.checkReadiness(work, receiptId, options)
        : await client.requestGuidance(work, receiptId, { ...options, assistance: action === 'ai-guidance' ? 'ai' : 'deterministic' })
      const activeWork = { ...work, work_revision: process.env.KALAI_ACTIVE_REVISION ?? revision }
      if (!isGuidanceCurrent(guidance, activeWork)) {
        process.stdout.write(JSON.stringify({ status: 'stale', work_revision: guidance.work_revision }) + '\n')
      } else {
        process.stdout.write(JSON.stringify({
          ...guidance,
          warning: guidance.previous_context === 'stale' ? 'Earlier guidance has been superseded.' : undefined,
        }, null, 2) + '\n')
      }
    }
  } catch (error) {
    const safe = error instanceof KalaiError
      ? { error: error.category, hint: error.message }
      : { error: 'host_error' }
    process.stderr.write(JSON.stringify(safe) + '\n')
    process.exitCode = 1
  }
}

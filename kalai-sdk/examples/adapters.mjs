// Synthetic host shapes. The adapter supplies work data and has no authorization role.
export const marketingAdapter = {
  toWork(host) {
    return {
      work_id: host.campaignRecord,
      work_revision: host.copyVersion,
      operation_id: host.operation,
      modality: 'text',
      content_text: host.draft,
      attributes: { audience: host.audience, campaign_objective: host.objective },
      ...(host.taskId ? { task_definition_id: host.taskId } : {}),
    }
  },
}

export const manufacturingAdapter = {
  toWork(host) {
    return {
      work_id: host.inspectionId,
      work_revision: host.reportRevision,
      operation_id: host.operation,
      ...(host.artifactId == null
        ? { modality: 'text', content_text: host.observations }
        : { modality: 'image', artifact_id: host.artifactId }),
      attributes: {
        lot: host.lot, stage: host.stage,
        ...(host.gaugeReading == null ? {} : { gauge_reading: host.gaugeReading }),
      },
      ...(host.taskId ? { task_definition_id: host.taskId } : {}),
    }
  },
}

export const accountingAdapter = {
  toWork(host) {
    return {
      work_id: host.entryId,
      work_revision: host.amendment,
      operation_id: host.operation,
      modality: 'text',
      content_text: host.description,
      attributes: {
        reporting_period: host.period, transaction_category: host.category,
        ...(host.amount == null ? {} : { amount: host.amount }),
      },
      ...(host.taskId ? { task_definition_id: host.taskId } : {}),
    }
  },
}

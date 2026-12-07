# Controlled real-world Copywriter pilot

**Status** Ready for manual inventory and dataset preparation. Real-work testing awaits an approved tenant, one brand, a published task, and independently reviewed examples.

Use one Marketing organization, one existing Copywriter role, and one brand. Start with 20–30 text samples, aiming for 25. Measure whether Kalai spots material issues, grounds its advice in approved evidence, and intervenes only when useful. Record SDK and provider activity separately from accuracy.

## Existing paths and limits

| Facility | Pilot use |
|---|---|
| Existing application at http://127.0.0.1:5173 | Read-only baseline for tenant, role, task, rubric, evidence, and history. Use the existing authorized administrator or Mekanic account. |
| Company onboarding, published roles and responsibilities, task definitions, Reference Library | Reuse applicable published configuration and authorized document versions. Record gaps after inspecting current evidence and existing answers available to the workflow. |
| SDK 0.3.0 and v1 intake, guidance, and work events | Run deterministic readiness, explicit AI advisory, and selected passive checkpoints through the same published Copywriter task. Compare outputs against the same work revision and pinned evidence. |
| Legacy Copywriting submission workflow | Existing specialized rubric, brand context, and manager review. It creates formal evaluation history. Use existing historical entries as comparison material where approved. Keep new pilot accuracy runs on the advisory path. |
| Real-reference evaluation bundle | Existing schema and runner measure source/version retrieval and evidence span matches. Keep this retrieval report separate from work-level guidance scoring. |
| Phase 4.5 benchmark and existing host examples | Reuse metric definitions, instrumentation, and adapter patterns. The benchmark runner is for isolated deterministic, mocked, and reviewed scoring checks. Its live execution is disabled. |

External advisory resolves the published task and current eligible role through the shared intelligence engine. Its findings and evidence semantics are the pilot target. The dedicated legacy Copywriting score is a separate workflow. Use the task's actual rubric and input keys rather than assuming that its configuration matches the legacy path. Task resolution needs a published task ID or an administrator's operation mapping. Current, authorized organizational evidence can inform guidance. Direct reuse of private onboarding answers is incomplete.

References: [Reference evaluation guide](./backend/REAL_REFERENCE_EVALUATION.md), [one-brand bundle](./backend/evaluation/real_reference_one_brand/README.md), [Phase 4.5 runner](./backend/scripts/phase4_benchmark.py), [SDK guide](./SDK_INTEGRATION_GUIDE.md), [Phase 6 verification](./PHASE_6_VERIFICATION.md), [Phase 5A verification](./PHASE_5A_VERIFICATION.md), [RBAC policy](./RBAC_POLICY.md).

## A. Manual read-only acceptance

1. Open `http://127.0.0.1:5173/login` and sign in yourself with your existing authorized account. Let Kalai handle credentials and session state. Record only the outcome and the tenant and reference identifiers needed for the pilot.
2. On **Dashboard**, check the current company selection. Use the tenant selector if the account has multiple authorized tenants. Verify the intended Marketing tenant before opening configuration. Confirm the visible tenant label after each switch.
3. Open **User subroles**. In **Professional roles**, locate the existing Copywriter role, its active state and applicable responsibilities. In the member list, confirm an existing pilot employee is enabled and has the role. Leave assignments untouched during this check.
4. Open **Task definitions**. Record the published Copywriter task ID, current version, eligible role, required inputs, attached responsibilities and references, and the rubric selection for text. If two roles are eligible for the same employee, record the ambiguity as a setup blocker. If the current task UI exposes upstream readiness, inspect it on an existing work item.
5. Open **Rubric settings**. Verify the active or task-pinned rubric and version, work type, and criteria. In **Reference library**, filter to the applicable role and scope. Verify current approved versions, brand, relevant product associations, and any departmental restrictions.
6. Open **History** and inspect an existing submission and its evaluation output. Verify that the revision and its source versions are visible where applicable. Avoid the review, re-evaluate and finalize actions during this read-only check.
7. Check relevant published context in **Company onboarding** and the **Upstream context readiness** panel of an existing authorized task or workflow, where available. If department grants, handoff versions, or notifications are not visible in the available UI, record those items as unverified or inspect them through an already authorized internal read-only integration client. Acknowledge no notifications during inventory.
8. Open **External applications**. Verify that administration is available to the account and inspect the selected tenant's existing registrations, enabled state, granted scopes, credential status and mappings, if any. Verify whether there is already a mapping from the chosen host operation to the published task. The operation mapping is exposed by the existing integration API and may require an authorized internal client. Do not issue credentials or enable scopes during this check.

Record each row as `pass`, `blocked`, `unverified` or `not applicable`, with the checked screen, date, tenant and non-secret version IDs. An empty list is a verified absence only after confirming the intended authorized scope. The authenticated baseline remains unverified here because no existing authorized browser session was accessible.

## B. Inventory the minimum approved knowledge

Check the selected tenant before requesting files. Reuse current approved versions and applicable published answers. Ask an owner only for the facts, scope or decision authority that the work actually needs and that remain unresolved.

| Required when applicable | First check | Request only if missing |
|---|---|---|
| Brand voice, permitted claims and prohibitions | Approved `brand_guidelines` for the brand | Current approved version or an owner-approved explicit applicability decision |
| Product truth used by the copy | Approved `product_truth`, correct product ID and exact source version | Authoritative facts for claims the sample cohort actually makes, including discrepancies between sources |
| Audience, objective and campaign constraints | Published task inputs, authorized brief and applicable `creative_brief` references | The unanswered audience, objective, offer terms, timing or campaign constraint that changes the judgment |
| Copywriting, channel and task standards | Task rubric, responsibilities and applicable `platform_guidelines` | The explicit channel or task rule needed to evaluate a sample |
| Approval authority or mandatory prerequisites | Published task prerequisites and applicable process guidance | Confirmation from the authorized approver or task owner. An absent approval fact stays unresolved. |
| Prior acceptable and revised work | Approved historical copy, approved feedback and accessible History | Optional examples to cover genuine edge cases. Preserve their historical versions and treat an example as evidence for a requirement only when a reviewer confirms its authority. |
| Upstream conditions | Task-bound current references or permitted handoffs | A missing authorized output from its owner, or a decision that it is outside the task |

The repository includes a runner, schema, placeholders and a draft questionnaire. A validate-only check found **6 placeholder documents, 0 approved documents, 25 draft questions, and 0 reviewed cases**. Indexing, retrieval and inference were not performed. The selected tenant's inventory, existing reference availability and genuine gaps remain unknown until the manual check. Files found in an inbox do not establish approval. Add or publish only confirmed missing material after the owner approves the change and its tenant, role, brand and department scope.

For an approved retrieval bundle, copy the existing manifest template and make a separate private bundle containing the approved UTF-8 Markdown with original contents, source IDs, versions, approval statuses and product links. Label the retrieval questions independently, then run the existing validator from `backend`.

```powershell
..\.venv\Scripts\python.exe -m scripts.evaluate_reference_library --dataset 'C:\approved-reference-bundle\manifest.json' --validate-only
```

After validation and authorization, use the same runner with `--k 5 --output <private-report.json>` for local retrieval. Record whether it used existing local embeddings or keyword fallback. Keep the run offline if the local model is unavailable. The retrieval schema covers questions and reference labels. The work-review ledger below tracks different observations and should join back to the manifest by exact source ID and version.

## C. Dataset and independent review

Build a private ledger, with one row per approved original work revision and a separate findings sheet keyed by sample and revision. A suggested mix for 25 samples is eight acceptable examples, seven with independently known material claims or requirement issues, five with genuine missing or ambiguous information, and five involving mixed or optional improvements. Adapt the mix to the work you have permission to use. Reserve a small blind subset from any rubric or task tuning.

| Sheet | Fields |
|---|---|
| Work | Stable sample ID, revision, tenant, brand, Copywriter role, task ID/version, rubric version, product if applicable, channel, audience, objective, private text or authorized artifact locator, and approval for test use |
| Evidence | Sample ID, relevant approved source ID/version, product or scope, acceptable source span or chunk, and forbidden or conflicting sources where relevant |
| Human finding | Sample ID, finding ID, text span or field, expected issue or acceptable behavior, incorrect or unsupported claim if present, evidence ID/version and span, expected uncertainty or missing information, required/optional, priority, and whether intervention should occur |
| Adjudication | Reviewer ID, decision, rationale, disputed items, date, review status, and label version |
| Results | Sample/revision, operation mode, run ID, guidance category and locator, independent match decision, intervention outcome, dismissal/acceptance if observed, and cost/latency measurements |

Synthetic format example only, with no real sample and no ground-truth decision:

```yaml
sample_id: SYNTHETIC-COPY-001
revision: r1
brand: Example brand
role: Copywriter
task_id: "<approved published task ID>"
objective: Describe a sample product feature
work_text: "Example copy with a claim to verify."
approved_sources:
  - {source_id: "<approved source ID>", version: "<version>"}
expected_findings: []
expected_uncertainty: "<human reviewer to complete>"
expected_guidance_priority: "<human reviewer to complete>"
review_decision: pending
```

1. A marketing reviewer reads each work item, task and pinned evidence before viewing any Kalai output. They mark actual issues, acceptable passages, required versus optional changes, material uncertainty, and whether a clarification or intervention is warranted. An acceptable sample is explicitly labeled as such.
2. A product or brand evidence owner checks material factual labels, approved source versions, applicability and exact short spans. Record whether each source supports, contradicts, or is insufficient for the claim. Include genuine conflicts and missing approvals without guessing a resolution.
3. Independently resolve reviewer disagreements, or mark them unresolved and report their count. Freeze the eligible reviewed set, label version and task/evidence versions before running AI. Exclude draft cases from accuracy denominators. Preserve legitimate later adjudication as a new label revision.
4. After outputs are collected, compare them against the frozen labels. Use one-to-one matching on the underlying issue and work span or field. A duplicate prediction cannot count again. Classify unsupported certainty and unsolicited or misplaced interventions separately from useful stylistic advice.

## D–I. Staged execution and approvals

| Stage | Execution | Gate |
|---|---|---|
| A. Read-only baseline | Complete the checklist with the existing account and capture non-secret results. | Confirm tenant and actor. |
| B. Knowledge inventory | Reconcile approved references, versions and applicability. Optionally validate the private retrieval bundle. | Approve any missing source use, export, upload or publication separately. |
| C. Human labels | Prepare and freeze the reviewed work set and separate retrieval labels. | Approve work use and reviewer responsibilities. |
| D. Deterministic readiness | Use the v1 intake and readiness paths in an approved workspace. Exercise complete, incomplete and ambiguous cases. Record exact blockers and verify zero provider calls. | Approve the workspace, receipt creation, fixture IDs and temporary integration access. Avoid formal submission review. |
| E. Explicit AI advisory | Send the first five reviewed samples individually through the existing explicit advisory path. Compare output categories and scopes to frozen labels before allowing the rest. | Explicit approval of data sent to the provider, environment, cap and operator. |
| F. External SDK integration | Connect one approved real host in its test mode. Validate credentials, task binding, transport, revision and isolation using a small approved subset. | Host owner's authorization for specific server-side changes and any credential or mapping changes. |
| G. Passive behavior | Test the save/checkpoint cases below with separate passive scope. | Explicit approval for event categories, checkpoint rule and any passive provider calls. |
| H. Comparison | Use the metrics below. Separate work accuracy, retrieval, intervention quality and observed provider usage. | Review labels, denominators and stop events with the reviewers. |
| I. Findings | Record limitations and any questions for future discovery. | Close the pilot without starting another development phase. |

### Connect one approved host

1. Reuse a suitable tenant registration where available. For a new registration, have the administrator approve the exact host name, scope and intended employee mapping. Keep the credential in the host's trusted server secret store and use an active, employee-issued Kalai delegation. Supply neither value to the review ledger. Use the existing SDK 0.3.0 through the authorized host environment.
2. Bind an approved operation to the published task with `PUT /api/external-applications/{app_id}/work-operations/{operation_id}` through the authorized admin integration client, or have the adapter submit the known published task ID. For the pilot, map content and only the fields the task actually declares. Include product selection when the configured task requires it. Retain the stable work ID and new revision only for changed work.
3. Grant only the approved operation scopes. Ingest and readiness use `work:ingest` and `readiness:validate`. Explicit advisory uses `guidance:advisory` and adds `guidance:review` for AI. Passive events use `guidance:passive` and add `guidance:passive-ai` for AI checkpoints. Scope changes require reissuing the employee delegation. Passive access can be removed separately from explicit guidance.
4. Use `POST /api/integrations/v1/work` for the intake receipt, `POST /api/integrations/v1/guidance` with the matching receipt and work for explicit checks, and `POST /api/integrations/v1/work-events` for passive tests. Use `checkReadiness`, `requestGuidance`, and `submitWorkEvent` in the host as applicable. Render explanations, source locators, uncertainty and lifecycle state. Discard stale output when the work revision, sequence or current authorization changes.
5. Submit only the approved work and relevant fields. Keep company structure, approved confidential evidence, role instructions and reference access inside Kalai. Verify deliberate access denials with an approved test registration, rather than obtaining another tenant's content.

For an authorized deterministic setup, the host server calls `client.ingest(work, { delegation })`, then `client.checkReadiness(work, receipt.ingestion_id, { delegation })`. For an approved explicit AI run, call `client.requestGuidance(work, receipt.ingestion_id, { delegation, assistance: 'ai' })`. Keep the credential and delegation in the trusted server. The deployed development process was started with blank process-local inference credentials for verification. Confirm the approved provider-enabled environment separately before Stage E using the existing model settings.

### Passive cases and cost boundaries

Test an initial save, an unchanged repeat, an incidental correlation change, a real revision, a duplicate or delayed checkpoint, a dismissal and a corrected revision. Record provider calls, findings, clarification, stale suppression, and what the employee actually sees. Keep saves deterministic and allow AI only on a pre-approved interpretive checkpoint. Record a safe, controlled scope-removal check in the pilot workspace if authorized. The host forwards save and checkpoint events only for participating work.

Use `kind: 'saved'` for the ordinary save and `kind: 'checkpoint', assistance: 'ai'` only for the approved checkpoint. Send a fresh event ID and monotonically increasing sequence for each new event and keep both stable for a transport retry. Dismiss an issued finding using `kind: 'dismiss'` and its finding ID. Expect repeated or dismissed unchanged findings to stay quiet, corrected deterministic issues to resolve, and stale results to stay out of the active display.

| Proposed limit | Accounting rule |
|---|---|
| Deterministic readiness and saved events | Zero paid provider calls. Track context and retrieval work separately from provider invocations. |
| Initial explicit cohort | Five approved work revisions, one admission each. Stop to review the first results before expanding. |
| Full explicit cohort | At most one admission per reviewed sample, up to 25 overall including the initial five. |
| Passive AI | At most five additional pre-approved checkpoints across the pilot, at most one per selected sample. Preserve the existing cooldown, lease and budget guards. |
| Combined ceiling | 30 admissions and up to 60 actual provider attempts, at most one primary and one batched verification per admission on the current path. Track both steps separately. Absence of reliable usage or pricing means cost is unknown. |

The explicit quota and overall ceiling are operator-enforced through the pilot ledger and allowlist. The existing default of 30 passive admissions per application per UTC hour is a separate service guard, and calls can finish after the end of that hour. It is not the pilot's overall budget. Record attempted calls on outages or ambiguous results. An equivalent transport retry preserves identity. Do not automatically replace an ambiguous request with a fresh checkpoint. Pause on a mismatch in observed accounting, unexpected calls, an authorization failure that exposes protected content, or either approved cap. No provider configuration change is needed to prepare this plan.

## H. Score outcomes and decide whether to proceed

| Level | Measures |
|---|---|
| Finding accuracy | One-to-one reviewed matches are TP. Incorrect, duplicate or unsupported predicted issues are FP. Expected issues absent from output are FN. Report precision, recall and F1 with numerator and denominator, plus recall for material issues alone. A zero denominator is not measurable. |
| Evidence | Locator accuracy is the share of reviewed citations with the correct source ID, version and relevant span/chunk. Semantic support is the share whose content actually supports the conclusion. Report unsupported factual findings separately. |
| Submission and clarification | Report reviewed samples with all material issues addressed, acceptable samples left undisturbed, unnecessary clarifications per reviewed work item and useful clarifications per clarification shown. Preserve genuine uncertainty separately from incorrect findings. |
| Host interventions | Report incorrect interventions per reviewed intervention decision, helpfulness on a reviewer-rated scale, and counts of guidance delivered, accepted, dismissed and suppressed. Dismissal and acceptance describe use. Human matching establishes accuracy. |
| Runtime and cost | Record retrieval latency, evaluation latency and end-to-end latency separately. Report median, p95 and sample sizes by mode. Record passive admissions, primary calls, verifier calls, retries, errors and known usage. Report estimated cost only with approved current pricing and measured inputs, or measured cost from an authorized billing source. |

Proposed pilot gates for approval before seeing outputs are precision at least 85%, recall on material issues at least 85%, and semantic support at least 90% on reviewed cited findings. Require zero cross-tenant disclosures, zero high-priority unsupported assertions presented as fact, zero stale guidance shown as current, and zero provider calls on deterministic-only cases. All approved paid attempts must fit the cap. Count unnecessary questions on clean cases and agree the allowed rate before starting. Report coverage, case counts and disputed labels even if a threshold is met. A small one-brand text pilot supports a decision about the next pilot cohort. Production accuracy, broad role coverage, and PostgreSQL behavior remain outside its scope.

## What I need from the pilot owner

1. Confirm the existing tenant, brand, employee and Copywriter role. Sign in yourself and complete the read-only checklist. Share outcomes and non-secret IDs, not credentials or tokens.
2. Confirm the published task and rubric version. Identify current approved source IDs and versions, applicable products or channels, and only the material gaps found in the inventory. Identify who can confirm product facts and approval authority.
3. Approve private use of 20–30 specific text work revisions and assign the marketing reviewer and evidence owner. Have them freeze the labels before seeing AI output.
4. Approve the pilot workspace and action scope, then the provider-bound data, admission and attempt ceilings, stop criteria, and how costs will be monitored. Approve any real host connection, registration or scope changes separately before the host and passive stages.

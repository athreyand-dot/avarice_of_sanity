# Phase 4 — Universal Adaptive Evaluation Engine Verification

## Phase 4.6 — Final Universal Adaptive Evaluation Engine Functional Acceptance (2026-12-01)

### Verdict

**PASS — Functional browser acceptance completed for Marketing, Manufacturing,
Software, and Accounting using isolated services and process-local mocks.** The final
accepted workflow records are Marketing submission 10/event 9, Manufacturing
submission 6/event 5, Software submission 7/event 6, and Accounting submission
8/event 7. This verdict covers authentication, exact task/role selection, required
inputs and artifacts, mocked review rendering, persisted workflow/event agreement,
reload, and History reopening. It does **not** establish evaluation correctness or
actual AI accuracy.

### Isolation and provider-safety evidence

The acceptance database was migrated to Alembic head
`0015_phase4_evaluation_context` at:
`C:\Users\Percy_Venom\.copilot\session-state\534a215b-3fbf-4d2f-96dd-60cfc3a64866\files\phase46\phase46.db`.
Dedicated storage and embedding cache:

- `C:\Users\Percy_Venom\.copilot\session-state\534a215b-3fbf-4d2f-96dd-60cfc3a64866\files\phase46\storage`
- `C:\Users\Percy_Venom\.copilot\session-state\534a215b-3fbf-4d2f-96dd-60cfc3a64866\files\phase46\embeddings`

The [acceptance harness](./backend/scripts/phase46_acceptance.py) verified unused
dedicated ports before launch, backend readiness, exact CORS origin
`http://127.0.0.1:5184`, and the frontend API target
`http://127.0.0.1:8314`. It set `PYTHON_DOTENV_DISABLED=1`, an empty effective
`GROQ_API_KEY`, `KALAI_LIVE_PROVIDER_TESTS=0`, and
`SEMANTIC_EVIDENCE_VERIFICATION_ENABLED=true`. Process-local text, image, and
semantic-verification mocks were installed; a socket guard blocked non-loopback
TCP/UDP provider access. No paid or live provider calls were made.

Fixture provisioning was run repeatedly and was idempotent. The four isolated
tenants had valid synthetic accounts, assigned professional roles, published task
definitions, compatible pinned rubrics, approved reference versions, and the required
products/brands. Authenticated `/api/me` checks and the browser confirmed the
Marketing Copywriter, Manufacturing Quality Inspector, Software QA Engineer, and
Accounting Accounts Executive memberships. Existing development services on ports
`8000` and `5173`, their database, and their storage were not modified.

### Browser acceptance results

Each workflow was run sequentially in one stable browser context. Structured
Playwright assertions checked authenticated tenant/role, selected task, required
inputs, completed review output, History reopening, and persistence after page reload.
Historical diagnostics were expanded and checked for each accepted review.

| Industry | Browser result | Accepted record |
|---|---|---|
| Marketing | Signed in as the Copywriter. Created an incomplete draft missing Brand and Product, reopened it from History, completed the prerequisites, uploaded `marketing-campaign-support.md`, and ran review. Rendered structured findings, corrective guidance, and unresolved sufficiency. Reload and History reopening retained the review with no error banner. | Submission 10 / event 9 |
| Manufacturing | Signed in as the Quality Inspector. Selected Packaging Inspection, entered lot/date/seal/observation inputs, and uploaded the actual primary `manufacturing-primary.png` PNG. The review linked its recommendation to receipt metadata, marked the criterion not assessable, and directed a qualified inspector to verify pixels. Reload and History reopening retained the review and artifact. | Submission 6 / event 5 |
| Software | Signed in as the QA Engineer. Selected Bug Investigation; entered application version, environment, reproduction steps, expected/observed results, and arbitrary key `phase46_custom_case_id`; confirmed no Brand/Product dependency; attached `software-bug-evidence.md`. Rendered evidence coverage and unresolved guidance. Reload and History reopening retained the review. | Submission 7 / event 6 |
| Accounting | Signed in as the Accounts Executive. Selected Expense Verification; entered vendor, invoice number/date, amount, and description; confirmed no Brand/Product dependency; attached `accounting-invoice-evidence.md`. The invoice criterion remained independently assessable while policy eligibility was not assessable. Reload and History reopening retained the review with no stale failure banner. | Submission 8 / event 7 |

### Persisted workflow/API and event evidence

For each accepted record, `GET /api/submissions/{id}/workflow` was compared with the
rendered browser result and the stored `EvaluationEvent`. Tenant/user, performing
role, task snapshot/version, typed inputs, responsibility/rubric versions, reference
pins/chunks, evidence-coverage state, sufficiency, semantic state, findings, artifact
hashes, instrumentation, and mock-call counts were inspected directly.

- **Marketing — tenant `phase46-marketing`, user `phase46-copywriter-user`,
  role `phase46-copywriter`.** Task `phase46-marketing-task` v1
  (`task_version_id=1`); responsibility v1; rubric
  `phase46-copywriter-text-v1`. Inputs: campaign `Phase46 Winter Citrus Launch`,
  brand `Phase46 Brand`, product 1. Approved evidence retrieved: reference 6/v1
  chunk 2, 5/v1 chunk 3, 1/v2 chunk 1, and 7/v1 chunk 4; coverage 12/12 retrieved.
  Sufficiency was `missing_submission_information`; semantic verification was
  **executed by the mock** and inconclusive. The event recorded 2 inference calls
  (1 primary + 1 semantic), synthetic 140/58 input/output tokens, 18 embedding
  queries, 1,509.8 ms total / 1,400.8 ms retrieval. Text SHA-256:
  `7d583d89db54c88807dd24486e09715eeadc0af80ec873fa568163f1bda83725`;
  supporting Markdown SHA-256:
  `a88d336c99b05f9676349e62f604e285f9af1a5e612f6d0bea30a041b69ea151`.
  The API/event and UI both show an unresolved, not-assessable criterion and
  corrective evidence-locator guidance; this is not a truth/accuracy judgment.

- **Manufacturing — tenant `phase46-manufacturing`, user
  `phase46-quality-inspector-user`, role `phase46-quality-inspector`.** Task
  `phase46-manufacturing-task` v1 (`task_version_id=2`); responsibility v1; rubric
  `phase46-quality-inspector-image-v1`. Typed inputs included product 2,
  `LOT-PA46-008`, inspection date `2026-12-01`, damaged seal, and a cautious
  defect observation. Approved evidence: reference 8/v1 chunk 6, 9/v1 chunk 7,
  and 2/v1 chunk 5. Coverage was 12 retrieved and 2 `not_attempted_budget`;
  sufficiency was `missing_submission_information`. Semantic verification was
  enabled but skipped with `no_valid_candidate_inputs`. Instrumentation recorded
  1 primary mock call, 0 semantic calls, synthetic 120/48 tokens, 17 embedding
  queries, 2,754.4 ms total / 2,667.3 ms retrieval. Primary PNG SHA-256:
  `9760e015014d4a95190270287185e59a611fa0b39bd77b4c591ea3163130af25`.
  The UI and event say the mock did not inspect pixels and request human-verified
  image-region observations. The persisted `visual_content_evaluated=true` field
  is therefore treated only as the image-path marker; it is **not** evidence of
  pixel inspection or visual accuracy.

- **Software — tenant `phase46-software`, user `phase46-qa-engineer-user`,
  role `phase46-qa-engineer`.** Task `phase46-software-task` v1
  (`task_version_id=3`); responsibility v1; rubric
  `phase46-qa-engineer-text-v1`. All six typed inputs, including
  `phase46_custom_case_id=QA-PA46-CASE-17`, were preserved; no Brand/Product
  dependency was present. Approved evidence: reference 3/v2 chunk 8. Coverage:
  7 retrieved, 5 `not_retrieved`, and 6 `not_attempted_budget`; sufficiency was
  `missing_submission_information`. Semantic verification was **executed by the
  mock** and inconclusive. Instrumentation recorded 2 calls (1 primary + 1
  semantic), synthetic 140/58 tokens, 16 embedding queries, 973.8 ms total /
  922.2 ms retrieval. Text SHA-256:
  `a848e3798e1247248fe93bdf3e036c11369697bd9117a0491bad2183916ef126`;
  supporting Markdown SHA-256:
  `08c0b1d40dda70001f87b850149af17c4091d2083931ddaa30b1ee1e073729a8`.
  The browser and event agree on an unresolved, not-assessable result and
  corrective evidence-locator guidance.

- **Accounting — tenant `phase46-accounting`, user
  `phase46-accounts-executive-user`, role `phase46-accounts-executive`.** Task
  `phase46-accounting-task` v1 (`task_version_id=4`); responsibility v1; rubric
  `phase46-accounts-executive-text-v1`. Typed invoice/expenditure values were
  preserved; no Brand/Product dependency was present. The two independent rubric
  criteria were `phase46-accounts-executive-criterion` (**met** by the mock for
  invoice/expenditure assessment) and
  `phase46-accounts-executive-policy-eligibility` (**not_assessable**). Reference
  4/v2 chunk 9 was retrieved; coverage was 12 retrieved and 5
  `not_attempted_budget`. Sufficiency was `missing_submission_information`;
  semantic verification was enabled but skipped with
  `no_support_sensitive_findings`. Instrumentation recorded 1 primary mock call,
  0 semantic calls, synthetic 120/48 tokens, 15 embedding queries, 3,694.5 ms
  total / 3,595.2 ms retrieval. Text SHA-256:
  `b0762a4eea6b4897e725467e0fe7d9b50710e5d59bdf29d03bcd265f638792e1`;
  supporting Markdown SHA-256:
  `472b86d195a64013cc07eebc1f81ad3715f8caa5481880375023f19e1ab8a8eb`.
  The UI/event agree that the applicable approved policy threshold and eligibility
  exception are missing and no reimbursement conclusion is made. The supporting
  evidence is synthetic Markdown; this verifies the workflow and abstention shape,
  not the truth or authenticity of an invoice.

All reported token counts are synthetic mock instrumentation; all estimated costs
were unavailable. Stage timings are local mocked-pipeline measurements, not live
provider performance. Marketing and Software invoked the semantic mock and recorded
`inconclusive`; Manufacturing and Accounting recorded explicit skip reasons while
semantic verification remained enabled.

### Confirmed corrections

- [`app/evaluations.py`](./backend/app/evaluations.py): text evaluation now accepts
  the schema-supported `not_assessable` state without evidence, while still rejecting
  unsubmitted evidence. Two focused regression tests were added in
  [`test_phase4_evidence_verification.py`](./backend/tests/test_phase4_evidence_verification.py).
- [`App.tsx`](./kalai-frontend/src/App.tsx): an automatic-review error passed through
  navigation state is no longer shown after a completed review, preventing a stale
  failure banner beside a persisted successful result.
- [`phase46_acceptance.py`](./backend/scripts/phase46_acceptance.py): the mock's
  prompt-injection detector now matches explicit instruction phrases rather than
  flagging benign occurrences of the substring `fabricat`.

The initial Accounting attempt exposed the validator mismatch and stale-banner issue;
it was not counted as a passing review. The final submission 8/event 7 completed
after both fixes. Earlier exploratory submissions/events remain in the isolated
database and are excluded from the four acceptance records above.

### Validation and remaining limitations

- Complete backend suite after application changes: **149 passed, 2 skipped, 0 failed**.
- Focused evidence-verification suite: **15 passed**.
- Frontend lint and production build: **passed**.
- Acceptance harness Python compilation and mock-classifier regression check: **passed**.
- Fresh isolated migration reached **0015**; fixture provisioning remained idempotent.
- Existing benchmark evidence remains **48 valid fixtures** and **48 successful mocked
  executions**; no benchmark labels were approved.
- Functional acceptance does not measure live AI accuracy. Marketing and Software
  remain unresolved because the semantic mock is inconclusive; Accounting correctly
  withholds policy eligibility; Manufacturing's mock received the PNG bytes but did
  not inspect pixels. Retrieval budgets left the explicitly reported needs unattempted
  or unretrieved.
- Dedicated backend and frontend were stopped after verification. Ports `8314` and
  `5184` were confirmed unbound; development services on `8000` and `5173` remained
  listening. Isolated database/storage were preserved.

Phase 4.6 is therefore **functionally accepted with mocks only**. This verdict must
not be represented as human-reviewed benchmark approval, actual AI accuracy, paid
provider verification, or visual inspection.

## Phase 4.5 — Universal Evaluation Benchmark Framework (2026-12-01)

**Status: implemented; fixtures remain DRAFT and unreviewed; live accuracy remains unmeasured.**

The prior 48-case manifest is replaced rather than relabeled. It now contains 48
self-contained synthetic fixtures: 12 Marketing cases for a Copywriter, 12 Manufacturing
cases for a Quality Inspector, 12 Software cases for a QA Engineer, and 12 Accounting
cases for an Accounts Executive. The distribution is preserved. The data is generated
by `backend/scripts/phase4_benchmark.py`, with a JSON Schema in
`backend/evaluation/phase45_schema.json`, and uses actual synthetic PNG files under
`backend/evaluation/phase45_artifacts/`. Supporting JPEG/PNG artifacts remain explicitly
`visual_content_evaluated=false`; primary PNG fixtures are primary-image artifacts only.
Supporting Markdown participates when present.

Every fixture pins a stable ID, dataset version, generic role, responsibility/rubric/task
versions, typed inputs, submission content, approved-reference content, source hashes,
states/findings/evidence labels, sufficiency, uncertainty/conflict behavior, fixture
keys, reviewer status, and adjudication history. Empty evidence fields use explicit
`explicitly-reviewed-not-applicable` markers. No DRAFT fixture has a reviewer identity,
timestamp, or approval.

Provisioning uses isolated `sqlite://` databases and temporary storage roots. Runtime
IDs are resolved from stable keys. It creates only benchmark tenants, roles, rubrics,
and references; it does not open or mutate the development database. Benchmark scripts
set dotenv loading disabled, an empty Groq key, and live test flags disabled before app
imports. `app/config.py` now honors `PYTHON_DOTENV_DISABLED` so dotenv cannot load in
isolated benchmark or test processes.

### Runner modes

Run from `backend`:

```powershell
python -m scripts.phase4_benchmark --generate validate
python -m scripts.phase4_benchmark deterministic
python -m scripts.phase4_benchmark mocked
python -m scripts.phase4_benchmark score
python -m scripts.phase4_benchmark live
python -m scripts.phase4_benchmark --generate validate --output phase45-validation.json
```

- `validate`: schema/completeness, exact 12-per-industry distribution, source/fixture
  integrity, and reviewer state.
- `deterministic`: isolated prerequisite/database/version provisioning verification.
- `mocked`: executes text and primary-image cases through the real `evaluate_text`,
  `evaluate_image`, retrieval, evidence-validation, and instrumentation paths with a
  mock provider.
- `score`: rejects all DRAFT/unapproved cases and refuses to manufacture accuracy.
- `live`: permanently disabled in Phase 4.5; it requires explicit future authorization
  and will still remain blocked unless this implementation is intentionally extended
  only after human-reviewed approval and environment authorization.

The generated mock report is `backend/phase45-mocked.json`; the optional report suffix
creates a concise Markdown report next to the JSON output.

### Metric formulas and unavailable values

- Recall@k: matched `(source_id, exact_version)` pairs in top k / expected pairs.
  `null` when no expected pairs exist.
- Precision@k: matched pairs / retrieved pairs. `0.0` only for an observed empty
  retrieved set; `null` is retained for genuinely unavailable measurements.
- Exact reference-version correctness: exact expected `(source_id, version)` matches /
  expected exact-version pairs.
- Forbidden-source retrieval rate: forbidden pair retrievals / labeled forbidden cases.
- Responsibility-state accuracy: correctly predicted responsibility states / all labeled
  responsibility predictions.
- Per-state precision and recall use TP/(TP+FP) and TP/(TP+FN); zero denominators are
  `null`, not zero.
- Macro-F1 is the arithmetic mean of available state-level F1 values; no state with
  an evaluable pair yields `null`.
- Finding correctness, sufficiency correctness, conflict correctness, and appropriate
  abstention are computed against human-reviewed labels only.
- Deterministic locator validity is a separate citation/locator check. It is not semantic
  support. Human-reviewed semantic evidence correctness, unsupported-claim rate, and
  fabricated-citation rate remain unavailable until adjudication.
- Guidance actionability/relevance are manual human ratings and are not inferred from
  provider agreement.
- Latency and token metadata reuse `evaluation_instrumentation.py`. Missing usage/cost
  is retained as unavailable metadata, never as zero. Mocked token metadata is synthetic
  fixture instrumentation, not provider usage.

### Human review and approval

A real reviewer must independently adjudicate source content, findings, evidence,
sufficiency, uncertainty/conflict, and semantic support. Approval is external and must
contain: reviewer identifier, review timestamp, dataset version, `sha256` fixture hash,
approval status, and adjudication notes when needed. Changing source content or relevant
fixture configuration invalidates the associated approval by changing the fixture hash
and restoring DRAFT/invalidation state. The framework never creates reviewer identities
or approves benchmark cases.

The implementation also provides test-only approved fixtures for unit tests, clearly
labelled as test-only; it never writes those approvals into the actual benchmark
dataset.

### Phase 4.5 verification

- Focused benchmark suite: **16 passed**.
- Complete backend suite: **147 passed, 2 skipped**.
- Frontend: `npm run lint` and `npm run build` passed.
- Python: `python -m compileall -q app scripts tests` passed.
- Dataset validation: 48 valid fixtures; 12 cases per industry; 0 reviewed cases.
- Deterministic provisioning: pass; 4 benchmark tenants/roles/references and 8 text/image
  rubric records in isolated SQLite.
- Mocked integration: 48 text/image cases executed through the real evaluation pipeline;
  48 mock primary inference calls, live inference false.
- Live mode: disabled and blocked; no paid inference call was made.

No AI accuracy threshold was chosen. Mocked-provider outcomes are not live accuracy.
Real-world company evaluation remains outside this synthetic benchmark.

## Verdict

**Phases 4.1–4.4 are implemented and verified within the documented mocked/integration
scope.** Remaining work includes live accuracy measurement, adjudicated benchmark
scoring, and isolated cross-industry/browser acceptance.

No Phase 5 work was started. No Groq configuration was changed and no live inference
was performed.

## Phase 4.1 — centralized evaluation context (2026-12-01)

**Status: implemented and verified for dynamic task text/image evaluation.** The pinned
task contract is resolved once in `backend/app/main.py` (`review_submission`) and passed
to retrieval and provider preparation. It carries the typed task schema and input values,
role/responsibility and rubric snapshots, authorized brand/product context, task
reference associations, primary artifact identity/hash/revision, and authorized
supporting artifact metadata/content. `backend/app/evaluation_context.py`
(`EvaluationContext`, `resolve_evaluation_context`, `to_retrieval_context`,
`with_supporting_content_budget`) is the typed source for the dynamic path.
`backend/app/evaluations.py` (`evaluate_text`, `evaluate_image`,
`_context_for_provider`, `_phase4_outputs`, `_retrieved_reference_locators`) uses that
contract before retrieval, then adds the exact retrieved reference IDs, versions, chunk
IDs, and excerpts supplied to the provider. `backend/app/adaptive_retrieval.py`
(`_dynamic_task_text_info`, `build_retrieval_plan`, `retrieve_adaptively`) consumes
schema descriptions, arbitrary typed input keys/values, rubric criteria, task
expectations, and bounded support content. `backend/app/ai_provider.py`
(`_separate_professional_role_context`, `GroqProvider.review`,
`GroqVisionProvider.review_image`) carries the contract as untrusted context.
`backend/app/schemas.py` (`TaskInputField.description`) and
`kalai-frontend/src/App.tsx` expose optional task-field descriptions to task authors.

The mocked integration test
`backend/tests/test_phase1.py::test_dynamic_copywriter_task_uses_generic_evaluator`
asserts actual retrieval query content, actual reference retrieval, provider inputs,
the persisted evaluation-context snapshot, and oversized-support truncation metadata.
`test_dynamic_task_version_validation_submission_and_evaluation_snapshot` and
`backend/tests/test_phase4_contracts.py` remain passing. Final validation:
**102 backend tests passed, 2 skipped**; frontend **lint and production build passed**.
Tests used temporary database/storage fixtures with dotenv loading disabled and mocked
providers. Migration `0015_phase4_evaluation_context` remains the supplied baseline;
no migration was added or rerun. No paid inference call or Groq configuration change
was made.

At the Phase 4.1 checkpoint, the remaining gaps included semantic evidence
verification. Phase 4.2 addresses that gap; the other gaps remain out of scope here.

## Phase 4.2 — conditional semantic evidence verification (2026-12-01)

**Status: implemented and verified with mocked inference.** Deterministic locator
validity is now separate from semantic support. In
`backend/app/evidence_validation.py`, `LocatorValidationState` and
`SemanticSupportState` model the independent dimensions;
`validate_semantic_citation` checks authorization, source/reference ID, version,
chunk ID, and exact quote containment. `validate_primary_artifact` checks primary
submission/revision identity and the SHA-256 of the evaluated text or image.
Submission evidence is checked against the primary work, not concatenated supporting
artifacts.

`backend/app/evaluations.py` (`_semantic_verification_candidates`,
`_apply_semantic_verification`, `evaluate_text`, `evaluate_image`) selects factual,
technical, compliance, and reference-dependent findings for one conditional batch.
The batch is capped at 10 findings, 5 authorized references, 2 chunks per reference,
700 characters per chunk, and 24,000 serialized prompt characters. It runs only when
such findings have authorized retrieved references and
`SEMANTIC_EVIDENCE_VERIFICATION_ENABLED` is true. That setting is declared in
`backend/app/config.py` and defaults to true. At most one extra inference call is made
per eligible evaluation; subjective criteria do not trigger it. A supported result
requires both an explicit semantic `supported` response and valid exact reference
locators. A valid locator alone never supports a finding.

Unsupported, inconclusive, missing, disabled, unavailable, malformed, or failed
verification downgrades a definitive affected criterion to `not_assessable` and a
responsibility assessment to `insufficient_evidence`; independent criteria and
suggestions remain intact. Missing or invalid locators cannot be used to establish
support. The guidance output records both locator and semantic states, and
`kalai-frontend/src/App.tsx` renders them with exact reference ID/version/chunk/quote
locators. The second check uses the existing provider/model and is explicitly not
described as independent proof. Legacy Copywriter scoring, gates, and output continue
through the specialized, unchanged `backend/app/copywriting.py` path.

Mock coverage is in `backend/tests/test_phase4_evidence_verification.py`:
`test_semantically_supported_finding_requires_a_valid_locator`,
`test_breathable_cotton_quote_does_not_support_waterproof_claim`,
`test_semantic_citation_locator_failures_are_independent`,
`test_inconclusive_semantic_result_downgrades_definitive_assessment`,
`test_disabled_or_unavailable_verification_does_not_promote_a_quote`,
`test_provider_failure_leaves_finding_unverified`,
`test_verification_batch_is_limited_and_uses_one_call`,
`test_subjective_criterion_does_not_trigger_extra_inference`,
`test_primary_artifact_identity_and_hash_are_checked`, and
`test_verifier_prompt_treats_submission_and_reference_injections_as_data`.
The end-to-end `backend/tests/test_phase1.py::test_dynamic_copywriter_task_uses_generic_evaluator`
uses real adaptive retrieval and a mocked provider to inspect the actual verifier
input, then asserts that the exact breathable-cotton quote does not support a
waterproof claim despite a valid reference/version/chunk/quote locator.

Final validation after Phase 4.2: **115 backend tests passed, 2 skipped**; frontend
`npm run lint` and `npm run build` passed; `python -m compileall` passed. Tests ran
with dotenv disabled and an empty Groq API key; all inference in the added tests is
mocked. No paid inference call, Groq model/configuration change, or migration was
performed.

**Remaining Phase 4.2 limitations:** semantic status still comes from the same
provider and is not independent proof; actual model accuracy has not been measured.
Support-sensitive selection is keyword/requirement driven and may miss domain-specific
claims. A missing or invalid retrieved reference makes the finding unresolved rather
than proving it true or false. Prompt-injection tests verify the request framing with
mocked content, not model resistance. Human-adjudicated benchmark and browser
acceptance remain unperformed.

## Phase 4.3 — dynamic evidence planning and universal context sufficiency

**Status: implemented and verified for generic dynamic text/image evaluation paths.**
Phase 4.1 was checked before implementation and found complete for its documented
scope; no Phase 4.1 dependency was reopened.

### Implementation evidence

- `backend/app/evaluation_context.py`
  - `EvidenceNeed`, `EvidenceNeedReference`, `EvidenceNeedCoverage`, and
    `SufficiencyIssue` extend the typed context contract.
  - `EvaluationContext` now records the stable needs, requirement-level coverage,
    query/result limits, sufficiency issues, and per-artifact
    `visual_content_evaluated`.
  - `to_retrieval_context` keeps the primary artifact, supporting artifacts, role,
    references, and dynamic task data distinct.
- `backend/app/adaptive_retrieval.py`
  - `_build_evidence_needs` derives stable IDs from task description, every schema
    field/typed input, expected deliverables, completion expectations, versioned
    responsibilities/outcomes, individual rubric criteria, primary text/image work,
    and authorized supporting Markdown.
  - `build_retrieval_plan` adds those needs only for dynamic task context and uses
    generic source identities and evidence cues; it does not require profession names
    or special input keys.
  - `retrieve_adaptively` runs at most 12 initial evidence-need queries plus the
    existing single global retry. Per-need coverage contains attempted/planned query
    text, exact reference/version/chunk IDs and excerpts actually supplied to the
    evaluator, status, missing evidence, and retry reason/outcome. Results returned
    by category queries do not count as requirement coverage. Results omitted by the
    final provider reference budget are marked `not_supplied_context_budget`.
  - Query calls continue through `retrieve_reference_chunks`, preserving its tenant,
    approval, role, brand, product, task, exact-version, ranking, embedding, and
    keyword-fallback filters. Unknown approved categories use existing generic
    query framing; no category registry was added.
- `backend/app/evaluations.py`
  - `_select_references_with_diagnostics` passes primary work separately from
    supporting content.
  - `_context_for_provider` supplies evidence needs, coverage, and pre-inference
    sufficiency to the existing evaluation call.
  - `resolve_context_sufficiency` retains simultaneous issues across all seven
    states and associates them with need, responsibility, and criterion IDs.
  - `_apply_context_coverage_downgrades` withholds definitive affected criterion and
    responsibility assessments, filters unsupported definitive summary claims, and
    leaves unrelated criterion guidance intact.
  - `_semantic_verification_candidates` limits dynamic criterion verification to
    retrieved requirement evidence plus explicitly pinned task references; no second
    mandatory inference call was added.
  - `_phase4_outputs` persists the final evidence coverage and sufficiency issues.
- `backend/app/ai_provider.py` instructs the existing evaluator to abstain on
  unresolved requirements, describe missing information, preserve independent
  criteria, and report conflicting sources without silently selecting one. Submitted,
  supporting, and retrieved content remains untrusted data.
- `evaluate_image` in `backend/app/evaluations.py` marks primary visual content as
  evaluated. Supporting JPEG/PNG artifacts remain metadata-only and explicitly record
  `visual_content_evaluated=false`; their contents are never inferred from filenames
  or metadata. Supporting Markdown remains separately authorized, bounded, and
  supplied to both retrieval and evaluation.
- `kalai-frontend/src/App.tsx` displays multiple sufficiency issues and their
  associated evidence needs, responsibilities, criteria, and next actions.
- `backend/app/task_definitions.py::validate_task_inputs` and the existing
  `backend/app/main.py::review_submission` deterministic prerequisite path remain
  before inference. Upload restrictions and specialized non-task Copywriter routing
  were not changed.

### Verification evidence

- `backend/tests/test_phase4_dynamic_planning.py`
  - `test_context_sufficiency_resolves_all_seven_states` exercises each state through
    `_phase4_outputs` and checks the persisted context/result shapes.
  - `test_context_sufficiency_retains_multiple_issues_and_associations` verifies
    simultaneous issues and affected IDs.
  - `test_unresolved_requirement_downgrades_assessment_and_summary_claims` checks
    that missing authoritative evidence cannot leave a definitive criterion or
    contradictory summary claim.
  - `test_contradictory_references_keep_criterion_unresolved` checks conflicting
    applicable sources and abstention.
  - `test_dynamic_evidence_needs_cover_arbitrary_inputs_rubric_role_and_support`
    checks generic needs, typed values, rubric/responsibility requirements, support
    Markdown, and stable IDs.
  - `test_category_match_does_not_establish_requirement_coverage` verifies that an
    irrelevant category result cannot satisfy a specific evidence need.
  - `test_mandatory_responsibility_coverage_records_supplied_exact_reference`
    checks requirement-level responsibility coverage and exact supplied locators.
  - `test_stale_and_unavailable_pins_are_requirement_level_gaps` checks exact pinned
    version state at retrieval coverage.
  - `test_conflicting_pinned_versions_do_not_collapse_to_one_version` ensures exact
    version conflicts remain unresolved rather than selecting one association.
- `backend/tests/test_phase1.py::test_dynamic_copywriter_task_uses_generic_evaluator`
  uses real adaptive retrieval and a mocked provider. It inspects actual category and
  evidence queries, arbitrary field values, custom `campaign_compliance` references,
  bounded Markdown in retrieval and provider input, metadata-only oversized content,
  an unevaluated supporting PNG, exact retrieved context, and the persisted snapshot.
  The mandatory breathable-cotton/waterproof regression remains covered and uses one
  base mocked provider call plus at most one conditional verification call.
- Existing authorization, exact-reference, task-version, legacy Copywriter scoring,
  gate, and historical evaluation tests remain part of the full backend suite.

Final Phase 4.3 validation: **130 backend tests passed, 2 skipped** (132 collected);
frontend `npm run lint` passed; `npm run build` passed (`tsc -b` and Vite); and
`python -m compileall -q app tests/test_phase4_dynamic_planning.py` passed. The full
backend suite ran with `PYTHON_DOTENV_DISABLED=1`, `DOTENV_DISABLED=1`, an empty
`GROQ_API_KEY`, and the opt-in live vision flag removed. Inference in the added tests
was mocked; no paid inference, migration, or Groq configuration/model change occurred.

### Phase 4.3 requirement traceability

| Requirement | Status | Evidence / boundary |
|---|---|---|
| Dynamic needs from task/schema/values/deliverables/responsibilities/rubric/primary/support Markdown | Implemented and tested | `_build_evidence_needs`; generic arbitrary-key planner test and mocked-provider integration. |
| Requirement-level retrieval coverage and bounded retry | Implemented and tested | `retrieve_adaptively`; exact IDs/versions/chunks/excerpts and query/retry diagnostics; 12 initial need queries plus one global retry. |
| All seven sufficiency states and simultaneous issues | Implemented and tested through evaluation output | `resolve_context_sufficiency`, `_phase4_outputs`; table-driven state and multi-issue tests. |
| Abstention, missing-information actions, independent guidance | Implemented and tested | Coverage downgrades and conflict handling; actual provider receives coverage; focused downgrade test. |
| Supporting Markdown and visual artifact distinction | Implemented and integration-tested | Actual Markdown query/provider input; supporting PNG remains unevaluated metadata; primary image flag is set by `evaluate_image`. |
| Arbitrary authorized reference categories | Implemented and integration-tested | Dynamic task retrieves custom `campaign_compliance`; generic unknown-category query framing; no new category registry. |
| Authorization, prompt injection, exact pins, compatibility, bounded inference | Preserved; regression-tested | Existing validation/filter and Phase 4.2 tests plus full-suite run below. Adversarial model resistance and live accuracy are not claimed. |

### Remaining Phase 4.3 gaps

- Sufficiency and retrieval integration are mocked; this does not prove semantic
  accuracy of generated evidence needs or model decisions. Contradiction detection
  relies on the existing evaluator identifying a conflict in its response; no
  independent semantic engine or additional inference pass was introduced.
- Only the 12 highest-priority dynamic evidence needs are queried initially, with the
  existing one global retry; other needs record the unattempted/budget status. The
  retrieval limit is explicit and bounded, but broad/high-volume tasks may need
  requirement prioritization tuned against an adjudicated benchmark.
- Supporting images are intentionally not visually evaluated; a separate workflow
  would be required to send them to a vision evaluator. No image content is inferred.
- Live model accuracy, adjudicated benchmark metrics, and isolated cross-industry
  browser acceptance remain out of scope. Phase 4.4 closes actual stage timing and
  historical snapshot instrumentation for the general evaluator.

## Phase 4.4 — historical snapshots and instrumentation (2026-12-01)

**Status: implemented and verified.**
No schema migration was needed: `EvaluationEvent` already has nullable JSON context,
sufficiency, and instrumentation snapshots, existing immutable-event ORM guards, and
tenant-filtered historical workflow reads.

### Implementation and requirement traceability

| Requirement | Implementation / evidence |
|---|---|
| Versioned bounded historical context | `backend/app/evaluation_context.py` (`EvaluationContext`, `ArtifactLocator`, `with_supporting_content_budget`, `resolve_evaluation_context`) now uses contract `phase4-evaluation-context-v2`; records role/task/rubric/responsibility versions, typed inputs/schema descriptions, artifact IDs/hashes/evaluated-content state, limits, and omissions. |
| Exact retrieval/provider evidence | `backend/app/evaluations.py` (`_select_references_with_diagnostics`, `_context_for_provider`, `_phase4_outputs`) preserves the exact bounded supplied excerpt and chunk IDs in the stored snapshot, along with evidence-need coverage, retry outcomes, sufficiency, and deterministic/semantic validation results. Duplicate excerpts are omitted from the evaluator's secondary context block and supplied once in primary references; they remain once in the historical snapshot. |
| Separate semantic context | `_semantic_verification_candidates` and `_apply_semantic_verification` record the exact bounded verifier findings/reference chunks and results separately; the prompt remains capped at 10 findings, 5 references, 2 chunks per reference, and 700 characters per excerpt. |
| Retrieval limits and termination | `backend/app/adaptive_retrieval.py` (`retrieve_adaptively`) retains chunk-ID deduplication, at most 12 initial evidence-need queries plus one global retry, explicit retry/query-budget termination, and per-need statuses for evidence not attempted or not supplied. `backend/app/reference_retrieval.py` (`retrieve_reference_chunks`) counts embedding query operations separately. |
| Measured stage performance | `backend/app/evaluation_instrumentation.py` (`empty_evaluation_metrics`, `timed_phase`, `mark_stage`) uses `time.perf_counter`; `backend/app/main.py` (`_run_review`) times prerequisite validation, supporting-artifact processing, and context resolution; `backend/app/evaluations.py` (`evaluate_text`, `evaluate_image`) records evidence-plan/retrieval, primary provider, deterministic validation, conditional semantic, final guidance, and end-to-end durations. Stages state `executed`, `skipped`, `failed`, or `not_measured`; unmeasured durations are null. |
| Calls, tokens, cost | `backend/app/ai_provider.py` (`GroqProvider.review`, `GroqVisionProvider.review_image`, `_request_semantic_verification`) counts actual outbound request attempts and captures provider-reported prompt/completion tokens only when present. Cost stays null with `reliable_model_pricing_unavailable`; there is no model pricing configuration. |
| Failure privacy and historical authorization | Provider failures attach sanitized metrics to the existing failure audit record, never submission text or credentials. `backend/app/models.py` already prevents event update/delete; `backend/app/main.py` (`_evaluation_response`) serves the snapshotted rubric version and existing tenant filters prevent foreign workflow reads. |
| Frontend visibility | `backend/app/schemas.py` exposes existing snapshots; `kalai-frontend/src/App.tsx` (`EvaluationDiagnostics`) displays evaluation/retrieval time, calls, token/cost availability, task/role/rubric identity, and reference versions/chunk IDs without rendering stored artifact contents. Legacy rows show unavailable historical context. |

### Stored snapshot and instrumentation examples

Snapshot shape (IDs and text abbreviated; real snapshots keep only the actual bounded
support content/excerpts supplied, and never binary uploads):

```json
{
  "contract_version": "phase4-evaluation-context-v2",
  "tenant_id": 17,
  "performing_role_id": "copywriter",
  "task_definition_id": "task-id",
  "task_version_id": 1,
  "task_schema": [{"key": "campaign_reference", "description": "…"}],
  "typed_inputs": {"campaign_reference": "campaign-204"},
  "responsibilities": [{"responsibility_id": "…", "version": 2}],
  "rubric": {"rubric_version_id": 31, "version": "v3", "criteria": ["…"]},
  "primary_artifact": {"submission_id": 1, "revision_id": null, "sha256": "…", "evaluated_content_status": "evaluated"},
  "supporting_artifacts": [{"artifact_id": 2, "sha256": "…", "evaluated_content_status": "truncated"}],
  "retrieved_evidence": [{"reference_id": 1, "version": 1, "chunk_ids": [1], "excerpts": ["…"]}],
  "evidence_needs": [{"id": "…", "requirement": "…"}],
  "evidence_need_coverage": [{"need_id": "…", "coverage_status": "retrieved"}],
  "context_budget": {"provider_primary_text_max_chars": 40000, "provider_supporting_content_truncated": true},
  "evidence_validation_results": {"…": "…"},
  "semantic_verification_snapshot": {"status": "executed", "input": {"findings": ["…"], "references": ["…"]}, "results": {"…": "…"}}
}
```

Instrumentation shape is separate and contains no submission/reference body:

```json
{
  "context_resolution_ms": 6.391,
  "prerequisite_validation_ms": 6.036,
  "supporting_artifact_processing_ms": 36.127,
  "evidence_plan_generation_ms": 4.157,
  "adaptive_retrieval_ms": 56.514,
  "primary_provider_evaluation_ms": 20.646,
  "deterministic_evidence_validation_ms": 0.223,
  "semantic_verification_ms": 20.508,
  "final_guidance_assembly_ms": 1.28,
  "end_to_end_ms": 160.854,
  "stage_status": {"semantic_verification": {"status": "executed", "elapsed_ms": 20.508}},
  "primary_evaluation_calls": 1,
  "semantic_verification_calls": 1,
  "inference_call_count": 2,
  "input_tokens": 140,
  "output_tokens": 53,
  "estimated_cost": null,
  "estimated_cost_unavailable_reason": "reliable_model_pricing_unavailable"
}
```

The instrumentation values above are the actual values read from both the mocked
review API response and its persisted workflow event; test artifact IDs and contents
are abbreviated in the snapshot example. The mock returned 140 input and 53 output
tokens across the two counted inference calls.

### Phase 4.4 verification and limitations

- `backend/tests/test_phase1.py::test_dynamic_copywriter_task_uses_generic_evaluator`
  checks the API/workflow event snapshot against actual mocked primary and semantic
  provider inputs, exact excerpts, supporting hashes/truncation, usage aggregation,
  measured delays, and snapshot immutability after role/responsibility/task/rubric/
  reference changes and a later submission revision.
- `test_provider_timeout_failure_is_instrumented_without_context_logging` verifies
  failed/timeout metrics appear in sanitized audit details without submission text.
  `test_cross_tenant_submission_and_file_access_are_denied` verifies historical
  snapshot access remains tenant-isolated. Existing legacy Copywriter scoring/gate and
  event immutability tests remain in the full suite.
- Full backend suite: **131 passed, 2 skipped** (133 collected), with one upstream
  Starlette/AnyIO deprecation warning. The isolated dynamic review/sample integration
  passed independently (**1 passed**). Frontend `npm run lint` and `npm run build`
  passed; `python -m compileall -q app tests` passed. No migration was added or
  required.
- Provider usage is unavailable when a response omits metadata; pricing remains
  unavailable because no reliable model-specific rate source exists. Embedding query
  operations are counted separately; no inference is added for metrics. Live model
  accuracy, indexed-passage embedding counts, legacy Copywriter timing, and
  cross-industry browser acceptance remain limitations.
- The Pylance signature-compatibility helper reported the two keyword-based
  `evaluate_text`/`evaluate_image` callers as incompatible, but emitted no matching
  argument diagnostics for `main.py`; both exact call sites pass the declared keyword
  parameters, and the full runtime suite plus the dynamic workflow integration passed.
  This helper-only mismatch remains unsubstantiated as a runtime/type error.

## Scope and evidence standard

The repository contains this Phase 4 summary/verification file but no separate
approved Phase 4 specification or acceptance-test document. The requirement baseline
for this audit is therefore the complete Phase 4 checklist supplied in the task prompt.
This verification supersedes the earlier summary claims where those claims are not
substantiated by implementation or tests.

Classifications:

- **IMPLEMENTED AND VERIFIED** — code path and relevant executable test evidence both
  support the specific requirement.
- **IMPLEMENTED BUT UNVERIFIED** — implementation is present, but the specified
  acceptance/assertion was not executed.
- **PARTIALLY IMPLEMENTED** — only part of the requirement is present or the contract
  is materially incomplete.
- **NOT IMPLEMENTED** — no implementation of the requested behavior was found.

## Requirement traceability matrix

| # | Requirement | Classification | Evidence and remaining gap |
|---|---|---|---|
| 1 | Universal context resolution | **IMPLEMENTED AND VERIFIED for dynamic tasks** | `review_submission` in `backend/app/main.py` resolves one typed `EvaluationContext`; `evaluate_text`/`evaluate_image` pass it to retrieval and provider context construction. `to_retrieval_context` supplies exact pinned task schema/descriptions, typed values, role/responsibility/rubric, authorized brand/product values, task references and support artifacts. The primary artifact and retrieved reference locators (IDs, versions, chunk IDs, exact excerpts) are present. Non-dynamic generic evaluations retain their existing context fallback. |
| 2 | Dynamic evidence planning | **IMPLEMENTED AND VERIFIED with bounded coverage** | `_build_evidence_needs`, `build_retrieval_plan`, and `retrieve_adaptively` in `backend/app/adaptive_retrieval.py` generate stable generic needs and per-need query/coverage records from task, schema/values, deliverables, responsibilities, rubric, primary work, and supporting Markdown. At most 12 initial need queries plus the existing global retry run; excess needs are recorded as budget-limited. |
| 3 | Supporting artifact verification | **IMPLEMENTED AND VERIFIED for context participation** | Authorized Markdown is inspected by retrieval and supplied separately to the evaluator with truncation recorded. JPEG/PNG supporting content remains unevaluated and its visual-evaluation state is explicit; no filename/metadata-based inference occurs. Cross-tenant/owner/file restrictions remain enforced by task validation and review resolution. |
| 4 | Context sufficiency | **IMPLEMENTED AND VERIFIED through evaluation-output tests** | `resolve_context_sufficiency` and `_phase4_outputs` resolve all seven states, retain multiple simultaneous issues, and link issues to evidence needs/responsibilities/criteria. Missing/stale/unavailable/ambiguous/conflicting evidence is unresolved, not proof of compliance or noncompliance; affected definitive criteria/responsibilities are downgraded. |
| 5 | Semantic evidence verification | **IMPLEMENTED AND VERIFIED for conditional findings** | `backend/app/evidence_validation.py` separates locator validity from semantic support; `backend/app/evaluations.py` conditionally batches verification and downgrades unsupported/unverified dependent outcomes; `backend/app/ai_provider.py` uses the existing provider with bounded, untrusted-data framing. Mock tests cover supported, unsupported/contradictory, invalid locators, inconclusive, disabled/unavailable, provider failure, bounded calls, and prompt injection. Same-provider accuracy remains unmeasured and is not independent proof. |
| 6 | Universal guidance output | **PARTIALLY IMPLEMENTED** | Locator/semantic states, requirement coverage gaps, next actions, and multiple sufficiency issues render in `kalai-frontend/src/App.tsx`. Guidance from every strength/improvement and live-model conflict accuracy remain unverified. Legacy Copywriter scoring/gates remain on the specialized route. |
| 7 | Configurable reference categories | **IMPLEMENTED AND VERIFIED for authorized retrieval** | The dynamic task integration retrieves and inspects a custom `campaign_compliance` category using generic category query framing; no registry was added. Existing authorization and category length/storage constraints remain. |
| 8 | Historical snapshots | **IMPLEMENTED AND VERIFIED for dynamic evaluation context** | Snapshots include the same evidence needs, actual supplied per-need references/chunks/excerpts, truncation/budget metadata, and multi-issue sufficiency sent to provider preparation. Existing broader immutability tests after source updates remain unimplemented. |
| 9 | Cost and latency instrumentation | **PARTIALLY IMPLEMENTED** | The stored inference-call count now includes the optional semantic batch, and `provider_ms` includes the conditional call. Context-resolution, evidence-validation, and end-to-end timing remain placeholders; token and cost metadata are `null`; `timed_phase` still has no call sites. |
| 10 | Benchmark framework | **PARTIALLY IMPLEMENTED** | `backend/evaluation/phase4_manifest.json` has 48 DRAFT/unreviewed cases split 12 each across four categories, with four image scenarios. All 48 have empty expected findings, accepted evidence, forbidden evidence, responsibility versions, and adjudication history. `backend/scripts/phase4_benchmark.py` only generates the manifest; it implements none of the requested metrics or scoring gates. |
| 11 | Cross-industry acceptance | **PARTIALLY IMPLEMENTED** | Generic text/image evaluators and dynamic tasks exist; the full backend suite includes a mocked dynamic Copywriter workflow and other generic-role tests. The Phase 3 record documents four-industry acceptance, but it predates Phase 4. No Phase 4-specific isolated Marketing, Manufacturing, Software, and Accounting Input→Review→Output browser scenarios were run in this audit. |
| 12 | Safety and regression | **IMPLEMENTED AND REGRESSION-TESTED** | Phase 4.3 adds mocked sufficiency/retrieval tests and a real-retrieval/mock-provider integration while preserving upload, tenant, legacy Copywriter, and semantic-verification behavior. The full backend suite passed (**130 passed, 2 skipped**), frontend lint/build and targeted compileall passed. No live inference, Groq configuration change, or migration was performed. Cross-industry browser acceptance remains unverified. |

The historical detailed findings below record the pre-Phase 4.3 audit state. For
dynamic evidence planning, supporting artifacts, sufficiency, custom categories, and
the current regression baseline, the Phase 4.3 section above supersedes the older
gap descriptions.

## Detailed findings

### 1. Universal context resolution

**Implementation locations and functions:**
`backend/app/evaluation_context.py` (`EvaluationContext`,
`resolve_evaluation_context`, `to_retrieval_context`,
`with_supporting_content_budget`); `backend/app/main.py`
(`review_submission`, which resolves context from the pinned task version);
`backend/app/evaluations.py` (`evaluate_text`, `evaluate_image`,
`_context_for_provider`, `_phase4_outputs`, `_retrieved_reference_locators`);
`backend/app/adaptive_retrieval.py` (`_dynamic_task_text_info`,
`build_retrieval_plan`, `retrieve_adaptively`); `backend/app/ai_provider.py`
(`_separate_professional_role_context`, `GroqProvider.review`,
`GroqVisionProvider.review_image`).

- Dynamic evaluations resolve the pinned `TaskInputField` schema (including optional
  descriptions), typed input values, role, applicable versioned responsibilities,
  rubric criteria, authorized brand/product context, task-reference pins, supporting
  artifacts, and primary artifact before retrieval.
- `evaluate_text` and `evaluate_image` derive retrieval context and applicable
  responsibilities from the same `EvaluationContext`. `review_submission` does not
  pass a separate raw retrieval-context dictionary for dynamic evaluations.
  Non-dynamic generic evaluations keep the pre-existing fallback.
- Primary artifacts carry submission/file identity, revision, modality, and content
  hash. Supporting artifact metadata/content remains separate from primary work and
  authoritative references; support content is budgeted and truncation is represented.
- After retrieval, `_retrieved_reference_locators` maps diagnostic `source_id` to
  `reference_id` and attaches exact provider-supplied excerpt text, version, category,
  and chunk IDs. The enriched contract is supplied to the provider and stored as the
  evaluation context snapshot.
- Arbitrary dynamic field names and JSON values reach retrieval; schema descriptions,
  rubric criteria, task expectations and bounded support content also contribute.
  Retrieval task-context size and truncation are recorded in `context_budget`.
- Dynamic Copywriter tasks still use the generic evaluator; non-task Copywriter routing
  remains on the specialized evaluator.

**Verification evidence:** `test_dynamic_copywriter_task_uses_generic_evaluator`
in `backend/tests/test_phase1.py` wraps actual `retrieve_reference_chunks`, inspects
mock-provider arguments, and compares the persisted snapshot. It checks arbitrary
fields/descriptions, authorized brand, primary hash/modality, supporting content and
truncation, and retrieved ID/version/chunk/excerpt. The
`test_dynamic_task_version_validation_submission_and_evaluation_snapshot` and
`test_evaluation_context_contract_is_versioned_and_bounded` tests also pass.

### 2. Dynamic evidence planning

`_dynamic_task_text_info` in `backend/app/adaptive_retrieval.py` draws on task
name/description, schema key/label/description/type, all typed input values, expected
deliverables, completion expectations, rubric criteria, and bounded supporting Markdown
text. The planner also uses submission content and responsibility
title/description/outcomes/conditions.

Gaps:

- The task context string is capped at 2,000 characters; `context_budget` records the
  cap, actual pre-cap size, and whether it was truncated.
- Field constraints/options are present in the pinned schema and provider contract but
  are not all serialized into the retrieval query; coverage is not measured per field
  or rubric criterion.
- Retrieval diagnostics define `coverage_ratio` as the count of covered categories
  divided by planned categories. This does not measure coverage for each evidence need.
- Remaining hardcoded cues include `_PRODUCT_CUES`, `_CREATIVE_CUES`,
  `_EXAMPLE_CUES`, `_PLATFORM_CUES`, `_CATEGORY_QUERY_FRAMES`,
  `_CATEGORY_CONTEXT_KEYS`, and `_SUBROLE_FALLBACK_CATEGORY` in
  `backend/app/adaptive_retrieval.py`. These are still used for Copywriter/legacy
  behavior; the generic available-category fallback reduces, but does not remove,
  this profession-specific logic.
- `MAX_RETRIEVAL_RETRIES` is 1, but a retry targets one unmet mandatory responsibility,
  task reference, or category rather than every missing evidence requirement.

Legacy Copywriter retrieval remains covered by the full regression suite; no
Copywriter-specific code was changed.

### 3. Supporting artifacts

For dynamic tasks, `review_submission` in `backend/app/main.py` retrieves each attached
file by tenant, owner, validity, and ID. Markdown/plain-text contents up to 40,000
bytes are decoded. `EvaluationContext.with_supporting_content_budget` bounds aggregate
provider support content to the remaining 40,000-character allowance after primary
text; `content_truncated` and actual character budgets are recorded. The provider
receives support as distinct artifacts in the context rather than as primary text.
Retrieval text independently applies the recorded 2,000-character task-context cap.
The focused dynamic Copywriter integration test inspects actual retrieval and mocked
provider inputs, including an oversized Markdown artifact.

- **Relevant/irrelevant:** no relevance filter separates supporting documents; all
  authorized attached Markdown within budget is supplied. No
  relevant-vs-irrelevant finding acceptance test was run.
- **Unauthorized/cross-tenant:** review queries require the current tenant and submitter
  and valid file row; `validate_task_inputs` rejects foreign artifacts. Existing
  `test_dynamic_task_version_validation_submission_and_evaluation_snapshot` verifies
  foreign artifact rejection; broader file/tenant tests are in the full suite. No
  Phase 4 test asserts that a foreign artifact's bytes never reach the provider.
- **Oversized:** a Markdown file over 40,000 bytes is metadata-only and marked
  truncated. The integration test verifies this provider boundary; aggregate content
  clipping is also marked in the context budget.
- **Prompt injection:** generic text and image provider instructions identify the
  evaluation context, submitted content/image, history, and reference excerpts as
  untrusted data. No adversarial support-document acceptance test was run.
- **Supporting JPEG/PNG:** supporting file bytes are not passed to the evaluation
  provider; only filename/content type/size/hash metadata is stored. The primary image
  is evaluated separately. No image inference was added or performed.

### 4. Context sufficiency

`SufficiencyResult` declares the seven states, but `_phase4_outputs` only selects:

- `stale_reference` when a task-reference diagnostic is stale;
- `unavailable_reference` for unavailable/unapproved task references;
- `missing_authoritative_knowledge` when evaluator missing-evidence lists are nonempty;
- otherwise `sufficient`.

The direct mocked probe showed `missing_context`, `reference_conflicts`, and a
`not_assessable` criterion still result in `sufficient`. Therefore
`missing_submission_information`, `ambiguous`, and `conflicting_requirements` are
not implemented as output states. A stale or unavailable task reference may be
deterministically blocked before evaluation by task validation, leaving the
corresponding evaluator sufficiency state unavailable to the user in that blocked
workflow.

Required task fields, file artifacts, required reference associations, and explicit
`reference_available` prerequisites continue to block review:
`validate_task_inputs` in `backend/app/task_definitions.py` and the task-bound review
gate in `backend/app/main.py` reject invalid submissions before evaluator invocation.
Missing authoritative knowledge is currently recorded as missing evidence/unresolved
guidance and is not itself a deterministic noncompliance gate. The evaluator is still
given the rubric, so independently assessable criteria can be returned; this behavior
has not been verified for all insufficient-context combinations.

Generic contradictory-reference resolution is not implemented. Legacy Copywriter
conflict detection remains separate and tested; it does not establish universal
conflict sufficiency.

### 5. Semantic evidence verification

The following probe records the pre-Phase 4.2 defect. `validate_submission_quotes`
and `validate_reference_quote` tested substring containment only; a locator did not
establish that a quote supported a finding.

**Misleading-evidence probe (no inference):**

- Approved reference: `The product is made from breathable cotton.`
- Generated finding: `The product is waterproof.`
- Supplied locator: a valid reference ID/version/chunk and the exact reference quote.
- Exact quote validation returned `valid`.
- `build_guidance_items` returned `finding_type=evidence_supported` and
  `evidence_validation_state=valid` for the contradictory finding when the quote was
  supplied as evidence.

This defect is addressed in Phase 4.2: supported output now requires a semantic
verification result and valid exact locators; the mocked end-to-end regression confirms
the waterproof finding is downgraded. Tests also cover fabricated IDs, version/chunk
mismatch, quote mismatch, inconclusive, disabled/unavailable, provider failure, bounded
batch size, and both submission/reference prompt-injection framing. No live calls were
made; model accuracy remains unmeasured.

### 6. Universal guidance and compatibility

`GuidanceItem` has separate locator and semantic states, requirement, submission and
reference evidence, exact reference locators, explanation, corrective action,
missing-information, uncertainty, responsibility IDs, and rubric-criterion IDs.
Evidence-supported output requires both `semantic_support_state=supported` and
`locator_validation_state=valid`; disabled, unavailable, inconclusive, or unsupported
results are unresolved and definitive affected findings are downgraded.

- Rubric findings that do not require semantic verification remain suggestions;
  support-sensitive findings are unresolved unless both dimensions validate.
- Unresolved items are generated for missing evidence and unresolved responsibility
  states; conflicting items remain separate.
- The React renderer displays locator and semantic state and exact reference
  ID/version/chunk/quote locators.
- Historical results remain parseable because Phase 4 response fields are optional or
  defaulted in `EvaluationDraft` and the frontend. The browser check below did not
  exercise a Phase 4 result rendering.

Legacy Copywriter score calculation, mandatory gates, critical unsupported-claim gate,
and conflict gate remain on the pre-existing specialized path. The full suite includes
`test_weighted_score_and_mandatory_pass_gates`,
`test_critical_unsupported_claim_blocks_automatic_pass`,
`test_conflicting_product_sources_are_reported_and_block_pass`, and
`test_dynamic_copywriter_task_uses_generic_evaluator`; all passed.

### 7. Configurable reference categories

The category input schema accepts a generic lowercase slug rather than a fixed enum.
`_select_references_with_diagnostics` collects approved tenant/role categories and
passes them to `build_retrieval_plan`; unknown categories receive generic query
framing, priority `99`, and the default per-category limit. A no-inference planner
probe with `maintenance_standards` produced that category in the plan and included a
dynamic input value in its query.

This verifies planner support, not administrator authorization/UI configuration or
end-to-end retrieval. Existing priority/default maps still influence ranking. The
model column is declared `String(40)` while schema category fields permit up to 80
characters; long-category portability should be checked before claiming arbitrary
category support without qualification.

### 8. Historical snapshots

`EvaluationEvent` stores context, sufficiency, and instrumentation JSON. For dynamic
evaluations, the context snapshot now includes the contract version, tenant/owner/role,
pinned task schema/descriptions and typed values, applicable responsibility versions,
rubric criteria, authorized brand/product values, primary artifact identity/modality/
revision/hash, supporting metadata/content and truncation, task reference associations,
retrieved reference versions/chunk IDs/exact excerpts, and provider/model metadata.
`test_dynamic_copywriter_task_uses_generic_evaluator` compares the actual mocked
provider context to the persisted context snapshot for the task inputs, schema,
supporting artifacts, and retrieved references. Broader immutability assertions after
reference, responsibility, and rubric updates remain unimplemented.

### 9. Cost, latency, and bounds

The actual mocked `_phase4_outputs` instrumentation probe returned:

| Field | Observed value/availability |
|---|---|
| Context resolution | `0.0 ms` placeholder; not timed |
| Retrieval | Copied from retrieval diagnostics (`1.23 ms` in the probe) |
| Evidence validation | `0.0 ms` placeholder; not timed |
| Provider | Evaluator-local time, including conditional verification, is now stored; no upstream usage metadata |
| End-to-end | `0.0 ms` placeholder; not timed |
| Inference calls | Base call plus at most one conditional verification call |
| Input/output tokens | `null`; provider usage is not extracted |
| Estimated cost | `null`; no rate/usage calculation is implemented |
| Termination | `completed` default; no detailed failure/stop reason in successful result |

`timed_phase` exists but has no call sites. Retrieval is bounded to one retry,
`MAX_ADAPTIVE_RESULTS=12` (with required references allowed to raise the effective
selection floor), task input JSON is limited to 20,000 characters, responsibility
context to 24,000 serialized characters, retrieval queries to 4,000 characters,
dynamic retrieval task text to 2,000 characters, and text/provider input to 40,000
characters. Chunk matches are deduplicated by chunk ID. These limits are implementation
facts, not evidence that the required per-phase instrumentation is functioning.

### 10. Benchmark framework and readiness

Manifest inspection confirmed 48 cases: 12 Marketing, 12 Manufacturing, 12 Software,
and 12 Accounting.
Each category has four cases each for compliant, noncompliant, incomplete, ambiguous,
conflicting-reference, missing-knowledge, irrelevant-reference, prompt-injection,
text, image, stale-reference, and supporting-artifact scenarios. Four cases are
`work_type=image`; the other 44 are `work_type=text`.

All cases are `DRAFT` and `unreviewed`; `live_model_allowed=false`. All 48 have empty
expected findings, acceptable evidence, forbidden evidence, responsibility versions,
and adjudication history. `pinned_context` contains task/rubric version 1 but has no
reference versions. Thus the manifest is a scenario scaffold, not 48 labeled test
cases.

`phase4_benchmark.py` only builds/writes this JSON. It does not execute cases or
calculate retrieval recall/relevance, responsibility-state precision/recall/macro-F1,
evidence correctness, unsupported-claim rate, false-positive/negative rates,
actionability, consistency, latency, or inference cost. No requested metric is
implemented in this runner. DRAFT/unreviewed cases cannot currently produce an
accuracy score because no scoring runner exists; a future runner must explicitly
refuse to score non-reviewed cases. Synthetic labels must remain human-unapproved
until actual review/adjudication.

### 11. Cross-industry and browser acceptance

No Phase 4-specific isolated browser acceptance was executed. The two shared browser
pages were inspected read-only:

- `http://127.0.0.1:5176/users` displayed an existing Admin role-management page.
- `http://127.0.0.1:5181/submissions/1` displayed an existing Phase 3 mocked review
  without Phase 4 sufficiency/guidance output.

Neither page was used for mutations. They do not establish Phase 4 acceptance. No
dedicated Phase 4 backend/frontend server was started because the shared pages were
existing acceptance environments and no new isolated browser fixture/session was
prepared. The Phase 3 document's prior four-industry acceptance predates these Phase 4
requirements and is not counted as Phase 4 evidence.

Required follow-up is four isolated mocked Input→Review→Output workflows for Marketing
Copywriter, Manufacturing Quality Inspector, Software QA Engineer, and Accounting
Accounts Executive, covering text and supported primary-image review, new sufficiency
and guidance output, and a browser rendering check. This acceptance must seed fresh
tenant/task/reference/rubric data and not reuse the shared browser databases.

### Prior Phase 4 baseline safety and migration evidence (before Phase 4.1)

Before validation, the following fresh session-local targets were checked absent:

- Test DB: `sqlite:///C:/Users/Percy_Venom/.copilot/session-state/12f8b7a7-e415-4107-b600-a6c1e682f1ce/files/phase4-run-test.db`
- Migration DB: `sqlite:///C:/Users/Percy_Venom/.copilot/session-state/12f8b7a7-e415-4107-b600-a6c1e682f1ce/files/phase4-run-migration.db`
- Storage: `C:\Users\Percy_Venom\.copilot\session-state\12f8b7a7-e415-4107-b600-a6c1e682f1ce\files\phase4-run-storage`
- Embedding cache: `C:\Users\Percy_Venom\.copilot\session-state\12f8b7a7-e415-4107-b600-a6c1e682f1ce\files\phase4-run-embeddings`

Tests ran in-process through the backend test client; the imported backend module path
was the workspace's `backend/app/main.py`. `PYTHON_DOTENV_DISABLED=1` was set and
`dotenv.load_dotenv` was explicitly disabled in the validation process. The effective
provider key was empty (`GROQ_API_KEY` presence checked false); the opt-in live vision
test flag was removed. Storage was set to local and the embedding test functions were
deterministic/mocked by `backend/tests/conftest.py`. No service process was launched.
The frontend's source default API target is `http://localhost:8000`; the build does
not contact it. Host-side `netstat` returned no matching listeners on the checked
candidate ports 5176, 5181, 8301, 8302, or 5182; the attached browser pages are not
treated as isolated test services. Existing development data/services were not mutated.

Prior baseline validation results:

- Backend: **102 passed, 2 skipped** (104 collected), one existing Starlette/AnyIO
  deprecation warning. The three Phase 4 contract tests are included in these counts.
- Frontend: `npm run lint` passed; `npm run build` passed (`tsc -b` and Vite).
- Migration: fresh isolated SQLite database upgraded from empty through
  `0015_phase4_evaluation_context` (head).
- Live inference: not performed. No model accuracy claim is made.
- Browser acceptance: not performed for Phase 4.

## Pre-Phase 4.1 direct no-inference probes

The following context probe reflects the incomplete pre-Phase 4.1 wiring; its context
finding is superseded by the Phase 4.1 mocked integration test and updated verification
above. The remaining probes still describe gaps outside Phase 4.1.

These are focused Python probes, not additional pytest cases and not model-accuracy
measurements:

1. A custom `maintenance_standards` category and an arbitrary dynamic input value
   appeared in a generic retrieval plan.
2. The exact breathable-cotton quote was accepted by locator validation while the
   contradictory waterproof finding was returned as `evidence_supported` /
   `valid`.
3. Before Phase 4.1, `_phase4_outputs` returned an empty task schema, no primary
   artifact, and no reference associations from diagnostics using the source-record
   shape. The dynamic path now has integration coverage for these fields.
4. Instrumentation returned zero for context, provider, evidence-validation, and
   end-to-end time; retrieval latency was copied; tokens and cost remained null.
5. State probe returned `missing_authoritative_knowledge`, `stale_reference`, and
   `unavailable_reference` for their corresponding inputs. Missing context,
   `not_assessable` ambiguity, and conflicting-reference diagnostics returned
   `sufficient`.

At the time of this earlier probe, no semantic-verification provider interface
existed. Phase 4.2 adds mocked response coverage, documented above.

## Smallest changes needed to close gaps

| Gap | Smallest next change | Dependencies |
|---|---|---|
| Dynamic context integration | **Closed in Phase 4.1** for dynamic tasks. Broader snapshot immutability after source updates remains. | `main.py`, `evaluation_context.py`, `evaluations.py`, `adaptive_retrieval.py`; mocked integration tests. |
| Evidence planning/coverage is category-based | Add a bounded list of per-requirement evidence needs from field descriptions/values, task expectations, responsibility outcomes, rubric criteria, submission, and supporting text; calculate coverage against those needs while retaining legacy Copywriter category fallback. | `adaptive_retrieval.py`; planner tests plus Copywriter regressions. |
| Supporting-document behavior | Actual authorized Markdown, retrieval/provider context, oversized metadata-only handling, and context-budget metadata are verified. Relevant-vs-irrelevant findings, adversarial injection cases, and foreign-file exclusion at the provider boundary remain. | `main.py`, `evaluations.py`, `ai_provider.py`; isolated artifact tests. |
| Missing sufficiency states/conflicts | Add a deterministic sufficiency resolver for missing submission data, ambiguity, conflicts, stale/unavailable versions; preserve prerequisite gates and keep knowledge gaps unresolved rather than noncompliant. | `evaluation_context.py`, `evaluations.py`, task/reference diagnostics; table-driven tests. |
| Conditional semantic evidence verification | **Closed in Phase 4.2 for bounded support-sensitive findings.** The same-provider verifier is not independent proof and model accuracy remains unmeasured. | `backend/app/evidence_validation.py`, `backend/app/evaluations.py`, `backend/app/ai_provider.py`, `backend/app/config.py`; mocked tests in `backend/tests/test_phase4_evidence_verification.py` and the real-retrieval test in `backend/tests/test_phase1.py`. |
| Guidance labels/rendering incomplete | **Partially closed in Phase 4.2.** Locator/semantic states and reference locators render; guidance from all strengths/improvements and broader conflict derivation remain. | `backend/app/evidence_validation.py`, `kalai-frontend/src/App.tsx`; further universal-guidance tests. |
| Snapshot immutability | Context fields listed in Phase 4.1 are captured and compared to mocked provider inputs. Test immutability after reference, responsibility, and rubric updates. | `evaluation_context.py`, `evaluations.py`, `main.py`, snapshot tests. |
| Instrumentation placeholders | Time resolution/retrieval/validation/provider/end-to-end at actual call sites; propagate provider usage only when returned; keep unknown tokens/cost null; record failure/termination and bounded calls/retries. | `evaluation_instrumentation.py`, `evaluations.py`, provider response metadata, instrumentation tests. |
| Benchmark is only a manifest generator | Curate expected findings/evidence/context with human reviewers without marking synthetic cases approved; implement an offline runner with explicit reviewed/adjudicated gate and the requested metrics. | Manifest schema/data, `phase4_benchmark.py`, mocked evaluator/retrieval; human review required before scoring. |
| Cross-industry/browser verification absent | Add fresh isolated data fixtures and run all four mock workflows in a dedicated browser environment with independent DB/storage/cache, explicit API base, free dedicated ports, dotenv disabled, and no inference key. Assert rendered Phase 4 states and fields. | Test fixtures/API/UI; environment isolation and browser tooling. |

## Live accuracy boundary

Actual model accuracy remains **unmeasured**. It requires a human-reviewed, authorized
reference corpus and adjudicated expected findings/evidence, followed by separately
approved inference runs with exact provider/model, usage, latency, and cost recorded.
Mocked-provider behavior, deterministic locator checks, synthetic DRAFT cases, and
these probes are not live accuracy evidence.

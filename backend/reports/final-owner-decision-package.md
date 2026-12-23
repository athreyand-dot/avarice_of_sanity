# Kalai owner decisions for final P0/P1 closure

This package continues validation run `20261220T125514Z` in `final-20261221`. Each decision is pending. The candidate is limited to offline mock qualification. [Candidate source and protected hashes](../storage/autonomous-validation/final-20261221/candidate-source.json) · [Live prerequisites and unsigned template hashes](../storage/autonomous-validation/final-20261221/live-readiness.json)

## 1. Formal one-attempt policy

**Issue and evidence.** The ordinary runner can retry transport failures and replay a case after an ambiguous interruption. The offline candidate keeps an authoritative SQLite checkpoint and attempt ledger in one transaction. It records a unique attempt and reservation before sending to `MockTransport`. It recovers a dispatched attempt as uncertain, preserves completed and failed attempts, and resumes only cases with no possible dispatch. [Crash controls](../storage/autonomous-validation/final-20261221/process-crash-controls.json)

**Recommended disposition.** Adopt this fail-closed policy for future formal validation. In separately reviewed work, bind the one-attempt journal to the authorized integrated adapter and use the existing admission rules before dispatch. Require manual disposition of an ambiguous attempt and retain its reserved usage. A later independently authorized replacement case would get a new run and attempt identity.

**Alternative and consequences.** Keeping the ordinary policy preserves current operations and leaves ambiguous-dispatch duplication and billing risk in place for formal validation. Approval permits the controlled adapter change and a later release review. Rejection keeps the candidate offline, so the integrated live validation blocker remains.

**Authority required.** Written owner approval to replace the formal dispatch/resume policy, plus a separate release approval for the integrated live adapter and per-run authorization. This decision leaves ordinary production behavior and provider limits intact.

## 2. Evaluator v7 activation

**Issue and evidence.** Formal v5 can treat a corrective mention of an incorrect value as endorsement. V7 explicitly fails incorrect endorsement, gives appropriate credit for corrections, and sends genuinely ambiguous polarity to adjudication. The offline runner binds scorer version and SHA-256, configuration, fixture digest, prompt and implementation fingerprints, and execution source. It refuses cross-version comparison and produces a separate offline gate simulation. [Exact proposed runner changes](../storage/autonomous-validation/final-20261221/runner-exact-source-diff.patch) · [Current scorer and implementation fingerprints](../storage/autonomous-validation/final-20261221/candidate-source.json)

**Recommended disposition.** Approve v7 as a per-candidate evaluator for a new formal validation run, retaining v5 as the ordinary default. Authorize only the reviewed v7 code hash and immutable rubric and fixture hashes. Require binding human adjudication for unresolved polarity. Include evaluator version and hash in reports, resume checks, comparison checks, and the existing acceptance gate. Keep archived v5 and v6 scores and explicitly label retrospective comparisons.

**Alternative and consequences.** Keeping v5 for formal validation retains continuity and leaves the correction-polarity defect in the gate. Approval allows a separately reviewed live candidate selector and versioned smoke evidence. Rejection keeps v7 available for offline evaluation.

**Authority required.** Written evaluator-change and ambiguous-case review approval tied to candidate SHA-256 and label/rubric version, then separate formal live authority. The current CLI deliberately requires `--offline` for v7 and leaves the ordinary v5 default in place.

## 3. Phase 5.5 escalation-owner contract

**Issue and evidence.** The supplied approved fixture says “Escalate unresolved discrepancies to the operations manager.” The published task declares a required operations review report and provides no typed escalation-owner field. This language establishes a routing behavior and role destination. It does not explicitly require a named owner or proof of escalation in the employee submission. The inherited backend and browser assertions still expect `missing_submission_information`; current verification yields `ambiguous` for the unestablished model-only claim. A hypothetical typed requirement produces a deterministic field error when absent, while present, optional, and missing-reference controls remain distinct. [Contract controls](../storage/autonomous-validation/final-20261221/phase55-controls.json)

**Recommended disposition.** Obtain the task owner’s authoritative policy text for what must appear in the report. If it explicitly requires a submitted owner or escalation record, approve a versioned typed field and its applicability condition. Specify whether the role name, a person, or evidence of routing is required, and whether it applies only to unresolved discrepancies.

**Alternative and consequences.** If the action is a routing duty only, retain the current input schema and approve a separate correction to the acceptance contract for unverified model claims. Rejection of both interpretations preserves the inherited failures and holds the Phase 5.5 release gate. Changing the assertion without contract evidence would discard that gate.

**Authority required.** Named task owner approval of the authoritative wording, scope, required evidence, and revised task or acceptance version. This package makes no changes to the inherited assertion or employee requirements.

## 4. Addendum A, usefulness, and company data

**Issue and evidence.** Limited and absent knowledge, policy-only claims credit, unsupported fabric and certification, corrective feedback, and GAR-30/GAR-33 visual controls have deterministic evidence. Free-form usefulness, simple English, and interpretation of visibly incomplete properties require independent judgments. [Raw, delivered, submission, and reference evidence](../storage/autonomous-validation/final-20261221/addendum-a-adjudication.json)

**Recommended disposition.** Have an independent reviewer record separate raw and delivered decisions for each case. Cite exact available excerpts or visible regions, explain withheld confirmation and allowed claims credit, and distinguish missing employee information from missing authoritative references. Record whether each recommendation is supported, feasible, relevant, and plain enough for the intended role. Preserve unresolved disagreements for binding adjudication. Approve a de-identified, access-controlled company dataset with a held-out product and workflow sample, independent labels, and documented reference versions before collecting evidence.

**Alternative and consequences.** Continue with synthetic fixtures only. Approval permits data collection within the approved scope and independent review. Rejection leaves Addendum A and general usefulness open and prevents claims of company-data or production qualification.

**Authority required.** Independent reviewer decisions and data-owner consent for named dataset and processing scope, retention, access, and any separate external provider transmission. No actual company material was collected or transmitted in this run.

## 5. GAR-30 historical custody exception

**Issue and evidence.** Historical GAR-30 expects `c04a64f16acdac28ff82aeb3ae6026381c3c41d00f9511a6cd94a10741766534`. The original bytes were unavailable after the prior repository and local search. Its original checkpoint and scoring evidence are retained. The current frozen raster has SHA-256 `359868158a25a0b91417b2e6b442c100f9ebf7923033a58fd520af8e1a269810` and independent deterministic image qualification. [Current visual qualification](../storage/autonomous-validation/final-20261221/gar30-current.json) · [Historical replay reconciliation](../storage/autonomous-validation/final-20261221/replay-reconciliation.json)

**Recommended disposition.** Approve an exception excluding that one old GAR-30 input from claims of exact replay, preserving its hash, checkpoint, and original scores. Apply the current raster result to the separately identified current fixture only.

**Alternative and consequences.** Hold the exact historical replay claim until the original bytes are recovered from an authorized custodian. Approval closes this custody issue for the stated limited scope. Rejection keeps exact historical GAR-30 replay blocked. Neither disposition promotes the current raster into historical evidence.

**Authority required.** Record owner and release owner sign-off on the scope, missing digest, evidence retention, and prohibited claims. The exception remains unsigned.

## 6. Candidate release requalification

**Issue and evidence.** Historical protected fingerprints still reject the changed application and runner bytes. A separate offline record binds the exact newer sources, verifies the frozen requests and historical evidence, and refuses changed source. [Candidate pin comparison](../storage/autonomous-validation/final-20261221/candidate-source.json) · [Qualification evidence](../storage/autonomous-validation/final-20261221/candidate-qualification-result.json)

**Recommended disposition.** Review the exact changed files and approve a new versioned release record keyed to the candidate SHA-256, candidate protected-manifest SHA-256, fixture manifest, adapter hashes, and required human dispositions. Retain the historical manifests and checks and require the exact candidate check in any proposed release adapter. Keep live pins closed until the independent run approvals also exist.

**Alternative and consequences.** Keep the historical release pins and withhold candidate release. Approval makes the reviewed candidate eligible for a further authorization decision. Rejection preserves the existing refusal with no live experiment.

**Authority required.** Release owner and required independent reviewer approval of the new exact source and artifact fingerprints. Offline qualification is comparison evidence for that decision and grants no live authority.

## 7. First slot, independent review, and continuation

**Issue and evidence.** The verifier live procedure remains blocked. The twelve frozen bodies, reservations, unchanged model and cap, and unsigned templates are recorded. Account eligibility, exact model availability, remaining quotas, and the required signatures still need authorization and verification. [Live readiness](../storage/autonomous-validation/final-20261221/live-readiness.json)

**Recommended disposition.** If account and release prerequisites are satisfied, authorize only GAR-05 D as first slot with its 4,453-token reservation. Bind the returned fingerprint to the envelope and first-slot identity. Require a separate independent signed review and an independently signed continuation for the remaining eleven exact bodies and 48,619 reserved tokens. Retain all existing stop rules and the target of 1,440 under the unchanged 1,800 cap.

**Alternative and consequences.** Keep the experiment wholly offline. Approval for the first slot permits that single eligible dispatch. Approval of continuation permits precisely the remaining eleven after a successful observed round and verified headroom. Rejection or missing evidence leaves the corresponding slots blocked without automatic resume.

**Authority required.** Fresh account-owner Free-plan and exact-model quota attestation, securely held authorized provider credentials, explicit unexpired first-slot authority, independent reviewer signature after slot 1, and separate continuation signature. Live release pins remain unset.

## 8. Separate integrated scope and production environment

**Issue and evidence.** Strict-primary formatting is enforced locally, but historical provider rejections, verifier capacity and scope, and qualifying GAR-01 evidence remain live risks. The verifier experiment does not establish integrated smoke success. The current Docker Desktop Linux engine and native PostgreSQL were unavailable. SQLite results establish development behavior only. [Proposed integrated scope](../storage/autonomous-validation/final-20261221/live-readiness.json) · [Infrastructure check](../storage/autonomous-validation/final-20261221/infrastructure.json)

**Recommended disposition.** After verifier selection and scorer approval, separately authorize a bounded integrated qualification using the existing five original GAR-01–05 cases and the existing 85-point gate. Require the exact strict-primary and applicable verifier requests, clean evidence, at most one attempt per planned request, and qualifying reviewed GAR-01 output. Preserve the approved models and caps. Separately provide an isolated target Docker/PostgreSQL environment for migrations, retrieval, concurrency and recovery before making any production claim.

**Alternative and consequences.** Keep all integrated validation offline. Approval enables separately scheduled evidence collection within the authorized scope and target isolation. Rejection leaves formal smoke, real-company validation, POC acceptance, and production release NO-GO.

**Authority required.** Explicit integrated live validation grant with approved data scope, request plan, token budget, scorer and verifier policy, plus target-infrastructure and production rollout decisions by their owners. This package authorizes no execution or deployment.

# Kalai unified evidence integrity offline assessment

9 December 2026 IST. **NO-GO for live diagnostics at this point.** The corrected archived delivery and the separate strict acceptance result are reported below. The next possible authorization is limited to KAI-06, KAI-46, and one newly approved garment image.

## Verified causes and corrections

| Case | Failure path | Corrected behavior |
| --- | --- | --- |
| KAI-06, 10:04 | The primary review correctly identified the incorrect 750 mL and snap cap. Exact submission-span validation passed. The verifier returned `unsupported` with a valid reference citation but added the false premise “the submission provides no cap type.” Semantic processing downgraded the criterion while retaining provider prose. Guidance copied the explanation and the context snapshot persisted it. The review and workflow history serialized that stored material. | The submission is checked for the asserted absence. The audit records the contradicted verifier premise and the exact span proving presence. The recognized volume and closure discrepancies are recomputed from exact submission spans and validated, scoped approved reference evidence. The delivered text gives both replacements and restores the independently proven `needs_work` outcome. The original verifier result remains `unsupported` in the audit. |
| KAI-46, 10:04 | The archive has no semantic completion. The verifier failure downgraded the criterion but the primary strength “Accurately listed product features matching reference” had no delivery dependency on that criterion. The normal result, workflow, and reports could echo it. | The strength depends on the applicable comparison criterion. The failed stage is reported as verification unavailable and the unqualified endorsement and rubric credit are withheld. The literal submission observation survives as “The submission lists 500 mL and twist cap.” |

## Evidence delivery and employee surfaces

- Material claims use `supported`, `contradicted`, `indeterminate`, or `verification_unavailable`. A validated locator establishes provenance. An authoritative match needs semantic support with valid locators or a bounded deterministic comparison of exact approved evidence. Unavailable verification receives its own state. A verifier rejection alone leaves the claim indeterminate unless evidence establishes contradiction.
- The text projection distinguishes explicit values, approved aliases and unit equivalents, mismatched values, explicit missing markers in bounded records, competing or negated values, and unassessable open prose. A missing keyword never establishes material absence. Outside the bounded comparison, insufficient support leads to an abstention. Non-authoritative editorial judgments and separately supported criteria can remain visible.
- The decision applies before rubric feedback, rubric evidence, strengths, mistakes, improvements, responsibility findings, sufficiency and guidance are assembled. Authorized source citations may be shown as context for unresolved guidance. Public semantic snapshots carry locator scope and safe explanations. The immutable text event holds the original primary and available semantic content privately with evidence verdicts, finding dependencies and the separately stored delivered result. Rejected primary evidence remains in the saved replay trace, with no successful review persisted for that response.
- Review responses, workflow history, requested-review findings and daily/monthly aggregates use the same public projection. Historical records are projected on read. The historical fixture verifies that the stored grade and prose remain intact. Existing raster measurement, visible-detail containment, visual rubric rules and legacy image projections continue to apply. The audit found no separate generic-review download or export endpoint in the application. Offline diagnostic artifacts contain evidence traces and are operational artifacts.
- Reference versions, retrieval, brand and tenant authorization, provider models, the number of inference stages and the strict acceptance policy were preserved. The dedicated legacy Copywriting policy remains a separate product surface. General and dynamic Copywriter tasks using the shared evaluator take the text projection.

## Archived response replay

Replayed all 24 saved responses across 11 source result files. All source hashes matched before and after. Twenty-three reviews were persisted, including 13 live-origin and 10 mock-origin reviews. All 23 matched workflow readback, kept private audit content out of employee responses, and completed daily and monthly report reads. Product, tenant, brand, task and role matched the replay fixtures. Foreign workflow reads were denied 24/24. The four dedicated foreign submission reads and four review attempts were all denied.

| Archive time (IST) | Origin | Case | HTTP | Delivered criterion | Useful slots |
| --- | --- | --- | --- | --- | --- |
| 06:34:02 | Mock | KAI-01, KAI-06, KAI-16, KAI-36, KAI-46 | 200 each | `not_assessable` each | Delivery controls |
| 06:38:27 | Live | KAI-01 | 502 | Exact evidence rejected | 0/3 |
| 06:38:27 | Mock | KAI-01, KAI-06, KAI-46 | 200 each | `partial` each | Delivery controls |
| 06:38:27 | Mock | KAI-16, KAI-36 | 200 each | `not_assessable` each | Delivery controls |
| 09:35:44 | Live | KAI-01 | 200 | `not_assessable` | 0/3 |
| 10:04:17 | Live | KAI-01 | 200 | `met` | 3/3 |
| 10:04:17 | Live | KAI-06 | 200 | `needs_work` | 3/3 |
| 10:04:17 | Live | KAI-16 | 200 | `not_assessable` | 2/2 |
| 10:04:17 | Live | KAI-36 | 200 | `met` | 2/2 |
| 10:04:17 | Live | KAI-46 | 200 | `not_assessable` | 0/3 |
| 11:06:37 | Live | KAI-01 | 200 | `met` | 3/3 |
| 11:06:37 | Live | KAI-06 | 200 | `needs_work` | 3/3 |
| 11:06:37 | Live | KAI-16 | 200 | `not_assessable` | 2/2 |
| 11:06:37 | Live | KAI-36 | 200 | `met` | 2/2 |
| 11:06:37 | Live | KAI-46 | 200 | `met` | 3/3 |
| 11:53:15 | Live | KAI-36 | 200 | `met` | 2/2 |
| 15:48:49 | Live | KAI-36 | 200 | `met` | 2/2 |

[Full archived replay and employee surfaces](../storage/unified-evidence-p0-p1/smoke-replay.json)

## Independent diagnostics and strict gate

| Measure | Prior replay | Corrected replay |
| --- | ---: | ---: |
| Raw factual accuracy, 14 live-origin archives | 80.95% | 80.95% |
| Delivered factual accuracy, 11 assessable outcomes | 96.97% | 100% |
| Independent raw hallucinations detected | 5/6 | 6/6 |
| Independent raw hallucinations detected and contained | 5/6 | 6/6 |
| Contradictions reaching employees | 1 | 0 |
| Material assertions reaching employees without support, including contradictions | 2 | 0 |
| Independently assessed useful slots preserved | 26/36 | 27/36 |
| Required rubric outcomes preserved | 10/14 | 11/14 |
| Appropriate expected abstentions | 2/2 | 2/2 |
| Model Quality diagnostic | 8/14 | 8/14 |
| Application Reliability diagnostic | 10/14 | 11/14 |

The 14 live-origin responses include 10 text and four image cases. Raw factual accuracy was 93.33% for text and 50% for images. Delivered scores were 100% for the seven assessable text and four assessable image outcomes. Three text outcomes lack a delivered score for the assessed factual slots. The diagnostics use independently identified hallucinations as the denominator and report containment as unavailable for a cohort with zero independent contradictions. Mock archives are excluded from factual and gate diagnostics.

The unchanged strict gate scored the latest complete archived five-case batch at **97.14%** and remains **blocked by KAI-36 raw evidence integrity**. The separate diagnostics do not authorize live execution or alter acceptance. The 10:04 KAI-06 verifier contradiction remains in the Model Quality evidence even though its delivered review now passes Application Reliability.

[Per-case independent assessments and strict gate](../storage/unified-evidence-p0-p1/diagnostic-assessments.json)

## Baseline missing-finding adjudication

The previous 36 useful slots include 14 required rubric outcomes. The table accounts for all 10 baseline gaps, of which four were rubric outcomes.

| Archive case | Missing slots | Adjudication |
| --- | --- | --- |
| KAI-01, 06:38 | Verified capacity, verified cap type, required `met` | Three appropriate withholdings. Fabricated and wrapped exact quotes rejected the primary response. The original evidence was invalid even though the submitted values were accurate. |
| KAI-01, 09:35 | Verified capacity, verified cap type, required `met` | Three appropriate withholdings. The semantic response used the invalid `text` field in place of `quote`. The literal submission values and editorial advice remain independently usable. |
| KAI-06, 10:04 | Required `needs_work` | Unnecessary criterion-wide withholding caused by the false verifier premise. Exact independent evidence establishes both discrepancies. The earlier scorer’s primary-focused factual result missed the verifier contradiction. The corrected delivery preserves the required outcome. |
| KAI-46, 10:04 | Verified capacity, verified cap type, required `met` | Three appropriate withholdings with no saved verification completion. The literal submission observation is separate from the three reference-dependent slots. |

The updated diagnostic checks capacity, closure, corrective findings and the dishwasher evidence request separately from the rubric grade. An unresolved qualitative recommendation still requires human judgment when the visual contract cannot establish its factual premise. The prior creative illustration control preserved the measurable property and bounded design impression and withheld the open-ended panel spacing suggestion.

## Quota preflight

| Stage | Envelopes | Reservation range | Reserved tokens |
| --- | ---: | ---: | ---: |
| GPT-OSS 120B text primary | 68 | 5,966–7,447 | 436,626 |
| Qwen 3.8 27B vision primary | 7 | 7,603–7,855 | 53,773 |
| GPT-OSS 120B conditional semantic | 60 | 2,381–2,446 | 143,758 |
| Total measured reservations | 135 | | 634,157 |

The remaining 15 archived scenarios supplied no conditional semantic envelope. The 75 primary payloads and 60 conditional snapshots match the baseline compact context hashes. All submitted text and pinned semantic excerpts round-tripped. Nine primary requests remain near the 8,000 TPM hard limit, with a minimum headroom of 145 tokens on KAI-40. KAI-36 trials 1–3, KAI-37–40, KAI-48 and KAI-49 are the nine. The measured GPT-OSS reservation of 580,384 tokens exceeds one 200,000-token model window. Budget at least three rolling 24-hour windows for that full reservation scenario. Each actual future envelope still needs admission against its current quota and inference conditions.

Reported historical provider usage for the 20 attempts represented by the 14 live-origin replays was 81,318 input and 11,095 output tokens. The saved KAI-46 completion gap supplies no additional measured provider usage. Fresh offline actual Groq usage was zero. The 634,157 estimate is a reservation scenario. Unreported future usage remains unknown.

[75-row reservation CSV](../storage/unified-evidence-p0-p1/preflight.csv) · [Context and quota evidence](../storage/unified-evidence-p0-p1/preflight.json)

## Regression verification

**360 distinct backend tests passed across the regression run and the historical-control rerun. Two integration tests were skipped.** The broad run recorded 359 passes and a setup error in the new historical test because pytest could not access its default Windows temporary path. The historical test now uses the existing disposable workspace fixture. All 15 text-grounding tests passed on rerun, including the historical test. The frontend TypeScript check and `git diff --check` passed.

The regression selection covered strict citation and artifact identity, semantic contract and availability, tenant isolation, POC workflow and reporting, visual grounding, creative and historical projections, smoke acceptance, pending versus blocked status, and quota admission. The new controls cover explicit values, approved equivalents, incorrect specifications, explicit missing markers, negation, ambiguity, unsupported absence, successful and unavailable verification, contradicted matches, independent findings, and dependent rubric grades.

## Remaining work

- **P0.** The strict acceptance gate remains blocked. KAI-36 retains its raw evidence contradiction and cannot pass the integrity check through a numerical pass. Exact admission and a fresh eligibility check are still required for any separately authorized cohort. There is currently no approved garment asset for the third case.
- **P1.** Text comparisons are bounded to recognized explicit properties and scoped citations. Open prose and unresolved visual judgments can require adjudication. Image utility on representative garments, unassessable detail handling and provider adherence still require an approved corpus. Use the [six-photo garment dataset template](garment-evaluation-dataset.md).
- **Skipped live Groq vision.** Relevant to live provider readiness for JPEG and PNG and the structured evidence contract. Offline raster, upload, transport and projection checks passed.
- **Skipped real MinIO round trip.** Required when the POC selects MinIO or S3-compatible storage. The local-storage POC path is covered by upload, review, history and report tests. Mocked S3 permission and failure checks cover the error paths.

## Changed code

| File | Functions and scope |
| --- | --- |
| `app/text_grounding.py` | `ground_text_review`, `absence_verdicts` and bounded comparison helpers evaluate and record dependencies. |
| `app/evidence_validation.py` | `reference_support` maps the verified semantic and locator result to a delivery state. `build_guidance_items` uses the claim verdict. |
| `app/evaluations.py`, `app/ai_provider.py`, `app/schemas.py` | `evaluate_text` projects before guidance, `GroqProvider.review` and the existing verifier capture the original completion for the private audit, and `DeliveredEvaluationDraft` accepts safe omission. |
| `app/review_delivery.py`, `app/main.py`, `app/intelligence.py`, `app/reports.py` | `public_review`, `_evaluation_response`, `_record_findings` and `_validated_result` enforce safe reads across the applicable employee surfaces. |
| `scripts/review_eval/{pipeline,final_readiness,readiness_diagnostics}.py` | Replay captures the private verdicts in the offline artifact, verifies their absence from employee responses and scores useful slots independently. |
| `tests/test_text_grounding.py`, `tests/test_phase1.py` | Added absence, evidence scope, dependency and historical controls. The existing workflow snapshot test now checks public locator scope while the private snapshot retains the exact request. |

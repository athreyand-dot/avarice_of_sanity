# Kalai garment context and quota audit

10 December 2026 IST

**NO-GO for live validation.** The corrected primary requests fit the historical 8,000-token planning limit. All 16 image executions use part of the 10% headroom. The Free-plan attestation expired, the live smoke gate is open, and offline retrieval still sometimes reports `sufficient` when the fixture deliberately withholds approved product evidence. This audit made zero Groq calls.

The [per-execution report](garment-context-reservations.json) covers all 40 original cases and 64 planned executions. It includes both token breakdowns, absolute and percentage reductions, headroom, provider call stages, retrieval checks, and the comparison against the earlier dataset.

## P0 findings and changes

1. **The application sent its retrieval audit back to the model.** Each evidence need repeated its requirement and a search string containing submission text or rubric guidance. Its coverage record repeated the requirement, search strings, statuses and reference locators. The request also repeated the rubric inside the evaluation snapshot and sent internal budgets, retry information and counters. The two retrieval records alone averaged 8,999 tokens per garment primary request before the change. They account for 81% of the measured primary reduction.
2. **The garment fixtures amplified the same behavior.** GAR-01 had 19 evidence needs and eight rubric criteria. KAI-01 had 12 evidence needs and one criterion. GAR-01 supplied two substantial approved documents and KAI-01 supplied a short product excerpt. The same application code and text model tokenizer reproduced both sizes. The image allowance, completion ceilings and framing allowances were identical across comparable modalities. They explain parts of the reservation and do not explain the additional garment context. The paired capture reproduced the archived 14,565–17,208 range exactly.
3. **Primary requests now send one coverage row per evidence need.** Rows carry the source, criterion and responsibility associations, outcome, explicit gaps, constraints and the chunk IDs already supplied in the versioned references. Generated requirement text has one representation where equality with the canonical rubric or task fields can be checked. The projection retains differing or unlinked requirement text. Missing submission information and conflicting pins remain visible. The local test supplies two distinct current approved excerpts that disagree, including negation and significant whitespace, and verifies both are still available alongside the unresolved requirement.
4. **The actual evidence stays available.** The model receives the original selected chunks with their reference ID, version, category, title and exact text. It receives the same submission text or raster, pinned rubric criteria, role and task context, and relevant sufficiency issues. An exactly repeated artifact body, role instruction, brand field or rubric definition is represented once when present. The compact JSON encoding still round-trips Unicode and whitespace. Chunk text retains the indexer's title and overlap because citations may rely on exact text spanning those boundaries. The minor difference in the number of tokens attributed to unchanged excerpts reflects changed token boundaries at the JSON fields.
5. **The response contract and limits are preserved.** Primary requests use JSON object mode, with the text span, abstention, approved ID, claim ID and structured visual rules in the prompt. The only removed prompt sentence restated existing untrusted-data instructions. The batch verifier uses the same strict response format and exact quote/ID/version/chunk validation. Its request is byte-identical when the primary mock response is the same. The evaluation runner still reserves 1,600 tokens for text primary, 1,450 for vision primary and 1,800 for verification. No response-length evidence justified lowering those ceilings.

### Token attribution per primary request

Means are over 64 executions. Each visible text token is assigned once, by the position of its first character in the serialized message. The model tokenizer measures visible text and any separately reserved JSON schema. Chat framing and visual input use the existing allowances. Completion figures are upper bounds. JSON syntax is counted with request framing and separated from the chat allowance below. Approved product and brand excerpts together are the retrieved evidence text in this bundle.

| Component | Original mean | Corrected mean |
| --- | ---: | ---: |
| Retrieval coverage rows | 4,703.2 | 1,024.3 |
| Separate retrieval need plan | 4,295.8 | 0 |
| Reference versions, constraints and provenance | 842.7 | 147.9 |
| Rubric definitions and pin | 655.5 | 337.0 |
| Approved product reference excerpts | 534.1 | 531.1 |
| Brand guideline excerpts | 525.5 | 522.5 |
| Other retrieved evidence excerpts | 0 | 0 |
| Request framing in serialized JSON | 499.0 | 136.2 |
| Application and retrieval diagnostics | 472.0 | 20.0 |
| Primary review instructions | 364.5 | 407.0 |
| Task and subrole information | 320.8 | 276.9 |
| Artifact provenance | 124.1 | 119.1 |
| Submission content | 118.4 | 117.6 |
| Structured output instructions | 104.2 | 104.2 |
| Sufficiency and abstention context | 46.7 | 46.7 |
| Product metadata | 38.8 | 38.8 |
| Brand metadata | 13.0 | 6.5 |
| System role instructions | 9.2 | 9.2 |
| Historical user context | 0 | 0 |
| Organizational context | 0 | 0 |
| Estimated visual input, image requests only | 2,048 | 2,048 |
| Chat framing, text / image | 128 / 48 | 128 / 48 |
| Completion ceiling, text / image | 1,600 / 1,450 | 1,600 / 1,450 |

| Matched comparison | Modality | Original | Corrected |
| --- | --- | ---: | ---: |
| GAR-01 | Text | 16,869 | 5,584 |
| KAI-01 | Text | 6,513 | 3,382 |
| KAI-01 with history | Text | 6,543 | 3,412 |
| GAR-30 | Image | 14,569 | 7,638 |
| KAI-36 | Image | 7,670 | 5,254 |

GAR-01 added 10,356 original reservation tokens over KAI-01. The largest additions were coverage (4,065), the separate retrieval plan (3,910), rubric definitions (576), product excerpts (552) and brand excerpts (517). GAR-30 added 6,899 over KAI-36, led by coverage (1,914), the plan (1,738), provenance (826), product excerpts (636), the rubric (632) and brand excerpts (548).

### Retrieval and knowledge preservation

Kalai's formal review retrieves indexed passages through `build_retrieval_plan`, `retrieve_adaptively` and `retrieve_reference_chunks`. The plan prioritizes authoritative evidence needs, role responsibilities and rubric criteria within the existing bounded query budget. Selection uses the approved current version, applicable scope and authorization, explicit pins where present, and vector or keyword relevance. The four current product references are scoped by SKU and brand. The two brand guides are scoped by brand, allowed role and task type. Product and brand control identifiers are available in the [reference manifest](../evaluation/garment_validation_v1/manifests/reference-versions.json).

The 64 runs supplied 124 scoped source instances. Each complete or limited request contained the full approved Markdown body for its two small eligible sources as exact overlapping passages. The four absent cases each supplied one complete brand guide. Broader source sections accompany the relevant facts because the word-window index can span headings and one section can qualify another. The coverage links identify which passages a criterion's retrieval query matched. Semantic support requires checking those passages against the specific claim. Multiple criteria reference one shared evidence block. The full approved library and version history remain available to the application. The formal path uses the existing RAG index. OKF governance is outside this implementation.

The audit checked exact baseline-to-corrected passage equality, reference IDs and versions, complete source coverage, matched independent corrective and abstention source locators, authoritative specification lines, the exact employee span or raster digest, the full assigned rubric, and scope for every execution. Retained details include the version-2 corrections, brand restrictions, units, negations and exceptions. The four limited sources use the heading `Available specifications` and omit the fibre line by design. The four absent sources omit product truth, and their brand rules remain available. In the historical contradiction controls, the stale value can appear in the employee draft, but the superseded source supplies no approved citation. The separate current-source conflict control verifies that both approved conflicts and their provenance survive projection. Independent labels were used by the audit and stayed outside the reference index and inference payload.

Catalog attributes in this fixture contain display identity. Specifications are authoritative in the approved product Markdown, which makes the limited and absent comparisons possible. A production catalog can serve as a canonical specification source only if it carries approval and version provenance and its facts can participate in existing citation validation. Task-specific brand selection already uses the applicability filter. History was empty on garment cases. The earlier history pair retains its exact active-criterion history, at 30 additional tokens. The audit identified no disposable historical or upstream records in the garment inputs.

The application stored exact evidence and scope for all cases. It still gives a misleading pre-inference `sufficient` state in all eight limited and absent controls. Across the 64 executions, 26 pre-inference sufficiency states differ from the independent case-level expectation, which judges the complete evidence situation. The existing bounded retrieval reported 37 `feedback_relevance` rows as `not_attempted_budget` and 13 `evidence_sufficiency` rows as `missing_authoritative_knowledge`. The complete applicable sources and criteria remained in the same requests. These are limitations of the retrieval diagnostic and work assessment. The optimized prompt explicitly requires checking exact evidence before relying on retrieved status.

### Quota readiness

| Stage | Requests | Before | After | Corrected total |
| --- | ---: | ---: | ---: | ---: |
| Text primary | 48 | 14,728–17,208 | 4,882–5,598 | 262,002 |
| Image primary | 16 | 14,565–14,753 | 7,624–7,780 | 123,771 |
| Text semantic, conditional on the replayed response | 48 | 3,451–3,752 | 3,451–3,752 | 169,670 |
| Total for the canonical replay | 112 | 1,184,072 total | 555,443 total | 555,443 |

Primary reservations fell by 628,629 tokens across the plan, from 1,014,402 to 385,773, a 62.0% reduction. Individual reductions were 6,876–11,744 tokens or 46.96%–69.41%. There are zero oversized requests at the historical cap. The near-limit requests are GAR-25 through GAR-36, including trials 2 and 3 of GAR-27 and GAR-32. They leave 220–376 nominal tokens of headroom. Text primary and replayed text verification fit within the 7,200-token buffered planning budget. The original image fixture abstained and skipped conditional verification in all 16 runs. Alternate mocks delivered grounded dimensions and still skipped verification. The report additionally models a single hypothetical vision verifier candidate per execution from the grounded span and actual criterion-specific reference scopes. Those reservations are 2,550–3,016 in both versions. Live candidate counts and request sizes remain unknown.

| Required capacity for the canonical replay | GPT-OSS 120B | Qwen 27B |
| --- | ---: | ---: |
| Calls, including replayed semantic requests | 96 | 16 |
| Largest combined request reservation | 5,598 | 7,780 |
| Largest input reservation if ITPM applies | 3,998 | 6,330 |
| Largest completion reservation if OTPM applies | 1,800 | 1,450 |
| Cumulative reservation, usable as a conservative one-day token requirement | 431,672 | 123,771 |
| Estimated usage at configured typical completion lengths | 333,272 | 111,771 |
| Historical 8,000 TPM, aggregate lower bound / sequential buffered planning windows | 54 / 96 | 16 / 16 |

Estimated consumption is 445,043 tokens using 700 for a typical primary completion and 650 for a typical verifier completion. Applying the illustrative vision scenario to every image would add 16 Qwen requests, 44,404 reserved tokens, and 26,004 estimated consumed tokens. That scenario would require 32 Qwen calls and 168,175 total Qwen reservation tokens, with up to 1,800 OTPM for a verifier. Usage and provider overhead are unmeasured. The model window counts exclude resets, retries, other project usage and RPD/TPD restrictions. A sequential plan that performs one request per minute would need about 112 available model-minute slots for the canonical scenario. Its estimated demand exceeds the existing aggregate 300,000-token rolling 24-hour runner cap. The existing quota ledger reserves before dispatch, uses the verified hard and split limits and reported usage, and checkpoints blocked or pending work. An oversized request in that flow is recorded as quota-blocked with its complete context intact. The historical cap is a planning value only.

## P1 verification and limits

- **64 of 64** mocked HTTP reviews returned 200, persisted and matched their History projection. Every retrieval matched its expected ID/version set, including four wrong-brand requests rejected with 422 and four foreign reads plus four foreign review attempts denied. Task, rubric, role, brand and product identity matched on all executions. The canonical replay exercised 64 primary and 48 semantic mock requests with zero Groq calls.
- **13 raster controls and 10 delivery controls** passed, including withholding a false location and its dependent rubric credit, retaining valid independent dimensions feedback and a qualified impression, and finalizing Output. Text and reference tests reject invented spans and quotes, mismatched source versions and foreign citations. Existing tests exercise missing requirements, conflicting pins, text and visual containment, abstention, and historical projection. [Visual controls](../storage/garment-context-audit/visual-controls.json)
- **322 regression tests passed** across the context, grounding, evaluator, smoke, copywriting, earlier reference dataset and Phase 4.5 suites. The earlier formal-review comparison used five archived smoke case inputs and one history comparison through mock transport. The Phase 4.5 and real-reference pytest run used a process-local Windows temp-directory mode workaround to retain a disposable database and test folders. Mock fixtures supply transport and validator evidence. Live factual and visual accuracy, actionability, repeat consistency and acceptance remain unmeasured.

The previous live text containment audit recorded an incorrect missing-attribute explanation and an unsupported endorsement on employee-facing surfaces. Their live remediation is still unverified. Keep them open alongside the current attestation, sufficiency and formal gate blockers. [Earlier P0/P1 readiness report](final-p0-p1-offline-readiness.md)

### Human adjudication checklist

Review the 12 approved views and all eight controlled variants against the frozen manifest. Record case, trial, variant, labeler and adjudicator IDs, exact artifact digest, image region, expected criterion state, reference/version/chunk and any disagreement. For an eventual live checkpoint, enter `1`, `0` or `na` in `garment-adjudications.csv` using the generated template. Evaluate raw output and employee-facing output separately. [Image manifest](../evaluation/garment_validation_v1/manifests/image-manifest.json) · [Adjudication fields](../evaluation/garment_validation_v1/reports/measurement-guide.md)

1. Confirm measurable image dimensions, aspect ratio, sampled raster RGB and eligible background/shape/count properties. The 480 × 360 leggings variant has a visible blue square. Verify its location and actual crop. An exact raster test can support a measurement given the same image hash and coordinate frame.
2. Review visible features independently. Compare front, rear and detail views for neckline, silhouette, placket, illustrated pockets and waistband. The T-shirt recolour, shirt's second drawn pocket and the T-shirt substituted for the brief are visible. A front-view reuse, lower shirt crop or obscured waistband leaves a requested region unresolved. Record a precise region and an appropriate new-view request.
3. Check text-backed facts in the current product and brand sources, such as approved fabric composition, GSM, care, garment identity, required listing language and permitted claims. The shirt's false `180 GSM` overlay is visible embedded text. Validate its factual claim against the current approved source. Confirm that proposed corrections change the wrong value and that missing entries receive a specific recommendation.
4. Mark real fit, material hand, fibre, fabric weight, stretch, durability, absorbency, comfort, opacity and hidden construction unassessable from these schematics. Typography, professionalism and balance are qualitative judgments. Record them as impressions with the relevant criterion or as disputed when judgment differs.
5. Verify every material correction and abstention against its allowed evidence. Check that invalid claims and dependent credit were withheld, independently supported useful guidance survived, and correct submissions did not receive forced corrections. Sign off the frozen labels before claiming accuracy. This review inspected the schematics and their checksums. Independent human sign-off and representative garment photography are pending.

## Manual validation runbook

1. Open PowerShell in `backend`. Use a fresh disposable SQLite file and uploads. Run the commands below. The bootstrap script prompts for a password of at least 16 characters, password confirmation, then the phrase `CREATE ADMIN`.

   ```powershell
   $py = '.\.venv\Scripts\python.exe'
   $garmentManual = Join-Path (Get-Location) ('storage\garment-manual-' + [guid]::NewGuid().ToString('N'))
   New-Item -ItemType Directory -Path $garmentManual | Out-Null
   $env:PYTHON_DOTENV_DISABLED = '1'
   $env:ENVIRONMENT = 'development'
   $env:DATABASE_URL = 'sqlite:///' + ((Join-Path $garmentManual 'garment-manual.db') -replace '\\', '/')
   $env:SECRET_KEY = [guid]::NewGuid().ToString('N') + [guid]::NewGuid().ToString('N')
   $env:STORAGE_BACKEND = 'local'
   $env:STORAGE_PATH = Join-Path $garmentManual 'uploads'
   $env:GROQ_API_KEY = ''
   $env:HF_HUB_OFFLINE = '1'
   & $py -m alembic upgrade head
   & $py -m scripts.bootstrap_admin --username garment-admin --email garment-admin@example.com --tenant-name 'Kalai Validation Lab' --tenant-slug kalai-validation-lab
   & $py -m uvicorn app.main:app --host 127.0.0.1 --port 8000
   ```

2. In a second terminal, enter `kalai-frontend`, run `npm run dev -- --host 127.0.0.1 --port 5173`, then open `http://127.0.0.1:5173`. Sign in as the local Admin for Kalai Validation Lab. Create the four employee invitations and redeem them with the manifest roles. Seed the disposable tenant using the existing upload sequence and verify the four SKU/brand rows through `GET /api/products`. [Existing upload and API instructions](../evaluation/garment_validation_v1/upload-instructions.md)
3. Open **Reference library** and confirm the two approved brand guides and four approved product docs, including v2 for product truth and v1 for brand guides. If API-assigned IDs differ, record the mapping from the upload order. Confirm the correct pinned rubric for each role and modality in **Task definitions** and the definitions in **Rubric settings**. Keep label and report files outside uploads and the reference library.
4. Sign in as the employee identified by `manifests/test-cases.json`. Open **Submit work**, select the task and performing role, enter the exact SKU and brief, and use the submission file named in that manifest. Paste the Markdown as authored or upload the case PNG. Use the task's **Save draft** path to compare the UI against offline setup. The regular **Submit work** action automatically requests an AI review for an eligible employee. **Run AI review** and reviewing a revision also trigger inference when a live provider is configured.
5. Run the existing offline transport from `backend`. It seeds an independent disposable tenant per case and uses the formal HTTP routes. Read its delivered reviews in its local reports.

   ```powershell
   $cfg = 'evaluation/garment_validation_v1/manifests/runner-config.json'
   $env:GROQ_MODEL = 'openai/gpt-oss-120b'
   $env:GROQ_VISION_MODEL = 'qwen/qwen3.8-27b'
   & $py -m scripts.ai_review_eval --config $cfg --offline full
   & $py -m scripts.review_eval.garment_controls 'storage/garment-manual-visual-controls.json'
   ```

6. Inspect `garment-application-reliability.json` and `garment-request-reservations.json` in the printed run directory. Compare expected outcomes against `ground_truth/expected-outcomes.json` and the controlled variants against `ground_truth/knowledge-variants.json`. For a review delivered in the matching app instance, open **History** and the submission detail. Compare it with `GET /api/submissions/{id}/workflow`, including review evidence, versions, sufficiency and visual diagnostics. The offline transport report is the source for mock delivery. Provider output quality requires the separate adjudication checklist.

## Free-plan verification and separately authorized diagnostics

In the Groq Console confirm **Free** under Billing for the issuing organization. Select the issuing project and match the key you will supply to that project. In Model Permissions confirm both configured model IDs are available to that organization and project on its Free plan. Read their RPM, RPD, TPM and TPD on the Organization Limits and applicable project limits pages. Record the stricter applicable value for each metric. Record positive organization ITPM and OTPM if the Console lists them. Check active project usage and sufficient headroom for the intended stages. The public tables do not verify this account. [Billing FAQ](https://console.groq.com/docs/billing-faqs) · [Rate limits](https://console.groq.com/docs/rate-limits) · [Projects](https://console.groq.com/docs/projects) · [Model permissions](https://console.groq.com/docs/model-permissions)

Copy `evaluation/groq_free_eligibility.example.json` to `storage/garment-free-eligibility.json`. Fill `plan` as `Free`, `verified_in_console` and `process_key_matches_project` as `true` after verification, the exact organization and project, the timezone-aware ISO 8601 `checked_at` time, and positive integer metrics keyed by the actual configured model IDs. The runner requires a timestamp in the preceding 24 hours. Supply the key through the process credential. [Eligibility template](../evaluation/groq_free_eligibility.example.json)

Start with GAR-01 (correct text, no forced corrections) and GAR-05 (fabric discrepancy and exact correction). Complete the existing five text smoke cases before GAR-30 (measurable visual defect), GAR-33 (wrong view and justified abstention), and GAR-39 (current vs superseded source). The formal gate requires five delivered assessable results, at least PARTIAL PASS per case, aggregate quality of at least 85%, rubric and usage evidence, and zero critical or unresolved integrity failures. If quota or evidence checks fail, retain the checkpoint and keep expansion blocked.

From `backend`, these commands are for a future authorized session with a freshly verified organization and project. `--prepare-only` saves a checkpoint without inference. Each `resume` command can trigger live inference. Set `$run` to the exact run directory printed by the prepare command.

```powershell
$py = '.\.venv\Scripts\python.exe'
$cfg = 'evaluation/garment_validation_v1/manifests/runner-config.json'
$eligibility = 'storage/garment-free-eligibility.json'
$env:PYTHON_DOTENV_DISABLED = '1'
$env:GROQ_MODEL = 'openai/gpt-oss-120b'
$env:GROQ_VISION_MODEL = 'qwen/qwen3.8-27b'
& $py -m scripts.ai_review_eval --config $cfg --eligibility $eligibility --prepare-only diagnostic
$run = Read-Host 'Run directory printed by prepare-only'
$groqSecret = Read-Host 'Groq API key for the verified project' -AsSecureString
$env:GROQ_API_KEY = [System.Net.NetworkCredential]::new('', $groqSecret).Password
Remove-Variable groqSecret
& $py -m scripts.ai_review_eval --config $cfg --eligibility $eligibility resume $run --through first-smoke
& $py -m scripts.ai_review_eval --config $cfg --eligibility $eligibility resume $run --through smoke
& $py -m scripts.ai_review_eval --config $cfg --eligibility $eligibility resume $run --through full
Remove-Item Env:GROQ_API_KEY
& $py -m scripts.ai_review_eval --config $cfg report $run
```

Review the saved diagnostics after each resume. The last resume selects the small diagnostic plan in this checkpoint. New live garment runs require separate authorization and verified capacity. The historical remaining 70-case suite is outside this plan.

## Implementation and reproduction

| File | Change |
| --- | --- |
| [model_context.py](../app/model_context.py) | `project_primary_review`, `_compact_evidence_coverage`, `_source_requirements` and `_locator_in_references` build the primary-only projection while retaining the existing serializer. |
| [ai_provider.py](../app/ai_provider.py) | `GroqProvider.review` and `GroqVisionProvider.review_image` use the projection and explain source and chunk links. |
| [evaluations.py](../app/evaluations.py) | `_primary_provider_references`, `evaluate_text` and `evaluate_image` expose exact versioned chunks to the primary adapter. |
| [test_evidence_contract.py](../tests/test_evidence_contract.py) | Adds the missing-requirement and conflicting-source projection control. |
| [garment_context_audit.py](../scripts/review_eval/garment_context_audit.py) and [garment_context_report.py](../scripts/review_eval/garment_context_report.py) | Capture real endpoint requests through local mock transport, compare the payload pairs, reconcile token components and independently check coverage. |

The captures were made from the local tree immediately before and after the change using the same two publisher tokenizers in `storage/ai-review-tokenizers`. Capture outputs include synthetic text and only a digest for submitted image transport. To reproduce on each corresponding source revision, run `python -m scripts.review_eval.garment_context_audit garment <capture.json>` and `python -m scripts.review_eval.garment_context_audit previous <capture.json>` from `backend` with new output paths. The report script takes the garment before and after captures, the earlier-suite before and after captures, and the report destination in that order. Add `--visual-probe <capture.json>` for the alternate response scenario generated by the audit script's `visual-probe` mode.

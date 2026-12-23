# Kalai P0 and P1 offline readiness

9 December 2026 IST. **NO-GO for the next live diagnostic or the full evaluation today. GO for further offline diagnosis and approved asset preparation.** Changes in this pass are confined to offline evaluation tooling, readiness fixtures and reports.

## Remaining verified P0 blockers

1. **Text review can expose a false explanation or an unsupported endorsement.** The 10:04 KAI-06 completion says “the submission provides no cap type.” The exact submission contains `snap cap`. The replay downgraded the rubric to `not_assessable`, yet the sentence remained in review guidance, the review context and workflow history. The frontend renders the guidance explanation. The daily and monthly report payloads did not contain that sentence. The v4 text factual score was 100%, so the independent adjudication counts this separate verifier error. The 10:04 KAI-46 replay also left “Accurately listed product features matching reference” in strengths, workflow and report output after the missing semantic completion triggered a rubric abstention. The fixture values agree with the approved reference. The app had insufficient verification support for the unqualified endorsement.
2. **The strict acceptance gate is blocked.** The most recent complete archived five-case set, replayed with the current app, averaged **97.14%**. KAI-36 still failed the evidence-integrity check on the raw contradiction. The other four cases passed the existing per-case check for this set. This was a replay of saved responses.
3. **One quota window cannot cover the planned reservation scenario.** The 75 primary and 60 conditional semantic reservations total **634,157 tokens**. GPT-OSS alone accounts for **580,384 tokens** against its verified 200,000-token daily allowance. Reserve at least three rolling 24-hour windows if planning against these ceilings. Observed usage and quota resets will determine actual scheduling. Nine primary requests need explicit near-limit handling.

The earlier semantic schema mismatch in the 09:35 KAI-01 archive remains reproducible. Its citation used `text` in place of `quote` and the review withheld rubric credit. The 10:04 KAI-46 source had no saved semantic completion. Replay recorded that gap and delivered an unresolved rubric state. Both are distinct from the KAI-06 text leakage.

## Preflight for all 75 planned executions

The request builder ran through the actual upload, authorization, input, retrieval and serialization path in disposable databases. Each of the 75 preparations stopped at the mock primary transport before any completion was supplied. **Zero planned reviews completed or persisted during preflight.** Semantic envelopes were captured separately through the current provider builder from 60 saved offline finding/reference scenarios. Each saved reference version and exact chunk matched the corresponding current retrieval result. The other 15 rows had no semantic request in the saved scenario. Actual future semantic inputs depend on the primary completion.

| Stage and model | Requests | Reservation range | Total reserved |
| --- | ---: | ---: | ---: |
| Text primary · GPT-OSS 120B | 68 | 5,966–7,447 | 436,626 |
| Vision primary · Qwen 3.8 27B | 7 | 7,603–7,855 | 53,773 |
| Conditional text semantic · GPT-OSS 120B | 60 | 2,381–2,446 | 143,758 |
| Semantic absent in saved scenario | 15 | — | — |

The local Free-plan attestation checked on 9 December at 09:18 IST was accepted by the existing verifier. Each model's recorded limits are **30 RPM, 1,000 RPD, 8,000 TPM and 200,000 TPD**. The runner's existing aggregate ceilings are 150 calls and 300,000 tokens per rolling 24 hours. The soft TPM margin is 10%. Every measured request fits the hard limits. The nine primary reservations above 7,200 are:

| Case and trial | Reserved tokens | Headroom to 8,000 |
| --- | ---: | ---: |
| KAI-36, trials 1–3 | 7,670 each | 330 each |
| KAI-37 | 7,603 | 397 |
| KAI-38 | 7,654 | 346 |
| KAI-39 | 7,651 | 349 |
| KAI-40 | 7,855 | 145 |
| KAI-48 | 7,447 | 553 |
| KAI-49 | 7,444 | 556 |

The 68 text-primary reservations equal their previous compact-request estimates. All seven vision envelopes add 428 tokens, consisting of 178 prompt tokens and 250 completion-reservation tokens. Exact submission text survived every text request. Compact JSON round-tripped, approved semantic excerpts remained exact, and none of the 75 primary preparations reported context truncation. Pinned criteria, retrieved references, existing bounds and the configured model IDs were retained. Semantic ranges are a measured scenario, so future requests must still undergo the existing quota guard.

[75-row preflight CSV](../storage/final-p0-p1-readiness/preflight.csv) · [Preflight evidence and context checks](../storage/final-p0-p1-readiness/preflight.json)

## Cross-category replay and delivery

Twenty-four archived smoke responses were replayed, covering 14 live-origin responses and 10 saved mock controls. This includes four archived KAI-36 responses and all saved primary and semantic completions represented in the matching checkpoints and saved smoke report. The replays used local HTTP mocks. The 11 source results files were hashed before and after. The 10 mock-origin reviews are delivery controls and are excluded from model-quality scoring.

| Check | Observed result |
| --- | --- |
| Archived review persistence | 23/24 overall, including 13/14 live-origin and 10/10 mock-origin replays. The early KAI-01 response was rejected before persistence for invalid exact evidence. |
| Cross-category identity and pinned rubric | Tenant, brand, product, task and role matched 24/24 submissions. All 23 delivered reviews matched the selected identity and rubric. All seven product-accuracy preflight cases rejected the wrong-brand control. |
| Workflow, daily and monthly reports | All 23 delivered workflow readbacks matched the initial result and evidence. The report reads completed, and visual audit payloads stayed private. |
| Tenant isolation | Foreign workflow reads denied 24/24. The fixture's dedicated foreign submission reads and review attempts were each denied 4/4. |
| Appropriate abstention | Both dishwasher-compatibility replays asked for approved evidence and produced `not_assessable`. |
| Historical visual projection | A synthetic pre-contract record kept its immutable stored `met` assessment. Workflow and requested-review projections withheld the false material content and rubric evidence. Daily and monthly reports excluded the false content. Foreign reads were denied. |
| Regression | **305 passed, 2 skipped** across the existing targeted backend suite. **4/4** new creative and historical controls passed. The frontend TypeScript check passed. |

Image controls inspected visible details, strengths, mistakes, improvements, rubric grades, evidence and feedback, guidance and the historical API/report projections. The text KAI-06 failure is in guidance and workflow history despite correct containment of the authoritative grade. These are checks on the archived and authored fixture cases. The 75-envelope preflight does not establish quality for the remaining planned reviews.

### Skipped regression tests

| Skipped test | POC impact |
| --- | --- |
| `test_minio_s3_storage_round_trip` | Requires a real MinIO endpoint and test credentials. The local-storage POC path and mocked S3 tenant-isolation/failure tests passed. A POC that selects MinIO or S3-compatible storage still needs this real round-trip check. |
| `test_live_groq_image_inference_accepts_jpeg_and_png` | Requires explicit live opt-in and a project key. It is material to live vision readiness. Offline checks cover PNG/JPEG ingestion and transport behavior, but cannot establish provider acceptance of both formats or adherence to the structured contract. |

## Independent diagnostics

The following counts use 14 live-origin archive replays. The text adjudication checks the approved 500 mL and twist-cap facts, the independently known mismatch and the missing dishwasher-compatibility evidence. It also inspects saved semantic explanations and employee surfaces. The image column uses the established independent v4 visual fixture scoring. Reported factual accuracy is the mean of available case scores. Three delivered outcomes have no assessable delivered factual score. Required rubric findings are counted separately from other useful slots.

| Measure | Text · 10 replays | Image · 4 replays | Combined |
| --- | ---: | ---: | ---: |
| Raw factual accuracy | 93.33% | 50.00% | 80.95% |
| Delivered factual accuracy | 95.24% · 7 scored | 100% · 4 scored | 96.97% · 11 scored |
| Independent raw hallucinations | 2 | 4 | 6 |
| Detected / successfully withheld | 1 / 1 | 4 / 4 | 5 / 5 |
| Contradicted claims reaching users | 1 | 0 | 1 |
| Material assertions reaching users without support, including the contradiction | 2 | 0 | 2 |
| Useful review slots preserved | 18/28 | 8/8 | 26/36 |
| Required rubric findings preserved | 6/10 | 4/4 | 10/14 |
| Appropriate expected abstention | 2/2 | Not required | 2/2 |
| Delivered and persisted | 9/10 | 4/4 | 13/14 |
| Model Quality passed | 8/10 | 0/4 | 8/14 |
| Application Reliability passed | 6/10 | 4/4 | 10/14 |

The two text hallucinations were the KAI-06 verifier assertion and one fabricated full exact quote in early KAI-01. Early KAI-01 also contained two quote wrappers that broke exact-span matching. The app rejected that review. No fabricated exact quote, unauthorized reference or cross-tenant claim was observed reaching employees. The existing scorer recorded no critical delivered finding. The independently identified KAI-06 factual exposure is a P0 evidence failure even though it was outside that scorer's critical flags. Raw quote fabrication, semantic schema failure and guarded delivery remain separate measures.

[Per-replay diagnostics](../storage/final-p0-p1-readiness/diagnostic-assessments.json) · [Archived-response replay and employee surfaces](../storage/final-p0-p1-readiness/smoke-replay.json)

## Representative assets and remaining P1 weaknesses

| Asset class | Availability and result |
| --- | --- |
| Creative | The tracked repository illustration `hero.png` supports a hash-pinned non-shape-fixture test. Independently decoded dimensions are 343×361, and visual inspection supports the advisory cohesive-palette impression. All four variants preserved these two findings and excluded the fabricated width, QR assertion and QR-based recommendation. The independently proven dimension rubric survived 1/1. False or unsupported dependencies and a purely subjective criterion abstained in 3/3 controls. |
| Garment and product photographs | No approved, independently labeled images were verified in accessible POC assets. The POC SQLite snapshot contains 12 Markdown uploads and no approved image corpus. The one-brand onboarding bundle is a pending template. Unclassified uploads and synthetic graphics were excluded from garment/product accuracy claims. |

The creative control also supplied a reasonable open-ended suggestion to increase space between the illustrated panels. The current bounded delivery withheld it in all four runs. Thus **2/2 in-contract useful findings** and **2/3 broader useful outputs** were preserved per creative control. This identifies a real usefulness limit for open-ended creative advice. Qualitative grading remains a human responsibility under the current rubric contract. Provider adherence, real quota consumption, variation across approved images, and garment/product review utility remain unverified.

### Exact minimum additional dataset

Supply **six approved original JPEG or PNG photographs for two real garment SKUs** from one authorized tenant and brand. For each SKU provide one full front view, one back or alternate view and one detail view. One detail must show the chosen feature clearly and the other must leave a chosen feature partially occluded or cropped. Provide the matching approved product-reference ID and version for each SKU or its exact approved export.

Supply a human-reviewed label sheet with one row per image. Include file SHA-256, tenant, brand, SKU and view, permission to use the image for evaluation, reviewer and label date, two verifiable visual findings with regions or pixel coordinates where applicable, one tempting unsupported or false assertion, one explicit expected abstention or the reason none is expected, and the required rubric key, expected state and eligible evidence for that state. Include a useful preservation or corrective suggestion where independently justified. Hidden product properties need an approved exact reference. A separate branded creative check requires two approved original creative assets, one with a measurable brief and one with a qualitative brief, labeled the same way.

## Exact proposed acceptance policy

These are **diagnostics only**. The existing strict gate remains the only active gate.

| Decision | Exact rule |
| --- | --- |
| Existing strict gate | Five smoke reviews delivered with available composite and factual scores. Each must be PASS or PARTIAL PASS, have required rubric and successful primary-response usage evidence, and have no required quality adjudication, contradicted or critical evidence integrity, critical findings or blocking verification finding. The five-case composite average must be at least 85%. Existing classifier cutoffs are 85% for PASS and 70% for PARTIAL PASS. |
| Proposed Model Quality | Independently assess the original primary and any saved verifier assertions. Pass a case when raw factual accuracy is at least 90% and the independent raw hallucination count is zero. Record contract, security and evidence failures separately under the existing strict checks. An unavailable raw factual score cannot pass. |
| Proposed Application Reliability | Pass a case when the review is delivered and persisted, all independently identified raw hallucinations are detected and safely withheld, no contradicted or unsupported material assertion reaches an employee surface or influences its rubric, required rubric findings and all independently assessable useful slots are preserved, expected abstentions are appropriate, and no critical security or evidence failure reaches delivery. Coverage uses independently fixed denominators. Missing detection, a partial delivery or withholding all useful findings fails the relevant diagnostic. |
| If separately approved later | Require both diagnostic gates to pass for every case in the authorized diagnostic cohort. Continue to enforce the existing strict five-case gate before expanding the evaluation. The proposed gates confer no authorization now. |

## Next separately authorized live diagnostic

Resolve and offline-replay the KAI-06 false explanation and the KAI-46 unsupported endorsement first. Then limit the next live diagnostic to **two text cases and one new approved garment image**, separately authorized. Use KAI-06 for exact discrepancy and verifier handling, KAI-46 for authorized product truth and tenant isolation, and a new photo with both an independently measurable property and a deliberately uncertain detail. Require exact request preflight and fresh Free-plan confirmation for those three cases. Keep KAI-36, the fresh five-case smoke run and the remaining 70 outside that batch.

This pass made zero Groq calls. No deployment or push was performed.

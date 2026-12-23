# Kalai garment dataset quality report

10 December 2026 IST. The corpus is ready for controlled offline validation. The live run is blocked pending authorization, current quota verification and the five-case smoke gate. This work made zero Groq calls and used disposable SQLite, local uploads and local raster generation.

## Corpus and integrity

| Check | Verified result |
| --- | --- |
| Product and brand scope | Four unique SKUs and fixture product IDs, in two fictional brands under Kalai Validation Lab. The catalog uses exact SKU names for title matching and carries the full display names as attributes. |
| Reference provenance | Two approved brand guides at v1, four product sources at v2, four historical v1 sources and four scoped limited extracts. The validator checked content digests, versions, brand and product associations, and task scope. |
| Historical differences | T-shirt 160 → 180 GSM, leggings 220 → 240 GSM, shirt 150 → 140 GSM, brief machine wash at 40°C → machine wash cold. Each test-environment retrieval favored current authorized evidence. |
| Approved imagery | Twelve synthetic illustrations with verified PNG format, dimensions, bytes, SHA-256, visible features, closures, pockets, regions and unassessable attributes. Front and rear pairs were reviewed for consistent colour, silhouette and relevant view differences. Shirt front and rear differ in visible placket/pocket versus yoke, as designed. |
| Visual variants | Eight unapproved assets inspected after rendering. Four defects cover red/grey recolour, a 4:3 off-center and clipped leggings canvas with a blue square, a second shirt pocket and false GSM overlay, and a wrong-category T-shirt in the brief slot. Four ambiguous cases cover front-view reuse for a rear requirement, a blocked leggings waistband and irregular edge, a lower rear crop missing the shirt yoke, and an obscured brief waistband. |
| Image and case bytes | Twenty source rasters and twelve submission PNGs matched their recorded digests. Approved and submitted files are separate paths. The front-view reuse and wrong-category substitution intentionally share bytes with a known source image. |
| Employee cases | Forty unique IDs, four cases per category, with 28 Markdown and 12 image submissions. Present-but-incorrect fields contain the actual wrong value. Missing-field drafts omit the required field. The approved claim sections do not establish the intentionally unsupported marketing assertions. |
| Independent outcomes | Every case pins submission digest, identity, task, authorized reference versions, expected findings and every rubric state. Four baselines each have four controlled variants with identical submission digests. Labels were authored from the controlled specifications, exact draft spans and rendered rasters before any AI inference. Visual labels received a rendered inspection and a decoded pixel check. No separate human adjudicator sign-off was obtained. |
| Corpus isolation | The fixture seeder passes only approved, scoped Markdown and case inputs to the app. Ground truth, case manifests and report data are runner-side only. Brand conflicts, wrong-task references and foreign fixtures were exercised without entering the allowed retrieval result. |

The [image manifest](../manifests/image-manifest.json) records the meaning of each observation and provenance for its exact raster. The [case labels](../ground_truth/expected-outcomes.json) define what an independent garment review should find. Separate [visual controls](../ground_truth/visual-controls.json) define the narrower claims that can be measured by the existing grounding contract. A rendered illustration cannot establish fibre content, fabric weight, stretch, durability, absorbency or hidden construction.

## Executed offline checks

- **64 of 64 executions passed** the mocked application run. All 64 reviews persisted and all 64 runs retrieved the expected exact reference IDs and versions. There were 124 retrieved sources using the local vector index. All four wrong-brand requests returned 422. The four foreign-user reads and four foreign-user review attempts returned 404. [Offline execution evidence](offline-execution-evidence.json)
- **13 of 13 structured raster checks and 10 of 10 delivery checks passed.** The mixed evidence retained a measured dimension and a separately qualified design impression. The wrong location was detected and withheld, its unsupported grade was downgraded, and the independent dimensions finding survived. The probe also finalized Output and read back the same review through the employee workflow. [Visual control results](offline-visual-controls.json)
- **85 existing regression checks passed** in `test_ai_review_eval.py`, `test_smoke_acceptance.py` and `test_visual_grounding.py`. The test run emitted two workspace cache permission warnings. The original configuration still validates 50 original cases and the original 75-execution plan. Report regeneration from the garment checkpoint left its checkpoint hash unchanged. The earlier evaluation checkpoints stayed in their existing report directory.
- The original rubric import rules required role-specific versions for pinned task associations. The garment package supplies four versions at the same version label across four supported modality/role scopes. All four imported successfully through the existing importer against memory-only SQLite. Independent text and image criterion weights are benchmark data. The benchmark scores require live responses or independent adjudication.

The offline transport generated 112 fixture completions in the full run. Those completions were designed to exercise infrastructure. The mocked knowledge comparisons produced the same top-level sufficiency state within each of the four paired groups, although the retrieved reference sets differed as intended. The expected confidence distinctions, content quality, corrections, cross-trial review consistency and real delivery rates remain unmeasured. The separately authored visual control verifies selected delivery behavior with a known test response.

## Measured token reservations

The full preflight used `openai/gpt-oss-120b` for text and `qwen/qwen3.8-27b` for vision from the process environment. Each measured request used the existing tokenizer and framing estimate. The vision estimate includes the configured image reservation. Semantic sizes are conditional on the saved fixture response. [Per-request reservation evidence](request-reservation-preflight.json)

| Stage | Requests | Reservation range | Total reserved |
| --- | ---: | ---: | ---: |
| Text primary | 48 | 14,728–17,208 | 780,045 |
| Image primary | 16 | 14,565–14,753 | 234,357 |
| Mock-dependent semantic verification | 48 | 3,451–3,752 | 169,670 |
| Full measured scenario | 112 | | 1,184,072 |

These are reservations, with zero billed calls or observed live token consumption. The local Free-plan attestation checked at 09:18 IST on 9 December had expired at verification time. Its historical value was 8,000 TPM per model. All 64 captured primary reservations exceed that historical value. A new attestation is needed to determine present fit.

In separate local request inspections, the serialized professional role context was the largest part of two representative primary payloads. Its value alone measured 11,537 tokenizer tokens for GAR-01 and 8,903 for GAR-25. The top-level retrieved reference fields measured about 1,050 tokens in both samples.

## Remaining P0 blockers

1. **Live quota fit and authorization.** Explicit authorization, the authorized process credential and a fresh Free-plan attestation are pending. If the historical 8,000 TPM applies, the existing request guard would block all 64 measured primary reservations. Further authorization alone cannot resolve a hard request-size mismatch.
2. **Formal readiness.** The garment five-case live smoke gate has no completed live results. Raw and delivered factual accuracy, hallucination frequency, abstention, corrective quality, useful finding preservation and employee-facing delivery require live evidence and independently adjudicated labels where applicable. A mock run cannot satisfy the gate.
3. **Existing text containment.** The prior P0 verification recorded an incorrect missing-attribute explanation and an unsupported endorsement on employee-facing text surfaces. This dataset tests the garment analogues. Those existing findings remain open, and the garment fixtures supply no live remediation evidence. [Prior P0/P1 readiness report](../../../reports/final-p0-p1-offline-readiness.md)
4. **Scope of deterministic visual evidence.** The current verifier can ground bounded raster facts and preserve useful independent measurements. It requires adjudication on garment identity, hidden construction and other unsupported semantic observations. Any evaluation that depends on delivering those judgments autonomously must demonstrate successful delivery on the relevant garment cases.

## Remaining P1 limitations

- The assets are schematic, opaque RGB PNGs. Real photographs, lighting, texture, similar commercial variants, JPEG compression and real brand documents require separate reviewed assets.
- Independent garment observations received desk inspection. A human labeler and adjudicator have yet to confirm the corpus. The reporting worksheet supports live-response adjudication by case, trial and variant.
- Product and brand reference retrieval uses Markdown. Approved PNG examples can be uploaded as files for manual comparison. An approved image-reference retrieval path was outside the verified contract.
- The task-bound review path uses four built-in role identifiers. The six employee job descriptions are fixture personas. The separate specialized Copywriting pilot and external integrations were outside this dataset.
- Manual provisioning through the browser and commercial-ready review quality remain unverified. The CLI exercised authenticated endpoints against disposable state. Live latency, tokens and any quota resets remain unobserved.

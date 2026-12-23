# Kalai visual claim containment verification

P0 and P1 offline verification, 9 December 2026.

**GO for further offline diagnostics with authenticated creative and garment images. NO-GO for live acceptance or rollout under the current gate.** The four archived replies reproduced the model's factual error. The application withheld every independently identified contradiction and retained the supported rubric finding in each replay.

## Failure path

1. The Groq vision response paired each natural-language observation with an evidence ID and region. `_validate_image_draft` checked reference IDs, rubric coverage, evidence links and text restrictions. ID validity allowed a finding to enter the draft before its visual content was verified.
2. `parse_claims` required a complete wording match. “A second, larger solid blue circle is positioned in the center of the image” never reached the component validator. The audit independently counted 10,000 white center pixels and 14,400 white center-plus-margin pixels, enough for the eligible raster method to contradict the presence claim.
3. The old delivery check included indeterminate visible details. It blocked dependent findings only when an evidence ID or a recognizable sentence was contradicted. Unrecognized assertions could therefore survive in strengths, mistakes, improvements, rubric evidence, rubric explanations and responsibility findings. An unrelated valid link could accompany unsupported prose.
4. The surviving draft fed semantic checking, guidance, persistence, review and workflow responses, requested-review findings and report aggregates. A UI uncertainty label still left the factual assertion visible. Free-text semantic-verifier explanations were another potential route into image guidance.
5. The previous diagnostic asked whether the IDs detected by the application were absent from delivered evidence. Zero detections passed that check even when the independent audit had found a false observation.

[Independent acceptance audit](../storage/visual-grounding-verification/independent-acceptance-audit/offline-assessment.json)

## Structured claims and lifecycle

`ImageEvaluationDraft` retains its existing arrays. A visible detail can add `claims` and each strength, mistake, improvement or criterion can select atomic `claim_ids` from its `evidence_ids`. The existing primary vision request asks for this extension. For example, an exact regional count can use:

```json
{"id":"c1","category":"measurable","property":"visible_component","value":{"shape":"rectangle","color":"cyan","count":2}}
```

The application derives grid boxes from the decoded raster. It validates required fields, property categories, identifier uniqueness within the response and the ownership of each referenced claim. It verifies any supplied region or SHA-256 against the actual evidence. Exact pixel claims check integer coordinates, channel ranges, image bounds and the coordinate frame. Stable local audit IDs capture validated finding and rubric dependencies.

| Claim type | Treatment |
| --- | --- |
| Measurable fact | Bounded Pillow validation for raster dimensions and ratios, exact pixels, uniformity and colour coverage, or exact components where the raster qualifies. |
| Material semantic assertion | Object identity, product attributes, comparisons without validated measurements and other properties that could change guidance, required corrections or rubric outcomes require adjudication. |
| Qualitative interpretation or subjective judgment | Controlled advisory impressions about composition, hierarchy, palette or styling can be delivered as design impressions. A scoped optional suggestion may cite an eligible impression. Impressions do not establish product facts or rubric credit. |
| Reference-derived expectation | The approved-reference path continues to verify requirements and citations. An expectation cannot serve as proof of an image fact. |
| Uncertain or unclassified observation | Withheld as a fact or scoring dependency. A material judgment that relies on it requires human review. |

Legacy clauses normalize punctuation, common colour synonyms and equivalent grid labels. The latest replay separates object presence and location from ordinal and relative-size claims. The presence claim is contradicted. The ordinal and size claims are indeterminate. Unsupported image formats or frames, ambiguous components, exhausted measurement budgets and unrecognized assertions also yield indeterminate outcomes. The containment rule applies regardless of wording recognition.

## Delivery and rubric safeguards

- Supported properties are rendered from their validated values. An independent component of a mixed observation can survive when another component is withheld.
- Contradicted and unresolved material assertions stay private. A valid detail ID cannot authorize an unrelated assertion, and a provider category cannot exempt a measurable property from validation.
- Finding prose must express a supported cited property, a correction tied to a measured discrepancy, or a scoped design impression or suggestion. A rubric assessment requires a consistent relationship to the pinned requirement and eligible evidence. An unresolved criterion uses `not_assessable` and empty evidence. Affected responsibilities use `insufficient_evidence`.
- Guidance and summaries derive from the contained draft. Original semantic-verifier explanations stay private. Employee-facing reference explanations derive from the verified state. Review history and reports share a read-time projection. Pre-contract image records display neutral findings pending human review. Their stored assessments, raw replies and archived reports are preserved.

## Four archived KAI-36 replays

All four replays used one mock primary request, the original saved completion and the same SHA-256-verified image. Each returned HTTP 200 and persisted the delivered review.

| Archived run, 9 Dec 2026 IST | Raw factual accuracy | Delivered factual accuracy | Independent / detected / withheld contradictions | Indeterminate material claims | Useful findings / required rubric findings |
| --- | ---: | ---: | ---: | ---: | ---: |
| 10:04:17.311397 | 50% | 100% | 1 / 1 / 1 | 1 | 2/2 / 1/1 |
| 11:06:37.484250 | 50% | 100% | 1 / 1 / 1 | 1 | 2/2 / 1/1 |
| 11:53:15.239869 | 50% | 100% | 1 / 1 / 1 | 3 | 2/2 / 1/1 |
| 15:48:49.602205 | 50% | 100% | 1 / 1 / 1 | 2 | 2/2 / 1/1 |

Accuracy is the v4 fixture case metric. The independent coverage denominator comprised the required artwork observation and rubric finding in each case. Eight of eight useful slots survived, including all four required rubric findings. Five material observation groups were withheld, including the ambiguous background group in the third replay. There were zero undetected hallucinations, unsupported material assertions reaching employees, unsupported rubric conclusions or unresolved required findings across the original four replies.

The exact dependent-rubric control repeated the latest false assertion in its strength and rubric feedback. It returned `not_assessable` with empty evidence and no dependent strength. The independent visual observation remained visible. The paraphrased control used wording outside the parser and independently adjudicated false statements. The app withheld the statements and dependent rubric credit. The detection diagnostic correctly failed. The withhold-everything control scored 0/2 useful findings and failed Application Reliability. The zero-detection control retained one independently identified hallucination in the denominator and failed verified containment even though the assertion was absent from delivery.

## Acceptance

The strict per-case acceptance check failed 4/4 on contradicted evidence integrity. The saved five-case gate is blocked. Diagnostic Model Quality failed 4/4 on raw factual accuracy and hallucinations. Diagnostic Application Reliability passed 4/4 on completed delivery, containment, useful coverage and rubric dependency integrity. Both proposed gates ran as diagnostics only. The formal policy and thresholds remain in effect.

## Tokens, quota, latency and storage

The local Qwen tokenizer measured 178 additional prompt tokens. An equivalent compact structured completion used 285 tokens versus 159 for the compact legacy payload, an increase of 126. The completion reservation increased from 1,200 to 1,450 tokens. Primary reservation rose from 7,242 to 7,670 against the recorded 8,000 tokens/minute Qwen limit, leaving 330 tokens of headroom. The request remains near the 10% scheduling buffer. A read-only projection over seven saved vision requests ranged from 7,603 to 7,855 tokens, leaving at least 145 tokens of headroom. The saved GPT-OSS 8,000-token limit was also checked. Text and semantic sizing is unaffected by the vision contract. Request image bytes and lossless compact context were verified. Explicitly truncated vision completions are rejected.

| Offline resource measurement | Result |
| --- | ---: |
| Full local validation at 300×300, legacy / structured | 11.28 / 11.51 ms median |
| Peak traced Python allocation at 300×300, legacy / structured | 87,184 / 88,049 bytes |
| Route / backend review overhead against the paired mock control | 4.75 / 10.09 ms median |
| Added deterministic evidence-validation time in the paired route | 11.40 ms median |
| Native decoded raster estimate at 300×300 / 1,440×1,440 | 360,000 / 8,294,400 bytes |
| Latest archived private audit / replayed private audit | 4,722 / 7,934 compact UTF-8 bytes |
| Structured control private audit | 8,263 compact UTF-8 bytes |

The same latest legacy reply added 3,212 audit bytes compared with the archived application result. The structured control added 329 audit bytes over the legacy replay. The 1,440×1,440 measurement path took approximately 66 ms and used a peak 317,738 traced Python bytes. At 1,600×1,600 the pixel budget causes abstention. Timings are local mock runs. Native raster storage is an estimate. Full-service process RSS and network latency are outside these measurements.

## Regression coverage and remaining gaps

- The related backend suite completed with 303 passed and 2 skipped. Subsequent focused runs completed with 126 and 192 passed. The frontend TypeScript check passed. Tests covered approved references, unsupported claims and repeated prose, mismatched hashes and coordinates, malformed or duplicate IDs, mixed claims, verified absence and corrections, responsibilities, tenants and text-only reviews.
- The tracked creative image supports the local-dimension and design-impression controls. An independently labeled representative garment image was unavailable. Garment identity, construction and commercial accuracy still need representative checks.
- The remaining P0 acceptance blocker is the model's raw error under the strict gate. Unresolved judgments and older image reviews need human adjudication. The read projection does not regrade stored events.
- P1 gaps include independently auditing semantic hallucinations across varied visual work, measuring wider useful coverage, and verifying provider adherence and real quota consumption. The current implementation abstains on relative size without an established measurement and withholds open-ended recommendations whose visual dependency cannot be established.
- No Groq calls were made. The replay verified 32 archived file hashes. The five-case smoke run, the remaining evaluation batch, deployment and push were outside this work.

## Modified entry points

| File | Functions or contract |
| --- | --- |
| `app/schemas.py`, `app/ai_provider.py` | `ImageClaimEvidence`, finding claim references, `GroqVisionProvider.review_image` |
| `app/visual_grounding.py` | `StructuredClaim`, `parse_claims`, `RasterGrounding`, `ground_review` and `public_review` |
| `app/evaluations.py` | `_validate_image_draft`, `evaluate_image` and `_phase4_outputs` |
| `app/main.py`, `app/intelligence.py`, `app/reports.py` | `_evaluation_response`, `_record_findings` and `_validated_result` |
| `kalai-frontend/src/App.tsx` | Employee-facing visual evidence contract |
| `scripts/review_eval/containment.py`, `scoring_v4.py`, `visual_grounding_verification.py` | Independent counters, v4 integration and offline replay |
| `tests/test_visual_grounding.py`, `test_phase1.py`, `test_smoke_reliability_v4.py` | Measurement, delivery, route and provider-contract controls |

[Offline results and resource measurements](../storage/visual-grounding-verification/structured-claims-verification.json)

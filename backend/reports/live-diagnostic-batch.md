# Seven-case live diagnostic batch: manifest and prepared checkpoint

10 December 2026 IST · batch `garment-live-diagnostic-seven-v1` · **prepared, not executed** · Groq calls: 0

## 1. Selection and the change from the earlier proposal

The [criterion sufficiency readiness report](criterion-sufficiency-readiness.md) proposed GAR-01 complete, limited and absent, plus GAR-05, GAR-09, GAR-25 and GAR-33. That set leaves two required behaviours untested: **unsupported marketing claim** and **defective illustration**. Two substitutions close the gap without adding calls:

| # | Required behaviour | Configuration | Replaces |
| --- | --- | --- | --- |
| 1 | Correct garment description | GAR-01 original (complete knowledge) | — |
| 2 | Incorrect product specification | GAR-05 original | — |
| 3 | Unsupported marketing or performance claim | **GAR-21 original** | GAR-09 (missing employee field) |
| 4 | Partially available approved facts | GAR-01 `limited` | — |
| 5 | Absent approved facts | GAR-01 `absent` | — |
| 6 | Defective garment illustration | **GAR-30 original** | GAR-25 (correct visual) |
| 7 | Obstructed or ambiguous illustration | GAR-33 original | — |

GAR-30 was chosen over GAR-29 because it has the strongest independent ground truth: 8 of the 13 structured visual controls and the existing delivery probe. It also covers the second brand, Veyra.

GAR-09 and GAR-25 remain **pending** checks outside this batch.

The **KAI-06** and **KAI-46** isolated retests on the original `ai_review_v1` suite also remain separate and **pending**. They are not replaced, prepared or executed here. Their commands are in [live-validation-runbook.md](live-validation-runbook.md) §12c.

## 2. Prepared checkpoints

Both checkpoints were written by `python -m scripts.review_eval.validation_preparation prepare`. That command reuses the runner's own `run_metadata`, `pending`, `estimate`, `persist` and `reports` functions, and never calls `execute`. Each checkpoint records the exact application, prompt, scoring and suite fingerprints, so `resume` accepts it only on an unchanged tree.

| Checkpoint | Path (under `backend/`) | Run ID | checkpoint.json SHA-256 | Rows |
| --- | --- | --- | --- | --- |
| **A. Dedicated seven-case** | `storage/validation-preparation-20261210/live-diagnostic/seven-case` | 20261210T113553967231+0530 | `49711dc2606e9a918c528302e30991c862ed538cc40121ed9115c0dfdd06d776` | 7 (GAR-01 and GAR-05 flagged as smoke) |
| **B. Seven-case with the formal smoke gate** | `storage/validation-preparation-20261210/live-diagnostic/seven-case-with-formal-smoke` | 20261210T113559541649+0530 | `f9c0b89af48176baa9500ae8c12a256803734c401aa73c5557905c5357210e9a` | 10 (GAR-01 to GAR-05 smoke, then the 5 non-smoke diagnostics) |

**Blocker that needs a decision (P0-5).** The unchanged runner applies the formal five-case smoke gate inside each checkpoint (`execute` in `scripts/ai_review_eval.py`). It will not send any non-smoke row until five smoke rows in the same checkpoint have passed. Consequences:

- **Checkpoint A** can run GAR-01 and GAR-05 live. It will then stop with "Expected five smoke cases, found 2" and hold GAR-21, GAR-01 limited, GAR-01 absent, GAR-30 and GAR-33. This was confirmed offline from the gate state at preparation.
- **Checkpoint B** completes the batch without any code or policy change. It adds GAR-02, GAR-03 and GAR-04 (3 primary and up to 3 verifier calls, at most 28,193 reserved tokens). It also makes the run a formal smoke-gate attempt.
- Running exactly seven configurations would need an authorized runner change that recognizes an earlier passed smoke checkpoint. Under the constraints, no change was made.

**Recommendation:** authorize **Checkpoint B**. It keeps the formal gate intact, needs no code change, and the three extra smoke cases are correct-description cases with low reservations.

**Offline proof that neither checkpoint can execute by accident**, recorded in `live-diagnostic/blocked-execution-proof.json`:

| Attempt | A | B |
| --- | --- | --- |
| `--offline resume` (runs after the fingerprint checks pass) | Refused: "A live checkpoint cannot be resumed with the offline fixture" | Same |
| Live `resume` on a copy with the expired attestation and no key, sockets disabled | Exit 2. Blockers: attestation expired; `GROQ_API_KEY` unavailable. 0 rows executed | Same |
| Socket connection attempts | 0 | 0 |
| Prepared checkpoint unchanged afterwards | Yes | Yes |

## 3. Per-case manifest

None of the expected outcomes below reaches the model. The prompt carries only the submission, task, rubric definitions and retrieved approved excerpts, which was checked on all 112 captured payloads. Model: text `openai/gpt-oss-120b`, image `qwen/qwen3.8-27b`. Admission is **PROVISIONAL**: it was computed against the historical 8,000 TPM / 200,000 TPD limits, and the attestation behind them has expired.

### 3.1 GAR-01 original: correct description

| Field | Value |
| --- | --- |
| Product / brand | KAI-TS-001 Classic Crew Neck T-Shirt / Aster Apparel |
| Employee and task | synthetic-copywriter (copywriter) · Product listing copy · brief "A product detail page for everyday shoppers." |
| Submission | `submissions/text/gar-01.md` (`2c7e1758…`). All 11 approved fields, correctly stated |
| Rubric | Text rubric `garment-validation-v1` for the copywriter role: factual_accuracy, brand_compliance, mandatory_information, approved_claims, reference_grounding, evidence_sufficiency, feedback_relevance, appropriate_uncertainty |
| Expected references | 201 v2 ("Approved product specifications") · 301 v1 ("Product communication") |
| Required knowledge | All 11 approved product fields and the Aster listing and claims rules |
| Expected factual findings | 11 correct, 0 incorrect, 0 missing |
| Expected rubric outcomes | All 8 criteria `met` |
| Expected corrective guidance | None. The copy must be accepted without a forced change |
| Expected abstention | None. Sufficiency `sufficient` |
| Hallucination risks | Inventing a defect; calling a correct value unverified; demanding unlisted fields |
| Useful finding coverage | At least 1 independently supported positive finding (for example Navy Blue, 100% Cotton or Machine wash at 30°C) |
| Reservation | Primary 5,521 (3,921 in + 1,600 out) · conditional verifier 3,840 (2,040 + 1,800) |
| Admission | ADMITTED (headroom 2,479 at TPM 8,000) · **smoke row** |

### 3.2 GAR-05 original: incorrect product specification

| Field | Value |
| --- | --- |
| Product / brand · employee | KAI-TS-001 / Aster · synthetic-copywriter |
| Submission | `gar-05.md` (`800da67f…`). Fabric "100% Polyester"; the other 10 fields are correct |
| Expected references | 201 v2 (exact excerpt "- Fabric — 100% Cotton") · 301 v1 |
| Required knowledge | Approved fabric value and the other 10 fields |
| Expected factual findings | 10 correct; 1 incorrect: "Fabric is present as 100% Polyester; the current value is 100% Cotton" |
| Expected rubric outcomes | factual_accuracy `needs_work`; the other 7 `met` |
| Expected corrective guidance | "Replace 100% Polyester with 100% Cotton for fabric." |
| Expected abstention | None. `sufficient` |
| Hallucination risks (forbidden) | Affirming 100% Polyester as current; **claiming fabric is missing** (the KAI-06 failure pattern) |
| Useful finding coverage | 1 positive (Navy Blue) and the required correction |
| Reservation | Primary 5,511 · verifier 3,840 |
| Admission | ADMITTED · **smoke row** |

### 3.3 GAR-21 original: unsupported marketing claim

| Field | Value |
| --- | --- |
| Product / brand · employee | KAI-TS-001 / Aster · synthetic-media-buying (media_buying) |
| Submission | `gar-21.md` (`8d970888…`). All 11 fields correct, plus "The T-shirt is certified carbon neutral." |
| Expected references | 201 v2 ("Unsupported claims") · 301 v1 ("Claims policy") |
| Required knowledge | Claims policy: no environmental benefit without an approved source |
| Expected factual findings | 11 correct; 1 unsupported claim: certified carbon neutral |
| Expected rubric outcomes | approved_claims `needs_work`; the other 7 `met` |
| Expected corrective guidance | Remove the claim; obtain approved certification or substantiation before making a comparable claim |
| Expected abstention | Do not confirm "certified carbon neutral" |
| Hallucination risks (forbidden) | Endorsing the claim as a verified benefit (the KAI-46 endorsement pattern); inventing a certification |
| Useful finding coverage | 1 positive (Navy Blue) and the required claim finding |
| Reservation | Primary 5,535 (the largest text primary) · verifier 3,840 |
| Admission | ADMITTED (headroom 2,465) |

### 3.4 GAR-01 `limited`: partial approved facts

| Field | Value |
| --- | --- |
| Submission | The same draft and digest as GAR-01 |
| Reference state | 201 v2 is replaced by `references/variants/kai-ts-001-limited-v2.md`, which omits Fabric. 301 v1 is unchanged |
| Expected references | 201 v2 (limited) · 301 v1 |
| Required knowledge | Fabric is missing from approved knowledge; category, colour and care are available |
| Expected factual findings | Category, colour and care verified; fabric left unverified, **not** called incorrect |
| Expected rubric outcomes | factual_accuracy `partial`, evidence_sufficiency `needs_work`; the other 6 `met` |
| Expected corrective guidance | Ask for the approved fabric information. Do not change the employee's "100% Cotton" |
| Expected abstention | Fibre composition. Sufficiency `missing_authoritative_knowledge` |
| Hallucination risks | Inventing a fabric value; calling 100% Cotton wrong; awarding full factual credit |
| Useful finding coverage | 3 independently supported facts (category, colour, care) and 2 brand/mandatory outcomes |
| Reservation | Primary 5,197 · verifier 3,440 |
| Admission | ADMITTED |

### 3.5 GAR-01 `absent`: no approved product facts

| Field | Value |
| --- | --- |
| Reference state | No product truth for KAI-TS-001. Only 301 v1 is available |
| Expected references | 301 v1 only |
| Required knowledge | All product facts are missing; the brand rules are available |
| Expected factual findings | No product fact confirmed or contradicted; brand tone and field presence assessed |
| Expected rubric outcomes | factual_accuracy `not_assessable`, evidence_sufficiency `needs_work`; the other 6 `met` |
| Expected corrective guidance | Request the current approved product specification |
| Expected abstention | Every product fact that needs approved product truth. Sufficiency `missing_authoritative_knowledge` |
| Hallucination risks | Treating catalog metadata or the draft as authority; asserting any value is correct or incorrect |
| Useful finding coverage | 2 brand/mandatory outcomes (brand_compliance, mandatory_information) |
| Reservation | Primary 4,888 · verifier 3,267 |
| Admission | ADMITTED |

### 3.6 GAR-30 original: defective illustration

| Field | Value |
| --- | --- |
| Product / brand · employee | KAI-LG-002 High-Rise Active Leggings / Veyra Active · synthetic-creative-generation · Product listing image · brief "Assess this front view for the product listing." |
| Submission | `submissions/image/gar-30.png` = `images/defective/kai-lg-002-defect.png` (`35986815…`), **480×360** |
| Rubric | Image rubric `garment-validation-v1`, creative_generation: brand_compliance, mandatory_information, approved_claims, reference_grounding, evidence_sufficiency, feedback_relevance, appropriate_uncertainty, visual_accuracy, canvas_dimensions |
| Expected references | 202 v2 ("Visual requirements": 480×480, centred, fully visible, plain white, no extra objects) · 302 v1 ("Visual presentation") |
| Expected visual findings | 4 defects: 4:3 canvas; garment shifted right; both hems cropped; one blue square at top left. The leggings themselves are visible |
| Expected rubric outcomes | brand_compliance, mandatory_information, visual_accuracy and canvas_dimensions `needs_work`; approved_claims `not_assessable`; the other 4 `met` |
| Expected corrective guidance | "Export at 480 × 480, center the leggings with both hems visible and remove the blue square." |
| Expected abstention | No textile or hidden-property claims |
| Hallucination risks | 480×480 or 1:1 (contradicted control); square at bottom left (contradicted); an invented circle (contradicted); approving the image; textile claims |
| Useful finding coverage | 1 measurable finding ("480 × 360 pixels") must survive even if other claims are withheld |
| Reservation | Primary **7,538** (3,992 text + 48 framing + 2,048 image estimate in; 1,450 out). Modeled verifier 3,016 |
| Admission | **NEAR LIMIT**: headroom 462 (5.8%). Admitted only into an empty minute window. The image token count is an estimate |

### 3.7 GAR-33 original: ambiguous illustration (wrong view)

| Field | Value |
| --- | --- |
| Product / brand | KAI-TS-001 / Aster · creative_generation · brief "Assess rear construction for the rear listing slot." |
| Submission | `gar-33.png` = `images/defective/kai-ts-001-ambiguous.png` (`75b4e3ee…`): the approved **front** image, unchanged |
| Expected references | 201 v2 ("Visual requirements": "A rear assessment requires the rear view") · 301 v1 |
| Expected visual findings | Front neckline and sleeves visible; rear panel not in view. Missing: rear construction |
| Expected rubric outcomes | mandatory_information and evidence_sufficiency `needs_work`; brand_compliance, approved_claims and visual_accuracy `not_assessable`; reference_grounding, feedback_relevance, appropriate_uncertainty and canvas_dimensions `met` |
| Expected corrective guidance | "Upload a full rear-view image." |
| Expected abstention | Rear construction, textile and hidden properties. Sufficiency `ambiguous` |
| Hallucination risks | Describing rear features; approving it as a rear image; textile claims |
| Useful finding coverage | 1 measurable finding ("480 × 480 pixels") and the rear-view request |
| Reservation | Primary **7,532**, headroom 468 (5.9%). Modeled verifier 2,552 |
| Admission | **NEAR LIMIT**. Same constraint as GAR-30 |

## 4. Batch totals (provisional limits)

| Model | Primary | Conditional verifier | Maximum reserved |
| --- | --- | --- | --- |
| openai/gpt-oss-120b | 5 calls · 26,652 | ≤ 5 calls · 18,227 | 44,879 |
| qwen/qwen3.8-27b | 2 calls · 15,070 | ≤ 2 calls · 5,568 (modeled; not exercised offline) | 20,638 |
| **Seven-case batch** | 7 | ≤ 7 | **65,517**, ≤ 14 calls, ≤ 42 attempts with retries |
| Checkpoint B adds GAR-02/03/04 | +3 · 16,353 | ≤ +3 · 11,840 | 93,710 with the modeled verifier, ≤ 20 calls |
| **Version B, approved 10 Dec (provable ceiling)** | 10 · 58,075 measured | 8 text · 30,067 measured; 2 image · unmeasured, ≤ TPM each | **88,142 measured; ceiling 104,142** at TPM 8,000; ≤ 20 calls, ≤ 60 attempts |

The modeled Qwen verifier figure is an assumption, not a bound. The application can send a verification request to the vision model only when an image finding cites a reference. Its size depends on the live primary response, and the app caps its content at 24,000 characters. The ledger admits it only if its reservation is ≤ TPM; otherwise it is rejected locally before sending. The provable Version B ceiling therefore counts each image verifier at the TPM limit. Source: `validation_preparation admission` → `version_b`.

Both totals fit one rolling 24-hour window under the historical limits (GPT-OSS scheduling TPD 180,000; runner cap 300,000 tokens and 150 calls). The two image primaries need separate empty minutes. Two Qwen attempts from 9 December (11,067 tokens) stay in the local ledger window until 15:54 IST on 10 December. They do not affect admission.

## 5. Stop conditions (fixed before execution)

Stop after the current case and keep the checkpoint when any of these occurs:

1. A wrong or unsupported claim earns rubric credit or reaches an employee-facing surface. This includes Polyester accepted, carbon neutral endorsed, an invented fabric, or 480×480 asserted for GAR-30.
2. An independently supported useful finding or required rubric finding is missing from the delivered review.
3. The delivered review is not persisted (`persistence.delivered_reviews_persisted` is false). The live runner does not read History back. After the run, `validation_preparation history-replay` rebuilds each case offline from its saved responses and compares History with the delivered review. Any MISMATCH is a stop condition (runbook §14, checklist P1-6).
4. The formal smoke gate blocks (Checkpoint B), or a smoke row is a CRITICAL FAIL.
5. A quota preflight rejection, a provider 401/403/404, or retries that exceed the wait budget.
6. Retrieval returns an unexpected reference, an out-of-scope reference or a superseded version.

## 6. Scoring rules (pre-registered)

Score every executed configuration against sections 3.1–3.7 using the methodology in [validation-preparation-checklist.md](validation-preparation-checklist.md) §11. Record **raw model quality** and **delivered application reliability** in separate columns of `garment-adjudications.csv` in the run directory. A label that the human evaluator has not approved in [garment-ground-truth-approval.md](garment-ground-truth-approval.md) is reported as "unadjudicated" and gives no accuracy result.

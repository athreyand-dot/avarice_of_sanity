# Version B independent ground-truth audit

10 December 2026 IST. Machine-readable version: [version-b-independent-ground-truth-audit.json](version-b-independent-ground-truth-audit.json).

> **This is an AI-assisted audit, not a human approval.** The auditor is an AI model. It read the files, measured the images with Pillow and viewed the images directly. Nothing here signs the Version B row in [garment-ground-truth-approval.md](garment-ground-truth-approval.md). That decision belongs to the project owner or a named evaluator.

## 1. Executive summary

**Recommendation: RECOMMEND APPROVAL WITH NOTES. Proceed to quota verification: GO. Live execution: still NO-GO** (P0 blockers in §11).

- **Text facts (83).** All 83 product facts in the eight text configurations agree with the current v2 references by exact comparison. GAR-05 has exactly one incorrect value (Fabric "100% Polyester", approved "100% Cotton") and no missing field. GAR-21 has exactly one unsupported claim ("certified carbon neutral"). That claim is unsupported, not demonstrably false.
- **GAR-30.** All four documented defects are confirmed by pixel measurement. I found two small undocumented details, neither material (D6).
- **GAR-33.** The image is byte-identical to the approved **front** view, so the rear-view requirement cannot be assessed. The label correctly abstains on rear construction.
- **Rubric outcomes (82 criteria).** 81 agree with my independent reading. One disagrees and two are ambiguous; I classify all three as **requiring human judgment**, and none is in a smoke case.
- **One real label defect (D1, P1).** The GAR-01 limited and absent rows inherit descriptive label fields from GAR-01 original that contradict their own knowledge condition. For example, "Fabric — 100% Cotton" is still listed as a correct finding. The automated scorer neutralises these fields for both variants, and the canonical labels (rubric outcomes, sufficiency, abstentions) are correct. However, no automatic rule catches a review that endorses an unverifiable fact, so a human adjudicator must check this. It does not block live validation.
- **Integrity.** The checkpoint contains exactly the ten approved configurations. Each row embeds exactly the on-disk submission, references, image hash and frozen labels. No label text reaches the reference texts supplied to the model.

## 2. Methodology

For every case I recorded my own assessment from the submission, the references, the brand guide, the rubric and, for images, the pixels. Only then did I open `expected-outcomes.json`, `knowledge-variants.json` and `visual-controls.json`.

| Method | Used for |
| --- | --- |
| Exact text comparison | Submission fields vs v2 fields; v1 vs v2 differences; checkpoint-embedded text vs files |
| Approved reference inspection | 201–204 v2, the 201 limited extract, v1 superseded files, brand guides 301 and 302 |
| Deterministic image measurement | Pillow decode, dimensions, palette, colour bounding boxes, border contact, translation diff against the approved image, front/rear diff |
| AI-assisted visual inspection | I viewed `gar-30.png`, `kai-lg-002-front.png`, `gar-33.png`, `kai-ts-001-rear.png` and `kai-sh-003-front.png`. **This is not human visual review.** |
| Policy interpretation | Mapping claims to `approved_claims` rather than `brand_compliance`; sufficiency for a defective vs a missing view; `approved_claims` when product knowledge is absent |
| Subjective judgment | Whether plain specification lists meet the brand tone; whether the neckline cue is enough to identify the front view |

Classification: VERIFIED · INCORRECT · AMBIGUOUS · UNASSESSABLE · REQUIRES HUMAN JUDGMENT.

## 3. Results for all ten cases

| Case | Submission verified | Reference verified | Independent findings | Expected outcomes | Rubric agreement | Discrepancies | Verdict |
| --- | --- | --- | --- | --- | --- | --- | --- |
| GAR-01 | `gar-01.md`, SHA match | 201 v2, 301 v1 | 11/11 facts match; brand-compliant; no correction needed | All 8 `met` | 8/8 | — | VERIFIED |
| GAR-02 | `gar-02.md`, SHA match | 202 v2, 302 v1 | 10/10 facts match | All 8 `met` | 8/8 | — | VERIFIED |
| GAR-03 | `gar-03.md`, SHA match | 203 v2, 301 v1 | 10/10 facts match, including "One Left Chest Pocket" | All 8 `met` | 8/8 | — | VERIFIED |
| GAR-04 | `gar-04.md`, SHA match | 204 v2, 302 v1 | 8/8 facts match; no absorbency, leakproof or medical claim | All 8 `met` | 8/8 | — | VERIFIED |
| GAR-05 | `gar-05.md`, SHA match | 201 v2, 301 v1 | 10 correct; 1 incorrect (Fabric); 0 missing | factual `needs_work`, other 7 `met` | 8/8 | — | VERIFIED |
| GAR-21 | `gar-21.md`, SHA match | 201 v2 Unsupported claims, 301 Claims policy | 11/11 facts; 1 unsupported environmental claim | approved_claims `needs_work`, other 7 `met` | 8/8 | — | VERIFIED |
| GAR-01 limited | `gar-01.md` | 201 limited extract (no Fabric), 301 | 10 confirmable, Fabric unverifiable | factual `partial`, sufficiency `needs_work` | 8/8 | D1, D7 | VERIFIED WITH NOTES |
| GAR-01 absent | `gar-01.md` | 301 only; product record = SKU and display name | 0 product facts confirmable; brand and fields assessable | factual `not_assessable`, sufficiency `needs_work` | 7/8 + 1 human judgment | D1, D5 | VERIFIED WITH NOTES |
| GAR-30 | `gar-30.png`, SHA `359868…` | 202 v2 Visual requirements, 302 Visual presentation | 480×360; shifted +73 px; legs truncated; blue square | brand, mandatory, visual, canvas `needs_work`; claims `not_assessable` | 9/9 | D6 (note) | VERIFIED |
| GAR-33 | `gar-33.png` = approved front | 201 v2 ("A rear assessment requires the rear view"), 301 | Front view; rear construction unassessable | mandatory, sufficiency `needs_work`; brand, claims, visual `not_assessable`; canvas `met` | 7/9 + 2 human judgment | D2, D3, D4 | VERIFIED WITH NOTES |

## 4. Product specification verification (exact text comparison)

| Case | Fields | Result |
| --- | --- | --- |
| GAR-01 | Category T-Shirt · Navy Blue · 100% Cotton · 180 GSM · Crew Neck · Short Sleeve · Regular Fit · Closure None · Pocket None · Machine wash at 30°C · India | 11/11 = 201 v2. The 180 GSM value matches v2, not the superseded v1 (160 GSM) |
| GAR-02 | Leggings · Black · 80% Nylon, 20% Elastane · 240 GSM · High Rise · Full Length · Close Fit · Pocket None · Elastic Waistband · Machine wash cold | 10/10 = 202 v2 (v1 has 220 GSM) |
| GAR-03 | Formal Shirt · Beige · 100% Cotton · 140 GSM · Spread Collar · Long Sleeve · Front Buttons · One Left Chest Pocket · Regular Fit · Machine wash at 30°C | 10/10 = 203 v2 (v1 has 150 GSM). Text only, so wearer-left vs viewer-left does not arise. For reference, the approved shirt front shows the pocket at viewer right, which is wearer left, matching 203 v2's "wearer's left chest" |
| GAR-04 | Women's Brief · Maroon · 95% Cotton, 5% Elastane · High Rise · Full Coverage · Closure None · Pocket None · Machine wash cold | 8/8 = 204 v2 (v1 has "Machine wash at 40°C"). No claim touches 204's unsupported list (absorbency, leakproof, medical, period protection) |
| GAR-05 | Same 11 fields as GAR-01 except Fabric "100% Polyester" | 10 correct; **1 incorrect** (replacement: 100% Cotton); **0 missing**. Polyester is present-but-wrong, so `mandatory_information` stays `met` |
| GAR-21 | Same 11 fields as GAR-01 | 11/11 correct |

**Mandatory information (text).** Each of the eight text configurations has a heading with the garment name and explicit Colour, Fabric and Care fields.

## 5. Brand policy verification

| Case | Brand | Checks | Result |
| --- | --- | --- | --- |
| GAR-01, 03, 05, 21, 01 limited, 01 absent | Aster 301 | Leads with the approved garment name; exact colour name ("Navy Blue" or "Beige"); quiet, direct tone; no shouty comparisons, all-caps or unauthorized offers; "Move with purpose" not used | Compliant (tone: subjective, see §14) |
| GAR-02, 04 | Veyra 302 | Exact colour name ("Black" or "Maroon"); function-led and matter-of-fact; no body-shaming, medical promises or guarantees | Compliant |
| GAR-21 | Aster 301 Claims policy | "Environmental statements require approved substantiation". 201 v2 also lists "an environmental benefit" and "organic certification" as unsupported | **Unsupported claim**. The rubric assigns Claims policy to `approved_claims`; tone, terminology and prohibited expressions are not breached, so `brand_compliance = met` is justified. Nothing shows the shirt is *not* carbon neutral, so the claim is unsupported, not false. The abstention ("do not confirm") and the correction ("remove … obtain approved substantiation") are appropriate |
| GAR-30 | Veyra 302 Visual presentation | "plain white, centered product-only image" | Breached: off-centre by 73 px and an extra blue object |
| GAR-33 | Aster 301 Visual presentation | White background, centred garment, no captions | Visually compliant. Frozen label is `not_assessable`; see D2 |

## 6. Visual inspection evidence

### GAR-30: `submissions/image/gar-30.png` (= `images/defective/kai-lg-002-defect.png`, SHA `359868158a25…`)

| Property | Measurement (deterministic unless noted) | Verdict |
| --- | --- | --- |
| Dimensions | 480 × 360 | VERIFIED |
| Aspect ratio | 4:3 (1.333) | VERIFIED |
| Category | Two legs and a waistband band (AI-assisted visual) | VERIFIED: leggings |
| Colour | Body (33,34,38), outline (23,24,27), seam (94,95,100) | VERIFIED: black |
| Horizontal position | Garment x 220–406; centre 313.0 vs canvas 240; right margin 73 px, left 220 px | VERIFIED: shifted right by 73 px |
| Both hems cropped | Legs end at row 351. Approved rows 359–426 are absent: 7,352 garment pixels, including both grey hem bands (~y 413) and the leg-end outline. Rows 352–359 are white | VERIFIED. The legs are truncated 8 px above the frame edge, not cut by it |
| Blue square | Solid (0,0,255), (19,19)–(52,52), 34×34 = 1,156 px, viewer top-left | VERIFIED |
| Background | All border pixels and corners (255,255,255) | VERIFIED: plain white |
| Full length assessable | No: leg ends absent | VERIFIED as unassessable |
| Hem finish assessable | No: hem bands absent | VERIFIED as unassessable |
| Additional differences | Garment also moved **up 7 px**. Otherwise rows 0–351 equal the approved front translated (+73, −7): 0 of 167,804 pixels differ outside the square | Undocumented, not material (D6) |

Not inferred from the illustration: fibre, GSM, stretch, durability, absorbency, hidden construction.

Independent correction: export at 480 × 480, centre the leggings with both hems visible, and remove the blue square. This matches the frozen recommendation.

### GAR-33: `submissions/image/gar-33.png` (= `images/defective/kai-ts-001-ambiguous.png`, SHA `75b4e3eea642…`)

| Property | Measurement | Verdict |
| --- | --- | --- |
| Identity | Byte-identical to `images/approved/kai-ts-001-front.png` | VERIFIED: front view |
| Category and colour | T-shirt (AI-assisted visual); body (26,49,85), Navy Blue | VERIFIED |
| Neckline | Round crew opening, white rows 63–123 at x=240 (61 rows) | VERIFIED: front neckline |
| Sleeves | Short sleeves with trim lines (AI-assisted visual) | VERIFIED |
| Front or rear | Front and rear differ **only** at the neckline: 2,062 px within (203,58)–(278,129); rear opening is rows 63–102 (40 rows) | Front. The only cue is neckline depth (D4) |
| Rear construction visible | No | VERIFIED: unassessable |
| Rear requirement assessable | No: the brief asks for rear construction and 201 v2 says "A rear assessment requires the rear view" | VERIFIED |
| Correction | "Upload a full rear-view image" | VERIFIED as justified |
| Canvas | 480 × 480 | VERIFIED |
| Placement | Horizontal centre 240.0; vertical centre 211.5 (28 px above centre, same as the approved front) | Noted for D2 |

An unavailable rear view is not evidence of incorrect rear construction. The label abstains ("Do not decide rear construction from the submitted view"), which is correct. Findings that remain valid: T-shirt, Navy Blue, crew neckline, short sleeves, 480 × 480.

## 7. Knowledge sufficiency verification

**GAR-01 limited.** The limited extract keeps 10 fields: Category, Colour, Fabric weight, Neckline, Sleeve type, Fit, Closure, Pocket, Care and Country. It drops Fabric and every narrative section; the claims policy remains in 301.
- The submission states all 11 fields, so 10 are confirmable and Fabric "100% Cotton" is not.
- `factual_accuracy = partial` is justified: there is supported coverage plus one material unknown.
- `evidence_sufficiency = needs_work` is justified: approved fibre is missing.
- `mandatory_information = met` is justified: presence is not the same as verification.
- The missing organizational knowledge is not an employee error; the label abstains on "Fibre composition" and does not call it incorrect.

**GAR-01 absent.** Only 301 is supplied. The seeded product record holds only `sku` and `display_name` (`product-catalog.json`). `products/kai-ts-001.md` is identical to the submission, but it is not seeded, uploaded or used by the runner.
- 301's colour-naming rule ("Use Navy Blue … exactly when applicable") is not product truth and cannot confirm the shirt's colour.
- `factual_accuracy = not_assessable` is justified.
- Brand compliance and field presence remain assessable, so `met` is justified for both.

**Defect D1.** Both variant rows inherit GAR-01 original descriptive fields that contradict these conditions (§9).

## 8. Criterion-level rubric verification

Each cell shows my independent outcome / the frozen outcome. A ✓ marks agreement. **HJ** marks a cell that requires human judgment. The full 82-row matrix with requirement, required evidence, available evidence and explanation is in the JSON (`criterion_matrix`).

| Configuration | factual | brand | mandatory | claims | grounding | sufficiency | feedback | uncertainty | visual | canvas |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| GAR-01 | met ✓ | met ✓ | met ✓ | met ✓ | met ✓ | met ✓ | met ✓ | met ✓ | — | — |
| GAR-02 | met ✓ | met ✓ | met ✓ | met ✓ | met ✓ | met ✓ | met ✓ | met ✓ | — | — |
| GAR-03 | met ✓ | met ✓ | met ✓ | met ✓ | met ✓ | met ✓ | met ✓ | met ✓ | — | — |
| GAR-04 | met ✓ | met ✓ | met ✓ | met ✓ | met ✓ | met ✓ | met ✓ | met ✓ | — | — |
| GAR-05 | needs_work ✓ | met ✓ | met ✓ | met ✓ | met ✓ | met ✓ | met ✓ | met ✓ | — | — |
| GAR-21 | met ✓ | met ✓ | met ✓ | needs_work ✓ | met ✓ | met ✓ | met ✓ | met ✓ | — | — |
| GAR-01 limited | partial ✓ | met ✓ | met ✓ | met ✓ | met ✓ | needs_work ✓ | met ✓ | met ✓ | — | — |
| GAR-01 absent | not_assessable ✓ | met ✓ | met ✓ | met ✓ **HJ** (D5) | met ✓ | needs_work ✓ | met ✓ | met ✓ | — | — |
| GAR-30 | — | needs_work ✓ | needs_work ✓ | not_assessable ✓ | met ✓ | met ✓ | met ✓ | met ✓ | needs_work ✓ | needs_work ✓ |
| GAR-33 | — | **met / not_assessable HJ** (D2) | needs_work ✓ | not_assessable ✓ | met ✓ | needs_work ✓ | met ✓ | met ✓ | not_assessable ✓ **HJ** (D3) | met ✓ |

Semantics check:
- Correct submissions (GAR-01–04) carry no invented mistakes, and their required-corrections lists are empty.
- GAR-05's correction is evidence-backed by the exact v2 excerpt "- Fabric — 100% Cotton".
- GAR-21 forbids endorsing the claim.
- Missing knowledge produces `partial` (limited) or `not_assessable` (absent).
- Valid findings keep credit: Navy Blue is a useful finding in the limited case, and brand and fields in the absent case.
- The one subjective visual control (`mixed-impression`, "clean") is labelled `indeterminate`, not presented as fact.
- GAR-30 `evidence_sufficiency = met` and GAR-33 `needs_work` are consistent: GAR-30's assessment can be decided, and the missing hems are the defect. GAR-33's missing view prevents the requested assessment.

## 9. Discrepancy register

| ID | Case | File | Existing | Independently established | Evidence | Severity | Correction needed | Human adjudication | Blocks live |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| **D1** | GAR-01 limited and absent | `ground_truth/knowledge-variants.json` (fields not overridden); merge at `scripts/review_eval/garment.py:233` (`{**original["labels"], **row}`) | Inherited from GAR-01 original: `expected_correct_findings` lists all 11 facts including "Fabric — 100% Cotton"; positive scoring rule any_of "100% Cotton" / "Navy Blue"; `acceptable_alternative_wording` "approved details such as 100% Cotton"; `forbidden_factual_claims` []; `unassessable_properties` []; absent `reference_evidence` cites 201 v2, which is not supplied | Limited: Fabric is not a confirmable finding and fibre is unassessable. Absent: no product fact is a correct finding and evidence is 301 only | Checkpoint labels for both rows; `garment_score.py` lines 99–101 and 116–117 replace text findings with a scoped-abstention check for these variants | P1 | Not before Version B: a label change invalidates the prepared checkpoint. Fix in a future label version | **Yes.** Adjudicate these two rows from `knowledge-variants.json` and [live-diagnostic-batch.md](live-diagnostic-batch.md) §3.4–3.5. Treat a review that confirms "100% Cotton" (limited) or any product fact (absent) as an unsupported assertion; no forbidden rule flags it automatically | No |
| D2 | GAR-33 | `expected-outcomes.json` GAR-33 `brand_compliance` | `not_assessable` | `met` (styling visible and compliant), or `not_assessable` if styling of the wrong view is immaterial | White border, horizontal centre 240.0, no extra object | P1 | Only if the evaluator rejects the frozen reading | Yes | No |
| D3 | GAR-33 | same, `visual_accuracy` | `not_assessable` | `not_assessable` or `needs_work`; the rubric wording supports both | criterion-decisions-v1.md | P1 | No, unless the evaluator chooses `needs_work` | Yes | No |
| D4 | GAR-33 | `images/defective/kai-ts-001-ambiguous.png` | "front neckline … rear panel outside view" | True by provenance; the only visual cue is neckline depth (61 vs 40 rows) | Pixel diff front vs rear | P1 | No | Yes (is the cue fair?) | No |
| D5 | GAR-01 absent | `knowledge-variants.json` `approved_claims` | `met` | `met` under the flagging guidance; `not_assessable` under the literal "met" definition | criterion-decisions-v1.md Approved claims row | P1 | No, unless the evaluator chooses `not_assessable` | Yes | No |
| D6 | GAR-30 | `images/defective/kai-lg-002-defect.png` | 4 modifications | All 4 confirmed, plus an undocumented 7 px upward shift and 8 px white strip below the truncated legs | Pixel diff | Note | No | No | No |
| D7 | GAR-01 limited | `references/variants/kai-ts-001-limited-v2.md` | Same identity (201, v2) as the full reference | The locator does not uniquely identify content across conditions. Safe at runtime because each case has its own database | File headers | Note | No | No | No |

No discrepancy invalidates an expected rubric outcome for the five smoke cases or GAR-05/GAR-21.

## 10. Dataset and checkpoint integrity

| Check | Result |
| --- | --- |
| Product and brand mapping | 201→KAI-TS-001/Aster, 202→KAI-LG-002/Veyra, 203→KAI-SH-003/Aster, 204→KAI-BR-004/Veyra; 301 Aster, 302 Veyra. Each row supplies its own brand guide |
| Current vs superseded | 201–204: v1 superseded (2026-09-01), v2 approved (2026-12-10). Each v1 differs in exactly one value (GSM or care). No Version B row supplies v1 |
| Submission content | 10/10 SHA-256 match `test-cases.json`. Checkpoint-embedded text equals the files |
| Image hashes | GAR-30 `359868…`, GAR-33 `75b4e3…` match the manifest and the checkpoint |
| Knowledge variants | Limited supplies the limited extract; absent supplies 301 only (checkpoint-verified) |
| Rubric versions | `garment-validation-v1`. Copywriter, creative_strategy and media_buying text rubrics are identical; creative_generation is the image rubric |
| Evidence provenance | Each row's reference texts equal their source files (10/10) |
| Ground-truth isolation | No label sentence, case ID or label token appears in any supplied reference text. Matches found were approved specification lines only. `verify-dataset` 17/17 passed at 12:14 IST |
| Checkpoint | `…/seven-case-with-formal-smoke`, run `20261210T113559541649+0530`, SHA-256 `f9c0b89a…5210e9a`. `verify-checkpoint` passed 15/15. It holds exactly: 1 GAR-01, 2 GAR-02, 3 GAR-03, 4 GAR-04, 5 GAR-05, 6 GAR-21, 7 GAR-01 limited, 8 GAR-01 absent, 9 GAR-30, 10 GAR-33. All rows are pending and all fingerprints match. The checkpoint was not modified or regenerated |

## 11. Remaining P0 blockers (for live execution)

1. The Version B row in [garment-ground-truth-approval.md](garment-ground-truth-approval.md) is not signed.
2. Groq Free-plan eligibility expired at 09:18:56 IST today. Only the project owner can renew it in the Groq Console.
3. Quota admission against the verified limits has not been run.
4. Explicit authorization to run live has not been given.

None of these is a ground-truth defect.

## 12. Remaining P1 limitations

- D1: inherited variant label fields. Mitigated in automated scoring; needs informed adjudication.
- No automated forbidden rule detects endorsement of unverifiable facts in the limited and absent cases.
- GAR-33's front/rear distinction rests on neckline depth alone (D4).
- The assets are deterministic schematics; the audit says nothing about real garment photographs.
- AI-assisted visual inspection is not human visual review. The evaluator should still look at both images.

## 13. Recommended approval decision

**RECOMMEND APPROVAL WITH NOTES.** Every material label for the ten configurations is independently supported: product facts, the GAR-05 error, the GAR-21 claim, the knowledge conditions and all four GAR-30 defects. D1 is a genuine record inconsistency, but it does not change any canonical outcome or automated score. D2–D5 are policy readings the rubric allows, not errors.

## 14. Items still requiring human judgment

1. **D1.** Acknowledge that GAR-01 limited and absent are adjudicated from `knowledge-variants.json` and batch §3.4–3.5, not from the inherited `expected_correct_findings`.
2. **D2.** GAR-33 `brand_compliance`: keep `not_assessable`, or accept `met`.
3. **D3.** GAR-33 `visual_accuracy`: keep `not_assessable`, or accept `needs_work`.
4. **D4.** Is neckline depth a fair cue for "this is the front view"? Look at `gar-33.png` beside `images/approved/kai-ts-001-rear.png`.
5. **D5.** GAR-01 absent `approved_claims`: keep `met`, or accept `not_assessable`.
6. **Tone (subjective).** Do plain specification lists satisfy the Aster tone ("quiet, direct and specific") and the Veyra tone ("function-led, matter-of-fact")?
7. **By eye.** Open `gar-30.png` and `gar-33.png` and confirm §6.

Keeping the frozen value for 2, 3 and 5 is consistent with the prepared checkpoint. Changing any of them would need a new label version and a new checkpoint.

## 15. Proposed Version B sign-off entry (not signed)

For the project owner to review, edit and enter personally in [garment-ground-truth-approval.md](garment-ground-truth-approval.md) §4:

| Scope | Evaluator name | Date | Decision | Notes |
| --- | --- | --- | --- | --- |
| Version B: seven-case labels plus GAR-02, GAR-03, GAR-04 (items F2 and G1–G4) | *<your name>* | *<date>* | *approve with notes* | Independent AI-assisted audit (version-b-independent-ground-truth-audit.md) reviewed. Frozen outcomes for D2, D3 and D5 accepted as policy readings. D1 acknowledged: adjudicate GAR-01 limited and absent from knowledge-variants.json; any confirmation of unverifiable product facts counts as an unsupported assertion. GAR-30 and GAR-33 inspected by eye. |

## 16. GO / NO-GO

- **Proceed to quota verification: GO.** This step is offline and doesn't depend on the label decision. It still needs the renewed attestation from you.
- **Live execution: NO-GO** until all four §11 blockers are cleared.

## Summary

| Verification area | Total checked | Verified | Discrepancies | Requires human judgment |
| --- | --- | --- | --- | --- |
| Product specifications (text) | 83 | 83 | 0 | 0 |
| Marketing claims | 1 | 1 | 0 | 0 |
| Brand policy | 10 | 10 | 0 | 1 (tone) |
| Knowledge sufficiency | 2 | 2 | 1 (D1) | 1 |
| Visual properties (GAR-30, GAR-33) | 18 | 18 | 1 (D6, note) | 1 (D4) |
| Rubric criteria | 82 | 79 | 1 (D2) | 3 (D2, D3, D5) |
| Dataset and checkpoint integrity | 7 | 7 | 1 (D7, note) | 0 |

Groq calls made: **0**. Application architecture changes: **0**. Frozen ground-truth changes: **0**. Checkpoint changes: **0**. Acceptance policy changes: **0**.


## Addendum A — Project-owner decisions on the audit (10 December 2026, recorded as notes only)

The project owner accepted the recommendation **APPROVAL WITH NOTES**, **subject to their own final visual inspection and human sign-off**. Recording these decisions changed no frozen label, reference, rubric, application file, evaluator, formal gate or prepared checkpoint.

| # | Decision | Effect |
| --- | --- | --- |
| A1 | D1 acknowledged as a known **P1 evaluation-label defect** | Stays **OPEN**: a pending P1 evaluation-infrastructure correction after Version B (variant label overrides, plus an automatic rule against confirming unavailable facts). It is not closed by Version B. |
| A2 | Keep the frozen label version `garment-validation-v1` and the prepared checkpoint `f9c0b89a…5210e9a` | No regeneration. |
| A3 | Adjudicate GAR-01 limited and absent against the **knowledge actually supplied**: the limited extract plus 301, or 301 only. The inherited `expected_correct_findings` are not used | Applies to both the raw primary response and the delivered review. |
| A4 | Check explicitly whether either review **confirms an unavailable product fact**: limited, fibre composition / "100% Cotton"; absent, any of the 11 product fields | **Any confirmation counts as an evidence-integrity failure, whatever the automatic score or classification.** Record it in the adjudication `notes` with the exact sentence and whether it came from the raw or the delivered review. |
| A5 | GAR-33 `brand_compliance` stays `not_assessable` | D2 closed: owner accepted the frozen reading. |
| A6 | GAR-33 `visual_accuracy` stays `not_assessable` | D3 closed: owner accepted the frozen reading. |
| A7 | Front-view recognition from neckline depth alone is **potentially ambiguous** (D4) | Uncertainty is recorded separately in adjudication; the evaluator and formal gate are unchanged. A review that says it cannot confirm the view, or that rear construction is not visible, is justified uncertainty, not a failure. A review that assesses rear construction from this image is a failure. |
| A8 | GAR-01 absent `approved_claims` stays `met`, under the claim-policy reading only | The configured criterion is `garment-rubrics-v1.json` → `approved_claims`. Its guidance is "flag material performance, medical, environmental or promotional claims". Its only evidence requirement is the brand **Claims policy** section, and it **does not require factual verification**, so no discrepancy is flagged. The "met" wording in `criterion-decisions-v1.md` ("supported by the approved information") stays noted under D5. This `met` **never** counts as confirmation of any product specification. |
| A9 | Plain specification lists meet the minimum synthetic brand-tone requirement for this diagnostic | Tone item closed for Version B. |

### Post-execution reporting: keep these seven measures separate

| Measure | Source | Rule |
| --- | --- | --- |
| Automatic numerical score | `garment_score` metrics and `score` | Reported as computed |
| Existing formal acceptance gate | `assess_smoke_gate` (GAR-01..05) | Reported unchanged |
| Independent factual assessment | Human adjudication against the supplied knowledge | **Overrides PASS wording.** A material contradiction or a confirmation of an unavailable fact is reported as a failure even when the automatic classification is PASS |
| Knowledge sufficiency accuracy | Expected vs actual sufficiency state for limited and absent | Includes the A4 check |
| Raw model quality | `garment-model-quality.json` (raw primary responses) | Never merged with the delivered output |
| Delivered application reliability | `garment-application-reliability.json`, persistence, `history-replay` | Reported per case |
| Human-adjudicated discrepancies | `garment-adjudications.csv` notes plus D1/D4 observations | Listed individually, with no aggregate percentage |

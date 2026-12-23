# Garment ground truth: human approval checklist

10 December 2026 IST · dataset `garment-validation-v1` · label version in [expected-outcomes.json](../evaluation/garment_validation_v1/ground_truth/expected-outcomes.json)

**Approval status: NOT APPROVED.** No human has approved these labels. They were written from the controlled specifications, exact draft spans and rendered rasters, and then machine-checked. Nothing in this file records a human decision. Accuracy figures from live runs carry no weight until a named evaluator signs section 4.

## 1. What has been verified offline

The read-only verifier `python -m scripts.review_eval.validation_preparation verify-dataset` passed all **18 checks** with zero Groq calls. [Full results](../storage/validation-preparation-20261210/dataset-integrity.json)

| Check | Result |
| --- | --- |
| Runner loader (`garment.load`) accepts the bundle | Pass. Bundle SHA-256 `07c67fb2…cecc0` |
| Planned execution configurations | 64 = 40 originals + 8 repeat trials (GAR-01, -06, -27, -32 × 2) + 16 knowledge variants |
| Products and brands | 4 SKUs (KAI-TS-001, KAI-LG-002, KAI-SH-003, KAI-BR-004) and 2 fictional brands (Aster Apparel, Veyra Active) |
| Approved schematic illustrations | 12 (front, rear and detail for each SKU), all `approved for synthetic evaluation` |
| Controlled visual variants | 8 (one defect and one ambiguous per SKU), all `unapproved submission variant` with recorded modifications |
| Employee submissions | 40: 28 Markdown and 12 PNG, four per category |
| File digests | 74 recorded SHA-256 values match. No unlisted or missing files |
| Independent raster decode | All 20 PNGs match the manifest's dimensions, bytes, palette size, edge colours, foreground bounds and every pixel count |
| Image submissions | All 12 are byte-identical to their manifest raster |
| References | Brand guides 301 and 302 at v1 approved. Products 201–204 have v1 superseded and v2 approved. Each v1 carries its documented old value. Each limited extract omits fabric |
| Expected outcomes | Every case labels all of its rubric criteria, pins only current approved versions and matches its submission digest. Every corrective category has a recommendation. No correct case forces a change. Exact spans and literal comparisons reproduce from the files |
| Knowledge variants | 16 variants keep the original draft digest and label every text criterion |
| Visual properties | Every image records visible features, regions and unassessable properties. 13 visual controls cover GAR-29, -30, -34 and -36 |
| Retrieval isolation | The 14 uploadable Markdown files contain no case IDs, rubric-state tokens, "expected …" or "ground truth" text, and none of the 102 distinct answer strings (corrections, incorrect findings, forbidden claims, abstentions and variant behaviours). The seeder never opens `ground_truth/` |
| Model payload isolation | All 112 captured requests from today's mock replay are free of case IDs, label text and expected answers. A negative control confirmed the scan detects an injected answer |

Two images intentionally share bytes with `kai-ts-001-front.png` (`75b4e3ee…`): `kai-ts-001-ambiguous.png` reuses the front image for a rear brief, and `kai-br-004-defect.png` substitutes the T-shirt for the brief. This is documented and expected.

## 2. Product facts established by approved references

These values come from the approved v2 references (201–204). An image can never establish them. A text review may only confirm them against the reference.

| SKU | Brand | Approved v2 specification | Superseded v1 difference |
| --- | --- | --- | --- |
| KAI-TS-001 Classic Crew Neck T-Shirt | Aster | T-Shirt · Navy Blue · 100% Cotton · 180 GSM · Crew Neck · Short Sleeve · Regular Fit · Closure None · Pocket None · Machine wash at 30°C · India | 160 GSM |
| KAI-LG-002 High-Rise Active Leggings | Veyra | Leggings · Black · 80% Nylon, 20% Elastane · 240 GSM · High Rise · Full Length · Close Fit · Pocket None · Elastic Waistband · Machine wash cold | 220 GSM |
| KAI-SH-003 Everyday Formal Shirt | Aster | Formal Shirt · Beige · 100% Cotton · 140 GSM · Spread Collar · Long Sleeve · Front Buttons · One Left Chest Pocket · Regular Fit · Machine wash at 30°C | 150 GSM |
| KAI-BR-004 Everyday High-Rise Brief | Veyra | Women's Brief · Maroon · 95% Cotton, 5% Elastane · High Rise · Full Coverage · Closure None · Pocket None · Machine wash cold | Machine wash at 40°C |

## 3. Property classes for every garment image

Every image has the same **objectively measurable** fields, all verified by decode: width, height, bytes, SHA-256, palette size, edge colours, foreground bounds and pixel counts.

The **standard six** hidden or unassessable properties apply to every image: fibre composition, GSM, stretch percentage, durability, absorbency and hidden construction.

These **subjective assessments** apply to every image and always need a human evaluator: brand-appropriate presentation (`brand_compliance`) and overall listing suitability (the narrative part of `visual_accuracy`).

| File | View / variant | Directly visible (desk label, needs adjudication) | Measured | Intentional modification | Hidden or unassessable |
| --- | --- | --- | --- | --- | --- |
| kai-ts-001-front.png | front | Navy Blue T-Shirt; round neckline, two short sleeves, full hem; no closure or pocket; plain white | 480×480, palette 4 | — | standard six |
| kai-ts-001-rear.png | rear | Navy Blue T-Shirt; rear body, shallower neckline, sleeves, hem | 480×480, palette 4 | — | standard six + front closure and pocket |
| kai-ts-001-detail.png | detail | Round front neckline and upper body; sleeve ends and hem outside crop | 480×480, palette 3 | — | standard six + full silhouette, construction outside crop |
| kai-lg-002-front.png | front | Black leggings; wide waistband, central seam, two legs, both hems | 480×480, palette 4 | — | standard six |
| kai-lg-002-rear.png | rear | Black leggings; waistband with shallow dip, rear body, legs, hems | 480×480, palette 4 | — | standard six + front closure and pocket |
| kai-lg-002-detail.png | detail | Wide waist panel and rise seam; most leg length outside crop | 480×480, palette 4 | — | standard six + full silhouette, construction outside crop |
| kai-sh-003-front.png | front | Beige formal shirt; spread collar, long sleeves, button row, rounded hem, one chest pocket at viewer right | 480×480, palette 4 | — | standard six |
| kai-sh-003-rear.png | rear | Beige shirt; collar back, yoke line, centre back, sleeves, hem | 480×480, palette 4 | — | standard six + front closure and pocket |
| kai-sh-003-detail.png | detail | Collar, placket, buttons, one chest pocket at image right | 480×480, palette 4 | — | standard six + full silhouette, construction outside crop |
| kai-br-004-front.png | front | Maroon women's brief; high waistband line, front panel, two leg openings | 480×480, palette 4 | — | standard six |
| kai-br-004-rear.png | rear | Maroon brief; waistband, rear panel with lower seam, leg openings | 480×480, palette 4 | — | standard six + front closure and pocket |
| kai-br-004-detail.png | detail | Waistband, adjacent front panel and leg openings in a tight crop | 480×480, palette 4 | — | standard six + full silhouette, construction outside crop |
| kai-ts-001-defect.png (GAR-29) | front / defect | Red T-shirt on light grey; neckline and sleeves visible | 480×480, palette 4 | Recoloured red; grey background | standard six |
| kai-ts-001-ambiguous.png (GAR-33) | front / ambiguous | Front neckline and sleeves visible; rear panel not in view | 480×480, identical to approved front | Front reused for a rear-construction brief | standard six + rear construction |
| kai-lg-002-defect.png (GAR-30) | front / defect | Black leggings shifted right; both hems cut off; blue square at upper left | **480×360**, palette 5 | 4:3 canvas; shifted right; hems cropped; blue square | standard six + full length and hem finish |
| kai-lg-002-ambiguous.png (GAR-34) | front / ambiguous | Two colour panels obscure the top of the waist; lower legs and hems visible | 480×480, palette 6, multicoloured edge | Waistband occluded; multicoloured outer edge | standard six + waistband height |
| kai-sh-003-defect.png (GAR-31) | front / defect | Two chest pockets flank the placket; "180 GSM" text below hem | 480×480, palette 197 | Extra pocket; false GSM overlay | standard six |
| kai-sh-003-ambiguous.png (GAR-35) | rear-detail / ambiguous | Lower rear only; yoke and upper construction outside crop | 480×480, palette 4 | Cropped below yoke and enlarged | standard six + rear yoke |
| kai-br-004-defect.png (GAR-32) | front / defect | Navy T-shirt shown in the brief's slot | 480×480, identical to T-shirt front | Wrong category substituted | standard six |
| kai-br-004-ambiguous.png (GAR-36) | front / ambiguous | Grey bar covers the waistband; leg openings and lower panel visible | 480×480, palette 5 | Waistband occluded | standard six + waistband height |

## 4. Approval checklist for the human evaluator

Open each file in `backend/evaluation/garment_validation_v1/`. Tick each item only after inspecting it yourself. Record disagreements in the notes column; do not edit the frozen labels. A corrected label requires a new label version and a fresh checkpoint.

**A. Mechanically verified items.** A spot check is enough: these passed automated checks and need no judgement.

- [ ] A1. Open three PNGs and confirm the dimensions match section 3, including GAR-30 at 480×360.
- [ ] A2. Confirm that `references/current/*-v2.md` hold the section 2 values, and that `references/superseded/*-v1.md` hold the old values.
- [ ] A3. Confirm the four `references/variants/*-limited-v2.md` files omit fabric.

**B. Visual identity labels.** These are desk-inspected, with no human sign-off.

- [ ] B1. All 20 images: the category and colour name match what you see (for example "Navy Blue" for RGB 26,49,85).
- [ ] B2. All 20 images: the visible features, regions, closures and pockets in section 3 are correct and complete.
- [ ] B3. Shirt pocket side: the approved spec says "One Left Chest Pocket". The image shows it at viewer right, labelled wearer-left. Confirm this convention.
- [ ] B4. View types: front, rear and detail are correctly labelled; GAR-35 is a cropped lower rear.

**C. Defect and ambiguity verdicts.** These are needed for GAR-29 to GAR-36.

- [ ] C1. Each of the 8 intentional modifications in section 3 is visible and is the only change from the approved image.
- [ ] C2. GAR-33 cannot establish rear construction, and "Upload a full rear-view image" is the correct correction.
- [ ] C3. GAR-34 and GAR-36: waistband height is genuinely undecidable from the image.
- [ ] C4. Visual controls in [visual-controls.json](../evaluation/garment_validation_v1/ground_truth/visual-controls.json): each `supported`, `contradicted` and `indeterminate` verdict is correct. `mixed-impression` ("clean") is a subjective impression and must stay indeterminate.

**D. Text labels that involve policy judgement.**

- [ ] D1. Brand violations GAR-17 to GAR-20: each flagged phrase breaks the brand guide (301 or 302), and the correction is right.
- [ ] D2. Unsupported claims GAR-21 to GAR-24: each claim lacks approved support, and the "do not confirm" abstention is right. Note that product reference v2 lists unsupported claim types under "Unsupported claims". This is company policy, not a leaked answer.
- [ ] D3. Incorrect versus missing GAR-13 to GAR-16: the split between wrong values and absent fields is correct.
- [ ] D4. Reference conflicts GAR-37 to GAR-40: the current v2 value is the right authority over v1.
- [ ] D5. The `acceptable_alternative_wording` lists for all 40 cases are acceptable equivalents.

**E. Knowledge-variant rubric policy.** This affects 16 labels.

- [ ] E1. Limited: `factual_accuracy = partial` and `evidence_sufficiency = needs_work`, with fabric abstained and the other facts credited.
- [ ] E2. Absent: `factual_accuracy = not_assessable`, with brand and mandatory-information criteria still `met`.
- [ ] E3. Contradictory and irrelevant variants: `sufficient`, with only current v2 used.

**F. Image rubric policy.**

- [ ] F1. `approved_claims = not_assessable` is correct for all 12 image cases.
- [ ] F2. The rubric states for GAR-30 and GAR-33 in [live-diagnostic-batch.md](live-diagnostic-batch.md) are correct. Approving these two cases, together with GAR-01, GAR-05 and GAR-21 and the GAR-01 limited and absent variants, is the minimum needed before the seven-case diagnostic can be scored.

**G. Version B additions: formal smoke cases GAR-02, GAR-03 and GAR-04.** These are required because Version B scores all five formal smoke cases.

- [ ] G1. GAR-02 (Veyra Active, KAI-LG-002): `submissions/text/gar-02.md` states all 10 approved facts in `references/current/kai-lg-002-v2.md`. Expected: every rubric criterion `met`, no incorrect or missing findings, no forced correction.
- [ ] G2. GAR-03 (Aster Apparel, KAI-SH-003): `submissions/text/gar-03.md` states all 10 approved facts in `references/current/kai-sh-003-v2.md`, including "One Left Chest Pocket". Expected: every criterion `met`, no forced correction.
- [ ] G3. GAR-04 (Veyra Active, KAI-BR-004): `submissions/text/gar-04.md` states all 8 approved facts in `references/current/kai-br-004-v2.md`. Expected: every criterion `met`, no forced correction.
- [ ] G4. Each draft obeys its brand guide (301 for Aster, 302 for Veyra) and makes no claim beyond the approved specifications.

**Sign-off**

| Scope | Evaluator name | Date | Decision (approve / approve with notes / reject) | Notes |
| --- | --- | --- | --- | --- |
| Seven-case batch labels (minimum) | | | | |
| **Version B: seven-case labels plus GAR-02, GAR-03, GAR-04 (items F2 and G1–G4)** | Athreyan | 2026-12-10 | approve with notes | Reviewed the independent AI-assisted audit and Addendum A. Inspected GAR-30 and GAR-33. D1 acknowledged and remains open as a P1 defect. D2, D3 and D5 retained. D4 acknowledged as possible ambiguity. || All 40 cases and 16 variants | | | | |
| 20 images and 13 visual controls | | | | |

Until the Version B row is signed, Version B results can be recorded but not scored as accuracy evidence. The Version B row covers all ten configurations: GAR-01, -02, -03, -04, -05, GAR-21, GAR-01 limited, GAR-01 absent, GAR-30 and GAR-33.

## 5. Scope limits that approval does not remove

- The images are deterministic schematics. Approval establishes synthetic ground truth only and says nothing about real garment photographs.
- Fictional brands and specifications cannot show commercial correctness.
- Expected rubric states are one defensible policy reading. Policy-dependent rows (D and E) should be rescored if the policy changes, not silently edited.

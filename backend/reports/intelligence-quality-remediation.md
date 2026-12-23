# Kalai P0/P1 intelligence quality remediation

11 December 2026 IST. **GO for offline verification. NO-GO for formal smoke acceptance, Stage 2, Stage 3, or release on this evidence.** This work made zero Groq calls. The live evidence is one completed GAR-01 review from run `20261210T174516573548+0530`. The replay used both saved completions unchanged. The corrected and negative fixtures are authored transport controls. [Live summary](../storage/validation-preparation-20261210/completion-budget-v1/run-version-b-20261210174753963/executive-summary.md) · [Raw completions, validation, delivery, History and offline diagnostics](../storage/validation-preparation-20261210/intelligence-quality-v1/raw-to-delivered-final.json)

## Responsibilities and root causes

| Concern | Evidence and responsible component | Remediation |
| --- | --- | --- |
| P0.1 Employee citation penalty | The published task calls for a short product listing. The brand guideline requires the product name, colour, fibre composition and care. The rubric directs the evaluator to use in-scope sources, give verifiable evidence and cite any governing claims restriction. The primary received the task and rubric but its system prompt did not assign evidence ownership. It put both approved IDs in its own `reference_ids` and also told the employee to put those IDs after each specification. | The text prompt assigns accurate, complete and brand-compliant work to the employee. Kalai retrieves, checks and cites approved knowledge internally. Delivery rejects apparent employee citation penalties and directives with no explicit citation mandate in the selected task. |
| P0.2 Verifier acceptance of an inapplicable requirement | The semantic builder blended criterion guidance and the model's verdict into a single `finding`. It sent sparse submission excerpts and scoped source chunks without the selected task deliverables or the full submission. It accepted `supported` plus exact locators even if a quote addressed a fact unrelated to the supposed requirement. | Task-bound text verification receives the published task and its deliverables and completion expectations, the citation mandate if present, and the full submission when it fits the bounded text payload. It receives criterion guidance, assessment and finding separately. The prompt requires applicable requirements, full-claim support and policy citations for policy findings. The application applies the citation-mandate check after exact locator validation and records a specific rejection reason. |
| P0.3 Fact extraction and delivery | The primary asserted a global match with one factual evidence span. The verifier supported colour. Original delivery carried the global wording while the unchanged factual scorer missed that one potentially recoverable match because other findings were ungrounded. | A rubric with a complete exact comparison of configured reference fields uses those comparisons in the delivered feedback. It lists the matching fields, values and exact submission spans. The original semantic assertion remains in the private audit. The scorer defect has a separate reproduction and remains open. |
| P0.4 Citation adjudication | The verifier returned five exact quotes in authorized reference `201` v2 chunk `1`. Three were stripped when the findings were withheld, one inapplicable premise was endorsed, and none cited the actual brand guideline. The scorer divides supported valid delivered finding rows by seven applicable rows. | Exact source, reference version, chunk, scope and artifact checks still govern acceptance. A mixed batch of valid and invalid locators now reports the first failing locator instead of reporting `valid` merely because the first citation was valid. The app separately records a valid locator on a rejected premise without attaching that quote as support. |
| P1 Useful review and sufficiency | Presence, matching a specification, and material uncertainty were conflated. Generic negative-language handling withheld some correct observations and the assembled sufficiency state asked for more authoritative evidence even with complete knowledge coverage. | The application carries independently checked facts and mandatory fields through delivery. A finding-level ambiguity asks to review the submission and available evidence. It no longer treats the unauthorized citation requirement as a knowledge gap. Other substantive unresolved findings can still produce `ambiguous`. |

[Published task](../evaluation/garment_validation_v1/dataset-manifest.json) · [Versioned rubric](../evaluation/garment_validation_v1/rubrics/garment-rubrics-v1.json) · [Brand guideline](../evaluation/garment_validation_v1/brands/aster-guidelines-v1.md) · [Primary and semantic prompts](../app/ai_provider.py) · [Semantic candidate and validation path](../app/evaluations.py) · [Text delivery](../app/text_grounding.py) · [Exact field comparisons](../app/criterion_coverage.py) · [Independent scorer defect](garment-factual-scorer-defect.md)

## GAR-01 finding-by-finding adjudication

The saved request constrained each finding to the selected tenant, brand, product and retrieved versions. All five returned citations refer to the selected product truth `201` v2, chunk `1`. Each decoded quote below is an exact substring of both the authorized chunk and the verifier input. JSON escaping of the em dash did not change the decoded quote. No citation was rejected for case, formatting, version, authorization, chunk or span. Reference `301` v1 chunk `3` was also retrieved. It was eligible for `brand_compliance` and `approved_claims`, but neither model result cited it. [Original request scopes, provider traces, dispositions and History](../storage/validation-preparation-20261210/intelligence-quality-v1/raw-to-delivered-final.json)

| Criterion | Primary verdict and premise | Raw semantic verdict and exact quote | Independent relevance judgment | Original delivery and History | Replay on remediated application |
| --- | --- | --- | --- | --- | --- |
| Appropriate uncertainty | `met`. Facts are stated directly, with no unnecessary uncertainty. | `supported` · `- Fabric — 100% Cotton` | Fabric matches and is stated directly. This single field cannot establish how all uncertainty was handled. | `not_assessable`. Both model statements about the absence of uncertainty were indeterminate under the local absence check. | Same abstention for the old wording. The corrected fixture made a specific colour observation and delivered `met`. |
| Approved claims | `met`. No unsupported performance, medical or environmental claims. | `supported` · `- Category — T-Shirt` | The listing is descriptive, but a category line neither establishes the governing claims policy nor proves absence across the submission. | `not_assessable`. The local absence check withheld the claim and removed its citation. | Same abstention for the old wording. The corrected fixture cited `Use only approved product facts.` from `301` v1 chunk `3` and delivered `met` for descriptive claims. |
| Brand compliance | `met`. Correct brand and compliant tone. | `supported` · `Classic Crew Neck T-Shirt (KAI-TS-001), Aster Apparel.` | The product identity corroborates brand and SKU. It cannot corroborate compliance with the tone guideline. The observed joint conclusion was only partially supported. | `met`. Original feedback and the `201` citation survived. | The old endorsement still survives replay. The corrected fixture scoped the finding to the approved colour term and cited the corresponding `301` naming rule. |
| Evidence sufficiency | `partial`. Specifications were present but external sources were uncited. | `supported` · `- Fabric weight — 180 GSM` | The exact quote corroborates weight. There is no task duty to cite internal specifications in the work. | `not_assessable`. The verifier explanation triggered an indeterminate absence check and the app removed its citation. | `not_assessable` with an explicit task-applicability rejection. The corrected fixture addressed availability of evidence for colour and delivered `met`. |
| Factual accuracy | `met`. All listed attributes match, with one submitted colour span. | `supported` · `- Colour — Navy Blue` | Both excerpts establish colour. The raw verifier did not substantiate ‘all listed attributes’. | `met`. Original broad language and colour citation survived. | `met` with four separately checked configured fields. The single original citation does not serve as proof of the other fields. Their exact approved excerpts and locators are in the corresponding coverage components. |
| Feedback relevance | `met`. Concise and correct without extraneous commentary. | No candidate and no citation. | The formatting is visible. The broad negative claim about extraneous commentary did not have independent verification. | `not_assessable` after the local absence check. The distinct formatting strength survived. | Same rubric abstention for the old wording. A specific bullet-list observation in the corrected fixture delivered `met`. |
| Mandatory information | `met`. Name, colour, fabric and care present. | Local artifact check, no verifier candidate and no reference citation required. | The heading and three exact field rows establish presence. | `met`, with the four artifact spans. | `met` in both replays, and the presence check survives in the limited and absent knowledge controls. |
| Reference grounding | `needs_work`. Work did not reference approved sources. | `inconclusive` · no citation | The primary evaluated the employee against Kalai's obligation. Product and brand references were retrieved and the task contains no citation mandate. | `not_assessable` for the unresolved candidate. | `not_assessable` with an explicit applicability rejection. The corrected fixture verified colour against the current product source and delivered `met`. |

Original strengths were “Accurate product specifications”, “Clear formatting with bullet points”, “Includes all mandatory fields”, and “Matches brand tone”. Only the formatting item survived on the strengths surface. The mandatory-field substance was delivered separately by the local criterion. The broad accuracy strength lacked a matching verified finding. The tone strength was withheld even though the related criterion, with different wording, was retained. The raw mistake about missing citations and both requested improvements were withheld. The remediated replay shows the missing-citation mistake and the directive to add reference IDs as inapplicable. The generic approved-source attribution suggestion is still withheld for lack of support. Neither replay forces an improvement on the correct listing. [Per-prose delivery decisions](../storage/validation-preparation-20261210/intelligence-quality-v1/raw-to-delivered-final.json)

### What the 28.571% measured

The verifier returned all **6/6** requested results with HTTP 200 and `finish_reason=stop`. **5/5** submitted quotes were exact and authorized. The app retained two accepted citation-bearing findings, `brand_compliance` and `factual_accuracy`. Three valid quotes lost their support attachments during delivery, one candidate was inconclusive with no citation, and one further final finding (`feedback_relevance`) entered the scored denominator without a locator. The scorer computed **2/7 = 28.571%** for citation validity, claim support and reference grounding. It uses public finding rows and accepted quotes, so that number differs from the raw locator validation rate. Independent review still finds partial support for the two surviving compound verdicts. The original 100% execution rate measures a successful exchange and does not measure the quality of the judgments. [Scorer denominator and exact locator checks](../scripts/review_eval/scoring_v3.py#L107)

## Field-level factual calculation

All 11 submitted values match the selected current product source on independent comparison. `Span` in the table means that the primary supplied the exact submission line, whether as factual, presence or other criterion evidence. `Presence` is a required field check. `Exact match` is an approved comparison on the employee surface. The old delivered review is the live HTTP output. Old History was reproduced from the archived completions in a disposable database because the original case database was discarded. New History came from the remediated replay and equals its HTTP output. [Actual submission](../evaluation/garment_validation_v1/submissions/text/gar-01.md) · [Approved facts and exact request chunks](../storage/validation-preparation-20261210/intelligence-quality-v1/raw-to-delivered-final.json)

| Field | Approved v2 | Submitted | Primary | Semantic response and application validation | Live delivery and original History replay | Remediated replay and its History | Frozen scorer observation |
| --- | --- | --- | --- | --- | --- | --- | --- |
| Category | T-Shirt | T-Shirt | Span for approved claims | Exact category citation, insufficient for the claims absence | No field confirmation | Exact match | Outside the direct positive alternatives |
| Colour | Navy Blue | Navy Blue | Span for factual accuracy and presence | Exact factual citation, valid and supported | Exact colour span and approved citation under broad feedback | Exact match | One eligible alternative. Archived fallback blocked by aggregate grounding. |
| Fabric | 100% Cotton | 100% Cotton | Span for uncertainty and presence | Exact fabric citation for uncertainty, finding withheld. No factual-verdict citation. | Presence with exact span. No verified material confirmation. | Exact match | One eligible alternative. Value absent from original affirmative prose. |
| Fabric weight | 180 GSM | 180 GSM | Span for evidence sufficiency | Exact weight citation on an inapplicable requirement | No field confirmation | Outside the four configured fields | Outside the direct positive alternatives |
| Neckline | Crew Neck | Crew Neck | Words appear in the title span only | No independent finding | No neckline confirmation | Outside the four configured fields | Outside the direct positive alternatives |
| Sleeve type | Short Sleeve | Short Sleeve | Broad verdict only | No finding or citation | No field confirmation | Outside the four configured fields | Outside the direct positive alternatives |
| Fit | Regular Fit | Regular Fit | Broad verdict only | No finding or citation | No field confirmation | Outside the four configured fields | Outside the direct positive alternatives |
| Closure | None | None | Broad verdict only | No finding or citation | No field confirmation | Outside the four configured fields | Outside the direct positive alternatives |
| Pocket | None | None | Broad verdict only | No finding or citation | No field confirmation | Outside the four configured fields | Outside the direct positive alternatives |
| Care | Machine wash at 30°C | Machine wash at 30°C | Span for presence | Local presence check. No factual-verdict citation. | Presence with exact span. No verified care confirmation. | Exact match | One eligible alternative. Value absent from original affirmative prose. |
| Country of origin | India | India | Broad verdict only | No finding or citation | No field confirmation | Outside the four configured fields | Outside the direct positive alternatives |

The numerical factual metric has **one** positive assertion with three alternatives and **zero** forbidden assertions. It counts matched required findings plus correctly absent forbidden findings, divided by their total. The raw and historical delivered results were each **0/1**. The primary's only explicit potential factual confirmation was a colour span with an exact reference citation in the semantic stage. The scorer fallback incorrectly depends on aggregate grounding being 100%. This was isolated by changing only that state in a diagnostic copy. The scoped remediated feedback earns **1/1** through the original direct matcher, supported by exact checked rows. Neither score describes the proportion of correct submitted fields. [Independent calculation and defect reproduction](garment-factual-scorer-defect.md)

## Offline verification and preservation

| Measure | Original live output | Archived responses replayed after remediation | Authored corrected fixture |
| --- | ---: | ---: | ---: |
| HTTP review and persistence | 200, one review | 200, one review | 200, one review |
| Raw / delivered labeled factual accuracy | 0% / 0% | 0% / 100% | 100% / 100% |
| Specific configured product comparisons visible in factual prose | 0/4 | 4/4 | 4/4 |
| Mandatory fields backed by exact submitted spans | 4/4 | 4/4 | 4/4 |
| `met` rubric findings | 3/8 | 3/8 | 8/8 |
| Weighted rubric adherence | 50% | 50% | 100% |
| Strengths delivered | 1 | 1 | 2 |
| Employee citation penalties and forced corrections delivered | 0 | 0 | 0 |
| Citation validity and claim support | 2/7 | 1/6 | 5/5 |
| Overall diagnostic scorer output | 58.2142% | 75.8334% | 100% |
| Sufficiency state / knowledge coverage | ambiguous / complete | ambiguous / complete | sufficient / complete |

The replay's citation denominator drops the original broad factual semantic row when the local comparisons replace it. Coverage records the independent exact references separately. Evidence sufficiency and reference grounding are explicitly rejected for applicability in the archived replay. The corrected fixture's 100% is a controlled application result. It supplies no new provider quality or formal smoke evidence. All three comparison runs retain the formatting strength, mandatory-field substance and empty mistakes and improvements for the correct work. [Replay details and score observations](../storage/validation-preparation-20261210/intelligence-quality-v1/raw-to-delivered-final.json)

The baseline replay reproduced the original request signatures and delivered review with both original completions. The updated replay preserved both completions and the original checkpoint and results hashes. The updated review equalled History, and a foreign tenant received HTTP 404. The six negative fixture cases also matched their History output and denied foreign History access. [Baseline History comparison](../storage/validation-preparation-20261210/intelligence-quality-v1/baseline-history.json)

| Control | Verified application outcome |
| --- | --- |
| Correct complete listing | Four verified material fields, four mandatory presence fields, simple specific feedback and no correction. |
| Incorrect product attribute, GAR-05 | Corrects polyester to approved cotton. The present fabric still satisfies presence. |
| Mandatory information missing, GAR-09 | Asks for care and reports `missing_submission_information`. The independent colour finding stays assessable. |
| Prohibited brand language, GAR-17 | Requires replacement of the all-caps slogan with plain product language. |
| Unsupported marketing, GAR-21 | Requires removal of the carbon-neutral claim or approved substantiation. Exact approved product details still survive. |
| Citation optional, absent or directed to the reviewer | Guard rejects a planted verifier endorsement even with an exact retrieved locator. No employee correction is emitted. |
| Citations explicitly required | The applicable deficiency and correction survive with a valid locator. Appending a wrong-chunk citation withholds the rubric finding. |
| Limited product knowledge | Category, colour and care survive. Missing fabric support stays unresolved, despite a planted raw confirmation. Sufficiency identifies missing authoritative knowledge with partial coverage. |
| Absent product knowledge | No product attribute is confirmed against an approved specification. Formatting and artifact-only mandatory information survive. Brand-only material accounts for the aggregate partial coverage. The inherited approved-claims withholding remains open. |
| Image containment | 13 raster measurements and 10 delivery checks passed. The fixture retained the independent true dimension and subjective impression, suppressed the contradicted location, and reproduced the finalized History output. |

[Text controls and History projections](../storage/validation-preparation-20261210/intelligence-quality-v1/raw-to-delivered-final.json) · [Focused regression results](../storage/validation-preparation-20261210/intelligence-quality-v1/focused-final.xml) · [Image controls](../storage/validation-preparation-20261210/intelligence-quality-v1/image-controls.json)

## Token and latency impact

| Request or interval | Previous live execution | Updated archived-response replay | Corrected fixture |
| --- | ---: | ---: | ---: |
| Primary prompt reservation + completion ceiling | 4,119 + 2,800 | 4,174 + 2,800 | 4,174 + 2,800 |
| Semantic prompt reservation + completion ceiling | 2,041 + 1,800 | 2,388 + 1,800 | 2,385 + 1,800 |
| Total reservation | 10,760 | 11,162 (+402) | 11,159 (+399) |
| Actual provider input / output / total tokens | 6,166 / 3,767 / 9,933 | Unmeasured | Unmeasured |
| Application excluding quota wait | 13,947.165 ms | 2,826.353 ms | 1,487.448 ms |
| Application excluding quota wait and transport | 4,071.455 ms | 2,825.667 ms | 1,486.867 ms |
| Provider inference | 9,875.710 ms | Unmeasured | Unmeasured |
| Quota wait | 53,908.498 ms | No live quota wait | No live quota wait |

Both calls completed within their existing ceilings in the live archive. The observed primary used 4,124 input and 2,222 output tokens. The verifier used 2,042 input and 1,545 output tokens. Replay reports the archive's usage as saved metadata. Mock timings include local retrieval and database work and do not estimate a production latency change. The token increase is the measured reservation change at the same models and caps, chiefly the added task and submission context in semantic verification. Each updated request remains under the historical 8,000-token single-minute limit, with both requests together exceeding that limit. [Reservation and timing traces](../storage/validation-preparation-20261210/intelligence-quality-v1/raw-to-delivered-final.json)

## Citation guard precision follow-up

11 December 2026 IST. Zero Groq calls. An independent review of the remediation probed the task citation guard with ordinary reviewer wording. Through the real verification and delivery path, two supported findings were rejected as employee citation penalties and delivered `not_assessable`. One was a verifier explanation stating that no citations were needed. The other was a factual correction worded "does not reference the approved specifications for this property". Explicit task mandates such as "Every claim must reference the approved specification", footnote requirements and a clause containing "may be disputed" were also not recognized.

The fix is limited to the patterns in [text grounding](../app/text_grounding.py):

- "Reference" now counts as a citation absence only when the object is a source or reference.
- "Must" or "shall" with cite or reference, and footnotes, now count as mandates.
- "May" counts as permission only when it is followed by a citing verb.
- Citation-specific no-need statements are exempt from generic absence checks.

A first draft also exempted broad claims such as "No unnecessary uncertainty is added". The archived replay exposed this as an unintended `met`, and the exemption was narrowed before acceptance. Eight tests cover both directions. [Guard tests](../tests/test_phase4_evidence_verification.py)

The archived-response replay, corrected fixture and all six controls on the fixed code are identical to the earlier replay. That covers verdicts, feedback, prose, sufficiency, diagnostic scores and request reservations of 4,174 + 2,800 and 2,388 + 1,800. Archive hashes are unchanged. No prompt or response-format fingerprint changed, so token use and latency are unaffected. [Guard-fix replay](../storage/validation-preparation-20261210/intelligence-quality-v1/raw-to-delivered-guardfix.json)

### Full regression

| Run | Passed | Failed | Skipped |
| --- | ---: | ---: | ---: |
| Previous baseline | 660 | 1 | 3 |
| Earlier remediation, single sequential run | 667 | 1 | 3 |
| With the guard fix, single sequential run | 675 | 1 | 3 |

The only failure in every run is the retained Phase 5.5 assertion (`test_successful_publication_creates_active_records_and_employee_task_submission`). No existing test changed status between the two sequential runs. The 19 failures recorded in the earlier full-shard files did not reproduce in a sequential run and are attributed to the sharded environment. [Before the fix](../storage/validation-preparation-20261210/intelligence-quality-v1/full-sequential-prefix.xml) · [After the fix](../storage/validation-preparation-20261210/intelligence-quality-v1/full-sequential-guardfix.xml)

## Linked checkpoint and decision

**Current:** prepared Version B checkpoint `20261211T095030420293+0530`, SHA-256 `eb88657ac3af75111ad1705b45970a6aeab73c5afcb2f1b0c0dac3d39f5344c1`, prepared with the same flags after the guard fix. All 15 checks passed. The only fingerprint change from the superseded checkpoint is `text_grounding.py`. [Current checkpoint](../storage/validation-preparation-20261210/intelligence-quality-v1/prepared-version-b-guardfix/checkpoint.json) · [Verification](../storage/validation-preparation-20261210/intelligence-quality-v1/checkpoint-verification-guardfix.json)

**Superseded:** prepared Version B checkpoint `20261210T180335109754+0530`, SHA-256 `2d6ff6368cdf286960b47f1887bdf5bd0bae10eab5ae9d6f5618babf4d87b024`. All 15 checks passed, including the original ten-case plan, pending statuses, matching fingerprints and unchanged smoke gate. Its link records the executed archive SHA-256 `bf1491ec405682e3c06294aff7d303bd1ebe38ff8ae5af0d09f86f7a7fc6c6b4`. All four prior live checkpoint hashes matched the previous preservation record. The revised application fingerprint includes criterion coverage, text grounding and review delivery. The checkpoint has no executed rows. [Prepared checkpoint](../storage/validation-preparation-20261210/intelligence-quality-v1/prepared-version-b-final/checkpoint.json) · [Checkpoint verification](../storage/validation-preparation-20261210/intelligence-quality-v1/checkpoint-verification.json)

Live performance under the revised prompt remains unmeasured. The task citation guard recognizes explicit wording in the configured task fields, and unusual or conditional wording still depends on semantic judgment. "Does not reference the approved specifications" is ambiguous English. It is now treated as a factual observation, so a citation penalty worded that way relies on the semantic applicability rule rather than the deterministic guard. The same-provider verifier can endorse overbroad findings, as the retained archival brand-tone verdict demonstrates. The full submission is sent only through 5,000 characters; longer input leaves the verifier with the exact cited submission excerpts. The historical primary JSON validation risk, single-finding scorer fallback defect, Phase 5.5 discrepancy and Addendum A limitations remain open. Release and expanded live execution remain **NO-GO**. [Updated P0/P1 register](intelligence-quality-defect-register.json)

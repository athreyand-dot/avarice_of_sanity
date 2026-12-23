# P0 factual accuracy scorer remediation (evaluator v5)

11 December 2026 IST. **GO for offline scoring with `kalai-review-evaluator-v5`. NO-GO for formal smoke acceptance, Stage 2, Stage 3 and release.** This work made zero Groq calls. Retrospective rescoring and offline controls are not live evidence and do not count as a smoke result. The archived scores, provider responses and checkpoints are unchanged.

## Verified root cause

GAR-01 has one positive factual assertion with three accepted alternatives: `100% Cotton`, `Machine wash at 30°C` and `Navy Blue`. The delivered review stated only "All listed attributes match approved specifications". That prose names none of the three values, so the direct matcher missed. The v4 fallback should then have credited the colour fact. Every per-fact condition held:

- The factual criterion was `met` and its feedback affirmed a match.
- Its verifier result was `supported` with valid locators.
- The exact span `- **Colour** — Navy Blue` was in the submission.
- The citation `- Colour — Navy Blue` was valid, from 201 v2 chunk 1.

The fallback also required `grounding["reference_state"] == "supported"` ([scoring_v4.py:108](../scripts/review_eval/scoring_v4.py#L108)). `_grounding()` sets that state only when every applicable finding is grounded ([scoring_v3.py:155](../scripts/review_eval/scoring_v3.py#L155)). Five other findings were inapplicable or inconclusive, so aggregate grounding was 2/7 and the state was `insufficient_support`. The unrelated failures blocked the fact, and factual accuracy was 0/1.

The defect is confined to that gate. Calling archived v4 code with the archived inputs reproduces the stored evaluation exactly. [Defect investigation](garment-factual-scorer-defect.md)

## Implementation

| Change | Purpose |
| --- | --- |
| New [`scoring_v5.py`](../scripts/review_eval/scoring_v5.py) (`kalai-review-evaluator-v5`) | Per-fact recovery without the aggregate gate. Each citation is re-validated independently: approved current reference, product-truth category, version, chunk, quote, candidate scope and verifier input. A brand-guide line that happens to name the colour is a `wrong_source` and earns nothing. Each accepted alternative gets a decision (`correct`, `incorrect`, `omitted`, `unsupported` or `unassessable`) with its basis, spans and per-citation validation. |
| [`garment_score.py`](../scripts/review_eval/garment_score.py) | Optional `evaluator` argument. Without it, the archived v4 path runs unchanged. With v5, the row is stamped `kalai-review-evaluator-v5` and records `delivered_fact_decisions`. Previously garment rows inherited a `…-v2` stamp from the baseline scorer. |
| [`ai_review_eval.py`](../scripts/ai_review_eval.py) | The runner scores with v5 and fingerprints `scoring_v5.py` alongside the retained v4 files. |
| [`validation_preparation.py`](../scripts/review_eval/validation_preparation.py) | `prepare --evaluator-transition` can link a v4 baseline when only the scorer changed. The archive's source, dataset, bundle, assertions, config and models stay frozen, and the transition records both hashes. Without the flag, linking is still refused. `verify-checkpoint` adds a 16th check: a linked baseline scored differently must carry a matching transition. |
| [`factual_scorer_retrospective.py`](../scripts/review_eval/factual_scorer_retrospective.py) | Read-only v4 and v5 rescoring of every archive, with hashes checked before and after. |
| [Evaluator documentation](../AI_REVIEW_EVALUATION.md#evaluator-v5-and-per-fact-factual-recovery) | Documents the v5 semantics. |

Unchanged: models, prompts, schemas, completion caps, thresholds, rubric weights, frozen labels, evidence validation, the assertion denominator, and the reference grounding, citation validity, claim support and rubric calculations.

## Field-level scoring semantics

The scoring unit remains the frozen assertion. Each assertion counts once in the numerator and denominator, and it is met when at least one of its alternatives is `correct`. The field decisions explain the result. They never award credit for a fact without its own evidence.

| Decision | Rule |
| --- | --- |
| `correct` | The fact is named in affirmative delivered prose, as with the unchanged direct matcher. Otherwise all of the following hold: the criterion is `met` and affirming, its own verifier result is `supported` with valid locators, an exact submitted span names the fact, and an independently valid product-truth citation names the fact. |
| `incorrect` | The review denies or contradicts the fact. The assertion stays unmatched and goes to adjudication if it was also affirmed. |
| `unsupported` | Covered only by broad wording, or its span or citation is missing or invalid. The basis lists each failed condition. |
| `omitted` | Not addressed, or the factual criterion abstained. |
| `unassessable` | No approved product source available to the review states the fact. Limited and absent knowledge and the D1 inherited labels fall here. |

## GAR-01 replay and comparison

The archived primary and semantic responses are unchanged. The v5 row below is retrospective scoring of the archived delivery. [Retrospective record](../storage/validation-preparation-20261210/factual-scorer-v5/retrospective.json)

| Measure | Archived (v4) | Retrospective v5 |
| --- | ---: | ---: |
| Factual assertion numerator / denominator | 0 / 1 | 1 / 1 |
| Delivered labeled factual accuracy | 0% | 100% |
| Raw labeled factual accuracy (primary only, unverified) | 0% | 0% |
| Reference grounding, citation validity, claim support | 28.571% each | 28.571% each |
| Rubric adherence | 50% | 50% |
| Overall diagnostic score | 58.2142% | 78.2142% |
| Classification | FAIL | PARTIAL PASS (retrospective only) |
| Evidence integrity, critical findings, hallucination | No critical findings, none, none | Unchanged |

| Accepted alternative | Approved v2 | Submitted | Delivered span | Citation and validation | v4 | v5 decision |
| --- | --- | --- | --- | --- | --- | --- |
| Navy Blue | Navy Blue | Navy Blue | `- **Colour** — Navy Blue` | 201 v2 chunk 1 `- Colour — Navy Blue`, valid | Blocked by aggregate gate | `correct`: affirmed exact span and reference |
| 100% Cotton | 100% Cotton | 100% Cotton | None under the factual criterion | None | Unmatched | `unsupported`: broad wording, no span, no product citation |
| Machine wash at 30°C | Machine wash at 30°C | Machine wash at 30°C | None under the factual criterion | None | Unmatched | `unsupported`: broad wording, no span, no product citation |

The 100% is one assertion out of one. It does not mean all 11 submitted fields were verified. The other eight approved fields are outside the frozen assertion. The [field table in the intelligence remediation report](intelligence-quality-remediation.md#field-level-factual-calculation) shows that the broad sentence verified none of them.

## Offline controls

All controls run in [test_factual_scorer_v5.py](../tests/test_factual_scorer_v5.py) with zero provider calls. To check that they test the fix, I applied two mutations in memory. Re-adding the aggregate gate fails 6 controls. Removing the product-source rule fails the wrong-source and absent-knowledge controls.

| Control | v5 outcome |
| --- | --- |
| Fully correct listing | Matched. Evidenced facts are `correct`; the fact without evidence is `unsupported`. |
| Single incorrect attribute | Not credited. The approved cotton quote cannot back a submitted polyester span. |
| Multiple incorrect attributes | Not credited. Both facts are `unsupported`. |
| Correct fact with an unrelated invalid citation | v4 is unmatched under `insufficient_support`. v5 is matched with only the colour span. |
| Unsupported aggregate factual claim | Not credited. Every fact is `unsupported` with no span or citation. |
| Missing factual confirmation | Not credited. All facts are `omitted`. |
| Limited product knowledge | Colour is credited. Fabric is `unassessable`, and its citation is `quote_not_contained`. |
| Absent product knowledge | Not credited. Every fact is `unassessable`, even with a brand-guide quote naming the colour. |
| Fabricated evidence | Not credited. The invented span and quote are both rejected. |
| Wrong-source attribution | v4 credits a brand-guide quote. v5 rejects it as `wrong_source`. |
| Mixed supported and unsupported facts | Matched only on the evidenced fact. The other fact is `unsupported`. |
| D1 inherited label | A variant label expecting 100% Cotton earns nothing when no approved source states fabric. |
| Invalid locator on the factual finding itself | Not credited. Mixed-validity rejection is preserved. |
| Denied fact | `incorrect`, unmatched, with source `fact_denied_or_contradicted`. |
| Evaluator transition | Only `garment_score.py` may change, and the evaluator version must change. |

## Retrospective corpus

The tool rescored all 40 archived files with executions: 646 executed rows, or 318 unique executions after removing duplicates between checkpoint and results files.

- **Changed results:** exactly **one**, GAR-01 `original` from live run `20261210T174516573548+0530`, justified above.
- **Unexplained changes:** zero.
- **Other live GAR-01 runs:** each had a failed delivery and therefore no factual score.
- **Self-test fixtures:** their factual criteria never addressed the labeled values, so the values are `omitted`.
- **Knowledge variants:** the limited and absent variants keep the scoped-abstention check.

| Archived rows | Unique | v4 exact reproduction | Same outcome |
| --- | ---: | ---: | ---: |
| Garment rows scored by the v4 runner (inherited `v2` stamp), live and offline | 143 | 143 | 143 |
| `kalai-ai-review-v1` rows scored by v4 | 2 | 1 | 2 |
| `kalai-ai-review-v1` rows scored by v3 | 5 | 0 | 2 |
| `kalai-ai-review-v1` rows scored by v2 | 5 | 0 | 2 |
| `kalai-ai-review-v1` legacy v1 rows (no stamp) | 152 | 0 | 150 |
| Garment history-replay self-test fixtures stored as PENDING (never scored) | 11 | 0 | 0 |

Every row scored by the v4 runner reproduces its outcome. The other mismatches belong to rows scored by earlier evaluators or never scored, which is expected; that is the reason the evaluator is versioned. The one v4-stamped row with a difference (KAI-36, run `20261209T154849602205+0530`) differs only in a visual containment diagnostic. `containment.py` changed 30 minutes after that archive was written. Its outcome is identical. Archive hashes were unchanged after the run.

## Regression

| Run (single sequential pass, zero Groq calls) | Passed | Failed | Skipped |
| --- | ---: | ---: | ---: |
| Previous baseline (citation-guard fix) | 675 | 1 | 3 |
| Evaluator v5 | 691 | 1 | 3 |

The 16 added tests are the v5 controls, and all pass. No existing test changed status. The only failure is the retained Phase 5.5 assertion (`test_successful_publication_creates_active_records_and_employee_task_submission`). The 203 focused evaluator, scorer, smoke-acceptance and citation-guard tests also pass. [Full suite results](../storage/validation-preparation-20261210/factual-scorer-v5/full-sequential-v5.xml)

## Checkpoint

Prepared Version B checkpoint `20261211T102535016358+0530`, SHA-256 `c4ae3ed8de60c9177bc84c134d24620d597d0a261a32735dda66f5abafdb66be`, evaluator v5. It passed **16/16** checks with zero Groq calls. It links executed archive `20261210T174516573548+0530` (SHA-256 `bf1491ec…c6b4`, unchanged) through a recorded v4 → v5 transition: scoring `b70b38f0…` → `0e03a7b7…` and `garment_score.py` `5065540f…` → `8de6e064…`. Without the flag, the same link is refused. Earlier prepared checkpoints, including `20261211T095030420293+0530`, are superseded and kept unmodified. [Checkpoint](../storage/validation-preparation-20261210/factual-scorer-v5/prepared-version-b-v5/checkpoint.json) · [Verification](../storage/validation-preparation-20261210/factual-scorer-v5/checkpoint-verification.json)

## Decision and remaining risks

**GO** for scoring offline and future live runs with evaluator v5. **NO-GO** for formal smoke acceptance, Stage 2, Stage 3 and release.

- **Formal smoke:** the formal smoke gate still needs five delivered, assessable live reviews averaging at least 85%. GAR-01's retrospective PARTIAL PASS is one archived row and does not count toward it.
- **Assertion breadth:** the frozen assertion accepts one of three values. Broad wording that is correct for the other eight fields still earns nothing for them. That breadth is a label decision outside this P0.
- **Direct matcher:** prose credit is unchanged from v4. A specific value named in `met` feedback still counts without per-fact evidence.
- **Product-source rule:** legacy datasets with uncategorized references treat every approved source as product truth.
- **Inherited open items:** the strict primary JSON-validation risk, Phase 5.5, the Addendum A limitations and the live behavior of the revised prompts.

[P0/P1 register](intelligence-quality-defect-register.json)

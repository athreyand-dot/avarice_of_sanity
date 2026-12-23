# Deterministic intelligence delivery remediation (P0/P1)

11 December 2026 IST · evaluator `kalai-review-evaluator-v5` (unchanged) · **zero Groq calls**

**Decision: GO to authorize one live GAR-01 rerun on the new checkpoint. NO-GO for Stage 2 until verifier capacity is decided. NO-GO for formal smoke acceptance, Stage 3 and release.** The 100.0 below is an offline replay of saved live responses through the remediated code. It is not a live result, and it does not count toward the smoke gate.

## Root causes and fixes

| ID | Verified root cause | Fix | Files |
| --- | --- | --- | --- |
| P0-ABS | `absence_verdicts()` parsed any negative wording ("no unnecessary uncertainty", "no unsupported attribution") as a missing product field. No such field exists, so it returned `unassessable`, and that overrode the verifier's `supported`. | The statement is classified before it is checked. A recognized product property keeps the unchanged field check. A negative quality statement (claims, uncertainty, corrections or attribution) gets a bounded check of its own: <br>• claim language in the submission keeps it unresolved <br>• hedging in the submission keeps it unresolved <br>• attribution markers keep it unresolved <br>• any correction in the review keeps it unresolved <br>Anything unrecognized stays unresolved as before. Claims and attribution statements still need the verifier: without a verifier result they are withheld. | [text_grounding.py](../app/text_grounding.py) |
| P0-SUFF | Sufficiency is derived from verification states ([evaluations.py](../app/evaluations.py) `_sufficiency`), so the four false `inconclusive` states produced `ambiguous` despite `complete` knowledge. | No separate change. It is corrected by P0-ABS. | — |
| P1-STR | Strengths are never sent to the verifier. They came back `verification_unavailable` and were dropped. | `preserve_verified_strengths()` restores a withheld strength only when every part of it is already established in this delivery: <br>• **field correctness:** a configured comparison `match`, or a verified finding naming the field <br>• **presence:** a complete local check <br>• **other wording:** contained in one semantically verified, delivered finding <br>Contradicted, negated, partially supported and duplicate strengths stay withheld. It makes no new inference call. | [text_grounding.py](../app/text_grounding.py), [evaluations.py](../app/evaluations.py) |
| P1-FACT | For a criterion met by configured field comparison, `deliver_criterion_coverage()` replaced the feedback and evidence, discarding verified model facts. | `verified_model_facts()` keeps a model fact only when an exact submitted field line matches a validated verifier citation with the same label and value. It must also come from a supported verifier result with valid locators. Fields the comparison already covers are not repeated; a differing cited value is reported as a conflict and not merged; broad prose is never expanded. Provenance (reference, version, chunk, quote) is kept in the private audit. | [criterion_coverage.py](../app/criterion_coverage.py), [evaluations.py](../app/evaluations.py) |

These are all unchanged: models, prompts, schemas, the 2,800 and 1,800 completion caps, the evaluator, labels, thresholds, evidence and locator validation, tenant isolation, and the visual path.

## GAR-01 replay of the two exact saved responses

Tool: [delivery_replay.py](../scripts/review_eval/delivery_replay.py). It drives the saved primary and verifier responses through the real endpoints on a mock transport, reads History back, and scores with v5.

| Check | Result |
| --- | --- |
| Control: unmodified code reproduces the live result | 78.1666, metrics identical. Six checks true. |
| Zero network calls | ✔ |
| All saved responses consumed; replayed requests identical to the live requests | ✔ |
| History readable and equal to the delivered review | ✔ |
| Checkpoint hash unchanged before and after | ✔ |

History limitation: History is rebuilt from the saved responses in a disposable database. It is not the deleted live database.

| Measure | Live v5 (archived) | Replay, remediated |
| --- | ---: | ---: |
| Overall (v5) | 78.1666 PARTIAL PASS | **100.0 PASS** |
| Factual accuracy | 100 (1/1) | 100 (1/1) |
| Reference grounding · citation validity · claim support | 33.333 | 100 |
| Rubric adherence | 60 | 100 |
| Completeness | 50 | 100 |
| Retrieval, product/brand, task, actionability, clarity | 100 | 100 |
| Knowledge sufficiency (expected `sufficient`) | `ambiguous`, coverage complete | **`sufficient`**, coverage complete |
| Delivered criteria correct | 4/8 | **8/8** |
| Strengths delivered | 0/3 | **2/3** |
| Hallucination, corrections, mistakes | 0, none, none | 0, none, none |

**Why 100 and not "predicted 100":**
- Reference grounding counts only verifier-bound findings. `feedback_relevance` was never sent to the verifier, so its delivery depends on the deterministic zero-corrections check, not on grounding.
- Strength 0 is still withheld.
- Completeness needs only a non-empty strength list, so 2 of 3 strengths is enough for 100.

### Criterion decisions

| Criterion | Ground truth | Raw | Verifier | Before | After | Basis after |
| --- | --- | --- | --- | --- | --- | --- |
| factual_accuracy | met | met | supported | met (4 configured fields) | met (4 configured + 2 verified fields) | configured comparison, plus primary span with verifier citation |
| mandatory_information | met | met | not sent | met | met | local artifact check |
| brand_compliance | met | met | supported | met | met | verifier, 2 valid quotes |
| evidence_sufficiency | met | met | supported | met | met | verifier, 2 valid quotes |
| approved_claims | met | met | supported | **not_assessable** | **met** | verifier; claims check found no claim language |
| reference_grounding | met | met | supported | **not_assessable** | **met** | verifier; attribution check found no markers |
| appropriate_uncertainty | met | met | supported | **not_assessable** | **met** | verifier; hedge check found none |
| feedback_relevance | met | met | not sent | **not_assessable** | **met** | not material; review contains zero corrections |

I checked each newly delivered finding against the submission and reference 201 v2:
- The listing contains no hedging, no claim language and no attribution.
- The review proposes no corrections.
- All four verifier quotes are exact.

### Strengths

| Raw strength | After | Reason |
| --- | --- | --- |
| Correct product name, colour, fabric and care are listed | **Withheld** (`partially_supported`) | Colour, fabric and care have configured matches. Product name has only a presence check, and no verified finding names it. The statement is true, but its product-name part is not established, so it stays withheld. |
| Follows brand guideline tone and terminology | Restored | Contained in the verified, delivered `brand_compliance` finding |
| All mandatory fields are present | Restored | Complete local `mandatory_information` check |

### The 11 submitted values (all correct against 201 v2)

| Source in the remediated delivery | Fields |
| --- | --- |
| Deterministic configured comparison | Category, Colour, Fabric, Care |
| Model finding confirmed by an exact verifier citation | Fabric weight, Neckline (newly delivered), Country of origin (evidence_sufficiency), Fit (reference_grounding) |
| Shown as evidence only, not confirmed | Sleeve type (feedback_relevance evidence) |
| Not assessed | Closure, Pocket |

No broad statement was turned into a field confirmation.

## Regression and negative controls

[test_delivery_remediation.py](../tests/test_delivery_remediation.py) contains 48 controls, all passing with zero provider calls:
- Six negative quality statements, from the live primary and verifier text.
- Guards that keep claims, hedging, attribution and correction statements unresolved: certified carbon neutral, possibly relaxed, according to our lab, and two corrections.
- An unknown correction count is not treated as zero.
- Product absences are unchanged:
  - contradicted fabric weight;
  - explicit missing cap type;
  - unresolvable cap type;
  - dash-formatted `Closure — None` stays conservative;
  - unknown `collar stays`;
  - missing care instructions.
- Missing-knowledge and citation-need statements are skipped.
- An incorrect fabric is not a quality statement.
- Quality findings never bypass the claims guard, `unsupported`, `inconclusive`, invalid, unauthorized or version-mismatched locators, or a missing verifier result.
- Strength rules: restored, partial, negated, contradicted, incomplete mandatory check, unverified criterion, deduplication.
- Factual merge rules: provenance, conflicting value, unverified, invalid locator, no citation, broad prose, duplicates, and merge versus no merge.

**One existing test was intentionally changed.** [test_phase4_evidence_verification.py](../tests/test_phase4_evidence_verification.py) `test_only_citation_no_need_statements_skip_absence_checks` asserted the defect: "No unnecessary uncertainty" → `indeterminate`. It now asserts `quality:uncertainty` / `not_contradicted`, plus a hedged control that stays `indeterminate`. Its intent, that only citation-need statements are exempt from absence checks, is unchanged.

**Frozen garment suite offline** (`--offline full`, all 64 configurations, before [20261211T150018777002](../storage/garment-validation-v1/20261211T150018777002+0530) and after [20261211T150727223357](../storage/garment-validation-v1/20261211T150727223357+0530)):
- 64/64 OFFLINE OK both times.
- Zero criterion, strength, sufficiency, mistake or improvement changes.
- No factual change in the limited, absent, contradictory or irrelevant variants, and no verified-fact merge in any variant.
- The 16 image cases differ only in timing fields and private-audit byte length. The visual verdicts are identical.
- **Limitation:** the fixture responses contain no negative quality statements, so this suite proves the change does not regress anything, not that it improves anything. The improvement is measured by the GAR-01 replay and the controls.

**Full sequential suite:** compared against the evaluator v5 baseline of 691 passed, 1 failed and 3 skipped.
- **Result:** 739 passed, 1 failed, 3 skipped.
- **Earlier tests:** none of the 695 changed status.
- **New tests:** 48 added, all passing.
- **Only failure:** the inherited Phase 5.5 assertion `test_successful_publication_creates_active_records_and_employee_task_submission`, reported separately and unchanged.

[Results](../storage/validation-preparation-20261210/delivery-remediation-v1/full-sequential-delivery.xml)

An earlier attempt set `--basetemp` under `storage/`. That violated the recovery suite's rule that test files live under the system temp directory and caused 14 failures and 36 errors in unrelated suites. Its XML is kept as `full-sequential-delivery-basetemp-invalid.xml` and is not counted.

## Verifier capacity (assessment only; nothing changed)

| Run | Output / cap | Visible JSON | Hidden reasoning | Findings | Citations | Tokens per finding |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| GAR-01 v4 live | 1,545 / 1,800 | 409 | 1,136 (74%) | 6 | 5 | 257.5 |
| GAR-01 v5 live | 1,745 / 1,800 | 547 | 1,198 (69%) | 6 | 11 | 290.8 |

Breakdown of the visible JSON in the v5 run:

| Part | Tokens |
| --- | ---: |
| Locator keys (`reference_id`, `version`, `chunk_id`) on 11 citations | 220 (40%) |
| Explanations | 140 |
| Quotes | 83 |
| IDs and status | 37 |

The semantic request sets no `reasoning_effort` ([ai_provider.py](../app/ai_provider.py) semantic call), so most of the budget is hidden reasoning.

**Projected output by number of findings sent.** These are estimates from two samples, not measurements. Finding counts come from the offline suite.

| Findings sent | Configurations (offline) | Projected output | Against the 1,800 cap |
| ---: | --- | ---: | --- |
| 5 | GAR-01/02/04 limited and absent | 1,288–1,454 | fits |
| 6 | GAR-01, 02, 04, **05 (incorrect fabric)**, 21 (unsupported claim) and 24 others | 1,545–1,745 observed | 3–14% headroom |
| 7 | **GAR-03 (formal smoke)**, 07, 11, 15, 19, 23, 39 | 1,802–2,036 | **projected to exceed** |

Incorrect-specification cases such as GAR-05 need longer explanations and should be expected toward the upper end. Ways to compact the output, each needing separate authorization:
1. Set a low reasoning effort on the verifier. This is the largest lever.
2. Replace the three locator keys with one short handle per supplied chunk.
3. Cap citations per finding in the schema.
4. Cap explanation length.

## Checkpoint and integrity

New prepared Version B checkpoint:

| Item | Value |
| --- | --- |
| Run ID | `20261211T152506734676+0530` |
| SHA-256 | `a796f68845d663be76b0b3724237f4e922eb4b3d38bf0ca3ffd5c592126d6e41` |
| Verification | **16/16 passed**, zero Groq calls |
| Linked live run | `20261211T102535016358+0530` (`b81c2062…faf70`), same evaluator, so no transition needed |
| GAR-01 2,800-token candidate | kept |
| Fingerprints changed | exactly `criterion_coverage.py`, `evaluations.py` and `text_grounding.py` |

[Checkpoint](../storage/validation-preparation-20261210/delivery-remediation-v1/prepared-version-b-delivery/checkpoint.json) · [Verification](../storage/validation-preparation-20261210/delivery-remediation-v1/checkpoint-verification.json)

Unchanged and still kept:

| File | SHA-256 |
| --- | --- |
| Prepared v5 checkpoint | `c4ae3ed8…` |
| 401 blocked run | `8cee25ed…` |
| Live v5 run | `b81c2062…` |
| v4 archive | `bf1491ec…` |

The quota records show no request after the 14:41 live run.

## Remaining risks

- **Verifier capacity (P1-CAP):** GAR-03, a formal smoke case, is projected to exceed the 1,800 cap. Running Stage 2 unchanged risks a verifier failure on a known cause.
- **Same-provider verifier:** a negative quality finding is now delivered when the verifier supports it and no deterministic signal contradicts it. The claim and hedge word lists are not exhaustive; an unlisted unsupported claim would rely on the verifier.
- **Product-name correctness** has no configured comparison, so correct name-based strengths stay withheld.
- **Dash-formatted `None` fields** (`Closure — None`) are still not treated as proven absence.
- **Inherited:** the strict primary JSON risk (`json_validate_failed` 2 of 6 live GAR-01 attempts), Phase 5.5 and Addendum A.

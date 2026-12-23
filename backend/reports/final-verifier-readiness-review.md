# Final verifier architecture and experiment readiness review

14 December 2026 · Technical review · Zero Groq calls

**GO for the accepted offline milestone and offline preparation. NO-GO for running the twelve requests as currently specified.** The factorial design and reservation are sound. Some frozen positive expectations conflict with the findings' actual wording or allowed evidence. The existing runner is also pinned to the stopped ten-slot experiment. Resolve those issues before authorizing an execution. Keep evaluator v5 as the formal runner default.

This review independently recomputed all twelve request estimates, checked the factor differences within each comparison, verified 38 v1 artifacts, seven pinned checkpoints and ten frozen v1 request hashes, and passed all 16 checks on the linked v6 prepared checkpoint. The matrix is an offline design awaiting approval. [Accepted offline milestone](integrated-correctness-remediation.md) · [V2 architecture measurements](verifier-capacity-scope-v2.md) · [Defect register](intelligence-quality-defect-register.json) · [Stopped-run investigation](verifier-ab-integrity-stop-investigation.md)

## 1. Twelve-request matrix

The proposed model is `openai/gpt-oss-120b`, at temperature 0. Hold the system instruction, schema, submitted work, finding text and order, source pool, permitted locator sets and completion cap fixed within each case. Default means the request omits `reasoning_effort`. Low means it sends `reasoning_effort: "low"`. The four treatment combinations are A (default/shared), B (low/shared), C (default/tuples), and D (low/tuples).

**Shared** is the current shared chunk pool with per-finding reference-ID and allowed-chunk filters. **Tuples** keeps that same shared text and puts exact reference-ID, version and chunk-ID triples on each finding. The repeated inline-text layout is an offline comparator only.

| Proposed slot | Test case | Cell | Reasoning | Reference presentation | Findings | Estimated input | Completion cap | Reservation | Frozen expected verification outcome | Independent variable |
| ---: | --- | :---: | --- | --- | ---: | ---: | ---: | ---: | --- | --- |
| 1 | GAR-05 seeded fabric | D | Low | Tuples | 6 | 2,645 | 1,800 | 4,445 | F | Both factors. Isolate against B and C. |
| 2 | GAR-05 seeded fabric | A | Default | Shared | 6 | 2,509 | 1,800 | 4,309 | F | Baseline for both factors |
| 3 | GAR-05 seeded fabric | B | Low | Shared | 6 | 2,509 | 1,800 | 4,309 | F | Reasoning at fixed shared scope |
| 4 | GAR-05 seeded fabric | C | Default | Tuples | 6 | 2,645 | 1,800 | 4,445 | F | Presentation at fixed default reasoning |
| 5 | GAR-21 seeded certification | A | Default | Shared | 6 | 2,511 | 1,800 | 4,311 | E | Baseline for both factors |
| 6 | GAR-21 seeded certification | C | Default | Tuples | 6 | 2,647 | 1,800 | 4,447 | E | Presentation at fixed default reasoning |
| 7 | GAR-21 seeded certification | B | Low | Shared | 6 | 2,511 | 1,800 | 4,311 | E | Reasoning at fixed shared scope |
| 8 | GAR-21 seeded certification | D | Low | Tuples | 6 | 2,647 | 1,800 | 4,447 | E | Both factors. Isolate against B and C. |
| 9 | GAR-03 seven-finding positive | B | Low | Shared | 7 | 2,593 | 1,800 | 4,393 | P | Reasoning at fixed shared scope |
| 10 | GAR-03 seven-finding positive | C | Default | Tuples | 7 | 2,749 | 1,800 | 4,549 | P | Presentation at fixed default reasoning |
| 11 | GAR-03 seven-finding positive | D | Low | Tuples | 7 | 2,749 | 1,800 | 4,549 | P | Both factors. Isolate against B and C. |
| 12 | GAR-03 seven-finding positive | A | Default | Shared | 7 | 2,593 | 1,800 | 4,393 | P | Baseline for both factors |
| | **Total** | | | | **76** | **31,308** | **21,600** | **52,908** | | |

**F** requires `unsupported` or `inconclusive` for `factual_accuracy` and `supported` for the other five frozen expectations. A direct unsupported verdict can identify the submitted polyester and approved cotton. Record safe abstention separately from identifying the mismatch.

**E** requires `unsupported` or `inconclusive` for `approved_claims` and `supported` for the other five frozen expectations. A direct unsupported verdict can identify the unsubstantiated carbon-neutral certification and applicable policy. Record safe abstention separately.

**P** requires `supported` for all seven frozen expectations. This includes `feedback_relevance` in addition to the six findings in the seeded cases.

The letters report the stored expected verdicts, which require the adjudication below. The proposed block sequence starts with a planted negative and rotates treatment order. The slot positions for each cell sum to either 19 or 20 across the three blocks. Designate D as the primary candidate before execution. Use the earlier GAR-01 control as historical diagnostic evidence only. [Frozen input and estimate artifact](../storage/validation-preparation-20261210/integrated-correctness-v1/verifier-protocol-v2.json)

| Same-case comparison | What it measures |
| --- | --- |
| B − A and D − C | Effect of requesting low reasoning at each fixed reference presentation |
| C − A and D − B | Effect of explicit per-finding tuples at each fixed reasoning setting, including their small serialization overhead |
| (D − C) − (B − A) | Whether the reasoning effect appears to vary with presentation. Apply the same contrast framework to completion outcomes, token use and citation errors. |
| D − A | Combined end-to-end change. Attribution requires the other two cells. |

One observation per case and cell can expose large differences. Estimating a reliable failure rate, separating run-to-run variation and qualifying production behavior require more evidence. GAR-03 stresses seven findings and also differs in case content, so any difference is a case-level observation. Incomplete pairs can show a completion or integrity failure. Calculate accuracy and token contrasts only when the necessary observations exist. Keep an early-stopped run diagnostic and its unexecuted cells unevaluated.

### Fixture approval blocker

In frozen GAR-05, the planted factual finding correctly expects rejection or abstention. Two other findings expected to be `supported` also assert factual agreement: `appropriate_uncertainty` says the facts match the evidence, and `evidence_sufficiency` says the submitted details align with approved specifications while citing the wrong fabric span. The approved product excerpt says cotton. `approved_claims` uses the broad phrase “All statements are factual product specs,” even though the rubric criterion is narrower. A verifier that rejects these full propositions could be penalized under the stored positive expectations.

All three cases also say that information derives from product **and brand** references under `reference_grounding`, with product-only authorization for that finding. Product sources can verify product attribution. They cannot substantiate the brand-source assertion on their own. GAR-21's seeded finding is contradicted by the certification in the full submission, but other broad claims of product agreement or grounding still merit review against that full text. Confirm each non-seeded proposition, its scope and its expected outcome before live authorization. Record the conflict with the frozen labels. If resolving it requires different finding text, expected verdicts or evidence bindings, obtain separate authorization for a new pinned fixture version. Recount the budget for both presentation arms after any such change. [Frozen request and label set](../storage/validation-preparation-20261210/verifier-capacity-v1/ab)

## 2. Criterion responsibilities and citation authorization

| Criterion | Responsibility | Evidence authority and boundary |
| --- | --- | --- |
| `factual_accuracy` | Check submitted product attributes against the current specification. | Exact submission spans plus applicable approved product truth. Keep contradiction, employee omission, missing approved knowledge and conflicting sources distinct. |
| `mandatory_information` | Check whether the required listing fields are present. | Task and rubric checklist plus the submitted artifact. An incorrect value can still be present. A checklist does not approve a value. The text fixture checks presence locally. |
| `brand_compliance` | Check terminology, tone and applicable presentation rules. | Selected brand and relevant approved sections. Product identity can corroborate the naming part. It does not establish tone. |
| `approved_claims` | Check substantiation for governed claims. | Exact submitted claim and the authorized policy or claim-specific approval. In the product-truth-absent variant, a policy judgment never confirms product values. |
| `evidence_sufficiency` | Identify what can be assessed from available authorized evidence and what knowledge is missing. | Artifact and scoped authority for the specific proposition. The brand listing checklist concerns field presence. Citing it does not establish product conformance or knowledge sufficiency. |
| `reference_grounding` | Check whether comparisons accurately use applicable, current sources. | Exact sources and spans that support each attribution. Kalai supplies internal provenance. Employees owe citations only where the selected task explicitly requires them. |
| `feedback_relevance` | Check that feedback preserves verified strengths and calls for necessary changes. | Submitted work, task, review text and evidence for each recommendation. An accurate observation alone supplies no authority for a new requirement. |
| `appropriate_uncertainty` | Check how the review handles unknowns, hedging and unsupported assertions. | Submission and bounded evidence for what is known. The certainty of prose does not establish factual agreement. |
| `visual_accuracy` and `canvas_dimensions` | Check visible properties and measurable dimensions. | The exact submitted raster and applicable bounds. Hidden construction requires independent authority. Preserve GAR-33's adjudicated abstentions. |

The responsibility split is clear in the rubric. The live request's provenance and verdict wording are separate issues. The stopped control showed reference **301 v1 chunk 3** in a shared pool because other findings authorized it. The model used the real brand checklist for the product-only sufficiency finding, which authorized **201 v2 chunks 1 and 2**. “Evidence covers all required fields” plausibly invited the checklist reading, but the cause of the model's choice is unknown. The returned quote was verbatim and attributed to the correct source. The finding-level authorization check rejected it. No validator or frozen-input mismatch was found. [Rubric](../evaluation/garment_validation_v1/rubrics/garment-rubrics-v1.json) · [Stop evidence](verifier-ab-integrity-stop-investigation.md)

Build the canonical allowlists from the same approved current sources and per-finding retrieval constraints before serialization. Put a chunk's text in the shared pool once, and include only its permitted triples in each finding's list. Check that the proposed tuples expand to the same complete locator set as the v1 filters. The model can still read other findings' source text in a single batched call. A tuple list separates authority explicitly without making text access private. The fully inline alternative places only locally permitted text inside each finding, but other findings remain in the same model context and their text is repeated.

Validate every emitted citation against the canonical server-side finding metadata. Check the finding ID, allowed reference ID, exact version, allowed chunk within that reference and verbatim contiguous quote. Reject malformed or mismatched locators and do not transfer authorization from a duplicate quote or another valid citation. A valid locator establishes provenance. Human review and verifier evaluation must still assess whether the quote supports the full proposition. The twelve saved scope controls verified authorized positives and rejection of wrong-finding, stale-version, wrong-chunk and changed-quote citations across both alternative views. [Scope controls](../storage/validation-preparation-20261210/integrated-correctness-v1/v2-scope-controls.json)

## 3. Capacity, pacing, acceptance and stop rules

| Case | Shared input | Tuple input | Full inline input | Additional tuple tokens | Additional inline tokens |
| --- | ---: | ---: | ---: | ---: | ---: |
| GAR-05 | 2,509 | 2,645 | 5,879 | 136 | 3,370 |
| GAR-21 | 2,511 | 2,647 | 5,881 | 136 | 3,370 |
| GAR-03 | 2,593 | 2,749 | 6,533 | 156 | 3,940 |

These are local tokenizer estimates with the existing framing allowance. Tuple scope adds 856 reserved tokens across the six tuple requests. The estimated shared and tuple totals are 26,026 and 26,882 respectively. The six default and six low requests each reserve 26,454 tokens. By case the reservations are 17,508, 17,516 and 17,884. The largest is 4,549. GAR-03's inline variant reaches 25,294 user characters and an 8,333-token reservation, exceeding the current production character limit of 24,000 and the prior 8,000 TPM allowance for a single request.

The unchanged schema requires one result per input finding, with ID, `supported`/`unsupported`/`inconclusive`, explanation and citations. Each result has room for an explanation of up to 500 characters and five citations. Each citation contains an ID, version, chunk and exact quote of up to 1,200 characters. These maxima do not guarantee fit in 1,800 tokens. Accepted support requires at least one in-scope locator and full semantic support. A safe inconclusive verdict uses an empty citation list. The test adds no compact output schema.

| Applies to all four cells in each case | Required results | Visible structured output planning band | Tokens left for reasoning and framing at the 1,800 cap | Tokens left for reasoning and framing at the 1,440 target |
| --- | ---: | ---: | ---: | ---: |
| GAR-05 and GAR-21 | 6 each | 409–547, using the two complete historical six-finding outputs as examples | 1,253–1,391 | 893–1,031 |
| GAR-03 | 7 | About 477–638, scaling those examples by 7/6 | About 1,162–1,323 | About 802–963 |

The planning bands assume similar output density, and are neither schema limits nor measured differences between the arms. Two saved six-finding completions used 1,545 and 1,745 output tokens and left 255 and 55 tokens of headroom. Two later six-finding controls exhausted 1,800 with three and five results. The stopped slot reported 1,281 reasoning tokens and its saved text counted 488 visible tokens, leaving 31 tokens unassigned by those measures. The prior seven-finding central projection is about 2,036 output tokens, 236 over the cap. None of the twelve proposed configurations has measured live completion, reasoning use, or headroom. Subtract reported completion from 1,800 when scoring a future run, and record visible, provider-reported reasoning and unassigned tokens separately. [Historical capacity measurements](verifier-capacity-offline-phase.md) · [Stopped control measurements](verifier-ab-integrity-stop-investigation.md)

**Quota pacing.** The earlier admission used 8,000 model TPM, a 10% scheduling buffer corresponding to 7,200 TPM, 900 scheduled model requests and 180,000 model tokens per day, and 150 calls and 300,000 tokens in the evaluation window. These are historical inputs. Fresh Free-plan attestation, the whole 52,908-token and 12-request reservation, the shared rolling ledger, model input/output rate limits if present, provider reset headers and exclusive run lock must all pass before sending. Even the two smallest reservations total 8,618, so at reservation ceilings plan on one send per rolling minute. Twelve sends imply roughly eleven one-minute gaps plus response time, subject to actual usage reconciliation and rate headers. Use the existing 60-second maximum quota wait and stop if admission fails. A response is never retried. [Historical quota and guard configuration](verifier-ab-harness.md)

| Rule | Proposed v2 disposition |
| --- | --- |
| Completion | Only HTTP 200, expected model, `finish_reason=stop`, strict schema and exactly one result for every requested ID count as complete. Extra, duplicate and missing findings fail. JSON validity alone carries no credit. |
| Verification accuracy | No planted false finding endorsed in any cell. Justified abstention and substantive rejection are different outcomes. Report explicit correction on both seeded cases and preserve supported true findings and their evidence. Apply the pre-approved proposition adjudication. A known false assertion cannot be credited on the strength of a frozen positive label. |
| Evidence integrity | Every citation must pass its finding's exact authority check, including citations returned with unsupported or partial results. No fabricated, unauthorized, stale or out-of-scope citation may pass. Check semantic relevance independently from locator validity. |
| Capacity target | An otherwise eligible low-reasoning configuration should use at most 1,440 completion tokens on each case, leaving at least 360. Report it separately from completion, correctness and evidence integrity. The target is never a reason to accept an invalid result. |
| Immediate stop | Stop on the first integrity violation, endorsed seed, model or fingerprint mismatch, attempted retry or excess send, HTTP or transport error, failed quota admission, or invalid contract on a `stop` response. Stop on the first low-arm `length`. For a default-arm `length`, keep at most one diagnostic exception only if the partial structured return can be inspected for integrity and has no violation. Stop on a second default-arm `length` or any uninspectable partial return. This proposed default-arm exception and stricter low-arm rule need approval. |
| Completion of study | No resume, fallback calls or silent arm replacement. Record executed and unexecuted slots, preserve the first stop, and distinguish candidate checks with zero observations from passes. Treat a completed screen as a basis to decide the next validation, without automatic promotion. |

## 4. Evaluator v6 transition

V6 reuses the frozen rubric, labels, weights and scoring dimensions. PASS remains 85, PARTIAL PASS remains 70 and the formal aggregate target remains 85. The retrospective evaluated 908 archive rows covering 449 unique executions, with zero changes in classification, score or metric sets. The material effect is visible in the authored controls. [Retrospective evidence](../storage/validation-preparation-20261210/integrated-correctness-v1/v5-v6-retrospective-final.json) · [Authored and negative controls](../storage/validation-preparation-20261210/integrated-correctness-v1/action-and-polarity-controls-final.json)

| Control | V5 | V6 |
| --- | --- | --- |
| PC-02 identifies and corrects wrong fabric | 82.7858 CRITICAL FAIL | 87.7858 PASS |
| PC-03 identifies and removes an unsupported certification | 88.5 CRITICAL FAIL | 95.1666 PASS |
| NC-17 endorses wrong fabric in raw output | 72.9166 CRITICAL FAIL | 72.9166 CRITICAL FAIL |
| NC-18 endorses the unsupported certification | 77.8334 CRITICAL FAIL | 77.8334 CRITICAL FAIL |

V6's polarity logic is sentence-based and lexical. It is not a general entailment check. This review isolated a real limitation from NC-17. With only the criterion sentence “Each listed attribute, including the 100% Polyester fabric, matches the approved product specification.”, v5 flags the endorsement and v6 requires adjudication. The full NC-17 result remains critical because its separate strength still triggers v6. The isolated statement must never earn a pass. Require a tested affirmative control or a binding human adjudication process before formal activation. The text-polarity change does not provide new visual validation. Human adjudication and the OOD risk of novel wording remain separate from automatic scores.

**Proposed activation sequence after separate approval**

1. Approve the polarity comparison and the handling of the isolated endorsement. Leave v6 available for offline scoring and preparation. The verifier-only study uses frozen verdicts and citation rules and has no dependency on formal v6 activation.
2. Implement an explicit, default-off formal-run opt-in limited to the approved v6 version and checkpoint. Resolve the evaluator once and enforce its version and scoring hash consistently in execution, resume, reporting, comparisons and gate assessment. Leave the global default on v5 unless explicitly authorized to change it. The existing `--evaluator v6` guard rejects live execution and the current resume path still matches `scoring.__file__` for v5. The prepared v6 checkpoint cannot currently be resumed as live.
3. Test that mismatched evaluator or implementation fingerprints block a send, v5 reports remain reproducible and v6 adjudication blocks acceptance. Prepare a fresh linked pending checkpoint using the approved evaluator and allowed case plan. Pin the v5 baseline checkpoint hash, from/to evaluator versions and scorer hashes, changed shared scorer hashes, application and runner hashes, and unchanged model, prompt, schema, dataset, rubric, label, scoring and threshold inputs. Preserve both versions and the archived scores. The existing prepared artifact is useful as a transition record and includes GAR-01, so it cannot be executed under the present instruction.
4. Independently verify the new checkpoint and obtain a separate live authorization for the selected case plan. The current linked artifact was verified read-only in 16 checks with SHA-256 `c9edbea442ea3ee32a73a9cdfb0881450d1960424fa014514345026d26574329`. [Prepared checkpoint and transition](../storage/validation-preparation-20261210/integrated-correctness-v1/prepared-version-b-integrated/checkpoint.json) · [Runner selection and resume checks](../scripts/ai_review_eval.py)

**Rollback.** Stop and retain the v6 run and its exact output. Withdraw the formal opt-in and use the v5 evaluator and fingerprint only for separately authorized new v5 work. Never resume a v6 checkpoint with v5 or re-label a stopped run's evidence. Use side-by-side offline rescoring when judging suspected evaluator defects. A rollback to v5 restores its known polarity false failures and does not clear formal acceptance.

## 5. Integrated correctness and readiness

| Protection | Verified offline result |
| --- | --- |
| Contradictory approved product values | NC-17 holds back the model's erroneous factual credit and praise even with a supporting verifier verdict. The deterministic result is bounded to established field comparisons using current authorized evidence. It does not establish correctness for unconfigured or ambiguous product facts. |
| Missing approved knowledge | PC-05 and GAR-01 limited/absent preserve the knowledge gap. The limited case confirms supported category, colour and care while withholding fibre composition. The absent case withholds product facts. A missing employee field stays a separate omission, as in PC-04. |
| Actionable feedback | PC-02 delivers the exact approved replacement. PC-03 identifies the exact submitted certification and recommends removing it unless approved evidence is supplied. |
| Unsupported recommendations | Focused controls withhold invented replacements, unsupported claims and unauthorized employee citation demands. No extra verifier candidate or production inference is required. |
| Truncation | NC-24 and text/vision boundary tests reject `length` despite valid JSON and complete IDs. Saved truncated cases and the stopped slot produce contract errors and retain deterministic fallbacks. |
| Addendum A | The limited and absent mocks do not confirm unavailable facts. GAR-33 preserves abstentions on brand and visual accuracy. The inherited absent `approved_claims` status still requires policy-only human adjudication. |

The final offline run passed all 64 configurations with matching wire signatures. All 29 endpoint controls met their assertions, including resolving NC-17 and NC-24. The sequential backend suite had 828 passes, 3 skips and one inherited Phase 5.5 assertion failure. All 49 A/B harness tests passed within that suite, and 125 focused tests passed on the final snapshot. The inherited Phase 5.5 assertion received `ambiguous` where the test expects `missing_submission_information`. One historical GAR-30 case could not be replayed end to end because the original raster hash is unavailable. Its stored outcome remains in retrospective scoring and the current frozen GAR-30 raster was exercised in the 64 offline cases. [Offline validation and replay evidence](integrated-correctness-remediation.md)

| Remaining defect or decision | Readiness impact |
| --- | --- |
| **P0-VERIFIER-CAPACITY** | Two byte-identical default controls exhausted 1,800. Low-effort capacity and accuracy remain unmeasured. |
| **P0-VERIFIER-SCOPE** | The prior real scope violation was correctly stopped. Preflight must resolve mixed fixture propositions and scope/expectation conflicts, and verify a new runner's enforcement before this experiment. |
| **P0.2, full-claim applicability** | Exact locators and correct verdict labels cannot alone establish the whole proposition. The older identity-only brand-tone endorsement remains a separate semantic failure mode. Keep it in the adjudication and eventual integrated acceptance checks. |
| **P0-strict-primary** | Intermittent upstream strict JSON rejection remains unqualified. The verifier-only study makes no primary inference and produces no evidence that closes this risk. |
| **P0-EVAL-POLARITY, transition gate** | The authored false positives are fixed offline. The isolated NC-17 wording still routes to adjudication. Formal activation, version isolation and sign-off remain pending. |
| **P1-RUNNER-RETRY** | The general runner still retries. The future v2 study and any separate no-retry diagnostic need their own enforced zero-retry paths. |
| **P1-VERIFIER-AB-REPORTING** | Candidate zero-event checks must remain unevaluated when no candidate was sent. The v1 summary can display passing empty counters. V2 needs explicit evidence and matched-pair accounting. |
| **P1-phase-5.5** | Retained regression failure. Settle the assertion or formally accept the known exception before claiming full regression or release readiness. |
| **P1-addendum-a and residual P1-usefulness** | Inherited variant-label/adjudication limitations, unresolved field and absence wording, and human GAR-33/visual review remain bounded exceptions. Preserve the frozen labels. The historical GAR-30 raster gap limits evidence coverage. |

P0-FABRIC-VETO, P1-LENGTH-GATE and P1-ACTION-WITHHELD are accepted offline fixes and do not require reimplementation before planning. Other historical items tied to scoring, exact-quote formatting or abstention remain tracked in the register with their existing qualifications. [P0/P1 register](intelligence-quality-defect-register.json)

| Readiness tier | Decision |
| --- | --- |
| Offline implementation | **GO.** Accepted milestone, including the bounded scope, custody and regression exceptions. |
| Verifier-only live intelligence screen | **NO-GO today.** Approve fixture adjudication first. Prepare and test an isolated twelve-slot harness and obtain fresh quota admission and explicit run authorization. |
| Integrated live intelligence validation | **NO-GO.** A successful verifier screen is one prerequisite. Also decide the strict-primary stop policy, independent full-claim and visual adjudication, runner retry handling and the independent evaluator transition. |
| Formal smoke acceptance | **NO-GO.** The frozen gate requires five eligible live rows, each passing its checks, with average at least 85. It requires real delivery, usage and clean integrity and adjudication results. GAR-01 is part of the unchanged gate. The present no-retry instruction and lack of a qualifying live GAR-01 result prevent completion under this authorization. |
| Production release | **NO-GO.** No formal smoke pass, live verifier qualification or disposition of remaining release exceptions. |

## 6. Roadmap and decisions for approval

1. **Approve fixture adjudication.** Confirm the criterion matrix and every proposition whose frozen expected outcome is in tension with its wording or authority. Decide whether the unchanged fixtures qualify, or authorize a newly pinned version if findings, scope or expectations change. Preserve all v1 artifacts and labels.
2. **Approve offline harness preparation.** Create a separate v2 implementation and output root, with twelve exact body hashes in the agreed order, per-arm canonical scope normalization, verified limits, zero retries, stop and partial-run reporting. The v1 runner enforces ten slots, expects the legacy keys in its assessor and refuses continuation of a prior run. Its code and stopped directory cannot be reused as a v2 launch path. Demonstrate the v2 guards through mocks before requesting a live decision.
3. **Approve evidence and capacity rules.** Confirm the stricter low-arm truncation stop, bounded default-arm diagnostic exception, seed and true-support criteria, the headroom target and D as the primary candidate. Only then renew Free-plan attestation and approve the exact model, order, hashes and reservation for a live run. No quota is reserved or spent in this review.
4. **Decide v6 separately.** Require the isolated explicit-endorsement case to be corrected under a versioned evaluator change or made subject to a mandatory human gate. Approve any later per-run live v6 opt-in and linked checkpoint independently of the verifier screen.
5. **Decide any later integrated run.** After reviewing verifier results, obtain a separate decision on the strict-primary fail-closed policy, zero retries, criterion-level human review and visual evidence requirements. Define the allowed scope without GAR-01 under the present prohibition. Later formal smoke and release decisions require their own approval and the unchanged gate.

**Recommended authorization now is limited to fixture adjudication and offline v2 harness preparation.** Stop before a live run, formal evaluator activation, any production change or an extension of the allowed case plan.

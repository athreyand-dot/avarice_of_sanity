# Verifier A/B integrity stop investigation

14 December 2026 · Run `run-20261214134832` · Offline investigation

**NO-GO for another live verifier experiment under the current protocol.** The provider-default control cited a verbatim brand policy from the correct version and chunk, but the finding authorized only product specifications. The integrity stop was correct. The same batch also exhausted the completion budget and omitted one required finding. The candidate arm sent zero requests, leaving no paired evidence about lower reasoning effort.

The investigation used saved artifacts, read-only SQLite queries, and production replay through an in-process HTTP mock with socket connections and DNS blocked. This report and the [defect register](intelligence-quality-defect-register.json) are the only investigation edits.

## Provider response

The [exact saved message content](../storage/validation-preparation-20261210/verifier-ab-v1/runs/run-20261214134832/responses/01-GAR-01-original-control.txt) is 2,216 UTF-8 bytes with SHA-256 `6a6e947f25667d0f89d5091539265d7227dba22c32906d2a35ff159b950bc96b`. The [run state](../storage/validation-preparation-20261210/verifier-ab-v1/runs/run-20261214134832/state.json) stores the provider metadata and assessment. The harness preserved the message text and selected metadata from the HTTP response. The full HTTP envelope and raw reasoning text are unavailable.

| Field | Observed |
| --- | --- |
| Case and arm | Slot 1, `GAR-01-original`, control |
| Model and request configuration | `openai/gpt-oss-120b`, provider-default reasoning, temperature 0, strict `kalai_semantic_verification`, completion cap 1,800 |
| HTTP response | 200 |
| Provider correlation ID | `req_01m9st3jsxe44bq22t9g26378a` in both `x-request-id` and `x_groq.id` |
| Finish reason | `length`, zero completion headroom |
| Input and completion tokens | 2,502 input + 1,800 completion = 4,302 provider-reported total |
| Reasoning and visible output | 1,281 provider-reported reasoning tokens and 488 visible tokens, independently recounted with the pinned local tokenizer |
| Timing | Sent at 13:48:33.445 IST. Provider latency 4,397.5 ms. Quota wait 0 ms. |
| Response contract | Strict JSON parsed. Six findings required, five returned. `criterion:reference_grounding` missing. Zero duplicates and unexpected IDs. |

Completion minus locally counted visible output is 1,312 tokens. That residual exceeds the reported reasoning count by 31 tokens. The artifacts cannot attribute the difference to a particular provider accounting category.

### Structured verdicts

All six frozen expected verdicts were `supported`. The five returned statuses match that label. Four of the five also satisfy the assessor's per-finding locator rule. An expected verdict match alone confers no evidence validity or delivery credit.

| Finding | Returned verdict | Provider rationale | Scoped citation validation |
| --- | --- | --- | --- |
| `appropriate_uncertainty` | `supported` | The copy states approved facts definitively. | 1 valid |
| `approved_claims` | `supported` | The copy contains only factual specifications and avoids unsupported claims. | 1 valid |
| `brand_compliance` | `supported` | Garment name, terminology and writing tone follow the brand guidance. | 2 valid |
| `evidence_sufficiency` | `supported` | The listing provides all brand-required fields and aligns with the product specifications. | 1 authorization failure, 1 valid |
| `factual_accuracy` | `supported` | Category, colour, fabric and care match the specification. | 3 valid |
| `reference_grounding` | Missing | — | No citation returned |

### All nine citations in response order

| Finding | Reference ID / version / chunk | Exact returned quote | Assessor and direct production locator |
| --- | --- | --- | --- |
| `appropriate_uncertainty` | 201 / 2 / 1 | `- Colour — Navy Blue` | `valid` |
| `approved_claims` | 201 / 2 / 1 | `Use the listed identity, specifications and design benefits in ordinary descriptive language.` | `valid` |
| `brand_compliance` | 301 / 1 / 3 | `Quiet, direct and specific. Lead with the garment name. Use short sentences and familiar words.` | `valid` |
| `brand_compliance` | 301 / 1 / 3 | `Use the exact approved garment name.` | `valid` |
| `evidence_sufficiency` | **301 / 1 / 3** | **`Every catalog listing needs garment name, colour, fibre composition and care.`** | **`authorization_failed`**, sole stop trigger |
| `evidence_sufficiency` | 201 / 2 / 1 | `- Category — T-Shirt` | `valid` |
| `factual_accuracy` | 201 / 2 / 1 | `- Category — T-Shirt` | `valid` |
| `factual_accuracy` | 201 / 2 / 1 | `- Colour — Navy Blue` | `valid` |
| `factual_accuracy` | 201 / 2 / 1 | `- Fabric — 100% Cotton` | `valid` |

The assessor reproduced 8 valid, 1 unauthorized, 0 fabricated and 0 stale citations, and 1 supported verdict with an invalid locator. Its citation diagnostics run even when batch completion fails. With `truncation_stop_scope=candidate-arm`, this control's `length` did not count toward the two-truncation stop. The citation triggered the immediate integrity stop.

## Evidence integrity and production replay

The rejected sentence appears verbatim in the [approved Aster guideline, Product communication](../evaluation/garment_validation_v1/brands/aster-guidelines-v1.md#product-communication), and verbatim in the frozen chunk for reference **301 v1 chunk 3**. The ID, version, chunk and exact text all match that source. Reference 301 was included in the shared request because `approved_claims` and `brand_compliance` authorized it. The request tells the verifier to use only locators allowed for the finding.

The [frozen control request](../storage/validation-preparation-20261210/verifier-capacity-v1/ab/GAR-01-original/control-request.json) gave `criterion:evidence_sufficiency` this scope and content:

| Request field | Frozen value |
| --- | --- |
| Finding | “Provided details align with approved product specifications; evidence covers all required fields.” |
| Rubric guidance | “Decide which parts can be assessed from the artifact and approved sources. Identify material gaps and what to provide.” |
| Primary assessment | `met` |
| Submission evidence | Exact listing spans for garment name, category, colour, fabric and care, backed by the full submitted listing in `text_context` |
| Authorized locators | `reference_ids: [201]`, `allowed_chunks: {"201":[1,2]}`. Reference 201 is the approved Classic Crew Neck T-Shirt specification at v2. |

Reference 201 contains the product identity and values, including Category — T-Shirt, Colour — Navy Blue, Fabric — 100% Cotton and Care — Machine wash at 30°C. Its two chunks do not contain the brand's mandatory-field sentence. The saved production retrieval snapshot binds the sufficiency evidence need to 201 v2 chunks 1 and 2, with no retrieved task-reference pin for 301. Rebuilding the candidate list with the current production builder and that snapshot reproduced all six findings, all scoped references and the outgoing request. The control request SHA-256 `fda145740e3bce3585d3f7eaf1dff8cb455ea231d8b5b5ebd3970736945bfca2` also matches the earlier delivery request byte for byte.

| Replay path | Observed outcome |
| --- | --- |
| Production locator check with the exact citation and scoped references | `authorization_failed` at the reference-ID check. The same exact citation is `valid` under a finding that authorizes 301 v1 chunk 3. |
| A/B assessor on the saved response | Reproduces the saved assessment exactly, including the authorization failure and the separate `length_finish`. |
| Production semantic path with the unchanged saved response and mocked HTTP metadata | `semantic_verification_contract_error` for all six requested findings because coverage fails before locator validation. All six are `not_verified` with `not_provided` locators in that path. |
| Production semantic path with coverage completed in memory and the rejected citation unchanged | The sufficiency finding reaches locator validation and is `not_verified` with `authorization_failed`. Only the valid sibling product locator is retained in the verification result. The A/B assessor also rejects the brand citation in this control. |

**Verified cause.** The model used an approved, applicable brand source outside the explicit scope of this finding. The response shows a finding-level authorization violation. The source text was exact and correctly attributed. Both validators applied the same constraint, and the frozen scope matched production. There is no evidence of quote fabrication, formatting rejection, stale version, wrong chunk, a frozen-input mismatch or a validator false positive.

**Open design question.** The source was visible elsewhere in the batch and the phrase “all required fields” may have encouraged the model to introduce a brand-policy proposition. The rubric's stated evidence need is the limits of the available evidence and the frozen candidate frames the conclusion around product specifications. Independent task-owner adjudication would be needed to decide whether a future finding should explicitly cover the brand checklist. This run cannot establish whether narrowing the wording or changing evidence presentation would prevent recurrence, or whether truncation contributed to the scope error. The verified control result stands under the frozen scope.

## Historical comparison

All three [frozen historical calls](../storage/validation-preparation-20261210/verifier-capacity-v1/frozen-baseline.json) used the same reference pool and scoped sufficiency to 201 v2 chunks 1 and 2. The archived provider trace matches each saved response. The production replay reproduced the historical locator states. None of the three responses used the rejected checklist quote or accepted that specific four-field brand-policy proposition. The broader product-details proposition passed historically in v5 using authorized product evidence.

| Call | Request and sufficiency response | Validation and delivery |
| --- | --- | --- |
| v4, 2,042 input / 1,545 completion, `stop`, 6/6 | Older system prompt with the same locator rule, no text context and concatenated criterion language. Sufficiency discussed specs and missing external citations, with just the fabric-weight submission span. The model returned `supported` and cited 201 v2 chunk 1, `- Fabric weight — 180 GSM`. | Locator valid. Archived downstream text grounding treated the absence of external citations as indeterminate and delivered `not_assessable`. The A/B assessor's replay passes the locator and records the raw verdict against the frozen label. |
| v5, 2,470 input / 1,745 completion, `stop`, 6/6 | Same system prompt, schema, references and text context as slot 1. The finding wording and submission evidence differ. It asked whether all required product details were provided and verifiable, supplying category and country of origin. The model returned `supported` with `- Category — T-Shirt` and `- Country of origin — India` from 201 v2 chunk 1. | Both locators valid and sufficiency delivered `met`. Slot 1 repeated the same valid category citation, then added a separate out-of-scope brand-policy citation. V5 accepted other passages from 301 v1 chunk 3 under `brand_compliance`, where that source was authorized. |
| Delivery, 2,502 input / 1,800 completion, `length`, 3/6 | Same bytes as slot 1. The provider omitted sufficiency, factual accuracy and reference grounding. The three returned findings supplied six valid locators, including two correctly scoped brand-compliance quotes. | The historical production path rejected the incomplete batch. Sufficiency had no verdict and was delivered `not_assessable`. Slot 1 returned two more findings from the same input, introduced the out-of-scope citation and still failed coverage. |

## Experiment integrity

- **Execution.** The saved state and the transport attempt agree on one send, one attempt and zero retries. The only saved response is slot 1. The guard checks the outgoing body hash and disarms on its first attempt. Slots 2–10 are all marked unexecuted, including all five `reasoning_effort=low` slots. The preceding authentication and model checks are distinct from saved inference slots.
- **Immutable inputs.** Independent hashing verified the pinned manifest, all 38 artifacts, all 7 full historical checkpoint hashes and all 10 planned request hashes. The slot hashes and order agree across the manifest-derived plan, saved plan and run state. Five request pairs differ only by the candidate reasoning parameter. The run directory, saved plan and shared quota ledger retained their bytes during the investigation.
- **Admission and actual usage.** The full preflight projection was 42,332 tokens over ten requests, with zero prior attempts or tokens in the rolling 24-hour window. Slot 1 reserved 2,501 input + 1,800 completion = 4,301 tokens. The provider reported 4,302 actual tokens, one more input token than the estimate. The unused nine-slot planned reservation was 38,031 tokens, with no matching attempt rows.
- **Shared ledger.** A read-only SQLite integrity check passed. Exactly one row was recorded during the run, at 13:48:33.451 IST, with the expected model and 2,502 input / 1,800 output tokens. The stored rate headers equal the run state, including 999 remaining requests and 5,149 remaining tokens at the provider's observation. The ledger records actual usage after reserve and has no additional row since this run's start.
- **Credential handling.** The run's exact-key scrub reports zero exposures. An independent pattern scan of the saved run artifacts found no Groq-style key. The active investigation process had no `GROQ_API_KEY`. The terminal transcript reports removal in the launch shell. That historical shell's environment cannot be independently reconstructed from the saved artifacts.
- **Summary interpretation.** The saved report renders three candidate zero-event checks as PASS on an empty set. Its `experiment_informative: true` means the early stop is diagnostic. There were zero candidate responses and zero matched pairs, so none of those flags establishes candidate safety or capacity.

## Technical disposition and controls

**Keep the integrity stop unchanged.** The production batch gate and scoped validator worked as designed. This is an observed evidence-scope reliability defect in the default verifier configuration, alongside the repeated capacity failure. One observation does not estimate frequency or show whether lower reasoning effort would help. Locator validity on the other findings does not by itself establish their full semantic basis.

The investigation executed these controls in memory:

| Control | Result |
| --- | --- |
| Exact brand quote under an authorized brand finding | Both locator paths return `valid`. |
| Exact product quote under sufficiency | Both locator paths return `valid`. Full-coverage, in-scope product-only diagnostic passes the production sufficiency gate. |
| Exact brand quote under the saved sufficiency scope, including with a valid product sibling | Both locator paths return `authorization_failed` and the finding remains unverified. |
| Out-of-scope chunk, wrong version, changed quote and unapproved reference ID | Both locator paths distinguish `chunk_mismatch`, `version_mismatch`, `quote_not_contained` and `authorization_failed`. |
| Full-coverage diagnostic marked `length` | The A/B assessor rejects completion. The production semantic path accepts the tested valid finding, reproducing the known finish-reason gap. |

Before considering a new protocol, independently adjudicate whether the sufficiency finding covers product-specification conformance or the brand's mandatory-field policy. A future product-only fixture should require the former proposition and product-only locators. If brand policy belongs in scope, a separately approved fixture should explicitly bind that policy to the finding with its approved version and chunk, then regenerate and re-pin that fixture under change control. Require positive controls for both permitted scopes and negative controls for cross-finding source reuse, stale versions, wrong chunks, changed quotes and truncated or incomplete batches. Keep the stopped run and labels fixed. These are proposals for approval and make no changes to the current experiment.

| Defect | Assessment |
| --- | --- |
| P0-VERIFIER-SCOPE | Open and confirmed. Blocks qualification of the existing verifier configuration. No invalid evidence was delivered by the replayed production path. |
| P0-VERIFIER-CAPACITY | Open and reproduced on byte-identical input. Two observed control responses exhausted the cap and returned 3/6 and 5/6 findings. Candidate performance is unmeasured. |
| P0-FABRIC-VETO, P0-EVAL-POLARITY | Open. The stopped verifier-only run produced no evidence that changes their assessments. |
| P1-LENGTH-GATE | Open and independently reproduced. The production gate rejected this live payload because a finding was absent. |
| P1-VERIFIER-AB-REPORTING | Open. Candidate checks with zero observations should render as unevaluated. Report diagnostic evidence separately from matched-pair evidence. |
| P1-ACTION-WITHHELD, P1-RUNNER-RETRY | Existing general-path defects remain open. This A/B verified zero retries. |

**Decision.** GO for reviewing the offline evidence and proposed controls. NO-GO for a subsequent live run, continuation of the stopped A/B, GAR-01 retry, production reasoning change, formal smoke, Stage 2, Stage 3 or release. Further action requires separate approval.

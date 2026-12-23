# Verifier capacity and citation-scope protocol v2

14 December 2026 · Proposal for separate approval · Zero Groq calls

**NO-GO for execution at this checkpoint.** This proposal is a new study, with its own fixtures, admission record and run directory. The [stopped v1 run](verifier-ab-integrity-stop-investigation.md) stays in place. It provides evidence about the provider-default control and has no low-reasoning observations.

## Criterion responsibility and evidence scope

The [frozen rubric](../evaluation/garment_validation_v1/rubrics/garment-rubrics-v1.json) assigns the required listing fields explicitly. Its evidence-sufficiency row asks what can be assessed from the artifact and approved sources. These clauses resolve the distinction for Version B without editing or reinterpreting the rubric labels.

| Responsibility | What the finding decides | Evidence allowed |
| --- | --- | --- |
| Factual product accuracy | Whether stated product attributes match current approved specifications. A wrong value is distinct from an omitted field or unavailable knowledge. | Exact submission field spans and current, retrieved product truth mapped to the field. Use the candidate's authorized versions and chunks. |
| Mandatory information | Whether the listing supplies the required name, colour, fibre composition and care. A present but incorrect field counts as present. | The submitted listing and the rubric's task-specific checklist. The text fixture checks these fields locally. |
| Brand compliance | Whether the work satisfies selected brand guidance on tone, terminology or visual presentation. | The selected brand's approved, applicable sections. Other sources can corroborate identity within scope, while a product specification alone cannot establish tone. |
| Approved claims | Whether material performance, environmental, medical or promotional claims have the required substantiation. | The exact submitted claim and an authorized policy or claim-specific approved source. Addendum A keeps absent-product `approved_claims` a policy judgment only. |
| Evidence sufficiency | Whether the authorized evidence is adequate for the specific assessment, and what evidence is missing or ambiguous. | The artifact and the reference scope of that proposition. The frozen GAR-01 sufficiency finding had product reference 201 v2 chunks 1 and 2. It did not authorize the brand checklist at 301 v1 chunk 3. |
| Reference grounding | Whether the reviewer used current, applicable sources accurately for each comparison. | Exact current reference locators and exact submission spans. Kalai handles internal citations. Employee citation duties arise only from explicit task requirements. |

The active candidate builder serializes the primary finding text and rubric requirement separately. Its per-finding `reference_ids` and `allowed_chunks` narrow a shared reference pool. The semantic verifier already receives a rule to cite only allowed locators. In v1 a product-only finding said “evidence covers all required fields,” while the shared pool also visibly contained the brand checklist. Both factors are plausible contributors to the observed scope error. Offline replay cannot attribute model behavior to either factor. The fixture and frozen labels remain as authored.

If a future product-only sufficiency finding needs wording clarification, adjudicate it as a separate fixture change. A separate brand-policy proposition would need explicit criterion responsibility and scoped authorization. Adding the brand source as a global permission would invalidate the comparison.

## Offline request representations

The [measurement artifact](../storage/validation-preparation-20261210/integrated-correctness-v1/verifier-protocol-v2.json) contains the proposed inputs, original request hashes, token estimates, and an offline identity check for every finding's permitted locator set. The system message, output schema, temperature and 1,800-token completion cap are the same for the comparison. None of these request representations is activated in the application.

| Representation | GAR-05 seeded input | GAR-21 seeded input | GAR-03 input | Tradeoff |
| --- | ---: | ---: | ---: | --- |
| Original shared pool plus ID and chunk filters | 2,509 | 2,511 | 2,593 | Existing production wire shape |
| Shared chunk text plus exact permitted reference/version/chunk tuples on each finding | 2,645 | 2,647 | 2,749 | 136–156 additional input tokens. No duplicate chunk text. |
| Inline authorized chunk text repeated at each finding | 5,879 | 5,881 | 6,533 | 3,370–3,940 additional input tokens. GAR-03 exceeds the existing 24,000-character serialization limit and the prior 8,000-token single-request allowance once the completion cap is added. |

Use exact per-finding tuples for the next proposed comparison. Inline full text was measured as an offline alternative. In both views, an authorized version and chunk can carry an exact quote and an identical quote in a different source carries no authority. The production validator remains the final check for the canonical locator.

Structured output size is a third, independent variable. Replacing the locator triple with a handle in offline copies reduced visible content from 409 to 352 tokens, 547 to 447, and 306 to 250 in the three historical responses. These measurements exclude any input handle dictionary and cannot predict reasoning usage. The projected schema has no live arm. A later isolated schema comparison would hold input representation and reasoning effort fixed, measure actual completion size, and require exact handle round-trips and rejection of unknown, cross-finding, wrong-version and wrong-chunk locators.

## Proposed factorial comparison

Each of three frozen case inputs receives the four combinations of provider-default or explicit low reasoning and original shared or explicit per-finding tuple scoping. The cases are GAR-05 seeded wrong specification, GAR-21 seeded unsupported certification, and GAR-03 seven-finding positive coverage. GAR-01 is excluded from the proposed live plan. The seeds and expected verdicts come from the frozen v1 inputs.

Use same-case comparisons in both directions. Compare low versus default while holding scope representation fixed. Compare scope representations at each fixed reasoning setting. Inspect their interaction separately. Rotate the order of the four cells between cases and pin it before authorization. Put one seeded case first. Predetermine a review of any interrupted comparison. The stopped v1 control remains diagnostic evidence and is excluded from this design's paired analysis.

| Proposed budget | Maximum |
| --- | ---: |
| Requests | 12 |
| Retries | 0 |
| Configured model | `openai/gpt-oss-120b` |
| Completion cap per request | 1,800 |
| Largest single-request reservation | 4,549 tokens |
| Total planned reservation | 52,908 tokens |

Reservations use the pinned tokenizer and existing framing allowance. Prior live reported input exceeded the corresponding estimate by one token. Fresh quota admission and the existing scheduling buffer are prerequisites. The reservations describe a future proposal and spend no quota.

## Controls and decision criteria

- **Scope positives.** The same exact product quote and locator pass where the finding permits it. The same approved brand passage passes in an authorized brand finding. A valid second citation does not compensate for an invalid first one.
- **Scope negatives.** Reject a verbatim quote assigned to an unauthorized finding, an identical quote attributed to a disallowed source, a correct quote paired with a stale version or wrong chunk, and a changed quote in an otherwise correct locator. Judge the scopes from fixture metadata rather than model output.
- **Correctness.** Keep the frozen verdict labels. Require rejection of each planted false finding and record whether the explanation identifies the wrong submitted value or unsupported claim accurately. Count support retained on independently correct findings, and record ambiguity separately from hard errors.
- **Completion and integrity.** Require complete strict JSON with each requested ID exactly once, explicit `stop`, valid locators, and the previously established candidate headroom target of at least 20%. An unauthorized, fabricated or stale citation, an endorsed planted falsehood, an HTTP error, or an integrity mismatch triggers an immediate stop. A `length` batch is a failed completion, even when all IDs appear. A stopped run leaves unexecuted comparisons unevaluated.
- **Measurement.** Record provider-reported input, completion, reasoning, and locally counted visible tokens separately. Compare provider latency separately from quota waits and local replay latency. A complete three-case factorial is a screen for large differences, not a reliability or release qualification.

**GO for offline fixture review only.** Live execution requires separate approval of the authorized scopes, exact versioned request representations, frozen result expectations, case order and Free-plan admission. The production prompt, schema, reasoning effort and evidence-integrity stop remain in force.

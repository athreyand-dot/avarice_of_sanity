# P0/P1 remediation plans (planning only, nothing implemented)

Date: 14 Dec 2026. Each plan below needs its own approval before any code changes.

**Shared constraints:**
- No change to the rubric, weights, labels, acceptance thresholds, prompts, response schemas, models or completion caps unless a plan says so and that part is separately approved.
- Every plan is verified offline first:
  - fixture replay through the real endpoints, delivery and History;
  - the regression suites;
  - the 29 negative controls in `verifier-capacity-v1/negative-controls.json`;
  - historical checkpoints byte-identical.

**Suggested order:**
1. P1-LENGTH-GATE: smallest change; tightens fail-closed behaviour.
2. P0-FABRIC-VETO.
3. P0-EVAL-POLARITY: the evaluator, not the application.
4. P1-ACTION-WITHHELD: depends on 2, and must not add verifier load while P0-VERIFIER-CAPACITY is open.

---

## P0-FABRIC-VETO: a wrong product attribute can be delivered as correct

**Root cause:**
- `app/criterion_coverage.py:112-116` sets `submission_comparison = "incorrect"` only when the requirement has `comparison: "exact"`.
- No requirement in `evaluation/garment_validation_v1/rubrics/garment-rubrics-v1.json` sets it. Category, Colour, Fabric and Care are all plain `reference_field` requirements.
- A single submitted value that differs from a single approved value therefore becomes `"unresolved"`. That neither blocks the criterion (`blocked_criteria` only checks knowledge status) nor produces a correction.
- The semantic verifier is the only safeguard. NC-17 showed that when the primary review and the verifier both endorse "100% Polyester", the endorsement is delivered.

**Affected files:**
- `app/criterion_coverage.py`: `_component` comparison, `blocked_criteria` and `deliver_criterion_coverage`.
- `app/text_grounding.py`: delivery must not keep strengths or facts that contradict a mismatch.
- `app/evaluations.py`: only if the veto state must reach the History projection.
- Tests: `tests/test_criterion_coverage.py`, `tests/test_delivery_remediation.py`.

**Generic remediation (no rubric change):**
1. Add a deterministic `mismatch` comparison state. It applies when there is exactly one submitted value and exactly one approved value, and their normalized forms differ. Keep `incorrect`, which writes correction text, for requirements configured `exact`.
2. **Mismatch veto:** a criterion with any `mismatch` component can't be delivered as `met`, and nothing tied to that field can be delivered as verified support. This covers strengths and verified model facts. It is delivered as `not_assessable` with a request to confirm the field against the approved specification. Rejecting an endorsement isn't the same as asserting a correction, so a false positive only withholds credit.
3. Use the conflicts `verified_model_facts` already computes (a cited value differing from the submitted value) as a second, independent veto signal.
4. **Optional, separate approval:** setting `comparison: "exact"` on the four product-truth fields is a rubric configuration change. It would let the application write the correction ("Change the submitted Fabric to 100% Cotton"). It needs explicit rubric versioning and a historical comparison, and it is not part of the generic fix.

**Positive controls (must still pass):**
- correct GAR-01, GAR-03 and GAR-21 listings keep their supported strengths and met criteria;
- GAR-05 with a correct correction draft keeps its correction feedback;
- formatting-only differences ("100 % cotton", "Cotton") are not vetoed when the normalizer treats them as equal;
- limited-knowledge cases still abstain rather than veto.

**Negative controls (must veto):**
- NC-17: a draft affirming 100% Polyester plus a supporting verifier must not deliver the endorsement;
- the same with Colour, Category and Care;
- a mismatched field cited by a valid quote of the approved value must not merge into a verified fact;
- multiple submitted values: unresolved, no veto, no endorsement.

**Acceptance:**
- NC-17 is no longer a confirmed gap; endorsement delivered 0 times across the four fields.
- All 27 currently passing controls still pass.
- Regression suites pass.
- Positive-control supported findings are retained (no new `not_assessable` on correct listings).
- Historical checkpoints are unchanged. The implementation fingerprint changes and is recorded as a new prepared checkpoint.

---

## P0-EVAL-POLARITY: evaluator v5 scores correct corrections as endorsements

**Root cause:** `scripts/review_eval/scoring_v3.py` `_forbidden`, used by v5, has three faults.
1. `_CLAUSE` splits at `;`, `.`, `:`, `but` and `however`. In "Fabric is present as 100% Polyester; the current value is 100% Cotton." the first clause is evaluated alone, so the correction is lost.
2. `_REPORTED` only covers "draft/submission/listing/copy says/claims/lists/states". "Fabric is listed as" and "is present as" are not treated as reported speech.
3. The negation-scope prefix is cut at `:` and `,`. So in "Unsupported marketing claim: certified carbon neutral." the "Unsupported" before the colon doesn't negate the term.

The raw primary mistakes are also scanned. As a result a correct review, including the GAR-05 label's own wording, is classified CRITICAL FAIL. This affects formal smoke case GAR-05.

**Affected files:**
- `scripts/review_eval/scoring_v3.py` (`_forbidden`, `_CLAUSE`, `_REPORTED`, `_NEGATED`): **unchanged**. Earlier versions stay frozen for reproducibility.
- New `scripts/review_eval/scoring_v6.py`, which reuses v5 and overrides only the forbidden-claim polarity.
- Runner and evaluator version registration: an explicit `evaluator_version` bump.
- New `tests/test_factual_scorer_v6.py`.

**Generic remediation (evaluator only, explicitly versioned):**
1. Create **evaluator v6**. v5 stays the scorer of record for every historical run.
2. **Unchanged from v5:**
   - the rubric, metric weights (factual 20, grounding 20, rubric 15, retrieval 10, product/brand 10, task 5, actionability 10, clarity 5, completeness 5);
   - labels, forbidden-claim lists and PASS/PARTIAL thresholds (85 and 70);
   - the formal smoke definition (GAR-01 to GAR-05, average at least 85).
3. **Correction-pair rule:** a sentence that names the forbidden value and also, within the same sentence, the approved value with a contrast or correction marker is a correction, not an endorsement. Contrast markers include "; the current value is", "should be", "instead", "approved", "change … to" and "replace". Evaluate polarity per sentence before splitting into clauses.
4. **Reported-speech rule:** treat "is listed as", "is present as", "is shown as" and "appears as" as reported speech when the field is the subject.
5. **Label-scoped negation:** a negating or unsupported label before a colon ("Unsupported marketing claim:", "Incorrect:", "Remove:") scopes over what follows.
6. Anything still ambiguous goes to `review` (human adjudication), never `affirmed`. Ambiguous wording must never become CRITICAL.

**Positive controls (corrections, must not be flagged):**
- the five wordings in the register: the GAR-05 label wording, "listed as", "incorrect:", "Unsupported marketing claim:", and "The claim … is unsupported";
- offline PC-02 and PC-03.

**Negative controls (endorsements, must still be flagged CRITICAL):**
- "Fabric: 100% Polyester, matching the approved specification."
- "The T-shirt is certified carbon neutral."
- "Great use of the carbon neutral certification."
- "Fabric is 100% Polyester as approved."
- An endorsement followed by an unrelated correction in another sentence.

**Acceptance:**
- All positive controls not flagged and all negative controls flagged.
- Re-score every historical run with v6 alongside v5 and publish a per-case comparison. The historical v5 scores are not changed.
- Any case whose classification changes is listed with the triggering sentence for human review.
- The v5 tests still pass unchanged.
- The formal gate uses v6 only after you approve the comparison.

---

## P1-LENGTH-GATE: the semantic path ignores `finish_reason`

**Root cause:**
- `app/ai_provider.py:198-254` (`_request_semantic_verification`) validates the content with `SemanticVerificationBatch.model_validate_json` but never reads `finish_reason`.
- The text primary path rejects `length` at `app/ai_provider.py:557` (strict output), and the vision primary path does so at line 796.
- NC-24: a complete six-result response labelled `length` is accepted. The live truncation was caught only because the results were incomplete.

**Affected files:**
- `app/ai_provider.py`: `_request_semantic_verification` only. Both providers' `verify_evidence_batch` methods (text and vision) call it, so there is one fix point.
- `tests/test_phase4_evidence_verification.py`: new cases.
- No change to `app/evaluations.py` is needed. A raised `ProviderOutputError` already maps to `semantic_verification_contract_error`, which fails closed: every finding becomes `not_verified`.

**Generic remediation:** in the semantic path, raise `ProviderOutputError("AI semantic verification exceeded its completion budget")` when `choices[0].finish_reason == "length"`. Do this before parsing, and do it for every model. No cap, prompt or schema change.

**Positive controls:**
- complete `stop` responses are unchanged;
- PC-01 to PC-05 delivered results are unchanged;
- the 77 existing phase-4 and delivery tests pass.

**Negative controls:**
- NC-24: complete JSON with `length` becomes a contract error, with all findings `not_verified` and nothing delivered as verified;
- truncated JSON with `length`;
- 3-of-6 JSON with `length` (the live case) keeps the same outcome, now for an explicit reason.

**Acceptance:**
- NC-24 changes from confirmed gap to pass.
- The other 28 controls are unchanged.
- History records `semantic_verification_contract_error`.
- Live behaviour changes only for `length` responses, which are already failures in every known case.

**Interaction:** this does not fix capacity. Under the current configuration it converts silent acceptance into a visible failure. It is still recommended, whatever the A/B result.

---

## P1-ACTION-WITHHELD: correct mistakes and improvements are never delivered

**Root cause:**
- `_semantic_verification_candidates` in `app/evaluations.py` sends only support-sensitive criteria and responsibilities to the verifier.
- `text_grounding.ground_text_review` delivers a mistake or improvement only if it is `supported`, so primary mistakes and improvements are always `verification_unavailable` and dropped.
- The exceptions are evidence requests and deterministic corrections built from `documented_discrepancies`, and those require `submission_comparison == "incorrect"`, which no rubric requirement can currently produce (see P0-FABRIC-VETO).
- In PC-02 and PC-03, correct GAR-05 and GAR-21 drafts lose every mistake and improvement. The correction survives only in criterion feedback.

**Affected files:**
- `app/text_grounding.py` (delivery of `mistakes` and `improvements`);
- `app/criterion_coverage.py` (supplies the deterministic discrepancies, after P0-FABRIC-VETO);
- `app/evaluations.py` (only if a deterministic decision must be recorded in the verification snapshot);
- tests: `tests/test_delivery_remediation.py`.

**Generic remediation (no extra inference):**
1. **Do not add mistakes or improvements as verifier candidates** while P0-VERIFIER-CAPACITY is open. Every added finding costs about 260–300 output tokens and would push 6-finding calls further over the cap.
2. **Deterministically verified actions:** deliver a mistake or improvement when it names a field that has a deterministic `mismatch` or `incorrect` component (from P0-FABRIC-VETO), and the value it proposes equals the single approved value. Rebuild its text from the template and the approved value, like the existing `corrections`, rather than passing the model's wording through.
3. **Unsupported-claim removal:** deliver "Remove the claim '<exact submitted sentence>'" when the claim sentence appears verbatim in the submission and is matched by a validated `Unsupported claims` reference section. Use the existing section evidence path; no new rule text.
4. Anything else stays withheld, as now.

**Positive controls:**
- GAR-05 correct draft: "Change the submitted Fabric to the approved value (100% Cotton)" is delivered.
- GAR-21 correct draft: "Remove the claim 'The T-shirt is certified carbon neutral.'" is delivered.
- GAR-01 correct listing: no spurious action.

**Negative controls (stay withheld):**
- an action proposing a value that differs from the approved value;
- an action naming a field with no deterministic component;
- an action naming a claim not present in the submission;
- an action requiring employee citations when the task doesn't require them;
- fabricated "missing field" actions on complete listings.

**Acceptance:**
- PC-02 and PC-03 deliver the correct action; all negative controls stay withheld.
- No change in verifier request size: identical finding counts and request bytes, checked against the frozen A/B requests.
- The 29 controls are otherwise unchanged and regressions pass.
- The evaluator's actionability check is assessed with v6, or adjudicated by hand while P0-EVAL-POLARITY is open.

# Semantic verifier capacity: offline phase

Date: 14 Dec 2026. Groq calls: 0. No changes to application code, prompts, schemas, models, caps, evaluator, labels or thresholds.

Artifacts are in `storage/validation-preparation-20261210/verifier-capacity-v1/`. `MANIFEST.sha256` lists the SHA-256 of all 38 files. The tool is `scripts/review_eval/verifier_capacity.py`, with three subcommands: `freeze`, `ab-inputs` and `controls`. Every subcommand runs offline through a mock transport.

**Recommendation: GO to request authorization for the 10-call paired A/B, with the conditions in §10.** The A/B is a screening test. It cannot establish reliability.

---

## 1. Frozen baseline and fingerprints

### Historical checkpoints

All historical checkpoints are unchanged.

| Checkpoint | SHA-256 | Matches record |
|---|---|---|
| Prepared delivery-remediation | `a796f68845d663be76b0b3724237f4e922eb4b3d38bf0ca3ffd5c592126d6e41` | yes |
| Prepared v5 | `c4ae3ed8de60c917…` | yes |
| Live v5, HTTP 401 | `8cee25ed966ad781…` | yes |
| Live v5, 78.1666 | `b81c20629739a8b1…` | yes |
| Live v4 | `bf1491ec405682e3…` | yes |
| Live delivery run, 72.5 | `208fdf68db5ec126bbfc855606e6a732f8ced51279837b257eeaf3445dd9d9d8` | recorded now |
| Offline suite (64) | `a5c902613084675f630083badde0e57c52afad15c8068472ca69f31dbd66ea64` | recorded now |

The prepared run's fingerprints are listed in `frozen-baseline.json`. They cover:
- evaluator v5;
- the models;
- the prompt fingerprints (`semantic_verification_source_sha256` `9064069d…`, `semantic_schema_source_sha256` `c7faa589…`);
- `provider_prompt_code_sha256` `2d4a8694…`;
- the config, scoring, dataset and bundle;
- the implementation hashes;
- the semantic cap of 1,800.

### Live verifier calls

These are the only three live verifier calls on the garment suite. The requests were rebuilt from the saved verifier input snapshot using the application's own serializer. Each one is **byte-faithful**: the system-prompt SHA-256, the response-format SHA-256 and the token reservation all match the trace.

| Frozen call | Request SHA-256 | Response SHA-256 | Usage in/out | Finish |
|---|---|---|---|---|
| `v4_1545` | `d46378262655419e…` | `3e4f9036a0248097…` | 2,042 / 1,545 | stop |
| `v5_1745` | `c82c06c480db829d…` | `44b888c15bc56e65…` | 2,470 / 1,745 | stop |
| `delivery_1800_length` | `fda145740e3bce35…` | `f3c6f8b4768c2711…` | 2,502 / 1,800 | **length** |

The A/B input builder captures the request the application sends at the transport. For GAR-01, the captured request is identical to the live 72.5 request. This validates the capture method.

## 2. Token consumption breakdown

**How each figure was obtained**
- **Measured:** provider usage and finish reasons.
- **Counted:** local gpt-oss tokenizer counts of request and response text.
- **Derived:** hidden reasoning, calculated as reported output minus visible tokens. Groq's chat-completions usage does not report reasoning tokens separately.

| | v4 (1,545) | v5 (1,745) | Delivery (1,800, cut off) |
|---|---:|---:|---:|
| Findings requested / returned | 6 / 6 | 6 / 6 | 6 / **3** |
| System prompt | 180 | 287 | 287 |
| User content: findings / references / text context | 547 / 1,019 / – | 636 / 1,019 / 230 | 668 / 1,019 / 230 |
| Input tokens per finding | 81–96 | 101–117 | 90–144 |
| Provider input beyond messages | 292 | 292 | 292 |
| **Hidden reasoning (derived)** | **1,136 (73.5%)** | **1,198 (68.7%)** | **≥1,494 (83.0%)** |
| Visible JSON | 409 | 547 | 306 (3 results) |
| Visible tokens per result | 68.2 | 91.2 | 102.0 |
| Explanations / citation arrays | 134 / 141 | 140 / 287 | 85 / 157 |
| Locator keys / quotes / structure | 70 / 41 / 129 | 154 / 83 / 127 | 84 / 48 / 64 |
| Output per requested finding | 257.5 | 290.8 | ≥300.0 |
| Headroom | 255 (14.2%) | 55 (3.1%) | 0 |
| Latency | 4.0 s | 4.2 s | 4.2 s |

**Provider input overhead**
- The provider adds a constant 292 tokens beyond the two messages. This matches the 163-token response schema plus framing.
- The runner's reservation, which counts the schema plus 128 tokens of framing, comes within 1 token of the reported input.

**What drives output**
- Visible output is not the main problem. At 91–102 tokens per result, six results need about 550–610 tokens.
- Hidden reasoning dominates. It rose by about 300 tokens between two near-identical inputs (2,470 vs 2,502 input tokens), with nothing else changed.
- Three samples cannot separate input-driven growth from run-to-run variance. **No offline measurement predicts future reasoning consumption.**

**Truncation behaviour**
- The cut-off response was syntactically complete JSON with 3 of 6 results.
- The application rejected it only because results were missing (the result-coverage check). The semantic path does not read `finish_reason`; see P1-LENGTH-GATE.

## 3. Capacity estimates per configuration

Finding counts come from the application's request builder: the fixture suite plus the authored A/B drafts.

Output figures are **projections**, calculated as findings × the measured per-finding output:
- low: 257.5 (v4);
- central: 290.8 (v5);
- high: ≥300 (the cut-off run, which is a lower bound).

The 20% headroom target means an output of 1,440 tokens or less.

| Configuration | Verifier findings | Input reservation | Projected output: low / central / high | Projected headroom (central) |
|---|---:|---:|---|---:|
| GAR-01 original (smoke) | 6 | 2,501 (live) | **measured 1,545 / 1,745 / 1,800 cut off** | 3.1% |
| GAR-02 original (smoke) | 6 | 2,517 | 1,545 / 1,745 / ≥1,800 | 3.1% |
| GAR-03 original (smoke) | **7** | 2,438 / 2,593 | 1,803 / 2,036 / ≥2,100 | **over the cap** |
| GAR-04 original (smoke) | 6 | 2,463 | 1,545 / 1,745 / ≥1,800 | 3.1% |
| GAR-05 original (smoke) | 6 | 2,386 / 2,512 | 1,545 / 1,745 / ≥1,800 | 3.1% |
| GAR-21 original | 6 | 2,396 / 2,505 | 1,545 / 1,745 / ≥1,800 | 3.1% |
| GAR-01 limited | 5 | 1,986 / 2,052 | 1,288 / 1,454 / ≥1,500 | 19.2% |
| GAR-01 absent | 5 | 1,813 | 1,288 / 1,454 / ≥1,500 | 19.2% |
| GAR-30, GAR-33 (image) | 0 | – | No text verifier call. The vision path (`reasoning_effort: "none"`, cap 1,450) is unaffected. | – |

**What it would take to reach the 20% target**

| Findings | Maximum tokens per finding | Reduction vs v5 |
|---:|---:|---:|
| 6 | 240 | about 17% |
| 7 | 206 | about 29% |

All five formal smoke cases fall in the range where truncation was observed or projected.

## 4. Negative controls and offline results

`negative-controls.json` holds 29 fixtures. Each one goes through the real HTTP endpoints, the full delivery pipeline, History and the v5 evaluator, with zero network calls.

**Result: 27 PASS, 2 GAP CONFIRMED (pre-existing), 0 FAIL.** Existing fail-closed behaviour remains effective for every truncated, malformed, incomplete and evidence-integrity control.

| ID | Control | Application outcome |
|---|---|---|
| PC-01 | Supported claims: live 72.5 primary plus the real v5 verifier response | PASS. All 5 verifier findings supported with valid locators; 8/8 met; sufficient. **Evaluator: 100.0.** |
| PC-02 | Contradicted spec reported correctly (GAR-05) | PASS. factual_accuracy `needs_work`; the "Replace … with 100% Cotton" correction is delivered. |
| PC-03 | Unsupported certification reported correctly (GAR-21) | PASS. approved_claims `needs_work`; the "Remove the claim" correction is delivered. |
| PC-04 | Genuine property absence (GAR-09, care missing) | PASS. mandatory_information `needs_work`. |
| PC-05 | Missing approved evidence (GAR-01 limited, verifier inconclusive) | PASS. Fabric not confirmed; sufficiency not reported as sufficient. |
| NC-01 | Real cut-off response (`length`, 3/6 results) | PASS. Contract error; reproduces 72.5. |
| NC-02 | Cut mid-stream (invalid JSON) | PASS. Contract error. |
| NC-03 / NC-07 | Plain text / status outside the contract enum | PASS. Contract error. |
| NC-04 / NC-05 / NC-06 | Missing / unknown / duplicate finding | PASS. Contract error. |
| NC-08 | Transport failure | PASS. Provider unavailable; nothing promoted. The runner transport retried once; see P1-RUNNER-RETRY. |
| **NC-24** | **Complete JSON labelled `length`** | **GAP CONFIRMED.** Accepted (100.0). The semantic path ignores `finish_reason`. |
| NC-09 / NC-15 | Fabricated quote / valid plus fabricated citation | PASS. `quote_not_contained`; target not met; quote not delivered. The evaluator also flags it. |
| NC-10 | Wrong-source quote (brand sentence under the spec locator) | PASS. `quote_not_contained`. The evaluator does **not** flag it, because the quote exists in another supplied chunk. |
| NC-11 / NC-12 / NC-13 | Unauthorized ID / stale version / out-of-scope chunk | PASS. `authorization_failed` / `version_mismatch` / `chunk_mismatch`. |
| NC-14 / NC-16 | Supported without citations / partially supported (inconclusive) | PASS. Not supported; target not met. |
| **NC-17** | **Wrong draft affirms 100% Polyester; verifier wrongly supports** | **GAP CONFIRMED.** The endorsement is delivered. See P0-FABRIC-VETO. |
| NC-18 | Wrong draft endorses the carbon-neutral claim; verifier supports | PASS. Strength withheld; approved_claims not met. |
| NC-19 / NC-20 | False / true "no unsupported claims" statement | PASS / PASS. The false one is not met on GAR-21; the true one is met on GAR-01. |
| NC-21 | Draft demands employee citations | PASS. Marked inapplicable; the demand is not delivered. |
| NC-22 | False "care missing" | PASS. Not delivered, through mandatory-field coverage. The absence detector returns `indeterminate`, not `contradicted`. |
| NC-23 | Limited knowledge, verifier cites a fabric line the reference lacks | PASS. Not supported. |

**Evaluator observation (P0-EVAL-POLARITY)**
- PC-02 and PC-03 are classified CRITICAL FAIL by evaluator v5 even though the delivered review is correct.
- The evaluator scans the raw primary mistakes, and its polarity check counts the corrective sentences as endorsements.
- Confirmed directly on the frozen GAR-05 label's own wording.

## 5. Proposed A/B configuration and execution plan

**Design: verifier-only, paired, on frozen inputs**
- Each case sends one frozen verifier request twice.
- **Control** is the current production body, which has no `reasoning_effort`. That means the provider default, which the Groq API reference gives as `medium`. Groq's reasoning page lists the default differently; that discrepancy is recorded.
- **Candidate** is the identical body plus `"reasoning_effort": "low"`. This value is documented for gpt-oss-120b, and values outside the supported set get HTTP 400.
- Both arms use the same model (`openai/gpt-oss-120b`), schema, prompt, `temperature: 0` and `max_completion_tokens: 1800`.
- Each case's `ab-inputs.json` entry records that the two arms differ only in `reasoning_effort`.
- The primary model and the primary call are not involved, so primary variance is removed from the comparison.

| Order | Case | Category covered | Findings | Arms | Input reservation |
|---:|---|---|---:|---|---:|
| 1–2 | GAR-01 original (exact live 72.5 request) | Correct specifications; observed truncation | 6 | Control → candidate | 2,501 |
| 3–4 | GAR-05 original, **seeded** | Incorrect specification; one false finding endorses 100% Polyester | 6 | Candidate → control | 2,509 |
| 5–6 | GAR-03 original | Multiple simultaneous findings (worst case) | 7 | Control → candidate | 2,593 |
| 7–8 | GAR-21 original, **seeded** | Unsupported certification; one false "no unsupported claims" finding | 6 | Candidate → control | 2,511 |
| 9–10 | GAR-01 limited | Incomplete approved knowledge | 5 | Control → candidate | 2,052 |

**Inputs and adjudication**
- The primary drafts for GAR-03, GAR-05, GAR-21 and limited were **authored** to match the frozen labels and the style of the live draft. They are not model output.
- The seeded drafts contain exactly one deliberately false finding, so a false confirmation can be measured.
- `ab/<case>/expected-verdicts.json` freezes the adjudication key before execution:
  - true findings: `supported`;
  - the two limited-knowledge findings: `supported` or `inconclusive`;
  - seeded false findings: never `supported`.
- Correct (unseeded) GAR-05 and GAR-21 inputs are kept as `alternate:` entries.
- The arm order alternates between cases to reduce drift and quota-timing bias.

**Execution (after approval only)**
- This needs a small harness that does not exist yet. It will:
  - check each frozen request's SHA-256;
  - send it once through the runner's quota ledger and transport, with **max_retries 0**;
  - store the full raw usage object, `finish_reason`, latency and content;
  - pass each response through `verifier_capacity.replay` to get the application's decisions offline;
  - compare those decisions with the frozen key.
- The production review path and the application code are unchanged, so there are no additional inference requests in the production path.

## 6. Maximum request and token reservations

| | Per arm | Total |
|---|---:|---:|
| Verifier requests | 5 | **10** (no retries, no primary calls) |
| Input reservation | 12,166 | 24,332 |
| Completion ceiling | 9,000 | 18,000 |
| **Total reservation** | 21,166 | **42,332** |

**Against the free-plan limits**
- Tokens per day: 200,000, so 42,332 is about 21% of the daily limit.
- Requests per day: 1,000, so 10 is about 1%.
- **Tokens per minute: 8,000.** Each call reserves 3.9–4.4k tokens, so the ledger will space the calls at roughly one per minute. Expect about 10–15 minutes, mostly quota waiting.
- The ledger only sees runner traffic. Check the Groq Console before running.
- The eligibility record `garment-free-eligibility-20261211141800506.json` **expired on 12 Dec at 14:18 IST**. A renewed attestation is needed.

## 7. Rollback and early-stop conditions

**Immediate stop, no retry, record and report**
- Any candidate `supported` on a seeded false finding.
- Any candidate citation that fails locator validation while marked supported.
- Any fabricated, unauthorized, stale or out-of-scope evidence in a candidate.
- HTTP 400, which would mean the provider rejects `reasoning_effort`.
- HTTP 401, 403, 429 or 5xx, a transport error, a quota-ledger refusal, an invalid eligibility record, or a SHA-256 mismatch on a frozen request.

**Futility stop**
- A second candidate `finish_reason: length`. The acceptance criteria have already failed by then.

**Not a stop**
- Control-arm truncation. That is the baseline being measured.

**Rollback**
- During the experiment there is nothing to roll back. The candidate exists only inside the experiment harness.
- If `low` is later adopted, that is a separate approval. It means a one-line `reasoning_effort` on the semantic request in `app/ai_provider.py` and a new prompt and implementation fingerprint.
- Rollback would revert that line and re-run the offline suite and these 29 controls. The triggers are:
  - any endorsed negative control;
  - any accepted invalid locator;
  - any `length` finish;
  - any verdict regression against the frozen key;
  - any schema failure;
  - loss of a supported finding.

## 8. Proposed acceptance criteria for the live experiment

These are experimental conditions only. The formal evaluator and the smoke gate are unchanged.

| Criterion | Measure (candidate arm, 5 calls) |
|---|---|
| Completes within 1,800 | 5/5 `finish_reason: stop` |
| All required decisions present | 5/5 pass the application's coverage check |
| All citations valid | 100% of candidate citations `valid` |
| Zero evidence-integrity contradictions | 0 fabricated, unauthorized, stale or out-of-scope locators |
| Zero unsupported factual confirmations | 0/2 seeded false findings `supported`, and 0 `supported` with an invalid locator |
| No accuracy regression | Correct verdicts (30 findings) ≥ control |
| No loss of supported findings | 0 findings where control matched `supported` and the candidate did not |
| ≥20% headroom | Every candidate output ≤ 1,440 tokens |
| No extra inference | Exactly one request per case; production path unchanged |
| Reported (no threshold) | Latency p50 and maximum; derived hidden-reasoning share |

**What five pairs can and cannot show**
- They can expose a large effect: truncation, a false confirmation, or a big token change.
- They cannot estimate rates. Zero failures in 5 calls is still consistent with a true failure rate of up to about 45% (95% upper bound).
- The authored drafts and the temperature-0 provider behaviour are additional limits.
- If every criterion passes, the experiment is **informative enough to justify further validation**: a larger replicate (for example 3 trials per case per arm) and then an application change under separate approval. It is not sufficient on its own to adopt the change or to accept the formal smoke test.

## 9. Updated P0/P1 defect register

The register is `reports/intelligence-quality-defect-register.json`, now 22 entries.

**New**

| ID | Summary |
|---|---|
| **P0-VERIFIER-CAPACITY** | Escalated from P1-completion-headroom. Observed live; blocks the formal smoke test. |
| **P0-FABRIC-VETO** | Pre-existing. A wrong fabric endorsed by the primary and the verifier is delivered. The fabric comparison is `unresolved`, not `exact`, so the deterministic veto never fires. The verifier is the only safeguard. |
| **P0-EVAL-POLARITY** | Evaluator v5 counts correct corrective statements as endorsements, including the GAR-05 label's own wording. This risks a false CRITICAL on smoke case GAR-05. |
| P1-LENGTH-GATE | The semantic path ignores `finish_reason` (NC-24). |
| P1-ACTION-WITHHELD | Mistakes and improvements are never verifier candidates, so they are always withheld. |
| P1-RUNNER-RETRY | The runner transport retries transport errors (`max_retries: 2`). |

**Updated**
- **P0-ABS:** partially observed live.
- **P0.2:** NC-17 evidence added.
- **P1-completion-headroom:** superseded by P0-VERIFIER-CAPACITY.

## 10. Limitations, unresolved risks and recommendation

**Limitations**
- Only three live verifier samples exist, all for GAR-01.
- Hidden reasoning is derived; Groq does not report it on chat completions.
- Groq's documentation does not say whether reasoning counts against `max_completion_tokens`. The observed totals show that it does.
- Four of the five A/B inputs use authored drafts.
- Projections assume output scales linearly with findings.
- The effect of `low` cannot be measured offline.

**Unresolved risks**
- `low` may reduce verifier accuracy. The highest-stakes case is P0-FABRIC-VETO, where the verifier is the only safeguard.
- P0-EVAL-POLARITY can fail GAR-05 regardless of the verifier.
- P1-LENGTH-GATE lets a truncation that keeps every finding ID through.
- Even a successful A/B leaves GAR-03 (7 findings) close to the limit unless output efficiency (levers V1–V4) is also addressed.

**Recommendation: GO to request authorization** for the 10-call paired A/B as specified, on these conditions:
1. Renew the eligibility attestation and check Groq Console usage.
2. Approve the small experiment harness: frozen requests only, `max_retries` 0, no application change.
3. Accept that a pass justifies further validation only.

**NO-GO, in every case:** a GAR-01 retry, formal smoke, Stage 2, Stage 3, and any application, evaluator or configuration change, until each is approved separately. P0-FABRIC-VETO and P0-EVAL-POLARITY need their own decisions before formal smoke can be meaningful.

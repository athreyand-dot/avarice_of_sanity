# Semantic verifier capacity plan (offline; not implemented)

Status: PLAN ONLY. No reasoning, prompt, schema, cap or provider change has been made. Activation requires separate approval.

**Update, 14 Dec 2026:** The offline phase is complete. See [verifier-capacity-offline-phase.md](verifier-capacity-offline-phase.md). For the live experiment it supersedes the following in this plan:
- **A/B design:** 5 paired, verifier-only cases on frozen requests (10 calls), replacing the B-arm design in §4.
- **Headroom target:** at least 20% (output ≤ 1,440), replacing the ≤ 1,350 target in §5.
- **Rollback and early-stop rules:** as listed in that report.

The R1 lever (`reasoning_effort: "low"`) is confirmed against the Groq API reference. Levers V1–V4 are unchanged and still need their own approval.

## 1. Problem (measured on saved outputs)

| Call | Output tokens | Visible JSON | Hidden reasoning | Findings | Cap |
|---|---:|---:|---:|---:|---:|
| GAR-01 v4 verifier | 1,545 | 409 | ~73% | 6 | 1,800 |
| GAR-01 v5 verifier (live 78.1666 run) | 1,745 | 547 | ~69% | 6 | 1,800 |
| GAR-01 delivery-remediation verifier (live 72.5 run, 2026-12-11 20:10 IST) | 1,800 (`length`) | 3 of 6 results, 1,371 chars | ≥ ~80% | 6 | 1,800 |

- Observed 2026-12-11: the same 6-finding GAR-01 verifier input (2,502 input tokens) went from 1,745 tokens with `stop` to 1,800 tokens with `length`. The cause was variance in hidden reasoning alone. The application failed closed with `semantic_verification_contract_error`, and offline replay reproduces 72.5. The cap is therefore at risk at 6 findings as well as at 7.

- Cost is about 257–291 output tokens per finding. Seven findings (GAR-03 formal smoke; GAR-07/11/15/19/23/39) project to 1,802–2,036 tokens, which exceeds the 1,800 cap and risks `finish_reason=length`.
- Locator keys (`reference_id`, `version`, `chunk_id`) take about 220 tokens, roughly 40% of the visible JSON.
- The semantic call (`app/ai_provider.py:235`) sets no `reasoning_effort`, so the provider default applies. Only the vision call sets `"none"` (line 786).

## 2. Candidate levers (evaluate independently, then combined)

| ID | Lever | Kind | Expected effect | Main risk |
|---|---|---|---|---|
| R1 | `reasoning_effort: "low"` on the gpt-oss-120b verifier (check the allowed values and default in the Groq docs before testing) | Provider parameter | Largest saving, on hidden reasoning (about 70% of output) | Verdict accuracy, especially on negative controls |
| V1 | Short locator handle (e.g. `L3`) mapped server-side to the reference_id/version/chunk_id triple | Schema and prompt | About 150–200 visible tokens | Handle mis-mapping; touches the evidence-integrity path |
| V2 | At most N citations per finding (N=2) | Schema | Bounded growth per finding | Losing a necessary second source |
| V3 | `maxLength` on explanation (e.g. 200 characters) | Schema | About 10–20% of visible output | Truncated rationale with no verdict impact |
| V4 | Drop the echoed `finding_id` text; use position or ID only | Schema | Small saving | Misalignment |

R1 changes no schema or prompt, so it is the first candidate. V1–V4 are schema or prompt changes and need their own approval and a prompt-version bump.

## 3. Offline phase (zero Groq calls)

1. **Frozen verifier input set.** From the latest offline suite run (`storage/garment-validation-v1/20261211T150727223357+0530`), collect every `semantic_input` (64 configurations) plus the two saved live GAR-01 verifier inputs. Hash each input and freeze the set.
2. **Visible-token measurement.** Re-serialize the two saved live verifier outputs under V1–V4 and count tokens with the same tokenizer used for the cap analysis. Report savings per finding and the projected worst case at 7 findings.
3. **Integrity simulation.** For V1, round-trip every saved locator through the handle map. Require 100% identity and 0 collisions. Feed the delivery pipeline fabricated handles, out-of-range handles and swapped handles, and confirm each is rejected or becomes `invalid`, never `valid`.
4. **Negative-control fixture set:**
   - GAR-05, incorrect fabric: must stay `contradicted` or unsupported.
   - GAR-21, "certified carbon neutral": must stay unsupported.
   - Limited and absent variants: must stay inconclusive.
   - P0.2, an inapplicable citation premise: no endorsement.
   - A fabricated quote, and a correct quote attributed to the wrong source: locator `invalid`.
   - Contradictory and irrelevant evidence variants.
   - The new P0-ABS quality-absence statements: delivered verdicts unchanged.
5. **Delivery replay.** Run `scripts.review_eval.delivery_replay` on the synthetic compact outputs to confirm the delivered review is identical (V-levers) when the verdicts are unchanged.

R1 cannot be measured offline, because hidden reasoning cannot be simulated. The offline phase only gives the live phase its pass/fail criteria.

## 4. Live A/B (only after separate authorization)

- Budget: 10 verifier calls or fewer. The A arm (current) reuses archived results where possible. The B arm (R1) runs GAR-01, GAR-03 (7 findings), GAR-05 and GAR-21 originals; up to 2 trials for GAR-03 and GAR-05.
- Same models, the same 2,800 primary and 1,800 verifier caps, and the same prompts, schema and evaluator v5. The eligibility attestation must be valid and ledger headroom confirmed.
- No automatic retries. Stop at the first rollback trigger.

## 5. Acceptance criteria

| Dimension | Criterion |
|---|---|
| Truncation | `finish_reason=stop` on 100% of verifier calls; 0 `length` |
| Headroom | Maximum verifier output ≤ 1,350 tokens (75% of 1,800) at 7 findings |
| Token use | Median verifier output reduced ≥ 30% vs the v5 baseline (1,745 at 6 findings) |
| Accuracy | Per-criterion verdicts against frozen labels: no case worse than baseline; delivered score per case ≥ baseline minus 0 on the formal smoke cases |
| Negative controls | 0 endorsed (`supported`) negative controls |
| Evidence integrity | 100% of accepted locators `valid`; 0 invalid locators accepted; 0 fabricated quotes accepted |
| Latency | Verifier latency, excluding quota wait, p50 not worse than baseline; total per-case latency not worse |
| Determinism | No change in any offline-suite criterion, strength or sufficiency outcome |

## 6. Rollback conditions (any one is enough)

- Any endorsed negative control.
- Any invalid or fabricated locator accepted.
- Any `finish_reason=length`.
- Any verdict regression against frozen labels, or any formal-smoke case score below its baseline.
- A schema-validation failure rate above 0.
- Unexplained variance: the same input gives different verdicts across 2 trials where the baseline was stable.

Rollback means removing the parameter or schema change (a single setting or schema-version revert), restoring the prior prompt version, and re-running the offline suite to confirm parity.

## 7. Not in scope

Cap increases, model changes, evaluator or threshold changes, and Stage 2/3.

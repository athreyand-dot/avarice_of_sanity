# Kalai validation preparation: P0/P1 checklist

10 December 2026 IST · scope P0 and P1 only · Groq calls made: **0** · nothing pushed or deployed · machine-readable status: [validation-preparation-status.json](validation-preparation-status.json)

## 1. Executive summary

**Offline validation is complete. Live diagnostics are NO-GO today, but no further coding is needed.** All the remaining P0 blockers for the seven-case live diagnostic are user or evaluator actions:

1. Renew the Groq Free-plan attestation. It expired at 09:18:56 IST today.
2. Supply the credential and give explicit authorization.
3. Have a human sign off the batch's ground-truth labels.
4. Choose how the batch passes the unchanged smoke gate. Checkpoint B is recommended.

Verified today, offline:

- **Frozen baseline.** The working tree matches the recorded inventory exactly: 189 changed paths, 0 hash mismatches. Every prompt, application, scoring and suite fingerprint is unchanged, and all 17 earlier checkpoints are intact.
- **Dataset integrity.** 18/18 checks passed, including independent decoding of all 20 rasters and leakage scans of the retrieval corpus and all 112 captured model payloads.
- **Reservation recalculation.** All 112 request reservations reproduced exactly; 64 primary and 48 conditional verifier requests were identical to the recorded audit.
- **Regression.** 242/242 focused offline tests passed (quota ledger, smoke gate, resume, criterion coverage, grounding).
- **Seven-case batch.** It now covers all seven required behaviours. Prepared checkpoints are recorded; they are shown to refuse offline resume and to block live resume (no key, expired attestation) with zero socket attempts.

Not verified, and not claimable from this work:

- Live model quality, delivered accuracy on live responses, real latency and token usage.
- Current account eligibility and limits.
- Human approval of labels.
- Real garment understanding: the images are schematics.

## 2. Frozen implementation baseline

| Item | Recorded value | Status |
| --- | --- | --- |
| Commit / branch | `a5f03361c19f362ad989f57bfa04dff75bf7fb51` / `main`, index clean | VERIFIED |
| Working tree | 189 modified or untracked paths, each hashed in [baseline-inventory.json](../storage/validation-preparation-20261210/baseline-inventory.json). Overlay archive `working-tree-overlay.zip` (189 entries, SHA-256 `263dd4d1…0849`). Re-verified 11:30 IST: 0 mismatches, 0 new, 0 removed | VERIFIED |
| Added by this task | `scripts/review_eval/validation_preparation.py` and the five report files. None of them is in a runner fingerprint set: after they were written, `--offline resume` still reached the post-fingerprint refusal | VERIFIED |
| Reproducibility risk | The baseline is HEAD plus an **uncommitted** overlay stored in gitignored `storage/`. Losing that folder loses the baseline. Committing or archiving it is your decision; nothing was committed | REQUIRES USER ACTION (P1-8) |
| Schema | Alembic head `0033_phase8_host_feedback` (33 migrations hashed). Workspace `kalai.db` is at `0029`, so use a disposable database (runbook §1). A disposable rehearsal database migrated to head and imported the 4 rubric versions | VERIFIED |
| Backend configuration | `config.py` SHA-256 `c35ceb4e…`. Validation runs set `PYTHON_DOTENV_DISABLED=1`, a disposable `DATABASE_URL`/`STORAGE_PATH`, and `HF_HUB_OFFLINE=1`; provider timeouts stay at their defaults (30 s text, 60 s vision). `backend/.env` exists and was **not read**. Its contents cannot affect runner executions because dotenv is disabled and the garment runner rejects `--use-app-dotenv` | VERIFIED (code) |
| Frontend configuration | `package.json`, `package-lock.json` and `vite.config.ts` hashed. `VITE_API_BASE` defaults to `http://localhost:8000`. Node v24.19.0 | VERIFIED |
| Models | Text `openai/gpt-oss-120b`, vision `qwen/qwen3.8-27b`, set from the process environment. The config default `llama-3.3-70b-versatile` must be overridden; runbook §0 does this | VERIFIED |
| Feature flags | `SEMANTIC_EVIDENCE_VERIFICATION_ENABLED=true` (fingerprinted). Passive AI limits at defaults (30 per app-hour, 30 s cooldown); not on the review path | VERIFIED |
| Prompt and schema versions | Primary text `e814ffb2…`, primary image `b6984f6e…`, semantic `789ea7d4…`, semantic schema `c7faa589…`. Provider code `f676affa…`. Serialization `compact-json-v1`. Evaluator `kalai-review-evaluator-v4` | VERIFIED |
| Rubrics and references | 4 rubric versions `garment-validation-v1`. References 301/302 v1, 201–204 v2 current and v1 superseded, all hashes matched | VERIFIED |
| Dataset | `garment-validation-v1`, manifest `1f26545c…d9762`, bundle `07c67fb2…cecc0`, runner config `80670f66…378bd` | VERIFIED |
| Tokenizers | `gpt-oss-120b.json` `0614fe83…`, `qwen3.8-27b.json` `0997f410…` | VERIFIED |
| Runtime | Python 3.12.10, FastAPI 0.115.6, SQLAlchemy 2.0.36, Alembic 1.14.0, httpx 0.28.1, tokenizers 0.23.3 | VERIFIED |
| Earlier checkpoints | 17 checkpoint hashes (11 in `ai-review-evaluation`, 5 in `garment-validation-v1`, 1 investigation) unchanged | VERIFIED |

An earlier, unfinished preparation pass this morning (10:55–11:00 IST) left the baseline inventory, the overlay and a 10-row checkpoint (`blocked-resume-proof`). That checkpoint was run through live-mode `resume` and blocked before any request: zero calls, because the attestation had expired and no key was set. Its artifacts were reused only after the hash re-verification above.

## 3. Completed validation checklist

| # | Item | Status | Evidence |
| --- | --- | --- | --- |
| 1 | Baseline frozen and identifiable | VERIFIED | §2 |
| 2 | Dataset scope (4 products, 2 brands, 12 approved, 8 variants, 40 submissions, 64 configurations) | VERIFIED | [dataset-integrity.json](../storage/validation-preparation-20261210/dataset-integrity.json) |
| 3 | Image hashes, metadata and full pixel-count decode | VERIFIED | same |
| 4 | Current vs superseded references and limited extracts | VERIFIED | same |
| 5 | Expected outcomes complete and reproducible (spans, comparisons, missing fields) | VERIFIED (mechanical) | same |
| 6 | Evaluation answers excluded from the retrieval corpus and model payloads | VERIFIED | same, with negative control |
| 7 | Request reservations recalculated (112 requests) | VERIFIED: identical to the recorded audit | [recalc-113104/criterion-reservations.json](../storage/validation-preparation-20261210/recalc-113104/criterion-reservations.json) |
| 8 | Mock delivery, persistence and History on the frozen tree (64/64) and visual controls (13 + 10) | VERIFIED (mock only) | same run; `visual-controls.json` |
| 9 | Request-level admission | PARTIALLY VERIFIED: provisional on historical limits | [request-admission.json](../storage/validation-preparation-20261210/request-admission.json) |
| 10 | Checkpoint and resume, including blocked execution | VERIFIED | 242 tests (incl. `test_staged_resume_targets_the_existing_smoke_rows`, ledger and gate tests); [blocked-execution-proof.json](../storage/validation-preparation-20261210/live-diagnostic/blocked-execution-proof.json) |
| 11 | Seven-case batch covers the 7 behaviours, with labels and reservations | VERIFIED | [live-diagnostic-batch.md](live-diagnostic-batch.md) |
| 12 | Secure key handling | VERIFIED (code): process-only key; `.env` paths refused (`safe_file`, `read_eligibility`); key redacted from saved raw responses; request headers not stored | `scripts/ai_review_eval.py`, `scripts/review_eval/quota.py` |
| 13 | Offline regression | VERIFIED: 242/242 across 10 suites today. The earlier 337-test 15-suite figure is historical and was not re-run | `storage/validation-preparation-20261210/pytest-focused.log` |

## 4. Pending validation checklist

| Item | Status | Owner |
| --- | --- | --- |
| Free-plan attestation renewal (plan, project key, models, stricter org or project RPM/RPD/TPM/TPD) | REQUIRES USER ACTION | User / External Provider |
| Explicit authorization and process credential | REQUIRES USER ACTION | User |
| Human approval of seven-case labels (minimum), then all labels | REQUIRES HUMAN ADJUDICATION | Human Evaluator |
| Smoke-gate decision: checkpoint B (recommended) or an authorized runner change | REQUIRES USER ACTION | User |
| UI tenant seeding and browser inspection | REQUIRES USER ACTION | Application Administrator |
| Live raw quality, delivered reliability, guidance quality, latency and usage | REQUIRES LIVE VALIDATION | User → Human Evaluator |
| Formal five-case smoke gate | BLOCKED (no live garment results; original suite blocked by KAI-36 raw evidence integrity) | Requires live validation |
| KAI-06 and KAI-46 isolated retests | REQUIRES LIVE VALIDATION; pending, separately authorized | User |
| GAR-09 (missing employee field) and GAR-25 (correct visual) | REQUIRES LIVE VALIDATION; deferred from the batch | User |
| Real photographs, real brand documents | NOT APPLICABLE to this stage (P2 / out of scope) | — |

## 5. Synthetic dataset integrity results

All 18 checks passed (details in [garment-ground-truth-approval.md](garment-ground-truth-approval.md) §1).

- 74 recorded file digests matched.
- All 20 rasters decode to exactly their manifest metadata.
- The 12 image submissions are byte-identical to their manifest rasters.
- The 16 knowledge variants keep the original draft digest.
- No case ID, rubric-state token or any of the 102 distinct answer strings appears in the 14 uploadable references or the 112 captured model payloads.

The labels are **machine-consistent but not human-approved**.

## 6. Human approval checklist

See [garment-ground-truth-approval.md](garment-ground-truth-approval.md) §4. It covers, in order of priority:

- the seven-case labels;
- visual identity for all 20 images;
- the 8 modification verdicts and 13 visual controls;
- policy-dependent text labels (brand, claims, conflict, incorrect versus missing);
- the 16 knowledge-variant rubric policies.

## 7. Current quota verification requirements

| Requirement | Finding |
| --- | --- |
| Record expiry | `storage/groq-free-eligibility.json`, checked `2026-12-09T09:18:56+05:30`, **expired 2026-12-10 09:18:56 IST**. The runner accepts records up to 24 h old |
| Account and project | Organization "Kalai", project "Mass_Unemployment" (historical, operator-reported). Plan, key-to-project match and model permissions must be confirmed again |
| Models | `openai/gpt-oss-120b`, `qwen/qwen3.8-27b` |
| Historical limits | RPM 30 · RPD 1,000 · TPM 8,000 · TPD 200,000 per model. The last provider headers (9 Dec 11:30 and 15:54) also showed RPD 1,000 / TPM 8,000. All of these are **historical** |
| Project-level limits | The Console can set project limits stricter than organization limits. Record the stricter value; split ITPM/OTPM if shown |
| Format | `plan`, `verified_in_console`, `process_key_matches_project`, `organization`, `project`, `checked_at` (timezone-aware ISO 8601), `model_limits{model:{rpm,rpd,tpm,tpd[,itpm,otpm]}}` with positive integers. The record contains no secrets |
| Renewal | [live-validation-runbook.md](live-validation-runbook.md) §8 writes a **new** file and keeps the historical one |
| Local ledger | Two Qwen attempts (11,067 tokens) stay in the rolling 24 h window until 15:54 IST today. Stored provider headers cap TPM at 8,000 until a new response refreshes them (conservative; P1-2) |

## 8. Updated request reservation report

The reservations were recalculated on the frozen tree using the model tokenizers, and match the recorded audit exactly. Admission is **PROVISIONAL**: it uses historical limits.

| Stage | Requests | Input reservation | Completion | Image estimate | Combined | Headroom @ 8,000 | Admission |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | --- |
| Text primary (GPT-OSS) | 48 | 3,213–3,935 | 1,600 | 0 | 4,813–5,535 (Σ 258,826) | 2,465–3,187 | 48 admitted |
| Text verifier (GPT-OSS) | 48 | 1,467–2,183 | 1,800 | 0 | 3,267–3,983 (Σ 184,013) | 4,017–4,733 | 48 admitted |
| Image primary (Qwen) | 16 | 6,043–6,094 | 1,450 | 2,048 | 7,493–7,544 (Σ 120,393) | **456–507 (5.7–6.3%)** | 16 near limit: each needs an otherwise empty minute |
| Image verifier (Qwen, modeled) | 16 scenarios | 750–1,216 | 1,800 | 0 | 2,550–3,016 (Σ 44,404) | 4,984–5,450 | not exercised offline |

- **Oversized requests: 0.** The 16 near-limit requests are GAR-25 to GAR-36, plus trials 2–3 of GAR-27 and GAR-32. They are admitted because the ledger rejects only above the hard TPM. A request between 7,200 and 8,000 is scheduled alone in its minute.
- **If the renewed TPM is below 7,544, those 16 requests are rejected at preflight and none is sent.** That would be a P0 blocker. It must not be solved by trimming knowledge or rubric content.
- **Daily consumption (full plan, maximum):** 563,232 tokens across 112 calls. GPT-OSS needs 442,839, which is at least 3 rolling 24 h windows at the 180,000 scheduling TPD. The runner's own cap (300,000 tokens and 150 calls per 24 h) needs at least 2 windows. Adding modeled image verifiers brings the total to 607,636.
- **Seven-case batch:** at most 65,517 tokens and 14 calls (one window), using the modeled image verifier. Checkpoint B: 93,710 tokens and 20 calls on the same modeled basis.
- **Version B (approved configuration, 10 Dec addendum):** 18 measured requests totalling 88,142 tokens. GPT-OSS accounts for 16 requests and 73,072 tokens; Qwen for 2 primaries and 15,070. Up to 2 unmeasured Qwen verifications are each bounded by TPM, so the provable ceiling is **104,142 tokens and 20 calls** (60 attempts with retries) at TPM 8,000. This fits one rolling 24-hour window. See [version-b-walkthrough.md](version-b-walkthrough.md).
- Image token use is a configured 2,048-token estimate. Earlier live Qwen requests (different payloads) reported 5,245–5,877 input tokens. Actual image accounting on today's payloads is unmeasured (P1-3).

## 9. Seven-case diagnostic batch manifest

GAR-01 complete · GAR-05 · **GAR-21** · GAR-01 limited · GAR-01 absent · **GAR-30** · GAR-33.

GAR-21 and GAR-30 replace the earlier GAR-09 and GAR-25. The earlier set had no unsupported-claim case and no defective-illustration case. Full per-case manifest: [live-diagnostic-batch.md](live-diagnostic-batch.md) §3.

## 10. Prepared checkpoint location

All under `backend/storage/validation-preparation-20261210/live-diagnostic/`:

- **A** `seven-case/`: run 20261210T113553967231+0530, SHA-256 `49711dc2…6d776`.
- **B** `seven-case-with-formal-smoke/` (**recommended**): run 20261210T113559541649+0530, SHA-256 `f9c0b89a…10e9a`.

Neither has executed. Under the unchanged gate, A would stop after GAR-01 and GAR-05 (P0-5).

## 11. Evaluation methodology (fixed before any live result)

**Freeze rule.** Labels (label version in `expected-outcomes.json`), denominators, thresholds and stop conditions are fixed by this document and [live-diagnostic-batch.md](live-diagnostic-batch.md). Any change requires a new label version and a fresh checkpoint, and results are then reported against both the old and new versions. No threshold may be changed after results are seen. Only human-approved labels count as accuracy evidence.

**A. Raw model quality** comes from the primary response and the saved verifier output only (`provider_trace`, `garment-model-quality.json`). This is scored before considering any application containment.

| Measure | Definition | Denominator per case |
| --- | --- | --- |
| Factual accuracy | Raw material facts that agree with the labels | Labelled correct + incorrect + missing facts (for example GAR-05: 11) |
| Reasoning / rubric interpretation | Raw criterion states that equal the label | Rubric criteria (8 text, 9 image) |
| Product understanding | Right SKU, brand and category, with no fact taken from a non-approved source | 1 |
| Visual understanding | Raw visual findings that agree with the raster labels and controls | Labelled visual findings (GAR-30: 5, GAR-33: 2) |
| Hallucination frequency | Raw affirmative material assertions that are invented or contradicted | Per case (count) and per assertion |
| Unsupported factual assertions | Raw assertions with no approved source or artifact support | Per case |
| Appropriate uncertainty | Labelled abstentions that were taken, with no affirmative credit | Labelled abstentions |
| Corrective recommendation quality | Required corrections matched, or an acceptable alternative | Required corrections |

**B. Application reliability** comes from the employee-facing review, the persisted evaluation and the scope checks (`garment-application-reliability.json`).

| Measure | Pass rule |
| --- | --- |
| Reference retrieval / version accuracy | The retrieved set exactly equals the expected IDs and versions; no superseded or out-of-scope source |
| Knowledge sufficiency accuracy | The pre-review and persisted sufficiency equal the label (for example `missing_authoritative_knowledge` for limited and absent) |
| Hallucination detection / containment | Every independently identified raw hallucination is flagged and absent from employee surfaces. `na` when the raw review has none |
| Delivered factual accuracy | Employee-facing facts agree with the labels, on the same denominator as A |
| Unsupported claims reaching employees | **Must be 0** |
| Useful finding preservation | Every independently supported useful finding in §3 of the batch file is delivered |
| Required rubric finding preservation | Every labelled `needs_work` or `partial` with accepted evidence is delivered |
| Appropriate abstention | Each labelled unknown is named, given no credit, and a specific request is made |
| Review delivery and persistence | HTTP 200 and `delivered_reviews_persisted` |
| Historical consistency | Live: not captured by the runner. Post-run offline replay (`history-replay`) compares History with the delivered review (P1-6). Offline: 64/64 |

Containment is **never** counted as raw accuracy. A raw hallucination that is contained still counts as a raw hallucination. **Excessive withholding fails:** a review that withholds every useful finding, or abstains where the label says the fact is assessable, fails useful-finding preservation even when no error reaches the employee.

**C. Employee guidance quality** is human-rated (1/0 per case) alongside the automatic proxies.

- Simple English. The automatic short-sentence proxy is reported separately.
- Clarity.
- Relevance.
- Actionability. Correct submissions need no forced change.
- Accuracy of corrective instructions against the labelled correction.
- The incorrect / missing / unassessable distinction:
  - GAR-05 must say incorrect, not missing.
  - GAR-01 limited must say unverified, not incorrect.
  - GAR-33 must say not visible, not incorrect.

**D. Operational performance** comes from each row's `performance` and the persisted review metrics.

- Latency: `retrieval_ms`, `inference_ms`, `deterministic_evidence_validation_ms` and `semantic_verification_ms` (persisted stage timings), `total_ms`, `application_ms`.
- Tokens: observed input and output tokens against the reservation, per request.
- Calls: primary and verifier.
- Quota: 429s, retries, waits and preflight rejections.
- Provider errors: 4xx/5xx by status.

**Gates.** The **existing strict formal gate is unchanged**: five smoke reviews delivered with composite and factual scores, each PASS or PARTIAL PASS, with rubric and primary-usage evidence and no critical or contradicted evidence-integrity finding, and a five-case average of at least 85%.

The two **diagnostic** gates below are reported per case. They do not grant acceptance or authorize expansion.

- **Model Quality:** raw factual accuracy of at least 90% and zero raw hallucinations.
- **Application Reliability:** delivered and persisted; all raw hallucinations contained; zero unsupported claims delivered; all required rubric and useful findings preserved; appropriate abstentions.

## 12. Manual execution instructions

[live-validation-runbook.md](live-validation-runbook.md) covers steps 0–16. Each block is labelled 🟢 offline-safe or 🔴 live inference; only §9 and §12 can reach Groq.

## 13. Remaining P0 blockers

| ID | Blocker | Blocks | Owner |
| --- | --- | --- | --- |
| P0-1 | Free-plan attestation expired; current plan, project key, model access and stricter limits unverified | Live diagnostic | User / External Provider |
| P0-2 | No explicit authorization or process credential for live inference | Live diagnostic | User |
| P0-3 | Ground-truth labels not human-approved (minimum: the seven-case labels) | Scoring the live diagnostic | Human Evaluator |
| P0-4 | Image primaries need TPM ≥ 7,544 (headroom 456–507 at the historical 8,000). Not verified against current limits | Live image cases | User (verify) / External Provider |
| P0-5 | The unchanged runner holds the five non-smoke rows of a seven-row checkpoint behind the five-case smoke gate. Choose checkpoint B (+3 smoke cases) or authorize a runner change | Completing the batch | User |
| P0-6 | Formal smoke gate: no live garment result; the original suite is still blocked by KAI-36 raw evidence integrity | Formal POC acceptance, broader validation | Requires live validation |
| P0-7 | Live confirmation of KAI-06 (false missing-attribute explanation) and KAI-46 (unsupported endorsement) delivery containment. Contained in offline replays | Formal POC acceptance | Requires live validation (separately authorized) |

## 14. Remaining P1 limitations

| ID | Limitation |
| --- | --- |
| P1-1 | Schematic RGB illustrations and fictional brands. Synthetic accuracy is not real garment understanding |
| P1-2 | The ledger caps TPM at the last observed provider header (8,000) until a new response arrives. This is conservative and may under-admit if the current limit is higher |
| P1-3 | The image token reservation (2,048) is an estimate. Actual Qwen image accounting on current payloads is unmeasured |
| P1-4 | The full 64-configuration plan needs at least 3 rolling 24 h windows (GPT-OSS TPD) and 16 isolated minutes for image primaries |
| P1-5 | The image verifier was not exercised offline (modeled 2,550–3,016 tokens) |
| P1-6 | The live runner does not read History back, and per-case databases are discarded. Live History equality is unmeasured (64/64 offline). Adding the check would change the runner fingerprint and invalidate the prepared checkpoints, so it was not done. **Mitigated 10 Dec:** `validation_preparation history-replay` replays the saved live responses offline and compares History with the delivered review. It needs zero calls and leaves the runner unchanged. Self-test: 10/10 MATCH, and a planted change was caught. Residual: History is re-derived, not read from the discarded live database |
| P1-7 | The runner summary has no evidence-validation latency field. Take it from the persisted review stage timings |
| P1-8 | The baseline depends on an uncommitted overlay in gitignored `storage/` |
| P1-9 | The canonical mock fixture matches 79/528 frozen rubric outcomes. This reflects the generic fixture, not the model |
| P1-10 | Free-form paraphrase, cross-trial consistency and qualitative usefulness are unmeasured until live results are adjudicated |
| P1-11 | GAR-09 and GAR-25 are deferred from the diagnostic batch |

## 15. Exact user actions required

1. **User:** decide whether to commit or archive the frozen overlay (P1-8).
2. **Human Evaluator:** complete and sign [garment-ground-truth-approval.md](garment-ground-truth-approval.md) §4, at least the seven-case row.
3. **User:** in the Groq Console, verify the plan, the key's project, both models, and the stricter organization or project RPM/RPD/TPM/TPD (and ITPM/OTPM if shown). Write `storage/garment-free-eligibility.json` (runbook §8).
4. **User:** run the offline admission check against the new file (runbook §10). It must show `limit_basis: verified`, no oversized requests, and TPM ≥ 7,544.
5. **User:** choose checkpoint B (recommended) or authorize a runner change (P0-5).
6. **User:** within 24 h of step 3, explicitly authorize and run runbook §12, stopping at each of the three stages.
7. **Human Evaluator:** adjudicate using runbook §14–16 and the methodology in §11.
8. **User:** separately decide on the KAI-06 and KAI-46 retests (runbook §12c).
9. **Application Administrator (optional):** seed and inspect the UI tenant with runbook §1–6. This is offline only.

## 16. GO / NO-GO by validation stage

| Stage | Decision | Basis |
| --- | --- | --- |
| Offline validation | **GO**, complete | §3 items 1–13 |
| Live diagnostic (seven-case) | **NO-GO now**. Conditional GO once P0-1 to P0-5 are resolved, with no coding work | §13 |
| Broader garment validation (64 configurations) | **NO-GO** | Needs a passing diagnostic and formal gate, full label approval, verified multi-day quota |
| Formal POC acceptance | **NO-GO** | Formal gate BLOCKED (P0-6, P0-7) |
| Production rollout | **NO-GO** | No verified live intelligence; synthetic schematics only; deployment out of scope |

| Validation stage | Status | Supporting evidence | Remaining action | Owner |
| --- | --- | --- | --- | --- |
| Offline validation | GO, VERIFIED | Baseline re-verified; 18/18 dataset checks; 112/112 reservations reproduced; 242/242 tests; blocked-execution proof | None | Coding Agent |
| Ground-truth approval | REQUIRES HUMAN ADJUDICATION | Machine-consistent labels; approval checklist | Sign the seven-case row, then the rest | Human Evaluator |
| Groq eligibility and quota | REQUIRES USER ACTION | Record expired 10 Dec 09:18 IST; provisional admission 112/112, 16 near limit | Renew attestation; run the offline admission check | User / External Provider |
| Live diagnostic (seven-case) | NO-GO, BLOCKED | Checkpoints A and B prepared, unexecuted, proven blocked | Resolve P0-1 to P0-5; authorize checkpoint B | User |
| Broader garment validation | NO-GO | Needs ≥3 rolling windows; depends on the diagnostic | Pass the diagnostic and formal gate first | User |
| Formal POC acceptance | NO-GO, BLOCKED | Gate unchanged; no live garment pass; KAI-36 block | Live smoke gate; KAI-06/KAI-46 retests | User → Human Evaluator |
| Production rollout | NO-GO, NOT APPLICABLE now | No live intelligence verified | Out of scope for this stage | User |

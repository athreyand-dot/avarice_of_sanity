# Kalai live validation execution report

**Blocked before dispatch.** Preflight continued `authorized-20261221-v3` and verified the sealed candidate. The verifier and integrated smoke used **0 live requests, 0 input tokens, and 0 completion tokens**. No authenticated Models request was made. Formal smoke is **not accepted**. The [operator handoff](chatgpt-live-validation-handoff.md) consolidates the missing records and the commands for the authorized workflow.

## Candidate and evidence integrity

| Verified artifact | SHA-256 |
| --- | --- |
| Candidate manifest, 402 source files | `0d2977bef7d2fb8ae155f8b5e4ffef043a483d408373f47bb97ea8bda76c7082` |
| Candidate protected baseline, 119 inputs | `9cf4944a5e954ede1ad6848eaacbb11ffc676848d7e1bf82fceb3a557ef0c3c8` |
| Evaluator v7 | `f94097b91207fb03e5a8ef03dee9ee6e362007bc45b92a81025bbccf6c749972` |
| Exact source patch from the prior offline candidate | `223ebb2e39b3610a24344073a2f3e59f8b57826656cdc36a381e8bf9e7581706` |
| Historical protected baseline still enforced by the executable | `70c04054e10aaa05f8bb8dc065743316ef97c287b732a6cf6b32d7332e8465cd` |
| Verifier fixture approval | `1929c4a435e3383d275c2784ab4024d047f3547d34e957145bc72812eab28e03` |
| Frozen proposal manifest | `fa2e448085edac9b530872b0567f154f906cc50c7418413256aa9596f614b296` |
| Local transport snapshot | `221c71f8ca6c53a9d34f0cf235e64890295cbd8c134197f1cd2346119d4451f6` |
| Shared quota ledger | `1b6c326238f52b0a9b9bff4be5f7cc8502fe741ec4827ed66bb23d920c025065` |
| This preflight record | `2c658298bc447c5a434e18f6936a350101a45697840e7188b2e5ed5a59c9cdcf` |
| This execution state | `dece3c6494aebe4928318e88482f139fedad3dcafe116950f67604905b625ba0` |

The source and protected inventories, 10 qualification tools, 20 evidence files, 12 frozen request bodies, adapter implementation hashes, and both canonical template copies matched. Historical checks matched 80 closure artifacts, 374 earlier artifacts, 100 archived scoring and checkpoint artifacts, seven separately pinned checkpoints, and all three files from stopped verifier v1. V1 remains stopped after one historical dispatch and one unauthorized citation. Its remaining nine slots are unexecuted. Its state digest is `6458bcb9185c4ccab017d212ec9fee37d092bdd8c9ad14b9e8927edc76d1abd0`. [Full preflight evidence and exact per-file pins](../storage/autonomous-validation/live-execution-from-authorized-20261221-v3/preflight-evidence.json) · [Persistent execution state](../storage/autonomous-validation/live-execution-from-authorized-20261221-v3/run-state.json)

The sealed candidate matched its own inventory. The installed observation adapter's read-only `inspect` refused it with `protected_input_fingerprint_mismatch` because the executable still compares against the historical baseline. The observation fixture and first-slot pins are unset. The fixture approval covers the frozen bodies. A candidate-bound executable release and the one-time first-slot authorization still require owner approval. [Observation adapter](../scripts/review_eval/verifier_ab_v2_observation.py) · [Historical source guard](../scripts/review_eval/verifier_ab_v2_live.py)

## Account and authorization preflight

The process had no `GROQ_API_KEY`. The four local Free-plan records failed the runner's eligibility check. The expected authorization and enrollment locations yielded no approved first-slot record, confirmed reviewer identity or key, confirmed distinct continuation identity or key, or integrated release or run authorization. The canonical files are unsigned templates. Current Free status, exact project model permissions, limits, provider headroom and key-to-project binding remain unverified. [Discovery and record digests](../storage/autonomous-validation/live-execution-from-authorized-20261221-v3/preflight-evidence.json)

The shared ledger was opened read-only. At `2026-12-21 15:15:06 UTC`, it recorded zero requests and zero tokens in the prior 24 hours across all models and for the exact model, and zero for that model in the prior minute. Internal rolling ceilings are 150 requests and 300,000 tokens with a 10% scheduling buffer applied where the quota policy specifies it. The latest saved provider rate state was dated `2026-12-14 08:18:37 UTC`. Live account admission remains pending. [Quota evidence](../storage/autonomous-validation/live-execution-from-authorized-20261221-v3/preflight-evidence.json)

Groq's public Free-plan table lists `openai/gpt-oss-120b` at 10 RPM, 100 RPD, 8,000 TPM and 200,000 TPD. The public model card lists a 131,072-token context window and 65,536 maximum output tokens. Account-specific availability, stricter organization or project limits, split minute limits, and daily balances require Console evidence. [Groq rate limits](https://console.groq.com/docs/rate-limits) · [Groq project settings](https://console.groq.com/docs/projects) · [GPT OSS 120B model card](https://console.groq.com/docs/model/openai/gpt-oss-120b)

## First slot and factorial assessment

`verifier-ab-v2-proposal-1` starts with GAR-05 D, SHA-256 `7d28a1217e596932fc078a324ea4a833120bad9f62a971da1fd978146bf7e76c`. The reservation is 4,453 tokens, including 2,653 input and 1,800 completion. Admit all 12 requests and 53,072 tokens before the first send. The maximum per request is 4,596 total and 2,796 input. The completion target is 1,440. The separate continuation covers exactly 11 requests and 48,619 reserved tokens. The design permits zero retries, fallbacks, or additional inference probes.

**Slot 1 is unexecuted.** There is no provider envelope, response, completion reason, fingerprint, citation result, latency, or signed finding review. The prepared review basis is the frozen GAR-05 adjudication, including the false `100% Polyester` match and the authorized `100% Cotton` evidence. [Frozen findings, locators and exact excerpts](../storage/validation-preparation-20261210/verifier-ab-v2/proposed-v2/GAR-05-original-seeded/adjudication.json)

| Arm | Reasoning | Reference presentation | Completed and independently reviewed |
| --- | --- | --- | ---: |
| A | Default | Existing scope fields | 0 / 3 |
| B | Low | Existing scope fields | 0 / 3 |
| C | Default | Authorized locator tuples | 0 / 3 |
| D | Low | Authorized locator tuples | 0 / 3 |

Completion reliability, finding coverage, incorrect-claim rejection, unauthorized or fabricated evidence, full-proposition correctness, retention of correct findings, unnecessary abstention, reasoning and visible tokens, completion headroom, latency, and actual versus reserved usage all remain unmeasured. There is no factorial comparison or configuration recommendation. [Frozen slot order](../storage/validation-preparation-20261210/verifier-ab-v2/proposed-v2/plan.json) · [Signed-evidence assessment tool](../storage/autonomous-validation/authorized-20261221-v3/assess_observed_verifier.py)

## Integrated primary cap and formal smoke

**1,600 is the cap in the sealed integrated plan. Live cap approval is pending.** The default strict primary and the integrated wire adapter both specify 1,600. The historical runner's 2,800-token override applies only when the GAR-01 completion candidate is enabled for original GAR-01, smoke trial 1. The historical checkpoints use that override for GAR-01. The integrated adapter rejects a wire body with a different cap. [Strict primary defaults](../app/ai_provider.py:75) · [Historical override](../scripts/ai_review_eval.py:393) · [Integrated wire policy](../scripts/review_eval/integrated_candidate.py:11)

At 1,600, two historical strict requests with matching recorded request metadata had different results. One stopped successfully at 1,261 completion tokens. The other returned HTTP 400 `json_validate_failed` with an empty failed generation and no usage or finish reason. The cause of that error remains undetermined. At 2,800, three archived GAR-01 primaries completed with `stop` using 2,222, 1,554 and 1,684 completion tokens. The corresponding case scores were 58.2142, 78.1666 and 72.5 on their historical evaluator and delivery paths. The later 72.5 run's verifier stopped at its 1,800-token cap. These are historical capacity and reliability observations. Current GAR-01 qualification remains open. [Historical provider issue draft](../storage/validation-preparation-20261210/completion-budget-v1/groq-issue-report.md) · [Historical checkpoint hashes and usage](../storage/autonomous-validation/live-execution-from-authorized-20261221-v3/preflight-evidence.json) · [Verifier cutoff record](verifier-capacity-plan.md)

| Owner decision | Effect on authorization |
| --- | --- |
| Keep 1,600 for GAR-01–05 | Retain the five primary body digests and the 28,650-token primary reservation from the sealed plan, subject to live release verification. GAR-01 must qualify in its one attempt within that cap, despite two archived completions having used more. |
| Approve the historical 2,800 scope for original GAR-01 only | Keep 1,600 for GAR-02–05. This requires a separately authorized, resealed integrated release and a new GAR-01 body digest. With the same inputs the five-primary reservation becomes 29,850, an increase of 1,200. Calculate the live semantic envelope after verifier selection in either case. |

**Integrated qualification is blocked, with 0 of 5 qualifying cases and no aggregate score or measured contradiction count.** Current CLI guards require offline operation for v7 and the one-attempt journal. The integrated policy is wired to mock transport. A separately approved live entry point must bind the chosen cap, strict primary, qualified verifier, v7, exact primary hashes, permitted dynamic semantic requests, and the live token ceiling. The existing mock estimate is ten requests and 49,840 reserved tokens. The live ceiling is undetermined. Formal acceptance requires a qualifying GAR-01, five qualifying original cases, aggregate score of at least 85, and zero evidence-integrity contradictions. [CLI guard](../scripts/ai_review_eval.py:652) · [Mock transport entry point](../scripts/ai_review_eval.py:874) · [Per-case reservation and body hashes](../storage/autonomous-validation/authorized-20261221-v3/integrated-admission-plan.json)

## Remaining P0/P1 work

| Open area | Disposition |
| --- | --- |
| Strict-primary completion and JSON reliability | Historical failures remain relevant. Cap decision and qualifying live GAR-01 evidence are pending. |
| Verifier completion and evidence scope | Historical cutoff and unauthorized-citation failures are preserved. Current qualified capacity, scope, and signed semantic evidence are pending. |
| Formal one-attempt dispatch and v7 polarity | Scoped offline qualification is accepted. Live release, independent ambiguous-polarity review, and formal qualification remain pending. |
| Addendum A and usefulness | Synthetic reviewer packet ready. Independent judgments, binding adjudicator, and representative company-data scope are pending. |
| GAR-30 historical raster custody | Exact replay is blocked by the unavailable historical bytes. Record-owner and release-owner decisions are pending. |

The Phase 5.5 synthetic contract and PostgreSQL development qualification were carried forward from the accepted baseline. This preflight used integrity checks and a read-only quota snapshot. It created a separate execution record to preserve the original v3 evidence. [Accepted baseline](authorized-validation-progress.md) · [Actions and reviewer packet](chatgpt-live-validation-handoff.md)

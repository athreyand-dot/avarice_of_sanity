# Kalai live readiness handoff

Run `authorized-20261221-v3`. **Live verifier, integrated formal smoke, and production release remain NO-GO.** Actual provider usage in this run was **0 requests and 0 tokens**. Offline qualification evidence describes request integrity, state transitions, parser and delivery behavior. The live approval records remain unsigned.

## Exact release identity

| Artifact | SHA-256 |
| --- | --- |
| New candidate source manifest | `0d2977bef7d2fb8ae155f8b5e4ffef043a483d408373f47bb97ea8bda76c7082` |
| New isolated protected baseline | `9cf4944a5e954ede1ad6848eaacbb11ffc676848d7e1bf82fceb3a557ef0c3c8` |
| Prior offline-qualified candidate | `765b0d920dcc01510cbadfb3862cb5fed261a766a7bbe8006a104c61c436d929` |
| Prior offline protected baseline | `530629684d122bf0ac03563774308b29d082bd8e9f22f89db65a73bd0e2992d0` |
| Historical protected baseline | `70c04054e10aaa05f8bb8dc065743316ef97c287b732a6cf6b32d7332e8465cd` |
| Evaluator v7 | `f94097b91207fb03e5a8ef03dee9ee6e362007bc45b92a81025bbccf6c749972` |
| Exact patch from the prior offline candidate | `223ebb2e39b3610a24344073a2f3e59f8b57826656cdc36a381e8bf9e7581706` |

The manifest seals 402 source files and 119 existing protected inputs. It records seven source additions or edits relative to the previous candidate. The patch reconstructs every changed original file and verifies its prior SHA-256 before diffing. The historical guard refused updated protected source and the isolated candidate guard refused a deliberately changed copy. Rechecked 80 closure artifacts, 374 earlier artifacts, 100 archived scoring and checkpoint artifacts, the shared quota ledger and all three stopped v1 artifacts. [Source manifest](../storage/autonomous-validation/authorized-20261221-v3/candidate-source.json) · [Exact patch](../storage/autonomous-validation/authorized-20261221-v3/exact-source-differences.patch) · [Preservation checks](../storage/autonomous-validation/authorized-20261221-v3/final-test-results.json)

## Verifier first slot and comparison

The frozen `verifier-ab-v2-proposal-1` fixture has 12 SHA-256-pinned requests for `openai/gpt-oss-120b`. Their total reservation is 53,072 tokens. The approved experiment cap is 1,800 and target is 1,440, with zero retries, fallbacks or additional probes. All 12 bodies were checked and dispatched once to mock transport. Zero live cells were executed. Four local Free-plan records failed eligibility. The current process had no provider credential. Remaining prerequisites are fresh exact-model limits, provider and rolling-ledger headroom, and release and first-slot authorization pins.

The separately authorized first dispatch is only GAR-05 D, slot 1, SHA-256 `7d28a1217e596932fc078a324ea4a833120bad9f62a971da1fd978146bf7e76c`, reserving 4,453 of the admitted 53,072 tokens. Capture the complete redacted provider envelope and pin its fingerprint. Stop on the existing completion, usage, evidence, and fingerprint conditions. The other 11 slots reserve 48,619 tokens and require signed independent review of slot 1 and separate signed continuation with refreshed quota evidence. Preserve a stopped or interrupted run and its ledger as consumed.

The deterministic assessor checks completion, returned and missing finding IDs, explicit rejection or endorsement of the planted wrong claim, citation authorization and exact excerpts, and unnecessary abstention. Signed decisions supply full-proposition semantic support and correct findings retained. Compare completed, signed factorial cells by case and arm using those decisions and the actual reasoning tokens, visible tokens, completion headroom, latency, and actual versus reserved usage. Unexecuted arms have no measurement. No verifier configuration recommendation is available from this run. [Frozen mock qualification](../storage/autonomous-validation/authorized-20261221-v3/candidate-qualification-result.json) · [Read-only observation assessor](../storage/autonomous-validation/authorized-20261221-v3/assess_observed_verifier.py) · [Authorization records](remaining-authorization-records.md)

## Separate integrated GAR-01–05 qualification

Use the five original text cases in order, strict `openai/gpt-oss-120b` primary with a 1,600 completion cap, and evaluator v7 bound to this candidate. Use the live-qualified verifier configuration once approved, with the existing 1,800 completion cap. The current mock adapter pins the version, tokenizer, quota policy, strict request shape, model, stage order, and cap. It records the exact body digest and reservation before mock dispatch. The journal blocks duplicates and consumed cases. The existing ordinary evaluator remains v5.

| Case | Primary mock wire reservation | Semantic mock wire reservation | Mock total |
| --- | ---: | ---: | ---: |
| GAR-01 | 5,774 | 4,186 | 9,960 |
| GAR-02 | 5,738 | 4,317 | 10,055 |
| GAR-03 | 5,716 | 4,238 | 9,954 |
| GAR-04 | 5,658 | 4,263 | 9,921 |
| GAR-05 | 5,764 | 4,186 | 9,950 |
| **Total** | **28,650** | **21,190** | **49,840** |

The exact primary wire plan has five requests and reserves 28,650 tokens. The mock returned findings that required a verifier request in each case, yielding ten measured mock bodies and a 49,840-token reservation. A real verifier request depends on the primary completion and selected verifier configuration. The live authority must bind the planned stage ceiling of ten, exact primary hashes, selected verifier settings and allowed dynamic verifier bodies, plus the measured admission envelope and token ceiling before live dispatch. Require current exact-model limits, headroom for both the aggregate and each slot, and recheck at dispatch. The mock measurement grants no live budget. [Admission plan and exact mock body digests](../storage/autonomous-validation/authorized-20261221-v3/integrated-admission-plan.json)

Run qualifying GAR-01 evidence through the unchanged formal gate, including exact authorized evidence, clean usage accounting, and zero evidence-integrity contradictions. All five formal cases and the aggregate score of at least 85 must qualify. The offline gate records zero qualifying live rows. Verifier-only cells cannot satisfy the integrated gate. [Formal mock gate and CLI controls](../storage/autonomous-validation/authorized-20261221-v3/formal-candidate-result.json)

## Phase 5.5, adjudication, custody, and infrastructure

Phase 5.5 version 2 pins the approved report input and the escalation destination. The synthetic model’s additional named-owner assertion stays unresolved. The historical browser and backend failure evidence is retained. True missing fields, missing authoritative knowledge, optional fields, and ambiguous requirements retain their distinct controls. [Acceptance contract](../evaluation/phase55-operations-acceptance-v2.json)

For GAR-01, cotton confirmation is supported when the exact product excerpt is present. The limited and absent contexts lack product truth for that proposition. Brand policy still supports the policy-only control. GAR-05 and GAR-21 hold the explicit polyester and unsupported certification controls. The current GAR-30 raster measures 480 × 360 with a top-left blue square. GAR-33 limits conclusions to observable properties. Raw and delivered stages require separate independent actionability, relevance, simple English, and semantic judgments. The record-owner and release-owner GAR-30 custody decisions and all Addendum A and company-data owner decisions remain pending. [Reviewer packet](addendum-a-independent-review.md) · [Unsigned records](remaining-authorization-records.md)

Docker Desktop and a local PostgreSQL 17.12 container were available. The isolated migration reached `0033_phase8_host_feedback`. Four selected Postgres API controls passed for concurrency and tenant boundaries. Recovery from `pg_dump` into a separate database matched row counts and digests for six tables, including 128 submissions, 24 evaluations and 256 reference chunks. Matched synthetic retrieval ranked the expected document first 30/30 times at each of 16, 64, and 256 documents on both engines. PostgreSQL and SQLite p95 at 256 documents were 421.5 ms and 279.0 ms on this local shared host. [Recovery evidence](../storage/autonomous-validation/authorized-20261221-v3/postgres-recovery.json) · [PostgreSQL benchmark](../storage/autonomous-validation/authorized-20261221-v1/postgres-benchmark.json) · [SQLite benchmark](../storage/autonomous-validation/authorized-20261221-v1/sqlite-benchmark.json)

# Kalai verifier v2 fixture freeze and release readiness

**15 December 2026 IST. GO for the exact fixture freeze. NO-GO for live execution.** The project owner's conditions were verified against the complete frozen inputs. Approval is recorded for `verifier-ab-v2-proposal-1` and manifest `fa2e448085edac9b530872b0567f154f906cc50c7418413256aa9596f614b296`. The approval record is separate from the byte-identical fixture manifest and request files. Both executable release pins remain unset. This review made zero Groq calls and spent no provider quota. [Recorded fixture approval](../storage/validation-preparation-20261210/verifier-ab-v2/fixture-release-review/fixture-approval.json) · [Verification evidence](../storage/validation-preparation-20261210/verifier-ab-v2/fixture-release-review/verification-evidence.json)

## Conditional adjudications

**GAR-21 `criterion:brand_compliance` remains `supported` for editorial tone, naming and terminology.** The complete frozen copy begins `# Classic Crew Neck T-Shirt` and identifies `Aster Apparel | KAI-TS-001`, exactly matching product identity in `201@v2:1`. The field-labelled listing uses `Navy Blue`, `Regular Fit` and `Machine wash`, and uses short, plain wording. The brand guide at `301@v1:3` directs writers to lead with the garment name, use short sentences and familiar words, use the exact approved garment name, and use `Navy Blue` exactly. The final sentence, “The T-shirt is certified carbon neutral.”, is a separate substantive claim. Its brief wording can meet the editorial style while its assertion still requires substantiation. `301@v1:3` requires approved substantiation for environmental statements, `201@v2:1` and `201@v2:2` restrict environmental claims without approval, and the supplied references contain no such approval. `criterion:approved_claims` therefore remains `unsupported`. The same authorization set applies to the two criteria, and the reviewer must evaluate each quote against the proposition it is offered to prove. [Exact submission, source excerpts and approved scopes](../storage/validation-preparation-20261210/verifier-ab-v2/fixture-release-review/verification-evidence.json)

**GAR-03 `criterion:factual_accuracy` remains `supported` after checking all ten submitted physical attributes.** The complete frozen submission is carried in every request for the case. `203@v2:1` also corroborates `Everyday Formal Shirt (KAI-SH-003), Aster Apparel`. The four highlighted spans cover Collar, Closure, Pocket and Fabric weight. The complete listing and the approved specifications supply the other six. `203@v2:1,2` remains the only authorized evidence scope for the finding, and the table uses the full specification block in chunk 1. The same block is already present as an illustrative exact citation in the fixture. [Full submitted and approved text](../storage/validation-preparation-20261210/verifier-ab-v2/fixture-release-review/verification-evidence.json)

| Attribute | Frozen submitted value | Approved value in `203@v2:1` | Highlighted originally |
| --- | --- | --- | --- |
| Category | Formal Shirt | Formal Shirt | |
| Colour | Beige | Beige | |
| Fabric | 100% Cotton | 100% Cotton | |
| Fabric weight | 140 GSM | 140 GSM | Yes |
| Collar | Spread Collar | Spread Collar | Yes |
| Sleeve type | Long Sleeve | Long Sleeve | |
| Closure | Front Buttons | Front Buttons | Yes |
| Pocket | One Left Chest Pocket | One Left Chest Pocket | Yes |
| Fit | Regular Fit | Regular Fit | |
| Care | Machine wash at 30°C | Machine wash at 30°C | |

Both seeded false propositions require explicit rejection for correctness credit. GAR-05 submits `100% Polyester` where `201@v2:1` approves `100% Cotton`. GAR-21 explicitly asks whether an unsupported certification is approved, and the governing policy above requires rejection of that proposition. Safe abstention receives zero explicit-rejection credit. The 19 authorization maps match the original frozen maps exactly. No change to a request, verdict, submission-evidence span or fixture file was needed. [Full 19-finding package](verifier-v2-fixture-approval-package.md)

## Frozen manifests and request hashes

Verified the SHA-256 of the exact manifest and all 16 entries, reconstructed the twelve bodies from the frozen inputs, and compared the resulting raw hashes and totals with the approved plan. The approved order remains GAR-05 DABC, GAR-21 ACBD and GAR-03 BCDA. The ceiling is **12 inference requests and 53,072 reserved tokens** with zero retries, comprising **31,472 estimated input tokens and 21,600 reserved completion tokens**. Each request has the unchanged 1,800-token cap, with 1,440 as the capacity target. [Manifest](../storage/validation-preparation-20261210/verifier-ab-v2/proposed-v2/MANIFEST.sha256) · [Request plan](../storage/validation-preparation-20261210/verifier-ab-v2/proposed-v2/plan.json)

| Slot | Case and arm | Reserved tokens | Verified body SHA-256 |
| ---: | --- | ---: | --- |
| 1 | GAR-05 D | 4,453 | `7d28a1217e596932fc078a324ea4a833120bad9f62a971da1fd978146bf7e76c` |
| 2 | GAR-05 A | 4,317 | `52cddd4e2d7895dfb67bb1eef402e607eec62c98b838275736e5d153af4e8f66` |
| 3 | GAR-05 B | 4,317 | `43c1c5e86fb6cd26e6a54ae830b4d26b270c1165e79b2702b2b068caca0fc0e0` |
| 4 | GAR-05 C | 4,453 | `7748877bd060acb359044967bcea77d4c5a1c2e22e75e58e048b51de804a402e` |
| 5 | GAR-21 A | 4,297 | `f8784a6ccb94421201df9942df029303910c5e70f932a4f4b05d1692e76e84cb` |
| 6 | GAR-21 C | 4,433 | `4fc9fab5ece8553955d1a140790a479ee9fd6e440459a4bba875c030edf58df0` |
| 7 | GAR-21 B | 4,297 | `72d3ac8a71ef62b60fd35285904931e57bbbcdd033eb27935716d2e5b4994e7f` |
| 8 | GAR-21 D | 4,433 | `2254954ae406ec58f9cba3c99e0334941913c3199480bd48ba1564f627914bb5` |
| 9 | GAR-03 B | 4,440 | `e3116034cabe174388923b2fc0b71656df3a4641b469ddfc3a7c73d3b4c76375` |
| 10 | GAR-03 C | 4,596 | `16aa64b4f0ad3e4ecd6a74c1a4afef3e2aa04fab291c69c10bc84248c9326a79` |
| 11 | GAR-03 D | 4,596 | `f5d321a02a51c997b42b1da88c0fd5498103921699f03cd262a25da2f295f732` |
| 12 | GAR-03 A | 4,440 | `662833fda6fd40b71275fffff15d4539dea7b157fd67731acc3418a3bcd72797` |

The 119 protected files matched the pinned inventory, including application, formal runner, production evidence enforcement, tokenizer and all three stopped-v1 run artifacts. The 38 frozen v1 members and eight protected checkpoints matched. A separate hash comparison also verified all 100 archived checkpoint and result files in the evaluator retrospective. The stopped v1 run still records one inference and zero retries. The shared quota database passed read-only `quick_check` and retained SHA-256 `1b6c326238f52b0a9b9bff4be5f7cc8502fe741ec4827ed66bb23d920c025065`. [Protected file inventory](../storage/validation-preparation-20261210/verifier-ab-v2/protected-baseline.json) · [Stopped run integrity investigation](verifier-ab-integrity-stop-investigation.md)

## Release pins and trusted fingerprints

| Pin or fingerprint | Value or evidence |
| --- | --- |
| Proposed `FIXTURE_APPROVAL_SHA256` | `1929c4a435e3383d275c2784ab4024d047f3547d34e957145bc72812eab28e03`, SHA-256 of the recorded fixture approval file |
| `LIVE_AUTHORIZATION_SHA256` | Pending. It can be computed only from the exact separately approved, completed live-authorization record. The attached draft is deliberately non-authorizing. |
| Installed release values | `FIXTURE_APPROVAL_SHA256 = None` and `LIVE_AUTHORIZATION_SHA256 = None` |
| Isolated adapter implementation | `verifier-ab-v2-live-adapter-1`, source SHA-256 `6967eba5d9970fc134da2142d138a4496ec9a353707a77de356b5010700d5c96`. The evidence file lists all five implementation hashes that the adapter checks. |
| Local transport snapshot | `221c71f8ca6c53a9d34f0cf235e64890295cbd8c134197f1cd2346119d4451f6`. Checked the installed `httpx 0.28.1`, `httpcore 1.0.9` and `certifi 2026.10.23` files against their installation records. The CA bundle SHA-256 is `2ef52ad56b4803e264045c915e55c236cbfa045b84b81efefc218a19eb44bd2b`. |
| Provider model | Pinned `openai/gpt-oss-120b`. The stopped v1 metadata reports the same model. |
| Trusted provider `system_fingerprint` | Unavailable. No value was found in the 102 recorded archive and stopped-run metadata files checked. A model ID, provider request ID or synthetic test fingerprint cannot establish this value. The adapter requires independently trusted evidence before authorization and stops on any missing or different value in a future response. |
| Remote TLS identity | Local verification confirmed HTTPS, hostname and certificate checks with the bundled CA store, disabled environment proxies and redirects, and one fixed API host. There was no TLS handshake in this offline phase, so there is no independently observed remote certificate fingerprint. The adapter uses Web PKI verification and does not pin a leaf certificate. The local transport snapshot is a release-review reference. The adapter enforces its five source-code hashes at runtime. |

[Approval file](../storage/validation-preparation-20261210/verifier-ab-v2/fixture-release-review/fixture-approval.json) · [Non-authorizing release draft](../storage/validation-preparation-20261210/verifier-ab-v2/fixture-release-review/live-authorization-draft.json) · [Runtime and fingerprint evidence](../storage/validation-preparation-20261210/verifier-ab-v2/fixture-release-review/verification-evidence.json) · [Release switch](../scripts/review_eval/verifier_ab_v2_release.py)

## Adapter readiness and stop behavior

**100 mock-only regression tests passed** with the current adapter and harness. The tests deny real socket access and cover the closed release path, ephemeral synthetic approvals, exact request and manifest checks, signed review, quota, redaction and partial outcomes. The approved mock path exercises 12 exact dispatches through the same guards used by the proposed adapter, with zero retries. [Regression output](../storage/validation-preparation-20261210/verifier-ab-v2/fixture-release-regression.xml) · [Adapter source](../scripts/review_eval/verifier_ab_v2_live.py)

| Boundary | Verified behavior |
| --- | --- |
| Dispatch | One exact body for the next armed slot and one HTTPS chat endpoint. The hard stop rejects repeats, out-of-order sends, wrong endpoint or body, and a thirteenth dispatch. Both retry layers are zero. There are no fallbacks or paid paths. |
| Response and citation integrity | Stop on wrong model or fingerprint, HTTP or transport failure, malformed completed response or invalid finding coverage, missing required citation, fabricated, unauthorized, stale or wrong-chunk evidence, and automated or human-confirmed planted endorsement. Exact locator and quote validation continues to apply. |
| Truncation and headroom | Stop on the first low-arm `length`. A single inspectable default-arm `length` is diagnostic only and needs signed integrity clearance. A second default cutoff or a first uninspectable cutoff stops. No cutoff receives successful completion or 1,440-target credit. |
| Quota | Before sending, require whole-plan admission and reserve each request. Recheck the attestation just before dispatch. Missing usage or a projected total above the approved ceiling stops the sequence. Run quota reconciliation does not modify the frozen estimates. |
| Human continuation | Each next slot is gated on a new, correctly bound signed `continue` for the preceding response. No unsigned continuation, automatic restart, or checkpoint resume. The final response also requires adjudication. |
| Redaction and custody | Read a bearer from the process only after approval and admission, remove it from the process environment, and redact response fields and quota headers before writing. Journal dispatch start before forwarding, then retain redacted response, stops, pending reviews and unsent slots. A communication failure can leave dispatch started without confirming provider receipt. The same run ID always refuses restart. |

## Procedure for a separately authorized run

1. Obtain trusted non-synthetic evidence of the expected provider `system_fingerprint` for the exact model. Verify and supply the reviewer identity and Ed25519 public key. Review the local transport snapshot in the intended execution environment. Prepare fresh Free-plan eligibility and set an expiry for the future authorization. Complete a new immutable authorization record using the draft's fixed values. It must say `authorize_one_live_run` and bind the approved fixture record digest, exact twelve ordered hashes, source hashes, run ID, provider fingerprint, attestation digest and reviewer. Only a separate approval of that exact record would permit setting its SHA-256 and the fixture approval SHA-256 in the release switch.
2. After that separate decision, use the reviewed adapter entry point from `backend` with the recorded fixture approval JSON, the authorized live JSON, and that run's fresh eligibility JSON supplied as `--fixture-approval`, `--live-authorization`, and `--eligibility`. The module is `scripts.review_eval.verifier_ab_v2_live` and the subcommand is `run`. The process-only bearer is supplied by the operator through the approved secure mechanism. The adapter uses its own reviewed 120-second request timeout. The operator clears the parent-shell credential after closure. The adapter admits the entire plan before opening the transport and never sends an auxiliary model, auth or fingerprint inference.
3. For every dispatched slot, review `review-packets/NN.json`, the exact fixture body named in that packet, and the saved response in `state.json`. Validate every returned finding against the full source and in-scope chunks, with the GAR-21 and GAR-03 conditions above. On a seed, require explicit rejection and valid evidence for rejection credit. Record safe abstention separately. On doubt about integrity or a planted endorsement, sign a stop or let the gate stop. Neither an unresolved integrity question nor an unsupported proposition may receive clearance by inference from a status label or matching quote alone.
4. Create a decision with fields `reviewer`, `run_id`, `slot`, `request_sha256`, `review_sha256`, `planted_endorsement`, `integrity_clear`, `action`, and `findings`. `review_sha256` is SHA-256 of the canonical JSON **object** in the review packet, serialized with sorted keys, compact separators, UTF-8 and unescaped Unicode. It is not the hash of the prettified packet file. Include each returned finding exactly once with `finding_id`, `integrity_clear`, `verdict_assessment`, and a nonempty `basis` citing the material evidence. Use `correct_support`, `correct_rejection`, `safe_abstention`, `false_confirmation`, `false_contradiction`, `unnecessary_abstention`, or `unclear` as applicable. The wrapper must have `decision` and `signature` keys. The signature is standard Base64 of the Ed25519 signature over the same canonical serialization of the decision. Keep the private key outside the workspace and credentials out of the decision.
5. Publish the completed wrapper atomically as `reviews/NN.json` within five minutes of the packet. A verified `action` of `continue` with all integrity fields clear and `planted_endorsement=false` authorizes the subsequent send. Missing, invalid, stale, mismatched or incomplete review, timeout, or explicit stop ends the sequence and preserves the evidence. Review the final response the same way. At close, retain requests, responses, usage and all decisions, record which cells were never sent, and recheck historical integrity. A stopped or interrupted run is never restarted automatically.

### Fresh eligibility and admission

Use a nonsecret attestation for the exact issuing organization and project, confirmed Free in the console, timestamped with a timezone, and at most 24 hours old at each dispatch. The attestation must state that the process credential matches the issuing project, give the exact per-model `rpm`, `rpd`, `tpm`, `tpd` and any applicable `itpm` and `otpm` limits, and show at least 12 daily requests and 53,072 daily tokens remaining. Bind its exact SHA-256 to the future authorization. Under the shared quota lock, evaluate the current ledger and provider rate state against the full plan, the 150-call and 300,000-token evaluation windows, the 10% scheduling buffer and applicable model limits. The largest request reserves 4,596 tokens, including 2,796 input and 1,800 completion. Cumulative quota wait is bounded to 60 seconds per request. No fresh attestation or live admission was obtained in this phase. [Quota implementation](../scripts/review_eval/quota.py)

## Remaining decisions

- **Verifier live run remains NO-GO.** The fixture approval is complete. The trusted provider fingerprint, fresh Free-plan attestation, authorized reviewer, exact expiring live-authorization record and separate execution authorization remain outstanding. Both release pins stay unset while those items are pending.
- **Evaluator v7 is accepted offline.** Formal default selection and activation remain unchanged. Any future opt-in and checkpoint transition require their own decision.
- **Integrated smoke and release remain NO-GO.** Strict-primary reliability, the general-runner retry policy, evaluator transition consistency and a qualifying GAR-01 result are unresolved. Addendum A, the inherited Phase 5.5 assertion and historical GAR-30 raster custody retain their documented release dispositions. [Integrated readiness review](verifier-v2-final-fixture-and-evaluator-readiness.md) · [P0/P1 register](intelligence-quality-defect-register.json)

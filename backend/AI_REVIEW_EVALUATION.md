# Kalai AI review evaluation

The suite uses 50 independently labeled synthetic submissions across ten categories. The full mode includes five smoke cases as part of those 50, two fresh repeats for each of ten cases, and five extra fixtures for context and user history. It records 75 planned executions. Every case has a pinned rubric expectation, expected source IDs and versions, findings, corrective feedback, prohibited claims, and expected uncertainty. The manifest was authored before inference.

## Application coverage

| Stage | Existing implementation exercised |
| --- | --- |
| Authentication and tenant isolation | Normal bearer authentication, user session checks, tenant membership, submission and review authorization |
| Input and identity | POST /api/submissions with typed product, brand, task and performing role fields. Title matching and wrong-brand rejection are explicitly exercised. |
| Image input | POST /api/files/upload with generated PNG fixtures, followed by the same submission and review routes |
| Formal review | POST /api/submissions/{id}/review and the existing formal persistence, context resolution and rubric selection code |
| Reference retrieval | The existing reference indexer, approval and authorization filters, adaptive evidence planner, vector or keyword search, ranking and evidence context construction |
| Model and output | The configured Groq text and vision providers, optional same-provider semantic verification, application validation, persisted review and response assembly |
| User history | The same case catalog, task, rubric and references with and without a synthetic behavioral-memory entry |

The existing Phase 4.5 and real-reference benchmarks remain available for their original purposes. This suite uses a different synthetic manifest and the actual formal-review HTTP path. Every execution provisions a new SQLite schema with synthetic users, tasks, rubrics and sources. Uploaded files use disposable local storage. The runner disables dotenv loading before importing Kalai. Published organizational interpretations follow a separate context path. Their effect, company-approved corpus accuracy, the copywriting pilot, and external guidance remain outside measured coverage.

## Verify the Free plan before live inference

1. Sign in to the Groq Console. Under Settings, confirm the organization that issued the key is on **Free**. Select the issuing project and verify that its API key belongs to that project. Use the applicable organization and project limits for each existing configured model. Where both apply, record the stricter limit. [Groq Billing FAQ](https://console.groq.com/docs/billing-faqs) · [Groq rate limits](https://console.groq.com/docs/rate-limits) · [Groq project settings](https://console.groq.com/docs/projects)
2. Copy [the eligibility example](evaluation/groq_free_eligibility.example.json) to a local JSON file under storage. Set the two verification fields to true after checking them. Fill in the organization, project, a timezone-aware ISO 8601 verification time, and the positive RPM, RPD, TPM and TPD values for the configured model IDs. Include itpm and otpm when the Console lists split limits. The verification is valid for 24 hours. Use the actual model settings already used by Kalai. The runner displays process model IDs in the run metadata.
3. Confirm that the key the evaluation will use belongs to the verified project. The process key takes precedence. On a live command, add `--use-app-dotenv` to use the key from the application's dotenv configuration when the process key is absent. The evaluator checks eligibility before attempting this lookup and imports only the Groq key into its isolated process configuration. You can also supply the key through your secret manager or an interactive PowerShell prompt.

```powershell
$groqSecret = Read-Host 'Groq API key' -AsSecureString
$env:GROQ_API_KEY = [System.Net.NetworkCredential]::new('', $groqSecret).Password
Remove-Variable groqSecret
```

If either configured model lacks Free-plan access, the live smoke and full suite are blocked. The runner only uses Groq chat completions. It keeps the application's prompts, temperature, configured models, retrieval and output handling. It adds a test-only completion ceiling to text requests whose production configuration leaves the ceiling open. Each response records its finish reason so truncated outputs can be identified. The current ceiling and all other runner settings are in [the config](evaluation/ai_review_config.json).

The runner tracks RPM, RPD, TPM and TPD independently for each model. It schedules routine requests with 10% headroom and accepts `--quota-safety-buffer-percent` on new runs and resumes. A request that needs the headroom waits for capacity within the verified hard cap. The runner also applies optional split limits, aggregate rolling 24-hour evaluation budgets, and Groq's remaining and reset headers. A process lock and one sequential client protect the durable ledger. Transient errors use bounded exponential backoff and the server's Retry-After signal. The runner checkpoints after each case and stops for exhausted daily quota or a reset beyond the wait budget.

The runner uses the publisher tokenizers from `storage/ai-review-tokenizers/gpt-oss-120b.json` and `storage/ai-review-tokenizers/qwen3.8-27b.json` when available. You can override the paths by model in `tokenizer_files`. Relative paths resolve from backend. Without a tokenizer, the runner uses a conservative UTF-8 estimate. The count includes chat framing, the existing completion ceiling, 2,048 tokens per Qwen image and a conservative reservation for a supplied structured-output schema. Groq headers and observed usage remain authoritative. Requests above the hard reservation are reported as blocked. The runner also records Groq's per-request size rejection when the service supplies it. [GPT-OSS tokenizer](https://huggingface.co/openai/gpt-oss-120b/blob/main/tokenizer.json) · [Qwen tokenizer](https://huggingface.co/Qwen/Qwen3.8-27B/blob/main/tokenizer.json) · [Groq vision token accounting](https://console.groq.com/docs/vision)

## Commands

Run these in PowerShell from backend. Substitute the actual timestamped run directory where indicated. A live selected-mode run establishes the five smoke checks first.

```powershell
$python = '..\.venv\Scripts\python.exe'
$runner = 'scripts.ai_review_eval'
$eligibility = '.\storage\groq-free-eligibility.json'
$run = '.\storage\ai-review-evaluation\<run-directory>'
$baseline = '.\storage\ai-review-evaluation\<baseline-directory>\results.json'

& $python -m $runner validate
& $python -m $runner --offline full
& $python -m $runner --eligibility $eligibility smoke
& $python -m $runner --eligibility $eligibility full
& $python -m $runner --eligibility $eligibility category brand-compliance
& $python -m $runner --eligibility $eligibility failed $baseline
& $python -m $runner --eligibility $eligibility consistency
& $python -m $runner --eligibility $eligibility context
& $python -m $runner --eligibility $eligibility resume $run
& $python -m $runner --eligibility $eligibility --use-app-dotenv resume $run
& $python -m $runner report $run
& $python -m $runner compare $run $baseline
& $python -m $runner re-evaluate $baseline (Join-Path $run 'archived-re-evaluation.json')
```

A prompt change requires a new run. Create a checkpoint without inference and link the prior run for provenance:

```powershell
$baselineRun = '.\storage\ai-review-evaluation\<prior-run-directory>'
& $python -m $runner --prepare-only --baseline-run $baselineRun full
```

Set `$run` to the prepared directory. After authorization and Free-plan verification, the following commands scope the same checkpoint to the first smoke case or the five smoke cases. The checkpoint skips any completed smoke case.

```powershell
& $python -m $runner --eligibility $eligibility --use-app-dotenv resume $run --through first-smoke
& $python -m $runner --eligibility $eligibility --use-app-dotenv resume $run --through smoke
```

New checkpoints record the evaluator version and independent source fingerprints for the primary text and image prompts, semantic verifier prompt and semantic schema. Provider traces record the exact system prompt and any structured schema checksum for each request. Repeat `--baseline-run` to link more than one prior run for provenance. Resume and automated regression comparisons require compatible versions. Offline `re-evaluate` reads an archived live report, writes a new JSON with both original and re-evaluated scores, and makes zero provider calls.

A new invocation of a testing mode performs fresh reviews. The failed mode selects cases previously classified as FAIL, CRITICAL FAIL or OFFLINE ERROR from the same dataset digest and execution source. Resume skips finalized executions and retains provider telemetry from resumable attempts. Before proceeding beyond smoke, the runner verifies five scored Groq responses with rubric and usage evidence and generates the reports. A completed FAIL stays in the checkpoint and blocks that gate. If process models, dataset or scoring have changed, start a fresh run. A confirmed critical smoke failure requires adjudication and a new run after remediation. Usage from a process killed mid-call is still reserved in the durable ledger.

## Outputs

Reports default to storage/ai-review-evaluation/ under backend. Each new run has its own timestamped directory.

| File | Contents |
| --- | --- |
| dashboard.html | Local interactive charts, result filters and complete case evidence |
| cases.csv | Per-execution labels, checks, review outcome, scores, performance and corrective actions |
| results.json | Raw Groq completion content, complete application response, retrieval trace, evidence, decisions, attempt telemetry, aggregate metrics and history |
| executive-summary.md | Coverage, scores, rates, cost status, acceptance targets and readiness |
| failures.md | Verified failure evidence, suspected causes and component-level corrective actions |
| regression.md | Matched scored cases and accuracy, latency and token deltas against a compatible run |
| estimate.json | Pre-execution calls and token estimate |
| checkpoint.json | Versioned plan, results and resumable status |

## Evaluator v2

- `met`, `partial` and `needs_work` map to 100, 50 and 0 for rubric comparison. Delivery status and the declared rubric assessment remain visible in the case payload. If the verifier fails, v2 can measure the original primary assessment independently when it has verifiable evidence. The case keeps its failed verification classification.
- Factual assertions use predefined per-case phrases and optional aliases. Matching normalizes Unicode, case, whitespace and supported decimal volume and time units. Evidence-only credit requires an exact submission span, a positive criterion assessment, affirmative feedback and an approved cited reference that independently establishes the expected fact. Negation, conflicting statements and uncertain matches require adjudication.
- Retrieval relevance is exact source/version F1. Citation validity checks supplied exact locators, evidence attribution measures exact submission excerpts where applicable, claim support measures findings supported by accepted locators, and verification success measures verifier execution. Only verified support counts toward grounding when verification applies. These diagnostic metrics carry no extra composite weight.
- Application delivery is reported independently. A failed delivery has no fact-quality or composite score. Fabricated and unauthorized evidence and tenant leakage retain critical overrides. Offline mock completions exercise the workflow without model quality scores. Live quality aggregates use original cases and report repeats and context comparisons separately.

## Evaluator v3 and the corrected smoke gate

V3 uses the original fixture manifest with a versioned assertion overlay. Product comparison checks require an exact submitted span, the applicable approved value, and language that identifies or corrects the discrepancy. The evaluator keeps abstention, citation validity, verified claim support and visual evidence separate. Reference support and corrective feedback can be inapplicable. The composite keeps the existing weights and uses the sum of applicable weights for that case. Genuine ambiguity requires human adjudication. The controlled PNG check authenticates the fixture hash before auditing shape, colour, count, location and visible contrast. Other images and unsupported attributes require human review.

The runner records pending executions separately from attempted executions blocked by quotas or infrastructure. It keeps upstream HTTP outcome, schema acceptance, evidence validation, review persistence and quality status separate. Reports show confirmed usage and the count of attempts that did not report tokens for both the latest results and checkpoint history. Error telemetry uses fixed messages and allowlisted provider codes.

The expansion gate requires five delivered, assessable smoke reviews, a minimum of PARTIAL PASS for each, an aggregate quality score of at least 85%, rubric and usage evidence, and no critical failures or unresolved evidence integrity defects. Individual oversized requests remain blocked with a quota diagnosis. Ordinary quality failures do not end the smoke batch. Report regeneration uses the matching evaluator version. To compare a previous live run, write a separate offline re-evaluation file with `re-evaluate`.

## Evaluator v5 and per-fact factual recovery

V4 recovered a missed fact only when the whole review's aggregate grounding reached 100%. An unrelated ungrounded finding could therefore erase an independently supported fact. V5 (`scripts/review_eval/scoring_v5.py`) removes only that gate. A missed positive assertion is credited from one of its alternative facts when all of the following hold:

- The factual criterion is `met` and its feedback affirms a match.
- The criterion's own verifier result is `supported` with valid locators.
- An exact submitted span names the fact.
- A citation naming the fact independently validates against an approved current product-truth reference. Validation checks the reference, version, chunk, quote, the candidate's authorized scope and the verifier's input.

A citation to another source category, such as a brand guide that mentions a colour, is a wrong-source attribution and earns nothing.

Each alternative fact receives one recorded decision with its basis:

| Decision | Meaning |
| --- | --- |
| `correct` | Confirmed by its own evidence, or named in affirmative prose |
| `incorrect` | The review denies or contradicts the fact |
| `unsupported` | Covered only by broad wording or invalid evidence |
| `omitted` | Not addressed, or the review abstained |
| `unassessable` | No approved product source states the fact. This covers the D1 inherited-label limitation. |

The assertion remains the scoring unit, so labels, thresholds, weights and denominators are unchanged. Reference grounding, citation validity, claim support and rubric adherence keep their v4 calculations.

V4 remains importable, and `garment_score.score_case` uses v4 unless an evaluator is supplied. `factual_scorer_retrospective` rescores every archive read-only and labels the output as retrospective. A prepared checkpoint can link a v4 baseline only with `--evaluator-transition`. This flag permits a change to the scorer alone and records both hashes.

Use `python -m scripts.review_eval.offline_verification <archive> <new-output> <empty-scratch>` from the backend directory to replay the versioned smoke archive and preflight its plan with local HTTP fixtures. The resulting files distinguish original live results, re-scored results, supplied diagnostic responses and mock application outcomes. Primary reservations are measured through the fixture request path. Semantic reservations depend on the primary response and are estimates for the replayed scenarios. Recheck the Free-plan attestation before any separately authorized live run.

## Evaluator v4 and isolated retesting

V4 scopes factual negation to the relevant clause and checks whether corrective feedback specifies an action and an applicable object. Its visual checks use an authenticated fixture image to distinguish observed details, requirements, missing elements and uncertain observations. Cases with contradicted evidence still fail acceptance regardless of their numerical classification. Reports show score, delivery, evidence integrity and acceptance separately.

The versioned formal-review requests use `compact-json-v1` for text, visual and semantic context. References, exact evidence spans and all decoded values retain their original content. Use `python -m scripts.review_eval.request_preflight <v3-archive> <new-output> <empty-scratch>` from backend to reproduce the paired local sizing and the saved-response diagnostics. No live calls are needed for this check.

Prepare an isolated case with `--prepare-only retest <smoke-case-id>`, using the configured model IDs and the verified Free-plan attestation. Prepare a separate five-case checkpoint with `--prepare-only smoke`. Both commands support linking older runs with `--baseline-run`. A successful isolated retest cannot satisfy the five-case gate.

## Local visual evidence grounding

The formal image review checks the hash of the submitted raster after the provider response passes the existing schema, reference, and rubric validation. The check runs before semantic verification and final guidance. It uses one bounded Pillow decode of the same bytes already sent to the provider. The provider still receives the original image and request. The local check adds zero prompt tokens and zero provider calls.

| Property | Required input and method | When the result is indeterminate |
| --- | --- | --- |
| Encoded dimensions and aspect ratio | Explicit pixel dimensions or positive integer ratio. Read decoded width and height and compare exactly. | Hash mismatch, decode error, an unverified orientation or animation, or the pixel cap. |
| Exact pixel RGB | Explicit zero-based `(x, y)` and three channels from 0 to 255. Compare the decoded pixel values exactly. | Invalid coordinates, transparency, ICC profile, or colour mode outside plain RGB. On JPEG this measures decoded samples only. |
| Region uniformity and colour coverage | Resolve the named grid region to a half-open pixel box. Inspect per-channel extrema and exact colour counts. Exact percentage wording is interpreted as integer pixel-area equality using the Pillow named RGB value. | Qualitative colour, non-PNG source, a palette above 16 colours for exact coverage, or missing or inconsistent coordinates. A plain uniformity claim requires a flat image and an explicitly exact uniformity claim can also be measured on a plain RGB PNG. |
| Background appearance | Measure the four outer edges and, for eligible flat PNGs, count exactly matching pixels in the entire raster. A matching white or black edge supports that measured property. | A nonuniform edge or a complex background requires judgment. A mismatching edge cannot disprove semantic background colour. “Light” and “no other visible elements” are indeterminate. Raster coverage measures exact matching colour, including any matching foreground pixels. |
| Visible components, location, and simple counts | Require an opaque, unprofiled RGB PNG, at most 16 exact colours, and an exactly uniform outer edge. Use four-connected foreground pixels. A positive match requires an unclipped, single-colour component and an exact filled rectangle or ellipse template. Squares and circles use equal axes. Count only when all examined components qualify as exact templates. A visible component claim can be contradicted by an exactly empty region with an empty guard margin. | Low contrast, clipped or overlapping shapes, more than 64 components, complex textures, JPEG, alpha, colour profiles, or an inconclusive template search. A template miss in a nonempty region cannot establish absence. |

The coordinate frame is the original decoded raster, with its origin at the upper left. Each grid dimension splits into thirds using integer pixel boundaries. Coordinates remain relative to the same unresized SHA-256-identified asset. The empty-region margin is 10% of the cell dimension, with at least one pixel and clipping to the raster boundary. The 32-channel-level contrast floor is a conservative eligibility rule for templates. Neither value measures confidence. Total decode budget is 2,097,152 pixels. Foreground scan work is limited to 262,144 pixels across the review. Claims beyond the 96-claim budget are indeterminate.

The private stored review audit contains the original provider response, image identity, structured claim IDs, asserted and observed values, region, method, limitations, rubric links, verdicts, measured time, and affected findings. The API returns the safe portions of the review with checked or unresolved visual details and a simple withholding notice where applicable. Evaluation reports distinguish the raw model check from independent re-evaluation of the delivered review. A raw contradiction still blocks the existing acceptance check.

Local controls cover exact shapes in empty and occupied regions, a near-boundary component, low contrast, overlaps, varied palettes, a compressed image, transparency, orientation, hash mismatch, scale, and invalid coordinates. They also use the frontend's layered illustration as a complex creative control. Garment material, construction, fit, colour under lighting, subjective aesthetics, and scene or object recognition require appropriate source evidence or human adjudication.

Run `python -m scripts.review_eval.visual_grounding_verification <output.json> <archive> [<archive> ...]` from backend to replay archived KAI-36 responses with a mock provider. The tool verifies the stored raw response hash, checks the independent review and dependent-finding controls, and measures paired application overhead and resolution scaling. Python allocation peaks are traced. The native Pillow raster allocation is estimated from pixel dimensions. Mock timing includes local route overhead and cannot predict live latency.

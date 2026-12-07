# Real reference-library evaluation

The real-library runner accepts a human-prepared JSON manifest and UTF-8 Markdown files. It does not import from or write to the configured application database, does not alter source documents or approval state, and does not call Groq. It creates an in-memory SQLite database, copies the supplied reference IDs, versions, scope metadata, associations, and exact Markdown text into it, then indexes only documents whose declared status is already `approved`.

The manifest format is defined in [real_reference_dataset.schema.json](./tests/real_reference_dataset.schema.json). Its `source_id` and `product_id` values are the original positive integer IDs. Store document paths relative to the manifest and keep all Markdown files under that directory. The loader rejects paths outside the manifest directory, non-Markdown files, missing approval states, and synthetic datasets. It records a SHA-256 digest of each original file in the report; Markdown text is decoded as UTF-8 without newline normalization.

Use the application's existing reference categories:

| Reference meaning | Kalai category |
| --- | --- |
| Product facts | `product_truth` |
| Audience truth | `creative_brief` |
| Brand guidelines | `brand_guidelines` |
| Task/channel guidelines | `platform_guidelines` |

Include only product attributes documented in the source files or the approved product catalog; omit unknown attributes. Set each document's approval state to its real state. `pending` and `rejected` documents are retained as non-approved decoys when supplied, never promoted. The runner does not infer a product association from text: use the existing `product_ids` associations.

## Labeling and review

Create cases independently of retrieval output. A product owner or reference-library reviewer should use the source documents and catalog—not the system's predictions—to set:

- `expected_references`: every source ID and exact version that is acceptable for the query; include short verbatim `acceptable_evidence` spans when evidence-level matching is required.
- `forbidden_references`: wrong, superseded, or otherwise unauthorized source IDs/versions, with a reason.
- `conflict_groups`: source IDs that represent conflicting approved statements for this test.
- `expected_missing_context` and `expected_insufficient_evidence`: what should be detected for ambiguous, negative, or undocumented requests.
- `scenario`: `positive`, `negative`, `ambiguous`, or `missing_information`.

Set `label_status` to `draft` during annotation. Change it to `reviewed` only after a human has checked each label against the authoritative source and scope. Draft cases appear as blocked and are not scored. Correct labels by editing the manifest and rerunning; the runner never learns from or rewrites labels. Keep contradictory versions explicit in the dataset rather than resolving them by guesswork.

Use field names such as `context:product_id` in `expected_missing_context`; `required_context` uses the bare context key (for example `platform`). Expected source versions must match the source version the reviewer considers authoritative. The report flags a selected source whose version differs from its reviewed label.

## Run

For a one-brand folder layout and a 25-question human-review template, start with [the onboarding bundle](./evaluation/real_reference_one_brand/README.md). The bundle is intentionally unapproved and unreviewed, so it is not an accuracy dataset.

From `backend` in PowerShell, validate the manifest, document paths, source/product IDs, category/scope metadata, and label readiness without indexing or retrieval:

```powershell
..\.venv\Scripts\python.exe -m scripts.evaluate_reference_library `
  --dataset .\evaluation\real_reference_one_brand\manifest.template.json `
  --validate-only
```

The template's expected references are empty and all cases are `draft`; validation should therefore report `ready_to_evaluate: false`. Replace its placeholder metadata and documents, then have a human reviewer complete expected source/version and evidence labels before changing any case to `reviewed`.

When approved references and reviewed labels are ready, run from `backend`:

```powershell
..\.venv\Scripts\python.exe -m scripts.evaluate_reference_library `
  --dataset C:\approved-reference-bundle\manifest.json `
  --output C:\approved-reference-bundle\report.json `
  --k 5
```

The command forces an in-memory SQLite database and disables dotenv loading and Groq in its own process. It tries the local `BAAI/bge-small-en-v1.5` model using `EMBEDDING_CACHE_DIR` from the process environment, or Kalai's default `backend/storage/embeddings` cache. If that model is unavailable, the existing keyword fallback is used and reported. No test cases or documents are fabricated when the approved corpus is unavailable.

The JSON report keeps `dataset_type: "real"` separate from the synthetic suite and reports source/version Recall@K and Precision@K, retrieval grounding accuracy (macro Precision@K, not generated-answer factuality), product contamination, incorrect-context rate, exact accepted-evidence matches, forbidden/outdated and conflicting selections, scope violations, missing-context and insufficient-evidence detection, and retrieval latency. Latency excludes manifest loading and embedding/index setup. All token and cost fields remain null because no inference is performed. If there are no approved documents or no human-reviewed cases, the runner returns a `BLOCKED` report without indexing or retrieval.

## Current validation result

See [reports/real-reference-evaluation.md](./reports/real-reference-evaluation.md). No approved company reference Markdown files or human-labeled real-document manifest were supplied in the workspace, so real-document accuracy remains unmeasured. Synthetic test results are regression checks only and are not evidence of success on company documents.

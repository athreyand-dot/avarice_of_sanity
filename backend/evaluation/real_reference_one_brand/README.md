# One-brand real-reference onboarding bundle

This is a ready-to-populate **template**, not a reference corpus. It contains no approved company facts and no final ground-truth labels. All six placeholder documents are marked `pending`; all 25 questions have `label_status: "draft"` and empty expected-reference labels. The runner must report `BLOCKED` until actual approved Markdown and human-reviewed labels replace them.

## Folder layout

```text
real_reference_one_brand/
  manifest.template.json
  documents/
    product_truth/
      product-a.md
      product-b.md
      product-c.md
    audience_truth/
      audience.md
    brand_guidelines/
      brand.md
    task_guidelines/
      task.md
  report.json                 # created only when you pass --output
```

The manifest maps each source to its original `source_id`, `tenant_id`, `brand`, `product_ids`, existing Kalai category, approval state, version, title, slug, subrole, task type, and Markdown path. It includes three placeholder product records but intentionally has **no product attributes**. Do not populate product attributes from memory, search results, marketing assumptions, or retrieval output.

## Populate checklist

1. Copy only company-authorized Markdown files into the matching `documents` folders. Preserve their exact text and line endings; do not rewrite or “clean up” the source.
2. Replace every `REPLACE_...` tenant, brand, product, source, title, and slug value with values from the authoritative tenant/product/reference library. Preserve the numeric IDs and versions that Kalai uses.
3. Use the existing category mapping: `product_truth`; `creative_brief` for audience truth; `brand_guidelines`; `platform_guidelines` for task/channel guidance. Do not add a new category.
4. Set each document's `approval_status` to its actual status. The template's `pending` values are deliberate and are never promoted automatically. Only already-approved documents are indexed.
5. Set product-to-reference links from existing `product_ids`; do not infer associations from document wording. Leave `attributes` absent unless the approved catalog explicitly documents them.
6. Replace each document's `path` with its relative `.md` path. Paths must remain inside this bundle.
7. Review all 25 queries for fit to the actual catalog. Add exact `source_id` + `version` entries and short verbatim `acceptable_evidence` spans only after a human checks the references. Fill `forbidden_references` and `conflict_groups` from independently reviewed evidence. The system's retrieval results are not labels.
8. Correct `expected_insufficient_evidence`, `expected_missing_context`, and `required_context` to match reviewer expectations. Keep every case `draft` until a named human reviewer has checked it; then set `label_status` to `reviewed`.
9. Run `--validate-only`. Resolve file, ID, scope, and readiness blockers before running retrieval. A structurally valid but unreviewed template is not ready to evaluate.
10. Run retrieval only when at least one approved document and at least one reviewed case are present. Preserve the JSON output with the dataset revision for review.

## Validation and run commands (PowerShell)

From `backend`:

```powershell
..\.venv\Scripts\python.exe -m scripts.evaluate_reference_library `
  --dataset .\evaluation\real_reference_one_brand\manifest.template.json `
  --validate-only
```

When populated and label-reviewed, run:

```powershell
..\.venv\Scripts\python.exe -m scripts.evaluate_reference_library `
  --dataset .\evaluation\real_reference_one_brand\manifest.template.json `
  --output .\evaluation\real_reference_one_brand\report.json `
  --k 5
```

The runner uses disposable in-memory SQLite, disables dotenv loading and Groq in its process, and uses local BGE embeddings when available; the existing keyword fallback is reported if BGE is unavailable. It never writes to the production database or modifies source documents or approval status.

The template's starting tenant/product/source IDs and names are examples only. Replace them before validation against a real library. The included draft queries are prompts for human review, not assertions about any company's product range or attributes.

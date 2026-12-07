# Real reference-library retrieval report

**Status: BLOCKED — authorized source corpus and reviewed labels unavailable**

| Item | Result |
| --- | --- |
| Dataset type | Real documents (not run) |
| Approved company Markdown references supplied | 0 |
| Onboarding placeholders | 6 Markdown files, all marked `pending` |
| Prepared evaluation questions | 25, all `draft` |
| Human-reviewed cases | 0 |
| BGE retrieval cases | Not run |
| Recall@K / Precision@K | Not measurable |
| Retrieval grounding accuracy | Not measurable |
| Cross-product contamination | Not measurable |
| Incorrect-context examples | None observable without source documents |
| Missing-context / insufficient-evidence detection | Not measured |
| Retrieval latency | Not measured |
| Groq inference | Disabled; no inference calls made |
| Production database or storage changes | None |

The workspace contains the RAG implementation and synthetic regression fixtures, but no approved company product-truth, audience-truth, brand-guideline, or task-guideline Markdown corpus with independently reviewed expected-source labels. The existing synthetic benchmark is intentionally not reported as real-document accuracy.

**Conclusion:** The success criterion—reliable retrieval from similar real products without unrelated product contamination—cannot yet be demonstrated. No accuracy or failure rate should be inferred from this blocked run.

**Next step:** Provide an authorized Markdown bundle and source metadata using [the dataset format and labeling instructions](../REAL_REFERENCE_EVALUATION.md). A human reference owner should review the expected source IDs, versions, acceptable evidence, forbidden/outdated sources, conflict groups, and missing-information cases before setting labels to `reviewed`. Then run the disposable evaluation pipeline and attach its JSON output here.

**Infrastructure findings (not retrieval failures):**

- Existing adaptive retrieval already filters tenant, approval state, current document version, brand, subrole, task type, and product associations before ranking; shared brand guidance remains eligible for product-scoped retrieval.
- The previous evaluation helper scored only product-truth sources. The new real-library runner adds source/version labels and accepted-span checks for the existing audience, brand, and task categories, plus explicit forbidden-reference and conflict checks.
- These checks make incorrect or unsupported context measurable only when reviewers supply independent labels. The runner does not infer factual truth from the retrieved content or resolve conflicting source documents.

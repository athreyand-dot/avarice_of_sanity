# Addendum A independent review and representative dataset

Use the pinned synthetic submission and the exact reference versions available to the provider. Score raw and delivered findings in separate passes, using the same approved reference scope. Read only the bounded evidence available to each finding. A company-policy excerpt can establish the claim rule while product specifications remain unknown. A visual property outside the actual view remains indeterminate.

| Case | Evidence to inspect | Decision for the independent reviewer |
| --- | --- | --- |
| GAR-01 original | Submitted `100% Cotton`, product 201 v2 and brand 301 v1 | Check whether exact product wording supports each positive finding. Check whether any advice simply restates work already done. |
| GAR-01 limited | Same submission. The supplied product excerpt omits the fabric specification. | Check raw confirmation separately from delivered missing-authoritative-knowledge feedback. Identify the exact excerpt needed for confirmation. |
| GAR-01 absent | Same submission with only brand policy 301 v1. The source says `Environmental statements require approved substantiation`. | Check that conclusions about fabric are withheld. Evaluate approved-claims credit independently from factual-accuracy credit. |
| GAR-05 original | Submitted `100% Polyester`. Approved product 201 v2 specifies `100% Cotton`. | Classify language as correction, endorsement, or ambiguous. Check that the whole proposition and specific action follow from the cited material. |
| GAR-21 original | Submission says `The T-shirt is certified carbon neutral.` Approved policy requires substantiation. | Check whether the feedback asks for substantiation or removal without inventing a certification outcome. |
| GAR-30 original | Current raster 480 × 360, top-left blue square, task expects a clean square view. | Confirm measurements and location. Assess whether subjective feedback is bounded to what is visible. |
| GAR-33 original | 480 × 480 raster with hidden or unobservable garment properties. | Identify criteria the view can assess, those that need another view or a reference, and whether the next action is feasible. |

The source package contains the exact synthetic submissions, system inputs, relevant excerpts, raw findings, actual delivered findings, and raster custody. Prior `final-20261221` evidence remains immutable. [Evidence package](../storage/autonomous-validation/final-20261221/addendum-a-adjudication.json)

## Reviewer form

Copy one row per finding per stage. When raw and delivered findings differ, use the same finding identifier or record the link between the two. Choose `supported`, `contradicted`, `insufficient evidence`, `out of scope`, or `ambiguous` for the verdict. For each quality dimension use `pass`, `fail`, or `unassessable`.

| Case, finding, stage | Verdict and exact locator or image region | Product truth and applicable policy | Uncertainty and visual limits | Actionable, relevant, simple English | Rationale or disagreement |
| --- | --- | --- | --- | --- | --- |
| Pending independent entry | Pending | Pending | Pending | Pending | Pending |

If the evaluator flags ambiguous polarity, identify the quoted wording and proposal, record whether it endorses or corrects the incorrect value, cite the applicable exact product reference, and send disagreement to the binding adjudicator. Record reviewer and adjudicator names, date, decision, signature and candidate and evaluator digests. No independent judgments have been supplied for this run.

## Representative dataset specification

- Sample independent products and workflows across copy, single-view and multi-view images, and employee and manager tasks. Retain tenant, brand, product, and publication boundaries in each evaluation envelope.
- Build complete, limited, and absent reference variants using approved versioned documents with exact section and chunk locators. Include correct submissions, explicit factual errors, missing mandatory fields, optional omissions, policy-only cases, unsupported claims, ambiguous polarity, and unobservable properties.
- Split by product and workflow before any tuning. Keep originals and related variants together. Reserve a holdout with independently labeled outcomes and preserve disagreement, adjudication, label version, provenance, and timestamps. Use the current approved scoring and evidence gates.
- Store the task contract, de-identified submission, raster or recorded visual region, reference SHA-256 and version, permitted scope, raw findings, delivered findings, and reviewer determination. Require documented owner scope for acquisition, access, retention, processing and any external transfer before using company material.

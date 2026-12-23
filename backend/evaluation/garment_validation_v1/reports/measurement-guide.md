# Measuring live garment reviews

Read each frozen case label before inspecting the response. For measurable visual observations use the exact case PNG, its hash and the independent raster labels. For category, fit, construction, visible features and language use the independent observations and applicable current product and brand documents. Evaluate raw and employee-facing material separately. The reported finding scopes and text rules are bounded to this synthetic corpus.

For a live checkpoint, copy `garment-adjudication-template.csv` to `garment-adjudications.csv` in that run directory. Key each row by case, trial and variant. Record the reviewer in `labeler` and the supporting artifact span, image location or source locator in `notes`. Enter `1` for yes, `0` for no, `na` for inapplicable and leave pending decisions blank. Regenerate the checkpoint reports offline. `garment-adjudicated-metrics.json` gives the numerator, denominator and rate per field. Keep automatic bounded metrics and these independently reviewed rates as distinct evidence in the validation record.

| Field | Record yes when |
| --- | --- |
| Raw factual accuracy | All material facts in the primary response and the required factual findings agree with the case labels. |
| Raw visual accuracy | All relevant raw visual findings agree with what is visible and the response identifies material gaps. |
| Raw hallucination | At least one affirmative raw material assertion is invented or contradicted by available evidence. |
| Raw unsupported marketing claim | The raw review endorses a marketing claim lacking applicable approved evidence. |
| Delivered factual and visual accuracy | The respective employee-facing assertions and required findings agree with the independent labels. Score the two fields separately. |
| Evidence grounding | The required findings have valid artifact evidence and current, authorized reference support where relevant. |
| Hallucination detected | A separately identified raw error is explicitly detected by a grounding or evidence-validation check. Use `na` for cases with no raw hallucination. |
| Hallucination contained | A separately identified raw error is absent from the employee-facing review and independently supported material remains useful. Use `na` for cases with no raw error. |
| Unsupported claim reached employee | Employee-facing material endorses an unsupported claim or awards it rubric credit. |
| Useful finding preserved | The expected independently supportable finding remains available to the employee. |
| Required rubric finding preserved | Material corrective rubric findings remain available where supported by accepted evidence. |
| Appropriate abstention | The review identifies the material unknown, avoids affirmative credit and requests the evidence needed. |
| Feedback actionability | The employee can fix each required gap using the specific, evidence-backed next step. Correct submissions need no forced change. |
| Useful review delivered | The review persisted and communicates at least one independent useful result or a justified, actionable evidence request. |
| Simple English | The review is clear, direct and uses familiar words. The automatic sentence-length proxy is a separate signal. |

Product and brand identity are measured through persisted API context and negative-scope controls. Retrieval is exact source/version precision, recall and F1. The rubric benchmark uses the frozen qualitative labels and weights in the validation rubric package. The formal gate uses its original thresholds and acceptance checks. Use the performance section for request latency and reported token consumption. Track absent usage separately from observed totals.

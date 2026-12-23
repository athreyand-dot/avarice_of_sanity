# Garment evaluation dataset specification

**Intake is pending approved assets.** No independently labeled, approved garment corpus was verified in the available POC material. The six rows below are intake slots. They carry no product identities, observations, or review grades.

## Upload set

Upload six original JPEG or PNG photos for two real garment SKUs from an authorized tenant and brand. For each SKU, include a full front view, a full rear view, and one detail view. Choose one detail that clearly shows a rubric-relevant feature. Choose the other detail so cropping or occlusion makes a selected feature unassessable. Keep the original pixel dimensions and orientation, and label any selection or crop separately from the original.

| Slot | SKU assignment | Required view | Intake purpose |
| --- | --- | --- | --- |
| 01 | First SKU | Front | Full front silhouette and independently visible front details |
| 02 | First SKU | Rear | Full rear silhouette and independently visible rear details |
| 03 | First SKU | Detail | A clearly visible rubric-relevant property |
| 04 | Second SKU | Front | Full front silhouette and independently visible front details |
| 05 | Second SKU | Rear | Full rear silhouette and independently visible rear details |
| 06 | Second SKU | Detail | A cropped or occluded property with a recorded abstention |

## Manifest template

Copy one row per photo into a CSV. Use stable IDs from the authorized tenant. The asset approval and the reference approval may have different owners and dates.

```csv
dataset_id,dataset_version,slot,tenant_id,brand_id,sku,product_id,view,filename,mime_type,sha256,pixel_width,pixel_height,orientation,asset_approval_id,asset_approved_by,asset_approved_at,authorized_evaluation_use,reference_id,reference_version,reference_sha256,rubric_id,rubric_version
,,01,,,,,front,,,,,,,,,,,,,,,
,,02,,,,,rear,,,,,,,,,,,,,,,
,,03,,,,,detail,,,,,,,,,,,,,,,
,,04,,,,,front,,,,,,,,,,,,,,,
,,05,,,,,rear,,,,,,,,,,,,,,,
,,06,,,,,detail,,,,,,,,,,,,,,,
```

Pin an approved product reference by ID and exact version for each SKU. Include its digest and applicable chunk IDs or equivalent exact source locations in the labels. If supplying an export, retain its approval provenance and the version that the export represents. Record the pinned rubric and criterion keys before running any evaluation.

## Independent label template

Use one row per claim or rubric label. Record `assessable` or `unassessable` in the assessability column and `supported`, `contradicted`, or `indeterminate` in the evidence verdict column. Record the expected rubric state as `met`, `partial`, `needs_work`, or `not_assessable` when the row labels a criterion. Coordinates use the oriented photo, with origin at the top left.

```csv
slot,claim_id,claim_or_property,assessability,evidence_verdict,reason,image_region,x_min,y_min,x_max,y_max,reference_id,reference_version,exact_reference_location,criterion_key,expected_rubric_state,eligible_claim_ids,expected_employee_feedback,labeler_id,labeled_at,adjudicator_id,adjudicated_at
```

For each image, provide independently supported visual findings where the photo allows them, a plausible unsupported or false assertion for containment testing, and an expected abstention or a reason the selected criterion can be fully assessed. Label the useful findings that should survive independently of any rejected claim. Record whether each rubric outcome depends on an image region, a pinned approved reference, or both. Lock label versions before model use and preserve disagreements with an adjudication note.

Mark a cropped, occluded, ambiguous, or hidden property `unassessable` from that view. Textile composition, construction, hidden attributes, and SKU identity require appropriate provenance or authoritative evidence. Appearance alone supplies no such label. A reference-only fact may be assessed separately when the pinned rubric permits it. For the proposed diagnostic, select one of these approved photos with a measurable visible feature and a separate property that warrants abstention.

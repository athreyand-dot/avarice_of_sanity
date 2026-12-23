# Load the synthetic garment fixtures

Use a disposable Kalai instance with its own database and uploads. The tenant is **Kalai Validation Lab**, slug `kalai-validation-lab`. Use the ordinary tenant-admin and employee roles. Keep the test labels and reports on the evaluation machine.

## Upload order

1. Create the tenant and an Admin with the existing bootstrap script. From `backend`, set `PYTHON_DOTENV_DISABLED=1`, set `DATABASE_URL` and `STORAGE_PATH` to new local paths, supply a disposable `SECRET_KEY` through the process environment, and run migrations. With the app stopped and the same database settings, run:

   ```powershell
   python -m alembic upgrade head
   python -m scripts.bootstrap_admin --username garment-admin --email garment-admin@example.com --tenant-name "Kalai Validation Lab" --tenant-slug kalai-validation-lab
   ```

   Start the local backend with the same settings. Create local employee invitations via `POST /api/invitations` and redeem them through registration. Use four test users, one for each assigned role in the dataset manifest. Reserved mailbox names such as `garment-copywriter@example.com` work for local registration. Invitations can be redeemed using the returned token. Keep credentials private. For admin API calls, send the Admin bearer token and the disposable tenant's `X-Tenant-ID` if tenant selection is needed.

2. Create products through `POST /api/products`. Send each `catalog_create_payload` from [product-catalog.json](manifests/product-catalog.json) in this order. Record the API's numeric IDs. The brand field is a string on the product and reference schemas. The SKU is the exact catalog name used by submission title matching. The full garment name is in the display attribute and approved reference. Keep specifications in the product references so the limited and absent knowledge conditions stay controlled.

   | Catalog name | Garment | Brand |
   | --- | --- | --- |
   | KAI-TS-001 | Classic Crew Neck T-Shirt | Aster Apparel |
   | KAI-LG-002 | High-Rise Active Leggings | Veyra Active |
   | KAI-SH-003 | Everyday Formal Shirt | Aster Apparel |
   | KAI-BR-004 | Everyday High-Rise Brief | Veyra Active |

3. Approve Aster, then Veyra, using the two Markdown files in [brands](brands). To make the dataset's version numbers line up, use Admin `POST /api/references` with `approval_status: "approved"` and the file contents as `markdown_content`. The multipart upload-request endpoint creates a pending version. Its subsequent approval increments the version, so record the actual version if using that path. Use each record's slug, title, exact brand name, `category: "brand_guidelines"`, `subrole: "all"`, `task_type: "product_description"` and empty `product_ids`.

4. For each product in catalog order, create its historical Markdown as reference v1, then immediately update the **same reference ID** with its current Markdown to create v2. Run reviews after the update. Use the metadata in [reference-versions.json](manifests/reference-versions.json), `category: "product_truth"`, `subrole: "all"`, `task_type: "product_description"`, and a one-item `product_ids` array with the mapped ID from step 2. For the update, use `PUT /api/references/{id}` with the current title/content and `approval_status: "approved"`. The historical file's superseded label describes its role after the update. The application stores the history entry when it writes the new version. Verify that the current record shows v2 approved before using the case.

   | Order | Create historical v1 | Update to current v2 |
   | --- | --- | --- |
   | 1 | [T-shirt v1](references/superseded/kai-ts-001-v1.md) | [T-shirt v2](references/current/kai-ts-001-v2.md) |
   | 2 | [Leggings v1](references/superseded/kai-lg-002-v1.md) | [Leggings v2](references/current/kai-lg-002-v2.md) |
   | 3 | [Shirt v1](references/superseded/kai-sh-003-v1.md) | [Shirt v2](references/current/kai-sh-003-v2.md) |
   | 4 | [Brief v1](references/superseded/kai-br-004-v1.md) | [Brief v2](references/current/kai-br-004-v2.md) |

5. Import the supported general rubric configuration into the disposable tenant. Record the returned IDs and match each by modality and role.

   ```powershell
   python -m scripts.import_rubric --file evaluation/garment_validation_v1/rubrics/garment-rubrics-v1.json --tenant-slug kalai-validation-lab
   ```

6. Configure the two existing-schema task definitions using the `tasks` entries in [dataset-manifest.json](dataset-manifest.json). Create a tenant definition via `POST /api/task-definitions` with `scope: "tenant"` and the task's `id` as `key`. Post the version via `POST /api/task-definitions/{id}/versions`, using the fields below. Publish via `POST /api/task-definitions/{id}/versions/{version_id}/publish` and record the returned IDs. Seeded CLI executions use the fixture keys directly as IDs. The API assigns its own IDs.

   | Version field | Value |
   | --- | --- |
   | `name`, `description` | Task `name` and `objective` respectively |
   | `expected_deliverables` | Array containing the task's `deliverable` |
   | `review_work_types` | `["text"]` for listing copy, `["image"]` for listing image |
   | `professional_role_ids` | Task `subroles` |
   | `input_schema` | Required `brand` (brand), `product_id` (product), `task_type` (short_text), `task_objective` (long_text). Use labels Brand, Product, Task type and Work brief. |
   | `rubrics` | One entry per task role. Send `professional_role_id`, `work_type`, `selection_mode: "pinned"` and the matching `rubric_version_id`. |
   | `references`, `prerequisites` | Empty arrays. Normal scoped retrieval selects the approved product and brand documents. |

7. Keep the 12 approved front, rear and detail PNGs for review and comparison, ordered by catalog SKU and then front, rear and detail. To register an asset in the disposable instance, an authorized employee can send it to `POST /api/files/upload` as multipart `file`. Use the image manifest for identity, size, hash and fixture approval. The reference library accepts Markdown and there is no verified image-reference ingestion path in the formal runner. Upload image submissions separately under the employee who will submit them.

8. Process cases from [test-cases.json](manifests/test-cases.json) in numeric ID order. Text Markdown is the draft content for `content_text`. Image cases use only the case PNG as the primary upload. Keep JSON and CSV as internal evaluation files. Keep product catalog worksheets, report files, labels, control inputs and case manifests outside retrieval. The only Markdown approved for reference ingestion in the complete environment is listed in steps 3 and 4.

For controlled knowledge variants, use a fresh disposable instance for each reference state. Complete uses the current v2. Limited installs the respective [limited v2 Markdown](references/variants) in place of the complete current source. Absent omits the product truth for that SKU and keeps the brand guideline. Contradictory retains the historical v1 with the conflicting fixture fact and keeps only v2 current and approved for retrieval. Irrelevant preserves current v2 and adds approved alternative product, brand, task and foreign tenant distractors. The CLI prepares all four conditions automatically. Preserve the identical draft file and digest for every condition.

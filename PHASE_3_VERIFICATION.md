# Phase 3 Verification — Dynamic Task Definitions and Submission Schemas

## Implementation summary

Phase 3 adds database-backed, tenant-owned task definitions with stable IDs, immutable published versions, optional Mekanic-managed global templates, role associations, pinned responsibility versions, declarative input schemas, prerequisites, approved reference associations, and compatible generic-rubric selection.

Submissions can pin one published task version and exactly one performing professional role. Server-side validation enforces schema types, required values, selection options, entity ownership, upload authorization, and configured prerequisites. Incomplete submissions can be saved as drafts, but review revalidates the pinned version and rejects unmet requirements before evaluation. Evaluation context includes the task version and inputs; evaluation events retain task, input, reference, responsibility, and rubric snapshots.

Dynamic tasks use the existing generic text/image evaluators, including when the selected role is Copywriter. Legacy submissions and the specialized Copywriter path remain unchanged. No new review modality, executable configuration, external integration, automatic workflow, or paid inference was added.

## Modified files

- `backend/app/models.py` — task definition/version, association, submission, and evaluation snapshot models.
- `backend/alembic/versions/0014_dynamic_task_definitions.py` — additive schema migration after revision 0013.
- `backend/app/schemas.py` — task configuration, validation, submission, and snapshot schemas.
- `backend/app/task_definitions.py` — task APIs, authorization, audit logging, publication checks, field validation, prerequisite resolution, and responsibility merging.
- `backend/app/main.py` — task-bound submission/review gates, version pinning, rubric selection, generic evaluation context, and snapshot assembly.
- `backend/app/adaptive_retrieval.py` — task context planning and exact-version task-reference retrieval/diagnostics.
- `backend/app/evaluations.py` and `backend/app/ai_provider.py` — generic evaluator context and instruction handling.
- `backend/tests/test_phase1.py` — task validation, drafts, version pinning, generic Copywriter evaluation, tenant isolation, and retrieval-plan tests.
- `kalai-frontend/src/App.tsx` — task management route/UI, typed dynamic submission fields, role attribution, validation feedback, and draft submission.
- `PHASE_3_VERIFICATION.md` — verification record.

## Database and migration results

- Migration `0014_dynamic_task_definitions` upgraded an isolated SQLite database from an empty schema and reported revision `0014_dynamic_task_definitions (head)`.
- Migration is additive; existing submissions retain nullable task fields and existing evaluation history remains readable.
- Automated tests use isolated databases and temporary storage. The UI acceptance run also used a temporary SQLite database and temporary upload/cache directories.
- Published versions are immutable through the task API. Editing is limited to drafts; publishing creates a new version. Submissions retain the selected version even if a later version is published or the definition is archived.

## API contracts

- `GET /api/task-definitions` — active published task versions visible to the caller’s tenant/role; managers also receive drafts for configuration.
- `GET /api/task-definitions/options?scope=tenant|global` — eligible roles, responsibilities, approved references, tenant products, and generic rubric versions for authorized managers.
- `POST /api/task-definitions` — create a tenant definition or Mekanic-managed global template.
- `POST /api/task-definitions/{id}/versions` and `PUT /api/task-definitions/{id}/versions/{version_id}` — create or update an unpublished version.
- `POST /api/task-definitions/{id}/versions/{version_id}/publish` — validate associations and publish the immutable version.
- `POST /api/task-definitions/{id}/instantiate` — create an independent tenant copy of a global template; unresolved responsibility mappings remain explicit and block publication.
- `POST /api/task-definitions/{id}/archive` — archive a definition without changing existing submissions.
- `POST /api/task-definitions/{id}/validate` — deterministic input and prerequisite validation; no AI call.
- `POST /api/submissions` accepts the legacy submission fields plus `task_definition_id`, `task_version_id`, `performing_role_id`, `task_inputs`, and `save_as_draft`.
- `GET /api/submissions/{id}/task-inputs` returns the original pinned schema and saved values for the authorized owner of a task-bound draft, including drafts whose task definition has since been archived.
- `PUT /api/submissions/{id}/task-inputs` merges supplied values with saved draft inputs, validates them against the pinned version, and allows incomplete drafts to be saved. It rejects invalid values, unauthorized artifacts, non-owner edits, and any submission that is no longer a draft.
- Review endpoints revalidate the pinned task version and return structured unmet-prerequisite details before evaluator invocation.

## Authorization matrix

| Action | User | Admin | Mekanic |
|---|---|---|---|
| List tenant tasks | Active tasks for an assigned eligible role | Tenant tasks and drafts | Tenant tasks and drafts |
| Submit/validate task | Must be a tenant member and select an assigned eligible role | Same membership and role checks | Same membership and role checks |
| Create/edit/publish/archive tenant tasks | No | Yes, within selected tenant | Yes, subject to existing tenant access |
| Manage global templates and instantiate them | No | No | Yes |
| Read/write submissions, references, products, and evaluations | Existing tenant-scoped permissions | Existing tenant-scoped permissions | Existing Mekanic permissions |

Task lookups return not-found for definitions owned by another tenant. Existing role assignments, User/Admin/Mekanic boundaries, and tenant filters are preserved.

## Test results

- Backend: **99 passed, 2 skipped**, one existing Starlette/AnyIO deprecation warning.
- Frontend: `npm run lint` passed without warnings; `npm run build` passed (`tsc -b` and Vite production build).
- Python: `python -m compileall -q app` passed.
- Migration: isolated SQLite upgrade reached `0014_dynamic_task_definitions (head)`.
- Evaluation verification was mocked with the existing test provider. No paid inference calls were made.
- Live AI accuracy remains **unverified**.

## Remaining-gap acceptance verification

Executed with dedicated isolated services and no paid inference calls.

| Requirement | Status | Evidence |
|---|---|---|
| Test environment safety | PASS | Existing development listeners were identified on 8000 (PID 16288) and 5173 (PID 39484). Dedicated acceptance services used 8301 (PID 36488) and 5181 (PID 29096), with CORS limited to the frontend origin. The acceptance database is `sqlite:///C:/Users/Percy_Venom/Downloads/POC - Mass Unemployment/backend/phase3_acceptance.db`; storage is `C:/Users/Percy_Venom/Downloads/POC - Mass Unemployment/backend/storage/phase3_acceptance/uploads`; embedding cache is `C:/Users/Percy_Venom/Downloads/POC - Mass Unemployment/backend/storage/phase3_acceptance/embeddings`. The backend process started with `GROQ_API_KEY` explicitly empty and dotenv disabled. |
| Realistic cross-industry configuration | PASS | Separate isolated tenants were provisioned for Marketing, Manufacturing, Software, and Accounting with the tenant roles Copywriter, Quality Inspector, QA Engineer, and Accounts Executive. Each tenant has an industry-specific published task, role responsibilities, an approved reference, and a compatible generic text rubric. Existing marketing roles were not used as substitutes. |
| Product and brand validation | PASS | Marketing has tenant product `Aurora Home` with brand `Aurora`. A brand/product mismatch and a cross-tenant product ID both returned HTTP 422. Software and Accounting tasks require neither brand nor product. Manufacturing product selection and brand-derived context were verified through task inputs. |
| Approved-reference integration | PASS | Marketing, Manufacturing, Software, and Accounting have approved version-1 task references. Exact task-reference versions, responsibility-reference links, tenant filtering, and task-role/rubric associations were inspected. Marketing's reference and responsibility were advanced together from version 1 to version 2 after the initial fixture mismatch; stale and unapproved handling is covered by the existing suite. No cross-tenant reference was substituted. |
| Artifact upload | PASS | Live isolated API uploads accepted valid Markdown, JPEG, and PNG, and rejected unsupported text and PNG bytes supplied with a `.jpg` filename with HTTP 400/415 responses. Existing suite coverage includes ownership, tenant, size, content type, signature, integrity, and S3 restrictions. |
| Draft completion | PASS | An isolated browser acceptance created an incomplete task-bound draft, reloaded its detail page, confirmed the original application value persisted, added the remaining required fields and a Markdown evidence artifact, then saved successfully. Server validation reported missing requirements before completion and all prerequisites satisfied afterward. Backend regression confirmed unauthorized-owner, cross-tenant, and foreign-artifact edits are denied; a newer published version and archived task definition do not migrate or prevent editing the original pinned version; and reviewed/finalized drafts cannot be edited or mutate evaluation snapshots. |
| Mocked end-to-end evaluation | PASS | Mocked Input -> Review -> Output passed for Marketing, Manufacturing, Software, and Accounting. The additional existing-draft browser flow entered the standard review workflow using the isolated mock provider. Rendered and retrieved results retained the task name/version, performing role, completed task inputs, evidence file ID, and evaluation snapshot. |
| Legacy Copywriter preservation | PASS | The complete backend suite verifies legacy Copywriter scoring, gates, and routing remain distinct from dynamic generic evaluation. No production routing or Groq configuration was changed. |
| Regression and reporting | PASS | Complete backend suite: 99 passed, 2 skipped, one existing Starlette/AnyIO deprecation warning. Frontend `npm run lint` passed without warnings; `npm run build` passed (`tsc -b` and Vite production build). Browser login, draft editing, artifact upload, prerequisite completion, and mocked evaluation rendering passed on isolated ports 5181/8301. |
| Live AI verification | NOT TESTED | Groq credentials were deliberately disabled. No paid inference call was made. Live inference accuracy is not verified. |

### Final isolation evidence

- Migration: isolated database reached `0014_dynamic_task_definitions (head)`.
- Existing development database: read-only verification found **0** rows for `phase3-ui-acceptance@example.com`.
- Existing database cleanup status: no record remains in the read-only user query, so there was no associated tenant, membership, submission, upload, evaluation, or auth record to report; no deletion was performed.
- Existing services on 8000/5173 and the existing development database/storage were not used for mutations.
- Acceptance mutations were restricted to the dedicated database and storage/cache directories under `backend/phase3_acceptance.db` and `backend/storage/phase3_acceptance/`.
- Remaining-gap acceptance used a new session-isolated SQLite database and storage under `C:\Users\Percy_Venom\.copilot\session-state\9dec7fce-8740-4c9c-8630-b47ea1451628\files\phase3-draft-edit-acceptance.db` and `...\phase3-draft-edit-storage\`. The backend started with `PYTHON_DOTENV_DISABLED=1` and an explicitly empty `GROQ_API_KEY`; evaluation was monkeypatched to an offline deterministic provider. Vite used `envDir: false` and `VITE_API_BASE=http://127.0.0.1:8301`.
- Before mutation, ports 8301/5181 were confirmed free and the new database/storage paths absent. Existing services remained on 8000 (PID 16288) and 5173 (PID 39484); afterward, both PIDs were unchanged. Repository database files and storage were not selected for acceptance; the recorded modification times of `backend/kalai.db`, `backend/phase3_acceptance.db`, and `backend/storage` were unchanged.

### Remaining limitations

- Brand-only context: verified for software/accounting tasks that use no brand or product; a standalone brand-only productless field was not browser-tested.
- Existing task-bound draft editing is implemented and verified for the pinned task-input schema, including an uploaded supporting artifact. Editing remains restricted to the original owner while the submission is still a draft; reviewed/finalized submissions cannot be changed through this operation.
- Live Groq inference remains unverified.

## Acceptance scenario evidence

Four independent tenant task definitions were created and published through the task-management UI, each as version 1:

| Scenario | UI configuration and submission evidence |
|---|---|
| A. Marketing — Advertisement Copy | Configured Brand, Product, Audience, and Campaign objective; form rendered the two entity selectors and text fields. Saved an incomplete draft without brand/product entities. Review returned HTTP 409 with deterministic missing-field/entity findings. |
| B. Manufacturing — Packaging Inspection | Configured Product, Batch number, Seal condition (single selection), and Observed defects. UI rendered those fields and saved a draft with the product prerequisite incomplete. |
| C. Software — Bug Investigation | Configured application name, version, reproduction steps, expected behavior, and actual behavior, with no brand/product fields. Completed all task inputs and saved a draft. The review page showed the pinned task version, performing role, and inputs. |
| D. Accounting — Expense Verification | Configured invoice identifier, department, amount, and a required file artifact, with no brand/product fields. Saved a draft without the artifact; review returned HTTP 409 before evaluation. |
| E. Existing-draft editing — isolated browser acceptance | Created a task-bound draft with `application_name=Kalai Desktop` while leaving other required fields/artifact missing. Reloaded the detail page and confirmed the saved value persisted. Added version, reproduction steps, and a Markdown artifact, saved, and observed prerequisites clear. Ran the existing review workflow; the UI rendered mocked evaluation output and the stored evaluation snapshot retained task version 1, the performing role, all updated inputs, and the artifact ID. |

The UI test used existing professional roles (Copywriter, Creative Generation, Ad Analyst, and Media Buying) as the task associations; it did not create new role definitions or responsibility versions. Draft/review-gate scenarios did not invoke AI.

Automated regression tests verify immutable version pinning, draft submission and review gating, tenant isolation, exact-version task-reference planning, and that dynamic Copywriter tasks use the generic evaluator. The existing suite covers legacy Copywriter behavior.

## Remaining hardcoded dependencies

- Review modalities remain the existing `text` and `image`; `video` remains a label only.
- Legacy Copywriter routes, task-type enums, specialized scoring/gates, and legacy submission context remain intentionally hardcoded and unchanged. Dynamic tasks bypass that specialized evaluator path.
- Role-wide responsibilities still come from the existing professional responsibility registry; task-pinned responsibility versions are merged without dropping mandatory role-wide assessments.
- Rubric criteria and reference categories remain owned by the existing rubric and reference systems. Task definitions associate to them rather than copying their contents.
- Brand identity is represented by the existing tenant `Product.brand`; there is no separate Brand model/registry. A configured Brand field therefore selects a brand represented by a tenant product.

## Known limitations and unverified items

- The isolated UI tenant had no product records or approved reference documents. Brand/product inputs were rendered and correctly blocked review when missing, but successful entity selection and end-to-end task-reference retrieval were not browser-tested.
- The earlier four-industry browser run checked the missing-artifact gate without uploading a real artifact; the subsequent existing-draft browser acceptance uploaded a real Markdown artifact and completed mocked review. JPEG/PNG upload restrictions remain covered by the existing suite.
- Global-template instantiation and responsibility-copy resolution were implemented but not exercised in browser acceptance.
- The task UI derives deterministic required-field, entity, artifact, and reference prerequisites from schema/associations; it does not expose an arbitrary expression editor. Selection options themselves are validated as an allowlist.
- Live Groq inference and its accuracy were not tested.
- An initial browser attempt used already-running local services on ports 5173/8000 before their ownership was checked and created `phase3-ui-acceptance@example.com` in that existing app. No task configuration or submission was performed there. All subsequent acceptance work used isolated services, database, and storage. That first account was not removed because cleanup would require modifying the existing app’s database outside the isolated test environment.

## Manual UI testing instructions

1. Sign in as an authorized tenant Admin or Mekanic and open **Task definitions**.
2. Select tenant scope, add eligible roles, configure typed inputs, associate available approved references/responsibility versions/rubrics, and publish.
3. Use **Submit work** to select the task, select one assigned eligible performing role, enter task values, and save an incomplete draft. Reopen it from history and verify existing values remain populated.
4. Add missing inputs or artifacts in the draft detail editor and save. Confirm deterministic validation details clear only when the server-side prerequisites are satisfied; review remains blocked while required inputs, entity associations, approved references, or supporting artifacts are invalid.
5. In an isolated environment with a mocked provider, run the standard review workflow and verify the historical evaluation's task/input/reference/responsibility/rubric snapshots. Do not enable paid inference for this acceptance.
6. For global templates, sign in as Mekanic, create/publish a global template, instantiate it into a tenant, resolve any responsibility associations, then publish the tenant copy.

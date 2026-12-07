# Phase 2 Verification: Structured Professional Responsibilities

**Verification date:** 2026-12-01  
**Scope:** Responsibility resolution, adaptive retrieval, generic text/image evaluation, Copywriter compatibility, immutable evaluation history, and responsibility UI.  
**Inference policy:** No live or paid inference calls were made.

## Implementation summary

- Active responsibility versions are resolved for the submission tenant and assigned professional role, with the available brand, product, task, and submission context. Archived records are excluded from new evaluations. Tenant ownership and existing membership/role authorization checks remain in force.
- Retrieval planning includes applicable responsibility guidance and prioritizes evidence associated with mandatory responsibilities. Associated references are resolved by exact ID and version. Existing tenant, approval, role, brand, product, and task filters remain in effect for the initial query and bounded retries. Stale, unavailable, or unapproved associations are reported rather than silently replaced; missing evidence is explicit.
- The generic text and image evaluators receive structured responsibilities and return one assessment per mandatory responsibility, plus relevant advisory assessments. Supported states are `satisfied`, `partially_satisfied`, `not_satisfied`, `not_applicable`, `insufficient_evidence`, and `conflict_detected`.
- Returned responsibility IDs/versions, submission evidence, and reference ID/version citations are validated against the context actually supplied to evaluation. Unsupported or fabricated citations are rejected. Applicable conditions are descriptive context, not executable rules.
- Responsibility assessments do not alter rubric weights, submission completion, or pass/fail.
- New evaluation events store a responsibility snapshot using migration `0013_evaluation_responsibility_snapshots.py`. Later edits and archives do not rewrite earlier snapshots. The field is nullable to preserve legacy evaluation compatibility.
- Responsibilities optionally supplement the specialized Copywriter context and output. The Copywriter rubric, scoring, gates, required context, and no-responsibility behavior remain unchanged.
- Evaluation output renders compliance findings, missing evidence, conflicts, corrective guidance, and supporting reference sources within the existing output.
- Admins manage tenant-specific copies; Mekanic can manage global templates. Tenant copies remain independent of later global-template edits. Users see responsibility details only for their assigned roles and tenant; backend authorization remains authoritative.

## Verification results

| Check | Result |
|---|---|
| Complete backend test suite (`PYTHON_DOTENV_DISABLED=1 python -m pytest tests -q`) | **96 passed, 2 skipped, 1 third-party deprecation warning** |
| Frontend lint | **Passed** (`npm run lint`) |
| Frontend production build and TypeScript compilation | **Passed** (`npm run build`) |
| Migrations through 0013 on isolated SQLite | **Passed**; evaluation snapshot column verified |
| Deterministic mocked-inference regression coverage | **Passed** for text/image evaluation, arbitrary roles, mandatory/advisory and archived responsibilities, conditions, missing evidence, conflicts, invalid citations, stale references, tenant isolation, historical snapshots, and Copywriter compatibility |
| Browser tenant switching and refresh | **Passed** on isolated services using the same `media_buying` role in two tenants with different approved references and responsibilities; switching and refreshing changed the visible records and retained the selected tenant |
| Browser read-only User access | **Passed**; the assigned responsibility and tenant-specific approved reference were visible in Submit Work; User navigation exposed no role-management page or mutation controls |
| Browser Mekanic global-template management | **Passed**; global-template scope was available and a global responsibility was created and displayed with edit, history, and archive controls |
| Browser Admin global mutation controls | **Passed**; tenant configuration was available, while global-template scope and global edit/archive controls were not |
| Live AI accuracy | **Not measured**; no live inference was requested or performed |

The backend tests used their test module's unique disposable SQLite database and temporary storage; `PYTHON_DOTENV_DISABLED=1` prevented dotenv loading and `GROQ_API_KEY` was empty. Migrations through `0013_evaluation_responsibility_snapshots` were also applied to a separate isolated SQLite database for browser acceptance. The browser services used backend port 8013 and frontend port 5176 with temporary storage. The tenant-switch fixture used two tenants, the same assigned role, and tenant-specific responsibilities and approved references. All browser test data and services were disposable; existing development services and databases were not used.

The two skipped backend cases are optional/external integration checks. No live Groq call was enabled. The frontend repository has no dedicated UI test runner, so the evaluation-output component was validated by build and backend response tests, not by a browser-rendered mocked evaluation response.

## Requirement traceability

| Requirement | Implementation / evidence | Status |
|---|---|---|
| Resolve exact active, applicable responsibility versions and omit archived items | `backend/app/professional_responsibilities.py`, evaluation integration in `backend/app/main.py`; backend regression suite | PASS |
| Retrieve exact approved reference versions with scope filters and bounded retries | `backend/app/adaptive_retrieval.py`, `backend/app/reference_retrieval.py`; stale-reference and tenant-isolation regressions | PASS |
| Assess mandatory and relevant advisory items for text and image | `backend/app/evaluations.py`, `backend/app/ai_provider.py`, `backend/app/responsibility_evaluation.py`; deterministic mocked-inference tests | PASS |
| Report missing evidence/conflicts and reject fabricated citations | `backend/app/responsibility_evaluation.py`; invalid-citation, missing-evidence, conflict, and stale-reference tests | PASS |
| Preserve immutable evaluation history and legacy output compatibility | `backend/app/models.py`, migration `backend/alembic/versions/0013_evaluation_responsibility_snapshots.py`; snapshot regression tests | PASS |
| Preserve Copywriter scoring, gates, rubric, and behavior without responsibilities | `backend/app/copywriting.py`; `backend/tests/test_copywriting.py` | PASS |
| Display structured findings in existing evaluation output | `kalai-frontend/src/App.tsx`; frontend lint/build | PASS (rendered browser fixture not run) |
| Keep tenant responsibilities and references isolated across tenant switch/refresh | `kalai-frontend/src/App.tsx`; isolated browser acceptance and tenant-isolation backend tests | PASS |
| Allow assigned Users read-only responsibility access | `kalai-frontend/src/App.tsx`; isolated User browser acceptance and backend authorization tests | PASS |
| Reserve global responsibility-template management for Mekanic | `kalai-frontend/src/App.tsx`, backend authorization tests; isolated Mekanic create and Admin control-visibility checks | PASS |
| Preserve Input → Review → Output, upload restrictions, inference settings, and profession-agnostic behavior | Existing submission/evaluation pipeline and configuration retained; backend regressions and frontend build | PASS |
| Exclude dynamic task schemas, workflow discovery, feedback learning, and external integrations | No such features added in this phase | PASS |

## Remaining limitations

- Deterministic tests verify integration and validation, not whether a live model will assess responsibilities accurately. Live AI accuracy requires separately approved inference and human-reviewed evaluation data.
- The evaluation-output renderer was not exercised with a browser fixture because there is no dedicated frontend UI test harness. No live review was used as a substitute.
- Optional external integrations represented by the two skipped backend tests were not run.

## Manual acceptance instructions

Use an isolated database and storage location with the migrations applied; do not use production or an existing developer database.

1. Sign in as a tenant Admin and open **User subroles**; use the **Professional responsibilities** section.
2. Select a role, create multiple responsibilities, associate an approved reference, edit one item, archive another, and inspect version history.
3. Switch to a second tenant with the same professional role. Confirm that responsibilities and approved references belong to that tenant, then refresh and confirm the selected tenant persists without stale records.
4. Sign in as a User assigned to the role. Open **Submit Work** and expand **Your assigned professional responsibilities**. Confirm that assigned details and approved references are visible and that role-management or mutation controls are not available.
5. Sign in as Mekanic and select **Global responsibility templates**. Create or edit a global responsibility; confirm that global controls are unavailable to a tenant Admin and that tenant-specific copies remain independent.
6. For evaluation acceptance, use deterministic mocked inference to cover text/image assessments, citation validation, missing evidence, conflicts, and historical snapshots. Do not use live inference unless it is explicitly approved.

# Test Plan

**Project:** Problem 22 - AI-Powered Upskilling Recommendation and Automation System for Students  
**Course:** PES University Software Engineering Mini-Project  
**Requirements baseline:** SRS_Project22.docx (user-designated source of truth)  
**Document status:** Planned test cases; no test execution results recorded  
**Inspection date:** 5 November 2026

> **Guideline note:** The supplied Part-2 PDF was available, but its embedded font encoding prevented reliable extraction of the full text with available read-only tools. The PDF title and sprint headings were recoverable; its complete test-plan instructions could not be verified. This plan follows the test-plan contents and minimum of 8-10 test cases per implemented use case specified in the project request. Verify against the full PDF before submission.

## Table of contents

1. [Testing objectives](#1-testing-objectives)
2. [Test scope](#2-test-scope)
3. [Test environment and tools](#3-test-environment-and-tools)
4. [Entry, exit, and execution rules](#4-entry-exit-and-execution-rules)
5. [Unit testing strategy](#5-unit-testing-strategy)
6. [Integration testing strategy](#6-integration-testing-strategy)
7. [System testing strategy](#7-system-testing-strategy)
8. [Test cases](#8-test-cases)
   - [UC-01 Authentication](#uc-01-register-log-in-and-authenticate-req-1)
   - [UC-02 Catalog and profile](#uc-02-view-catalog-and-manage-own-profile-req-1-req-3)
   - [UC-03 Role selection and analysis](#uc-03-select-target-role-and-view-skill-gap-analysis-req-4)
   - [UC-04 Roadmap and progress](#uc-04-generate-roadmap-and-update-milestone-progress-req-5-req-6-req-8-partial)
   - [UC-05 Evidence and review](#uc-05-submit-evidence-and-process-mentoradmin-review-req-7-req-10-partial)
   - [UC-06 Admin roles](#uc-06-admin-views-and-creates-career-roles-req-10-partial)
   - [UC-07 Deadlines and alerts](#uc-07-set-deadlines-and-receive-reminders-and-milestone-alerts-req-9)
9. [Requirements-to-test traceability](#9-requirements-to-test-traceability)
10. [Defect recording and reporting](#10-defect-recording-and-reporting)
11. [Test execution record](#11-test-execution-record)

## Document revision history

| Version | Date | Change |
|---|---|---|
| 0.1 | 2026-11-05 | Initial Test Plan with 51 planned cases and blank execution results. |
| 0.2 | 2026-11-05 | Added contents/history; improved case table layout; reconciled documented contracts with inspected source while preserving all cases and expected results. |
| 0.3 | 2026-11-08 | Added role-based account administration and privilege-escalation cases for Issue #13. |

## 1. Testing objectives

1. Check implemented API behavior against SRS_Project22 requirements and inspected route/schema behavior.
2. Check valid and invalid inputs, authentication, role access, and student ownership boundaries.
3. Check that profile, gap analysis, roadmap, progress, and evidence workflows integrate through the API and database.
4. Provide a traceable test set for implemented use cases and identify SRS requirements with no implementation to test.
5. Leave Actual Result and Pass/Fail empty until each case is executed and evidence is recorded.

## 2. Test scope

### 2.1 In scope: implemented use cases

- UC-01: Register, log in, and authenticate.
- UC-02: View catalog and manage the current student's profile.
- UC-03: Select a target role and view skill-gap analysis.
- UC-04: Generate roadmap and update milestone progress.
- UC-05: Submit evidence and process mentor/admin review.
- UC-06: Admin views and creates career roles and manages account roles.

Each use case has at least eight test cases below. The expected results describe current code behavior, not a change to the SRS.

### 2.2 Out of scope for execution against current code

The following SRS behavior is absent and cannot be verified as implemented: GitHub import (REQ-2), evidence-derived skill mapping (part of REQ-3), roadmap sizing against weekly hours (part of REQ-5), not_interested status (part of REQ-6), automatic verification (part of REQ-7), periodic/automatic resequencing (REQ-8), assigned-mentor access and skill-list management (part of REQ-10). Email delivery for alerts is optional and requires SMTP configuration.

## 3. Test environment and tools

| Item | Planned environment |
|---|---|
| Backend | Python environment meeting backend/requirements.txt; FastAPI and SQLAlchemy |
| API tests | pytest and FastAPI TestClient/httpx, already listed in backend/requirements.txt |
| Database | Dedicated isolated SQLite test database; current workflow tests set DATABASE_URL to test_upskill.db |
| Frontend | Node.js/npm and React/Vite as listed in frontend/package.json |
| System test client | Current browser against local Vite frontend and local FastAPI API |
| Test data | Synthetic accounts and role/profile/evidence records only |
| External AI | Test default no-key fallback separately from configured external call; do not use a real key in committed test data |
| Results evidence | Record response/status, relevant database/UI observation, date, tester, and test run identifier in the blank fields or execution log |

No test execution was performed while preparing this document. Availability of the packages is based on the declared dependency files; versions actually used in a test run should be recorded.

## 4. Entry, exit, and execution rules

### 4.1 Entry criteria

- Confirm the authoritative SRS remains SRS_Project22.docx.
- Start from an isolated test database and known seeded catalog.
- Confirm the local API and frontend configuration and test account roles.
- Keep secrets and personal data out of test records.

### 4.2 Exit criteria

- Every applicable test case has an Actual Result, Pass/Fail, date, and tester recorded.
- Failures are linked to a defect/issue and retested after correction.
- Requirements with no implementation remain reported as gaps; they are not marked passed.
- No test result is inferred from source inspection.

### 4.3 Execution rules

- Follow each case in order. Reset account/database state when preconditions require a clean account.
- Record the actual HTTP status/body or UI result and relevant evidence.
- Mark Pass only when the observed result matches the expected result; otherwise mark Fail and link a defect.
- A blank result field means not yet executed.

## 5. Unit testing strategy

Test small validation and business rules independently where practical:

- Pydantic validation for email, password length, score bounds, list sizes, URL, and role payload.
- Authentication token creation/decoding and role dependency behavior.
- Gap calculation, priority ordering, and match-score calculation.
- Local recommendation fallback, curated link selection, and malformed/unavailable optional AI response handling.
- Progress status validation and skill-score update rule.
- Evidence review state transition and role creation score validation.

Current code places many business rules inside route handlers. Pure functions can be unit tested directly; where logic is not separated, use focused API tests rather than claiming isolated unit coverage.

## 6. Integration testing strategy

Use FastAPI TestClient with an isolated SQLite database to check:

- Route, Pydantic schema, authentication dependency, ORM, and database interactions.
- Student ownership checks for roadmap and evidence operations.
- Profile data flowing into gap report and roadmap.
- Progress and evidence review updates flowing back into profile/roadmap state.
- Admin-created roles and skills appearing in the catalog.

Do not point tests at a user's populated local database. The current test module uses a file-backed test database and drops/recreates its schema at module import; preserve isolation when running it.

## 7. System testing strategy

With the API and Vite frontend running locally, manually verify complete browser workflows for student, mentor, and admin roles. Check visible loading/error/success feedback, route navigation, saved state after refresh, role-specific screens, and external-link behavior. Keep a browser/version and screen size record for each run.

System testing must not use production accounts or a real external AI key unless separately authorized and configured for a controlled test.

## 8. Test cases

All cases below are planned and unexecuted. Actual Result and Pass/Fail are intentionally blank.

### UC-01: Register, log in, and authenticate (REQ-1)

| ID | Preconditions, steps, and test data | Expected result | Actual Result | Pass/Fail |
|---|---|---|---|---|
| TC-01 | **Preconditions:** Clean test DB; email unused<br>**Steps:** POST /api/auth/register<br>**Test data:** Name Sam Student; email sam1@example.test; password valid length | HTTP 201; token returned; user role is student |  |  |
| TC-02 | **Preconditions:** Email unused<br>**Steps:** Register with malformed email<br>**Test data:** sam-at-example | HTTP 422 validation error; no account created |  |  |
| TC-03 | **Preconditions:** Email unused<br>**Steps:** Register with short password<br>**Test data:** Password abc | HTTP 422 validation error |  |  |
| TC-04 | **Preconditions:** Account already registered<br>**Steps:** Register same email again<br>**Test data:** Existing email, valid fields | HTTP 409 duplicate-account response |  |  |
| TC-05 | **Preconditions:** Valid account exists<br>**Steps:** POST /api/auth/login with matching credentials<br>**Test data:** Registered email/password | HTTP 200; token and user returned |  |  |
| TC-06 | **Preconditions:** Valid account exists<br>**Steps:** Login with wrong password<br>**Test data:** Correct email; wrong password | HTTP 401; no token returned |  |  |
| TC-07 | **Preconditions:** No token<br>**Steps:** GET /api/me<br>**Test data:** No Authorization header | HTTP 401 |  |  |
| TC-08 | **Preconditions:** Student token available<br>**Steps:** GET /api/mentor/reviews with student token<br>**Test data:** Bearer token for student | HTTP 403 role denial |  |  |

### UC-02: View catalog and manage own profile (REQ-1, REQ-3)

| ID | Preconditions, steps, and test data | Expected result | Actual Result | Pass/Fail |
|---|---|---|---|---|
| TC-09 | **Preconditions:** API started; seeded catalog available<br>**Steps:** GET /api/catalog<br>**Test data:** No body | HTTP 200; skills and roles arrays returned |  |  |
| TC-10 | **Preconditions:** Student account/token<br>**Steps:** GET /api/profile<br>**Test data:** Student bearer token | HTTP 200; current user's profile and profile arrays returned |  |  |
| TC-11 | **Preconditions:** No token<br>**Steps:** GET /api/profile<br>**Test data:** No Authorization header | HTTP 401 |  |  |
| TC-12 | **Preconditions:** Student token; valid skill IDs from catalog<br>**Steps:** PUT /api/profile<br>**Test data:** weekly_hours 7; one skill score 65; one course and one project | HTTP 200 saved true; GET profile returns saved values |  |  |
| TC-13 | **Preconditions:** Student token<br>**Steps:** Save profile with score above range<br>**Test data:** Skill score 101 | HTTP 422; profile not accepted |  |  |
| TC-14 | **Preconditions:** Student token; existing catalog skill<br>**Steps:** Save profile with duplicate skill_id entries<br>**Test data:** Same skill_id appears twice | HTTP 422 duplicate-skill validation response |  |  |
| TC-15 | **Preconditions:** Student token<br>**Steps:** Save profile with unknown skill ID<br>**Test data:** skill_id 999999 | HTTP 422 unknown-skill response |  |  |
| TC-16 | **Preconditions:** Student token<br>**Steps:** Save profile with weekly hours below minimum<br>**Test data:** weekly_hours 0 | HTTP 422 validation error |  |  |
| TC-17 | **Preconditions:** Student token; profile already has a skill<br>**Steps:** Replace profile skills and experiences, then GET profile<br>**Test data:** Existing skill plus a different valid skill | HTTP 200; submitted profile is returned and existing state is updated according to PUT behavior |  |  |

### UC-03: Select target role and view skill-gap analysis (REQ-4)

| ID | Preconditions, steps, and test data | Expected result | Actual Result | Pass/Fail |
|---|---|---|---|---|
| TC-18 | **Preconditions:** Student token; seeded role exists<br>**Steps:** PUT /api/target<br>**Test data:** Existing role_id | HTTP 200 saved true |  |  |
| TC-19 | **Preconditions:** Student token<br>**Steps:** Select nonexistent role<br>**Test data:** role_id 999999 | HTTP 404 career role not found |  |  |
| TC-20 | **Preconditions:** Student token; no target selected<br>**Steps:** GET /api/analysis<br>**Test data:** No body | HTTP 400 choose-target response |  |  |
| TC-21 | **Preconditions:** Student token; target saved; no manual skill scores<br>**Steps:** GET /api/analysis<br>**Test data:** Seeded Full-Stack Developer role | HTTP 200; report includes role, match_score, profile_summary, gaps |  |  |
| TC-22 | **Preconditions:** Student token; target role and known skill score saved<br>**Steps:** GET /api/analysis<br>**Test data:** Score below required score | Gap equals max(0, required-current) for that skill |  |  |
| TC-23 | **Preconditions:** Student token; profile/role saved<br>**Steps:** GET /api/analysis<br>**Test data:** Valid data with at least two gaps | Gaps are ordered by priority, then gap, then skill name as implemented |  |  |
| TC-24 | **Preconditions:** Student token; role has requirements<br>**Steps:** GET /api/analysis<br>**Test data:** Set one skill score at or above required score | That skill's gap is 0 and its priority is 0 |  |  |
| TC-25 | **Preconditions:** Mentor/admin token<br>**Steps:** GET /api/analysis<br>**Test data:** Non-student role token | HTTP 403 because endpoint requires student role |  |  |

### UC-04: Generate roadmap and update milestone progress (REQ-5, REQ-6, REQ-8 partial)

| ID | Preconditions, steps, and test data | Expected result | Actual Result | Pass/Fail |
|---|---|---|---|---|
| TC-26 | **Preconditions:** Student token; no target role<br>**Steps:** POST /api/roadmap/generate<br>**Test data:** No body | HTTP 400 choose-target response |  |  |
| TC-27 | **Preconditions:** Student token; target role and gaps exist<br>**Steps:** POST /api/roadmap/generate<br>**Test data:** Valid profile and seeded role | HTTP 200; roadmap array returned with ordered items and reasons |  |  |
| TC-28 | **Preconditions:** Student token; roadmap exists<br>**Steps:** GET /api/roadmap<br>**Test data:** No body | HTTP 200; current student's roadmap ordered by order field |  |  |
| TC-29 | **Preconditions:** Student token; own roadmap item exists<br>**Steps:** PATCH roadmap item<br>**Test data:** status in_progress | HTTP 200; returned status is in_progress |  |  |
| TC-30 | **Preconditions:** Student token; own roadmap item exists<br>**Steps:** PATCH roadmap item<br>**Test data:** status not_interested | HTTP 422; only the three implemented status values are accepted |  |  |
| TC-31 | **Preconditions:** Student token; own roadmap item exists<br>**Steps:** PATCH roadmap item<br>**Test data:** status completed, performance_score 90 | HTTP 200; item completed and skill estimate is increased/created according to implementation |  |  |
| TC-32 | **Preconditions:** Different student token; another student's item exists<br>**Steps:** PATCH other student's item<br>**Test data:** valid status | HTTP 404 item not found |  |  |
| TC-33 | **Preconditions:** Mentor token<br>**Steps:** GET /api/roadmap<br>**Test data:** No body | HTTP 403 because endpoint requires student role |  |  |

### UC-05: Submit evidence and process mentor/admin review (REQ-7, REQ-10 partial)

| ID | Preconditions, steps, and test data | Expected result | Actual Result | Pass/Fail |
|---|---|---|---|---|
| TC-34 | **Preconditions:** Student token; own roadmap item exists<br>**Steps:** POST /api/evidence<br>**Test data:** Own item_id; https://example.test/proof; note optional | HTTP 201; evidence pending; linked item becomes in_progress |  |  |
| TC-35 | **Preconditions:** Student token; own roadmap item exists<br>**Steps:** Submit invalid URL<br>**Test data:** URL not a valid URL | HTTP 422 validation error |  |  |
| TC-36 | **Preconditions:** Student token<br>**Steps:** Submit evidence for nonexistent item<br>**Test data:** item_id 999999; valid URL | HTTP 404 roadmap item not found |  |  |
| TC-37 | **Preconditions:** Student token; another student's item exists<br>**Steps:** Submit evidence for other user's item<br>**Test data:** Other item_id; valid URL | HTTP 404 roadmap item not found |  |  |
| TC-38 | **Preconditions:** Student has submitted evidence<br>**Steps:** GET /api/evidence/mine<br>**Test data:** Student bearer token | HTTP 200; current student's evidence returned newest first |  |  |
| TC-39 | **Preconditions:** Student token<br>**Steps:** GET /api/mentor/reviews<br>**Test data:** Student bearer token | HTTP 403 |  |  |
| TC-40 | **Preconditions:** Mentor token; pending evidence exists<br>**Steps:** GET /api/mentor/reviews<br>**Test data:** Mentor bearer token | HTTP 200; pending evidence appears in shared queue |  |  |
| TC-41 | **Preconditions:** Mentor token; evidence is pending<br>**Steps:** PATCH review with approval<br>**Test data:** status approved; reviewer note | HTTP 200; evidence approved; roadmap item completed and skill estimate adjusted |  |  |
| TC-42 | **Preconditions:** Mentor token; evidence is pending and item in progress<br>**Steps:** PATCH review with rejection<br>**Test data:** status rejected; reviewer note | HTTP 200; evidence rejected; item returns to not_started as implemented |  |  |
| TC-43 | **Preconditions:** Mentor token; pending evidence exists<br>**Steps:** PATCH review with invalid status<br>**Test data:** status pending | HTTP 422 review status validation response |  |  |
| TC-68 | **Preconditions:** Student token; own roadmap item exists<br>**Steps:** POST multipart evidence with PDF file and note<br>**Test data:** Valid PDF signature, filename, and item id | HTTP 201; evidence is pending, stored under a generated name, and listed for the student and mentor |  |  |
| TC-69 | **Preconditions:** Student token; own roadmap item exists<br>**Steps:** Upload an executable extension or mismatched file contents<br>**Test data:** .exe file or HTML named .pdf | HTTP 415; file is rejected and no stored upload remains |  |  |
| TC-70 | **Preconditions:** Student token; own roadmap item exists<br>**Steps:** Upload a file larger than 10 MB<br>**Test data:** 10 MB + 1 byte | HTTP 413; file is rejected and no stored upload remains |  |  |
| TC-71 | **Preconditions:** File evidence submitted by one student<br>**Steps:** Student owner and mentor download it; another student attempts download; mentor approves it<br>**Test data:** Valid evidence id and tokens | Owner/mentor downloads succeed, other student gets HTTP 404, and normal approval completes the milestone |  |  |

### UC-06: Admin views and creates career roles (REQ-10 partial)

| ID | Preconditions, steps, and test data | Expected result | Actual Result | Pass/Fail |
|---|---|---|---|---|
| TC-44 | **Preconditions:** Admin token<br>**Steps:** GET /api/admin/roles<br>**Test data:** No body | HTTP 200; seeded role array returned |  |  |
| TC-45 | **Preconditions:** Student token<br>**Steps:** GET /api/admin/roles<br>**Test data:** No body | HTTP 403 |  |  |
| TC-46 | **Preconditions:** Admin token<br>**Steps:** POST /api/admin/roles<br>**Test data:** Unique name, description, skills map with score 50 | HTTP 201; role id/name/description returned |  |  |
| TC-47 | **Preconditions:** Admin token; role exists<br>**Steps:** POST duplicate role name<br>**Test data:** Existing role name | HTTP 409 duplicate-role response |  |  |
| TC-48 | **Preconditions:** Admin token<br>**Steps:** Create role with score above 100<br>**Test data:** skills: {Python: 101} | HTTP 422 skill score range response |  |  |
| TC-49 | **Preconditions:** Student token<br>**Steps:** POST /api/admin/roles<br>**Test data:** Otherwise valid role payload | HTTP 403 |  |  |
| TC-50 | **Preconditions:** Admin token<br>**Steps:** POST role with missing/invalid required fields<br>**Test data:** Missing name or skills not an object | HTTP 422 validation error |  |  |
| TC-51 | **Preconditions:** Admin token; role not previously present<br>**Steps:** Create role, then GET /api/catalog<br>**Test data:** New role with a new skill | HTTP 201 on create; catalog includes created role and skill requirement |  |  |
| TC-52 | **Preconditions:** Student, mentor, and admin accounts exist<br>**Steps:** Log in with each role<br>**Test data:** Valid credentials | HTTP 200 and role-specific user returned for all roles |  |  |
| TC-53 | **Preconditions:** Admin token<br>**Steps:** GET /api/admin/users<br>**Test data:** Existing accounts | HTTP 200 with id/name/email/role only; no password hashes |  |  |
| TC-54 | **Preconditions:** Admin and student accounts exist<br>**Steps:** PATCH another user's role to mentor<br>**Test data:** role mentor | HTTP 200; subsequent login/session identifies mentor role |  |  |
| TC-55 | **Preconditions:** Admin token<br>**Steps:** PATCH own role<br>**Test data:** role student | HTTP 403; admin role remains unchanged |  |  |
| TC-56 | **Preconditions:** Student token<br>**Steps:** POST registration with role admin or PATCH admin role endpoint<br>**Test data:** Attempted role escalation | Registration remains student and admin API returns HTTP 403 |  |  |
| TC-57 | **Preconditions:** No token or invalid token<br>**Steps:** GET /api/me or protected profile<br>**Test data:** Missing/invalid bearer credential | HTTP 401 |  |  |
| TC-58 | **Preconditions:** Student token<br>**Steps:** Read/change admin resources or mentor review queue<br>**Test data:** Valid student token | HTTP 403 |  |  |
| TC-59 | **Preconditions:** Two student accounts; first has profile and roadmap<br>**Steps:** Second reads its own profile/roadmap and attempts first student's item update<br>**Test data:** First student's item id | Only second student's data is returned; cross-student update returns HTTP 404 |  |  |

### UC-07: Set deadlines and receive reminders and milestone alerts (REQ-9)

| ID | Preconditions, steps, and test data | Expected result | Actual Result | Pass/Fail |
|---|---|---|---|---|
| TC-60 | **Preconditions:** Student token; own roadmap item exists<br>**Steps:** PATCH its deadline with an ISO timestamp and UTC offset<br>**Test data:** Local time with +05:30 offset | HTTP 200; deadline is returned normalized to UTC |  |  |
| TC-61 | **Preconditions:** Student token; own roadmap item exists<br>**Steps:** PATCH deadline without an offset | HTTP 422; ambiguous local timestamp rejected |  |  |
| TC-62 | **Preconditions:** Student token; item is due within 24 hours<br>**Steps:** Run reminder sweep; GET /api/alerts | One due-soon alert exists and its timestamp is correct |  |  |
| TC-63 | **Preconditions:** Student token; item deadline has passed<br>**Steps:** Run reminder sweep repeatedly | One overdue alert exists for that deadline |  |  |
| TC-64 | **Preconditions:** Student token; due-soon alert exists<br>**Steps:** Change or clear the deadline; GET /api/alerts | Alert for the previous deadline is no longer shown |  |  |
| TC-65 | **Preconditions:** Student token; roadmap has four or more milestones<br>**Steps:** Complete enough milestones to cross 25%, 50%, 75%, and 100% | One alert is created for each crossed threshold, without duplicates |  |  |
| TC-66 | **Preconditions:** Student owns an alert<br>**Steps:** Mark own alert read, then try another user's alert | Own alert becomes read; other user's alert returns HTTP 404 |  |  |
| TC-67 | **Preconditions:** SMTP is configured<br>**Steps:** Trigger an alert, then poll repeatedly | One email attempt is made; in-app alert remains available |  |  |

## 9. Requirements-to-test traceability

**Status labels:** Implemented means the described behavior is present; Partially implemented means only some SRS behavior is present; Missing means no implementation was found. A planned test ID is not evidence of execution or a pass.

The test IDs below are planned coverage. “Not implemented” means the requirement is not covered by current implementation behavior; it is not a passing test result.

| SRS ID | Requirement summary | Planned test coverage | Current implementation status |
|---|---|---|---|
| REQ-1 | Account and manual profile | TC-01 to TC-17 | Implemented: account and manual profile paths exist |
| REQ-2 | GitHub linking/import | None | Missing |
| REQ-3 | Skill taxonomy and proficiency | TC-12 to TC-17, TC-21 to TC-24 | Partially implemented: manual scores and seeded skill names only |
| REQ-4 | Select target role and ranked gap report | TC-18 to TC-25 | Implemented with deterministic scoring |
| REQ-5 | Ordered resources/projects/certifications paced by weekly time budget | TC-26 to TC-28 | Partially implemented: ordering/content exist; time budgeting does not |
| REQ-6 | Explain rationale and allow completion/in-progress/not-interested | TC-29 to TC-30 | Partially implemented: rationale and three states; not_interested absent |
| REQ-7 | Upload/link proof and automatic/mentor verification | TC-34 to TC-43, TC-68 to TC-71 | Partially implemented: URL or PDF/PNG/JPEG file (10 MB max) and manual mentor/admin review; automatic verification is absent |
| REQ-8 | Periodic recalculation and resequencing | TC-31 | Partially implemented: score changes on completion; no periodic/automatic roadmap update |
| REQ-9 | Reminders and milestone alerts | TC-60 to TC-67 | Implemented in-app with optional SMTP email delivery |
| REQ-10 | Assigned mentor review; admin catalog and skill list | TC-40 to TC-59 | Partially implemented: shared queue, role catalog creation, and admin account-role management; no assignment or standalone skill-management UI |

### 9.1 Test coverage gaps

The existing backend test module has twelve pytest workflow tests. These cover the student workflow, mentor evidence review and progress, deadline alert timing and deduplication, roadmap threshold alerts, optional email delivery, and core account/admin behavior.

Additional planned coverage includes invalid emails/passwords, profile score bounds and duplicate skills, target-role errors, gap priority/match boundaries, roadmap ownership, rejection transitions, invalid review states, admin payload validation, and AI fallback. Frontend/browser testing is not present in the repository.

The remaining missing SRS features listed in Section 2.2 need implementation decisions and acceptance criteria before executable test cases can be finalized.

## 10. Defect recording and reporting

For each failed case, record:

- Test case ID and run date.
- Tester and environment/build identifier.
- Actual status/body/UI outcome.
- Expected versus observed behavior.
- Reproduction steps and relevant sanitized logs/screenshots.
- Linked GitHub issue and retest result.

Do not put credentials, API keys, or student personal data in issue descriptions or committed test fixtures.

## 11. Test execution record

The original case-level results below remain blank because the Issue #13 verification run executed the full automated suite as a group rather than recording each planned case separately.

| Run date | Command | Result |
|---|---|---|
| 2026-11-08 | `python -m pytest -q` from `backend` using the repository virtual environment | 12 passed; one Starlette/httpx deprecation warning |
| 2026-11-08 | `npm.cmd run build` from `frontend` | Passed; Vite production build generated `dist/` |

The frontend build initially hit a workspace ancestor access restriction in the sandbox; it completed successfully after the approved outside-sandbox retry. No browser/manual tests were performed.


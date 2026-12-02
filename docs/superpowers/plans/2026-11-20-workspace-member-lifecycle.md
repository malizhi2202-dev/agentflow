# Workspace Member Lifecycle Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Align workspace role changes, member removal, and self-leave with Mutica while preserving the last-owner invariant.

**Architecture:** Extend the existing workspace membership API and `WorkspaceMember` model. Serialize owner-changing operations on the workspace row; build a compact management dialog in the existing workspace switcher rather than creating a separate unconnected page.

**Tech Stack:** FastAPI, SQLAlchemy, MySQL, React, Vitest.

**Spec:** `docs/superpowers/specs/2026-11-20-workspace-member-lifecycle-design.md`

## Global Constraints

- Use disposable MySQL schemas for backend tests; do not run tests against the business database.
- Preserve workspace task/chat/approval/run history on member removal.
- Do not infer workspace ownership for Project/Team/Agent resources that have no workspace relation.
- Server-side membership and role checks remain authoritative; UI gating is convenience only.

## Review Focus

- Concurrent demotion/removal of the last two owners must leave one owner; test workspace-row locking and fresh membership counts.
- An admin must not demote/remove an owner or grant owner; cover both HTTP paths.
- A removed member must lose workspace-scoped API access immediately while the workspace's historical rows remain; test both conditions.
- A member leaving a non-default workspace must not erase their membership in another workspace; verify multi-workspace membership remains.
- Missing/foreign membership IDs must return non-enumerating not-found responses; verify route scope.

---

### Task 1: Membership API and transactional authorization

**Files:**
- Modify: `backend/routes/workspaces_api.py`
- Modify: `backend/tests/test_workspaces_api.py`

**Interfaces:**
- Add `PATCH /api/workspaces/{workspace_id}/members/{member_id}` with `{"role": "owner|admin|member"}`.
- Add `DELETE /api/workspaces/{workspace_id}/members/{member_id}`.
- Add `POST /api/workspaces/{workspace_id}/leave`.
- Include stable membership `id` in member list and add-member responses.

- [x] **Step 1: Write and run RED HTTP tests** for owner demote guard, admin restrictions, remove, leave, and last owner (in `test_workspaces_api.py`).
- [x] **Step 2: Implement membership lookup and workspace lock**; under that lock, authorize role and count owners before role changes/removal.
- [x] **Step 3: Implement the three endpoints** with `owner/admin/member` rules from the spec and a transaction for each mutation.
- [x] **Step 4: Extend the tests** to assert immediate request denial after removal, retained workspace history, foreign ID 404, and preservation of the leaver's other workspace membership.
- [x] **Step 5: Run** `AGENTFLOW_TEST_DATABASE_URL='mysql+pymysql://root@127.0.0.1:3307/mysql' python3 scripts/run_backend_mysql_tests.py -m unittest tests.test_workspaces_api tests.test_workspace_cross_route_scope -v`; 17/17 passed.

### Task 2: Workspace management dialog

**Files:**
- Modify: `frontend/src/App.tsx`
- Modify: relevant `frontend/src/__tests__` workspace/App tests.

**Interfaces:**
- Management dialog uses member `id`, `user_id`, `name`, and `role` from the API.
- Mutations call the endpoints from Task 1 and refresh workspace/member state.

- [x] **Step 1: Write failing UI tests** for opening management, owner role controls, member removal, and leave flow.
- [x] **Step 2: Add a dialog** reachable from the existing workspace picker; list members and expose role, add, remove, and leave actions allowed by the current membership.
- [x] **Step 3: Verify** affected Vitest tests, typecheck, lint, and production build. Dialog/navigation Vitest 38/38; full frontend 56 files/518 tests; all static frontend gates passed.
- [x] **Step 4: Run the isolated browser acceptance flow**: real UI add/role-change/remove covered in the 29-check flow; the MySQL API test confirms removal immediately denies workspace-scoped access.

### Task 3: Record implementation and limits

**Files:**
- Modify: `.specs/mutica-functional-parity/TASK.md`
- Modify: `.specs/mutica-functional-parity/DEV.md`

- [x] **Step 1: Record** behavior, exact MySQL/UI evidence, and retained-history boundary; keep T15 in progress until its remaining entity relationships and full ACL matrix are verified.

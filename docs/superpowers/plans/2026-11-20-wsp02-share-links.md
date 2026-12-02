# WSP-02 Workspace Share Links Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: use `superpowers:executing-plans` to implement this plan task-by-task.

**Goal:** Implement Mutica-compatible workspace share-link creation, preview, revocation, and bounded authenticated joining.

**Architecture:** Persist each active link in MySQL. Serialize link rotation and joins through a workspace row lock, then lock the link and atomically update use count, membership, and any matching pending email invitation. Add a public preview route that remains behind the deployment source gate and a React join route that survives the existing login reload.

**Tech Stack:** FastAPI, SQLAlchemy, MySQL migrations, React 18, TypeScript, Vitest.

**Spec:** [2026-11-20-wsp02-share-links-design.md](../specs/2026-11-20-wsp02-share-links-design.md)

## Global Constraints

- MySQL is the only supported runtime/test database; use `scripts/run_backend_mysql_tests.py` for disposable schemas.
- Do not change workspace authorization: owners/admins manage links; only authenticated accounts can join.
- Public preview returns only workspace name/slug, inviter display name, and role.
- Do not add dependencies or apply migrations to the business database.
- Invitation/Workspace row locks must stay in the established workspace → dependent record order.

## Review Focus

- Anonymous preview must not bypass the deployment source gate or expose IDs/email; test exact response keys and unauthorized preview of revoked/expired codes.
- Simultaneous joins at `max_uses=1` must produce exactly one member and one consumed use; pin with a concurrent disposable MySQL test.
- Duplicate membership must return conflict without consuming a use; pin in API test.
- A pending email invitation for the same account must be settled atomically and must not deadlock with accept/revoke; pin with API test.
- After login from `/join?code=...`, the page must still show the preview and permit joining; pin with frontend test.

## File Map

- Create `backend/models/workspace_share_link.py`; register it in `backend/models/__init__.py`.
- Modify `backend/migrations.py` with reversible migration 133.
- Modify `backend/routes/workspaces_api.py` for manager CRUD and authenticated join/anonymous preview routes; register the public router and source-gated auth exception in `backend/main.py`.
- Create `frontend/src/components/workspace/WorkspaceShareJoinPage.tsx` and add the manager section to `WorkspaceMemberDialog.tsx`; route `/join` before workspace loading in `App.tsx`.
- Create `backend/tests/test_workspace_share_links.py`; extend migration tests and add focused frontend tests/styles.
- Update `.specs/mutica-functional-parity/{TASK,DEV}.md` and `STATE.md` with evidence and remaining BILL-01/seat-capacity boundary.

## Tasks

### Task 1: Persisted share-link API

**Files:** model, model registry, migration 133, workspace routes, `main.py`, backend share-link tests, migration tests.

- [x] Expand the failing backend tests to cover manager roles, role/expiry/max-use validation, rotation, preview disclosure, revoked/expired links, authenticated join, duplicate membership, invitation settlement, and concurrent max-use claims.
- [x] Run the focused suite RED before implementation: all 6 initial API tests failed with the expected missing-route 404.
- [x] Add `WorkspaceShareLink` and reversible migration 133.
- [x] Add create/list/revoke routes; workspace lock, input validation, 24-hex opaque code, and one-active-link rotation.
- [x] Add anonymous preview without IDs/email; exempt only `GET /api/share-links/{code}` from session auth, after deploy source filtering.
- [x] Add atomic authenticated join: workspace → link → pending invitation lock order, no use consumed for existing members, unique membership, count cap, invitation settlement, audit record, workspace slug response.
- [x] Run the focused API and migration tests; verify exactly one success in the concurrent last-use case (share links + invitation lifecycle + migration: **15/15**).

### Task 2: Manager UI and join continuation

**Files:** `WorkspaceMemberDialog.tsx`, new `WorkspaceShareJoinPage.tsx`, `App.tsx`, component styles/tests.

- [x] Add component tests for manager link creation/list/revoke and join-page preview/login continuation/join/invalid link (manager tests were added after the initial UI implementation).
- [x] Write and run the initial failing join-page test before implementation.
- [x] Implement link controls in the existing workspace member dialog and public `/join?code=` page. Login returns to the same URL; successful join selects the joined workspace and reloads into it.
- [x] Run focused frontend tests (**8/8**) and `npm run typecheck`; production build also passes.

### Task 3: Integration and ledger

- [x] Run the related share-link/invitation/migration backend group (**15/15**) and workspace frontend tests (**8/8**).
- [ ] Run full frontend tests and `npm run lint`; `npm run build` passes.
- [x] Run `py_compile`, JavaScript syntax validation, and static diff/whitespace checks.
- [x] Record results in `DEV.md`; WSP-02 is partial while the separate seat-capacity scope and full deployed browser pass remain open.
- [ ] Full browser acceptance runs the share flow successfully but remains red on a React maximum-update-depth warning visible during task swimlane interactions; isolate/fix or document that regression before calling the browser acceptance gate green.

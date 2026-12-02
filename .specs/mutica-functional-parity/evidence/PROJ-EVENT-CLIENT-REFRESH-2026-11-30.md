# PROJ-EVENT-CLIENT-REFRESH-01 — Project update event delivery

Date: 2026-11-30. Scope is the project `update` event path from commit through the authenticated watch stream to open project pages.

## Contract implemented

- `PUT /api/projects/{id}` writes an ID-only `project`/`update` ChangeLog row in the same transaction as the project fields. The existing post-commit audit row remains separate.
- `GET /api/watch/cursor` requires the normal authenticated request and returns the current ChangeLog high-water mark. A page opens `/api/watch?since=<cursor>&max_polls=600` and can therefore establish its data snapshot without replaying the full event history.
- `/api/watch` publishes `event: project:updated` with only `{project_id}`. Existing owner/member/public visibility checks and send-time ACL rechecks still apply. A subscriber treats the event as a hint and re-reads the project store through the normal ACL-protected API.
- Project list and detail pages refresh on stream connection, project update, and resync. The client advances its cursor for ordinary `change` events too, resumes from the last received ID after a transport error, ignores duplicate IDs, and reads a fresh high-water cursor after `resync`.

## Acceptance evidence

- RED observed before implementation: the authenticated MySQL cursor test returned HTTP 404; the ProjectManager UI regression failed because no `EventSource` was opened.
- MySQL command:

  ```bash
  AGENTFLOW_TEST_DATABASE_URL='mysql+pymysql://root@127.0.0.1:3307/mysql' \
    python3 scripts/run_backend_mysql_tests.py -m unittest \
    tests.test_declarative.TestWatchSse \
    tests.test_declarative.TestProjectWatchIsolation \
    tests.test_project_resources.ProjectResourceApiTests.test_project_update_change_event_commits_with_project_state -v
  ```

  Result: **6/6 passed**. Covers high-water cursor, expired-cursor resync, workflow stream baseline, project-event visibility for owner/member/public viewer, ID-only SSE payload, and atomic project update/change-log commit with rollback on append failure.
- Frontend command: `cd frontend && npm test -- --run src/__tests__/project-events.test.ts src/__tests__/project-manager-search.test.tsx src/__tests__/project-detail-tabs.test.tsx` — **20/20 passed**. Covers list and detail page refresh, cursor bootstrap, reconnection from the last `change`/project ID, duplicate suppression, and cursor-expiry refresh/reconnect.
- `cd frontend && npm run typecheck` — passed.
- `cd frontend && npm run build` — passed; Vite transformed 2,908 modules.
- Changed backend Python files compiled; scoped `git diff --check` and new-file whitespace check passed. `python3 scripts/check_mutica_acceptance_ledger.py` reports 80 unique leaves with the recorded summary unchanged: **67 partial / 6 unassessed / 5 verified aligned / 2 verified intentional difference**.

## Limits and status

- No offline/online browser run or deployment health check was run in this slice; those remain T19 gates.
- Project create/delete/resource-change event parity is outside this slice. The project update action still has unresolved CLI name resolution, remaining role/scope and explicit-empty tuples, concurrent update behavior, and in-flight execution-context semantics.
- This is a verified project update event sub-slice only. It does not sign off a T09 leaf or a complete project CLI action; T09 counts and project CLI formal signoff remain unchanged.

# Project delete event ACL and replay — 2026-11-30

## Scope

Implement the fixed Mutica `project:deleted` event through AgentFlow's durable ChangeLog and authenticated watch stream, including deletion-time project visibility, current workspace membership, payload redaction, and frontend cursor handling.

## Contract implemented

- Project deletion writes a `project` / `delete` ChangeLog row in the same MySQL transaction as the project deletion. The ACL snapshot is taken before project-member cascade.
- A private-project snapshot contains the owner and explicit project members. A public-project snapshot contains the workspace members present at deletion.
- Event listing and send-time authorization both require current membership in the captured workspace. A current global admin can read only while still in that workspace.
- The watch stream emits `event: project:deleted` with exactly `{project_id}`. Internal ACL IDs and workspace metadata stay in the database.
- The existing project event client advances the SSE cursor, suppresses duplicate IDs, and refreshes subscribed list/detail views for the deletion event.

## Acceptance evidence

- RED before production changes: the MySQL route acceptance errored because the delete ChangeLog row did not exist. The focused frontend test received only the initial snapshot callback because `project:deleted` had no listener.
- MySQL command:

  ```bash
  AGENTFLOW_TEST_DATABASE_URL='mysql+pymysql://root@127.0.0.1:3307/mysql' \
    python3 scripts/run_backend_mysql_tests.py -m unittest \
    tests.test_declarative.TestWatchSse \
    tests.test_declarative.TestProjectWatchIsolation \
    tests.test_project_resources.ProjectResourceApiTests.test_project_cli_delete_retains_history_and_cleans_project_data \
    tests.test_project_resources.ProjectResourceApiTests.test_project_cli_delete_clears_only_deleted_project_view_preferences -v
  ```

  Result: **8/8 passed**, 32.234 seconds, on disposable MySQL. The new route→ChangeLog→SSE case proves private owner/member and workspace-admin delivery, same-workspace nonmember denial, public-reader delivery, current workspace-membership revocation, ID-only payload, and event cursor. The included deletion regressions preserve project history and unrelated saved-view preferences.
- Frontend command: `cd frontend && npm test -- --run src/__tests__/project-events.test.ts` — **3/3 passed**. The new case proves delete-event refresh, duplicate suppression, and resume from the last event ID.
- `cd frontend && npm run typecheck` — passed.
- `python3 -m py_compile backend/routes/projects_api.py backend/routes/watch_api.py backend/services/declarative.py backend/tests/test_declarative.py` — passed.
- Scoped `git diff --check` — passed.
- `python3 scripts/check_mutica_acceptance_ledger.py` — 80 unique leaves, **67 partial / 6 unassessed / 5 verified aligned / 2 verified intentional difference**, task summary matches.

## Limits

- No browser offline/online or deployment-health test was run; those are T19 gates.
- This closes only the project-delete event sub-slice. Project CLI formal signoff remains **0/10**; no T09 leaf or count changed. Same-workspace member denial status and other project create/resource event gaps remain open.

# Project delete denial status — 2026-11-30

## Scope

Match the fixed Mutica status for a caller who is a current member of the selected workspace but lacks project-delete authority, while preserving 404 for a missing or cross-workspace project.

## Contract implemented

- AgentFlow first resolves the project in the selected workspace. No matching row returns 404.
- An existing project returns 403 unless the caller owns it or has explicit `project:delete` authority.
- Existing owner and scoped-admin paths are unchanged. Rejection occurs before any project, task, chat, memory, resource, file, or event deletion side effects.

This matches Mutica `DeleteProject`: after resolving the project in the workspace, `requireWorkspaceRole(..., "owner", "admin")` returns 403 for an unauthorized workspace member. AgentFlow retains its explicit scoped `project:delete` permission as its corresponding authorized route.

## Acceptance evidence

- RED before the route change: both real-CLI cases expected HTTP 403 but received HTTP 404 from AgentFlow.
- Command:

  ```bash
  AGENTFLOW_TEST_DATABASE_URL='mysql+pymysql://root@127.0.0.1:3307/mysql' \
    python3 scripts/run_backend_mysql_tests.py -m unittest \
    tests.test_project_resources.ProjectResourceApiTests.test_project_cli_delete_retains_history_and_cleans_project_data \
    tests.test_project_resources.ProjectResourceApiTests.test_project_cli_delete_denies_public_viewer_and_cross_workspace_identity \
    tests.test_project_resources.ProjectResourceApiTests.test_project_cli_delete_allows_scoped_admin_and_preserves_unrelated_project -v
  ```

  Result: **3/3 passed**, 16.760 seconds, using real CLI identity PATs through local Uvicorn/FastAPI and disposable MySQL. The same-workspace private ProjectMember and public reader receive 403; the cross-workspace ID remains 404. The identity-only admin PAT remains denied with 403, while the explicit `project:delete` admin PAT still succeeds. Existing assertions confirm project and linked resource/memory/task/chat/file data are retained after rejection.
- Changed Python files compiled; scoped `git diff --check` passed.
- `python3 scripts/check_mutica_acceptance_ledger.py` — 80 unique leaves, **67 partial / 6 unassessed / 5 verified aligned / 2 verified intentional difference**, task summary matches.

## Limits

- This closes only the project-delete denial response tuple. Project CLI formal signoff remains **0/10**; no T09 leaf or count changed.
- No frontend, browser, deployment, or T19 gate was run.

# Project CLI list ordering and status filters — 2026-11-30

## Scope

Match the fixed Mutica project-list ordering and prove the AgentFlow CLI's five lifecycle filters while preserving AgentFlow's separation between planning and runtime status.

## Contract and change

- Mutica `runProjectList` passes its `--status` value to the `status` query, and the fixed `ListProjects` query sorts by `created_at DESC`.
- AgentFlow intentionally maps the CLI's five lifecycle values to `planning_status`; runtime `status` remains separate.
- AgentFlow's API/UI list order remains `updated_at DESC`. Only `project list` CLI output is sorted by the serialized `created_at` value descending.

## Acceptance evidence

- Added `ProjectResourceApiTests.test_project_cli_list_filters_planning_status_and_orders_by_creation_time`. It seeds all five planning values, assigns varied runtime values, and makes creation order disagree with update order. It invokes the real CLI as a subprocess against local Uvicorn/FastAPI backed by disposable MySQL.
- RED before production change: actual project IDs were `[1, 2, 3, 4, 5]`; expected creation-time order was `[5, 4, 3, 2, 1]`.
- GREEN after CLI-only sort: focused command passed **1/1** in 12.507 seconds. It asserts exact no-filter ID order and the exact project ID for each of `planned`, `in_progress`, `paused`, `completed`, and `cancelled`, with runtime statuses deliberately varied.
- Command:

  ```bash
  AGENTFLOW_TEST_DATABASE_URL='mysql+pymysql://root@127.0.0.1:3307/mysql' \
    python3 scripts/run_backend_mysql_tests.py -m unittest \
    tests.test_project_resources.ProjectResourceApiTests.test_project_cli_list_filters_planning_status_and_orders_by_creation_time -v
  ```

- Frozen evidence reused: `PROJ-CLI-STATUS-RBAC-2026-11-30.md` for the already verified planning/runtime separation, scoped status writes and filter/RBAC cases; existing project-list isolation tests for workspace visibility. Those suites were not rerun.

## Limits

- This proves CLI ordering and status filters only. It does not prove project-list role visibility/redaction, total/count and response-shape parity, pagination, or all status authorization tuples.
- API/UI ordering and project visibility were not changed. No T09 leaf/count or formal project CLI action signoff changed; project CLI remains **0/10**. Browser, deployment and T19 gates were not run.

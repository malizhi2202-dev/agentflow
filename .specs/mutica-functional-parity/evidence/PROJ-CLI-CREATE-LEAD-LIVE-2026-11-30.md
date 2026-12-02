# Project CLI create lead-name live acceptance (2026-11-30)

## Scope

Close the real create-path persistence and fail-closed tuple for member/Agent `--lead` names. This is a focused extension of the shared resolver evidence; it does not sign off `project create`, `project update`, or a T09 leaf.

## Scenario and assertions

`ProjectResourceApiTests.test_project_cli_create_lead_display_names_and_fail_closed` runs the real CLI as an authenticated PAT user against local Uvicorn/FastAPI and disposable MySQL:

- Exact member display name `Alice Owner` creates a project whose response and persisted row contain `lead_kind=member`, `lead_id=alice`.
- Unique partial Agent name `Release` creates a project whose response and persisted row contain `lead_kind=agent` and the created Agent's ID.
- `Review Owner` deliberately matches both workspace member Bob and an Agent. The CLI reports both typed IDs and exits before POST.
- `No Such Lead` has no candidate and exits before POST.
- The two successful projects each have exactly one persisted `MemorySpace`. After both rejected create attempts, project and MemorySpace totals remain at baseline plus two; no failed-title project or orphan MemorySpace exists.

## Verification

```text
AGENTFLOW_TEST_DATABASE_URL='mysql+pymysql://root@127.0.0.1:3307/mysql' python3 scripts/run_backend_mysql_tests.py -m unittest tests.test_project_resources.ProjectResourceApiTests.test_project_cli_create_lead_display_names_and_fail_closed -v
```

Result: disposable MySQL **1/1 passed**. The test process ran for 13.439 seconds. This batch added acceptance coverage only; production resolver code did not change, so the already-passing CLI fake-server and update-name integration suites were not rerun.

## Disposition

- The tested create path persists exact member and unique partial Agent name resolutions, and ambiguous/missing names do not create project or MemorySpace rows.
- Untested here: all create field mappings together, title validation, bundled repository/resource failure rollback, and full role/workspace matrix.
- Project CLI formal signoff remains **0/10**. T09 remains **67 partial evidence / 6 unassessed / 5 verified aligned / 2 verified intentional difference**; no leaf status changed.

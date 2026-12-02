# Project CLI create date fields live acceptance (2026-11-30)

## Scope

Verify the project create CLI maps `--start-date` and `--due-date` through the real API to MySQL, and that an invalid calendar date creates no project or MemorySpace. This does not repeat the existing ten-action create flow or change production code.

## Scenario and assertions

`ProjectResourceApiTests.test_project_cli_create_dates_round_trip_and_invalid_date_creates_nothing` runs the real CLI with an Alice PAT against local Uvicorn/FastAPI and disposable MySQL.

- Creates a project with start date `2026-12-01` and due date `2026-12-31`; both values match in the CLI response and a subsequent CLI `project get`.
- Reads the same dates as MySQL `date` values from the persisted `Project` row.
- Attempts a second create with valid start date and impossible due date `2026-02-30`; CLI reports HTTP 400.
- Project and MemorySpace counts increase by exactly one for the valid create, and the invalid-title project is absent.

## Verification

```text
AGENTFLOW_TEST_DATABASE_URL='mysql+pymysql://root@127.0.0.1:3307/mysql' python3 scripts/run_backend_mysql_tests.py -m unittest tests.test_project_resources.ProjectResourceApiTests.test_project_cli_create_dates_round_trip_and_invalid_date_creates_nothing -v
```

Result: disposable MySQL **1/1 passed** in 11.953 seconds. This batch added acceptance coverage only; prior create lead-name and bundled-resource rollback tests were not rerun.

## Disposition

- Project CLI create date mapping and invalid-date/no-partial-create behavior have direct real CLI evidence.
- Other create role/workspace tuples and empty-title handling remain open. Existing live create evidence covers title, description, planning status, icon and two repositories; separate evidence covers lead resolution.
- Project CLI formal signoff remains **0/10**; T09 remains **67 partial evidence / 6 unassessed / 5 verified aligned / 2 verified intentional difference**. No leaf status changed.

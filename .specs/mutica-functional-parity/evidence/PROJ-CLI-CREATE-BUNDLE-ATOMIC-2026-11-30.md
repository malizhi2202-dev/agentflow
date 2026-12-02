# Project CLI create bundled-resource rollback (2026-11-30)

## Scope

Verify the CLI-to-API failure path when a project create includes more than one bundled repository and a later resource is invalid. Existing `test_invalid_bundled_repository_rolls_back_project_and_memory_space` exercised the API directly; this adds the missing real CLI and resource-row assertions.

## Scenario and assertions

`ProjectResourceApiTests.test_project_cli_create_invalid_bundled_repository_rolls_back_every_row` invokes the real `agentflow_cli.py` with a PAT against local Uvicorn/FastAPI and disposable MySQL. It submits a project title, one valid GitHub repository, and then an invalid `ftp:` repository.

- CLI exits with failure and reports HTTP 400 from project creation.
- Project count, MemorySpace count, and ProjectResource count all remain at their pre-request baseline.
- The requested project title and its derived MemorySpace name are absent.
- Because the first valid bundled resource is processed before the second invalid resource, the unchanged resource count proves the earlier row was rolled back with the project and MemorySpace.

## Verification

```text
AGENTFLOW_TEST_DATABASE_URL='mysql+pymysql://root@127.0.0.1:3307/mysql' python3 scripts/run_backend_mysql_tests.py -m unittest tests.test_project_resources.ProjectResourceApiTests.test_project_cli_create_invalid_bundled_repository_rolls_back_every_row -v
```

Result: disposable MySQL **1/1 passed** in 11.732 seconds. This batch added acceptance coverage only; no production code changed and the prior lead-name tests were not rerun.

## Disposition

- Real CLI bundled-create failure is atomic across Project, MemorySpace, and ProjectResource rows for the tested invalid-repository tuple.
- Other bundled-resource failures, duplicate identities, invalid dates/title, and complete create field/role matrices remain open.
- Project CLI formal signoff remains **0/10**; T09 remains **67 partial evidence / 6 unassessed / 5 verified aligned / 2 verified intentional difference**. No leaf status changed.

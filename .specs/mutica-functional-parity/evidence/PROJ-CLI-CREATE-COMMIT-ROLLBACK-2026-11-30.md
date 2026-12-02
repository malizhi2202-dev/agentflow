# Project CLI bundled-create commit rollback — 2026-11-30

## Scope

Verify that a database commit failure after a project, its MemorySpace, two bundled Git resources, and project/resource ChangeLog records have been flushed does not leave a partial create behind.

## Acceptance

- Added `ProjectResourceApiTests.test_project_cli_create_commit_failure_rolls_back_bundle_and_events`.
- It invokes the real `project create` CLI as an identity-PAT workspace member against local Uvicorn/FastAPI and disposable MySQL, with two valid repository resources.
- The test injects an exception at `Session.commit` after the route has flushed the new project and its bundled graph. CLI receives HTTP 500. A new SQLAlchemy session confirms the Project, MemorySpace, both ProjectResources, and project ChangeLog count all returned to baseline; the attempted project and its derived MemorySpace are absent.
- The injection is immediately before the database commit; it verifies request-session rollback on close. It does not simulate a MySQL server crash or an ambiguous network result after MySQL has committed.
- Command:

  ```bash
  AGENTFLOW_TEST_DATABASE_URL='mysql+pymysql://root@127.0.0.1:3307/mysql' \
    PYTHONPATH=backend python3 scripts/run_backend_mysql_tests.py -m unittest \
    tests.test_project_resources.ProjectResourceApiTests.test_project_cli_create_commit_failure_rolls_back_bundle_and_events -v
  ```

- Result on the final CLI source: disposable-MySQL **1/1 passed**, 15.688 seconds.

This closes the injected commit-failure rollback tuple. It does not claim disaster-recovery behavior after an ambiguous committed response and does not promote a T09 leaf by itself.

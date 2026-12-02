# Project CLI status write denial for a public-only reader — 2026-11-30

## Fixed Mutica contract

Baseline: `757732a205239357e8893ffbf20b8cb465bc1a83`.

`server/cmd/server/router.go` registers project `PUT /api/projects/{id}` as `UpdateProject`. The handler resolves the project in the selected workspace and requires an authenticated user, but does not add a project-owner or project-member gate. The route's workspace-membership boundary therefore permits a workspace member to update a project even when they are only a public project reader. This matches Mutica's workspace-based project access model recorded in [PRO-02](PRO-02-ACL-2026-11-29.md).

## AgentFlow result and product basis

AgentFlow deliberately separates public project metadata reads from project writes. A public-only reader without an explicit `project:write` grant is not a project participant; writes require project ownership or that explicit permission. This is the accepted owner/member/public ACL in PRO-02.

The real CLI→Uvicorn/FastAPI→disposable-MySQL test now verifies the exact tuple:

- A workspace member with an identity-only PAT can `project get` the public project; the CLI exits `0` and returns the project ID.
- The same identity-only PAT runs `project status <id> completed`; the CLI exits `1`, reports HTTP 404, and a fresh database read confirms `planning_status` remains `planned`.
- The same test retains the existing owner five-status cycle, project member denial, identity-only admin denial, and explicitly scoped `project:write` success assertions.

Command:

```sh
AGENTFLOW_TEST_DATABASE_URL='mysql+pymysql://root@127.0.0.1:3307/mysql' PYTHONPATH=backend \
  python3 scripts/run_backend_mysql_tests.py -m unittest \
  tests.test_project_resources.ProjectResourceApiTests.test_project_cli_status_lifecycle_is_separate_from_runtime_status_and_scoped -v
```

Result: **1/1 passed**, test runtime **16.928 seconds**. The integrated status matrix was rerun because the public-reader assertion was added to that real CLI harness; its previous owner/member/admin tuples are reused evidence, not counted as newly covered behavior. The added tuple is the public reader's successful read, failed status write, and unchanged MySQL row.

## Disposition and limits

The default public-reader write denial is an intentional security difference from Mutica's workspace-member write boundary. No production code changed. This closes only the named `project status` CLI public-reader tuple; status event/timestamp behavior, remaining transitions/error conditions, all ten project CLI actions, T09, and T19 remain open. No Mutica Go test was run because the fixed source contract was read-only and the repository's default test database must not be touched.

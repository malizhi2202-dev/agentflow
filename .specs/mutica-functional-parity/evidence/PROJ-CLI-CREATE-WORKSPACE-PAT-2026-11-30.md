# Project CLI create workspace membership authorization (2026-11-30)

## Scope

Verify a non-admin PAT cannot create a project in a workspace where its user is not a member, even when the CLI is explicitly directed to that workspace. This is a create authorization tuple, not project-create or T09 action signoff.

## Scenario and assertions

`ProjectResourceApiTests.test_project_cli_create_rejects_workspace_without_membership` creates a real workspace with Bob as its only member, then invokes the real CLI as Alice using an identity-only PAT and `--workspace-id <Bob workspace>`.

- The request includes a valid repository so it would exercise bundled project/resource creation if authorization were bypassed.
- The CLI fails with HTTP 404 from workspace-scoped API authorization.
- Project, MemorySpace and ProjectResource counts remain at baseline; neither the attempted project nor its derived MemorySpace exists.
- Direct API evidence for successful project creation in the caller's selected workspace remains in `test_project_creation_is_bound_to_selected_workspace`; this test covers the complementary non-member denial through CLI.

## Verification

```text
AGENTFLOW_TEST_DATABASE_URL='mysql+pymysql://root@127.0.0.1:3307/mysql' python3 scripts/run_backend_mysql_tests.py -m unittest tests.test_project_resources.ProjectResourceApiTests.test_project_cli_create_rejects_workspace_without_membership -v
```

Result: disposable MySQL **1/1 passed** in 11.240 seconds. No production code changed; unrelated project CLI tests were not rerun.

## Disposition

- Explicit workspace selection is enforced by current membership on the real project create route, and the failed CLI path leaves no project, memory or resource rows.
- Project create title handling and remaining resource/role tuples remain open.
- Project CLI formal signoff remains **0/10**; T09 remains **67 partial evidence / 6 unassessed / 5 verified aligned / 2 verified intentional difference**. No leaf status changed.

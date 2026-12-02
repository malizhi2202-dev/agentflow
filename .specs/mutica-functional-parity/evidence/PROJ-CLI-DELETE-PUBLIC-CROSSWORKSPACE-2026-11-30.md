# Project CLI delete public-viewer and cross-workspace denial (2026-11-30)

## Scope

Verify public read access does not grant project deletion and that a user in another workspace cannot delete a project by numeric ID through the real CLI.

## Scenario and assertions

`ProjectResourceApiTests.test_project_cli_delete_denies_public_viewer_and_cross_workspace_identity` runs real CLI subprocesses with identity-only PATs against local Uvicorn/FastAPI and disposable MySQL.

- Bob is a workspace member but has no explicit `ProjectMember` row. He successfully runs `project get` for Alice's public project, then `project delete` returns HTTP 404.
- Alice, authenticated in workspace 1, attempts `project delete <numeric-id>` for a private project owned by Bob in a separate workspace; it returns HTTP 404.
- After both denials, both Project rows, their ProjectResource rows, and their MemorySpace rows remain in MySQL.

## Verification

```text
AGENTFLOW_TEST_DATABASE_URL='mysql+pymysql://root@127.0.0.1:3307/mysql' python3 scripts/run_backend_mysql_tests.py -m unittest tests.test_project_resources.ProjectResourceApiTests.test_project_cli_delete_denies_public_viewer_and_cross_workspace_identity -v
```

Result: disposable MySQL **1/1 passed** in 13.218 seconds. No production code changed; the owner/member deletion flow was not rerun.

## Disposition

- Public visibility grants the tested read path but not deletion; numeric IDs do not bypass the caller's workspace scope.
- The owner/member and public/cross-workspace tuples now have real CLI evidence. Global-admin deletion, delete events/view cleanup and post-commit memory-file failure behavior remain open.
- Project CLI formal signoff remains **0/10**; T09 remains **67 partial evidence / 6 unassessed / 5 verified aligned / 2 verified intentional difference**. No leaf state changed.

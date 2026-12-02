# Project CLI scoped-admin delete acceptance — 2026-11-30

## Scope

Verify a global admin can delete a non-owned project through the real AgentFlow CLI using an explicitly scoped `project:delete` PAT, while an identity-only PAT cannot, and while unrelated project data remains intact.

This is one project-delete permission and side-effect tuple. It does not sign off the project CLI action or any T09 leaf.

## Acceptance path

- Fixture: disposable MySQL; Alice owns the target project; Bob owns a separate project in the same workspace. Each project has one `ProjectResource` and one `MemorySpace`.
- Identity boundary: a root/admin identity-only PAT (`scopes: []`) attempts the target delete through the CLI and is denied. At the time of this first acceptance run the response was HTTP 404; the later [denial-status acceptance](PROJ-CLI-DELETE-DENIAL-STATUS-2026-11-30.md) changes the current same-workspace response to HTTP 403 and reruns both denied and scoped-success paths. A database reread confirms the target Project, ProjectResource, and MemorySpace remain.
- Scoped-admin boundary: root creates a PAT with only `project:delete`. The real `scripts/agentflow_cli.py project delete <numeric-id>` subprocess calls a local Uvicorn/FastAPI server backed by the disposable MySQL database and succeeds.
- Side effects: the target Project, ProjectResource, and MemorySpace are deleted. Bob's unrelated Project, ProjectResource, and MemorySpace remain with their original identifying values.

## Root cause and implementation

The initial RED run returned HTTP 404 for the scoped admin PAT. PAT authentication intentionally changes the request-local role to `user` and represents granted permissions in `custom_permissions`; `api_delete_project` previously used only the owner/admin-role query filter. The route now permits deletion when the caller owns the project or has the explicit `project:delete` permission, while preserving workspace scoping and keeping identity-only PATs from inheriting the account's admin bypass.

## Verification

- RED before the route change: the new focused test failed at the scoped-admin CLI success assertion with `HTTP 404; 项目不存在`.
- Initial final GREEN after the scope change: `AGENTFLOW_TEST_DATABASE_URL='mysql+pymysql://root@127.0.0.1:3307/mysql' python3 scripts/run_backend_mysql_tests.py -m unittest tests.test_project_resources.ProjectResourceApiTests.test_project_cli_delete_allows_scoped_admin_and_preserves_unrelated_project -v` — **1/1 passed**, 12.242 seconds. This scoped-admin path was rerun with the denial-status change and passed in the 3/3 final command linked above.
- Verification covered real PAT creation, real CLI subprocess, local HTTP boundary, and MySQL state assertions.

## Residuals

- The normal-path deletion of project memory files is covered by `PROJ-CLI-DELETE-HISTORY-LIVE-01`; injected post-commit unlink failure is still open.
- The former project-member denial-status difference, project-view outcome, `project:deleted` event parity, and unlink-failure retry gap were resolved in the later `PROJ-CLI-DELETE-DENIAL-STATUS`, `PROJ-CLI-DELETE-VIEW-PREF`, `PROJ-CLI-DELETE-EVENT`, and `PROJ-CLI-DELETE-DURABLE-UNLINK` batches. The broader owner/scope versus Mutica workspace-role authorization axis remains open in the project action signoff.
- No T09 leaf state, T09 counts, or formal project CLI signoff changed. Project CLI action signoff remains 0/10.

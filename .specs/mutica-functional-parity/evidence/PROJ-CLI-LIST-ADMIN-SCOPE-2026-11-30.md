# Project CLI admin PAT visibility — 2026-11-30

## Fixed contract and AgentFlow policy

At Mutica SHA `757732a205239357e8893ffbf20b8cb465bc1a83`, `/api/projects` is inside the workspace-member route group (`multica/server/cmd/server/router.go`), and `ListProjects` queries projects by the selected workspace (`multica/server/internal/handler/project.go`). Its list does not apply per-project private/public visibility filtering.

AgentFlow project listing uses `_filter_visible`: a normal caller sees owned, explicitly shared, and public projects; an admin session bypasses that filter within the selected workspace. PAT authentication is intentionally attenuated by `apply_pat_scopes`, which changes the request-local role to `user` so a bearer token never inherits the account's admin bypass. The project-list ACL therefore continues to hide private projects from an admin's CLI PAT unless the project is owned/shared/public. An explicit `project:read` scope does not override project-level visibility.

This is an intentional security difference for the CLI PAT boundary, consistent with AgentFlow's private-project ACL and the rule that PATs cannot inherit account-admin privileges. It does not declare the entire project-list action or T09 project leaf aligned.

## Acceptance

- Added `ProjectResourceApiTests.test_project_cli_list_admin_pat_does_not_bypass_private_project_visibility` as a real CLI→Uvicorn/FastAPI→disposable MySQL characterization.
- The same workspace had Alice's private project and Bob's public project. Root's authenticated admin session listed both. A root PAT carrying `project:read`, used by the CLI, listed only the public project; the private project ID was absent.
- Disposable MySQL focused case: **1/1 passed**, 11.672 seconds.
- No production code changed; the test freezes the existing least-privilege behavior.

## Boundaries

- Only the admin-session versus admin-PAT project-list visibility tuple is recorded here. Other roles, count scope, identifier model, and response-shape parity remain separate.
- No T09 leaf/count change; project CLI action signoff remains **0/10**. No browser, deployment, or T19 gate was run.

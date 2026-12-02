# Project CLI admin PAT detail visibility — 2026-11-30

## Fixed contract and AgentFlow policy

At Mutica SHA `757732a205239357e8893ffbf20b8cb465bc1a83`, `GET /api/projects/{id}` is inside the workspace-member route group and loads the project by both ID and workspace ID (`multica/server/cmd/server/router.go`, `multica/server/internal/handler/project.go`). It does not apply per-project visibility filtering.

AgentFlow `api_get_project` uses the shared `_filter_visible` policy. An admin session can read private/public projects in the selected workspace. A PAT is reduced to a request-local `user` identity and cannot inherit the account's admin bypass; even with `project:read`, it must satisfy project owner/member/public visibility. Public serializers continue to redact owner identifiers.

This is an intentional security difference for admin PAT use, consistent with private-project ACLs and non-escalating bearer tokens. It is not full `project get` action signoff.

## Acceptance

- Added `ProjectResourceApiTests.test_project_cli_get_admin_pat_respects_private_visibility_and_hides_missing_ids`.
- Through the authenticated admin session, private and public project detail both returned HTTP 200.
- Through the real CLI with a `project:read` admin PAT, the private project returned HTTP 404, the public project returned JSON without `owner_id`, and a missing numeric project ID also returned HTTP 404.
- Disposable MySQL CLI→Uvicorn→FastAPI: **1/1 passed**, 13.349 seconds.
- No production code changed; this test freezes the existing entity ACL and PAT boundary.

## Boundaries

- Existing public-detail redaction and cross-workspace ID evidence was reused, not rerun. Malformed IDs, complete Mutica response-shape comparison, and other project-get role/error tuples remain open.
- No T09 leaf/count change; project CLI action signoff remains **0/10**. No browser, deployment, or T19 gate was run.

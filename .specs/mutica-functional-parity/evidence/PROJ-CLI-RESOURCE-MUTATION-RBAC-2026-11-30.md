# Project resource mutation authorization — 2026-11-30

## Frozen contract and product decision

The pinned Mutica resource endpoints are workspace-member scoped. AgentFlow uses the explicit project-owner model recorded in [PRO-02 ACL](PRO-02-ACL-2026-11-29.md): a project owner or caller with `project:write` may change project settings/resources; an explicit project member or public viewer may read according to visibility but cannot manage resources. Workspace admins receive `project:write` in their session. A PAT is bounded by its granted scopes and never inherits the account's admin bypass. This is the accepted AgentFlow owner/member authorization difference; it is not a security expansion for public visibility.

## Evidence and verification

- Added MySQL/API `ProjectResourceApiTests.test_resource_mutation_owner_member_public_admin_and_pat_matrix`.
- Explicit project member and public outsider each receive 404 for resource add, update, and remove; the original resource rows remain unchanged.
- Admin session completes add/update/remove. An administrator PAT with no scopes receives 404 for all three operations. A PAT with explicit `project:write` completes add/update/remove and its created row is removed afterward.
- Existing owner CRUD and real CLI evidence remains credited: `test_owner_can_manage_repo_resources_and_project_detail_returns_them`, the ten-action real CLI round-trip, and `test_project_cli_status_lifecycle_is_separate_from_runtime_status_and_scoped` (CLI member/identity-PAT denial plus scoped-PAT resource add). They were not rerun for this slice.
- The first isolated test attempt returned 403 from the local-source guard because the raw `TestClient` used a non-loopback default peer. Setting its peer to `127.0.0.1`, matching the shared AuthHarness, fixed the test setup. Final disposable-MySQL run: **1/1 passed**.

## Boundary

This evidences resource write authorization for the named role/scope tuples and records the accepted project-owner difference. Resource data validation, executor capability/ownership, per-action error and side-effect matrices, and the remaining project CLI action signoffs are separate. No T09 leaf status changed; project CLI action signoff remains **0/10**. T19 and deployment gates were not run.

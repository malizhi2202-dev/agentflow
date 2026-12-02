# `project status` CLI action sign-off — 2026-11-30

## Decision

`project status` is signed off as **1 of 10** AgentFlow project CLI actions. This is an action-level sign-off only; it does not promote a T09 leaf or seal T09.

## Fixed-source contract and AgentFlow mapping

Mutica's fixed `project status` command calls the project update operation with one of the five lifecycle states. The server persists that project `status`, advances `updated_at`, and publishes the updated project after persistence.

AgentFlow's `project status` command resolves a project reference and maps the chosen state to `planning_status` through `PUT /api/projects/{id}`. The distinct runtime `Project.status` is preserved. The shared route advances `updated_at`, writes a durable ID-only project update record in the same transaction, and the authenticated watch stream sends an ACL-filtered `project:updated` hint for clients to re-read.

## Acceptance evidence credited

- [Status/RBAC CLI acceptance](PROJ-CLI-STATUS-RBAC-2026-11-30.md): all five states persist through CLI→Uvicorn→MySQL; runtime status stays unchanged; filters, invalid state, project member denial, identity-only admin PAT denial, and explicit `project:write` success are covered.
- [Public-reader CLI denial](PROJ-CLI-STATUS-PUBLIC-DENIAL-2026-11-30.md): an unscoped workspace member can read a public project but cannot write its status; HTTP 404 and unchanged MySQL state are verified.
- [Timestamp/event contract](PROJ-CLI-STATUS-EVENT-PARITY-2026-11-30.md): same-value update timestamp, transactional ChangeLog/SSE, and list/detail refresh consumer evidence are composed over the same project PUT path.
- [Identifier mapping](PROJ-CLI-GET-ERROR-SHAPE-2026-11-30.md) and `ProjectCliTests.test_status_resolves_name_and_updates_planning_status`: AgentFlow positive integer IDs/exact names are the deliberate resolver model; status accepts names and numeric IDs rather than importing Mutica UUID parsing.
- `TeamProjectAuthorizationTests.test_project_routes_are_isolated_by_selected_workspace`: an update addressed in the wrong selected workspace returns 404 and leaves the foreign project's name unchanged. The status CLI sends the selected workspace through the same guarded project update route.
- [PRO-02 access model](PRO-02-ACL-2026-11-29.md): public project visibility is metadata-only, project members are read participants, and project configuration writes remain with owner/admin or explicit scoped write authority.

All listed evidence is reused from its recorded result. No test command was rerun in this sign-off slice.

## Intentional differences

- Mutica's lifecycle field is named `status`; AgentFlow maps it to `planning_status` so execution state is not overwritten.
- Mutica uses workspace-member project writes and UUID references. AgentFlow preserves owner/explicit `project:write` authorization and positive integer/exact-name references. The narrower write boundary follows the accepted project ACL; the identifier model is documented as an architecture difference.
- Mutica publishes the full project response on a workspace event. AgentFlow publishes only an ID hint to current project readers and requires an ACL-protected refetch. This is the accepted security/data-minimization contract.

These differences preserve the accepted product contract and all status-specific source behavior is covered or mapped. No open status-specific validation, role, scope, persistence, timestamp, event, or consumer tuple remains in the fixed sign-off row.

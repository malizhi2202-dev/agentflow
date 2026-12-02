# Project status CLI timestamp and update-event contract — 2026-11-30

## Mutica source contract

Baseline: `757732a205239357e8893ffbf20b8cb465bc1a83`.

- `multica project status` uses the normal project update operation with the chosen lifecycle status.
- `server/pkg/db/queries/project.sql::UpdateProject` assigns `updated_at = now()` for every successful update, including a value-preserving request.
- `server/internal/handler/project.go::UpdateProject` publishes `project:updated` after persistence with the returned project response, scoped to the workspace event bus.

## AgentFlow status CLI path

The CLI `project status` command maps the selected lifecycle value to `project_update`, which sends `PUT /api/projects/{id}` with `planning_status`. That shared route unconditionally updates `Project.updated_at`, appends an ID-only project/update ChangeLog entry in the same database transaction, and commits the project plus event together. `/api/watch` maps that durable row to `project:updated`; ProjectManager and Project Detail refresh and re-read through their ordinary ACL-protected API. There is no separate status-only update path that skips these effects.

## Reused acceptance evidence

- [Status CLI acceptance](PROJ-CLI-STATUS-RBAC-2026-11-30.md): all five planning statuses persist through the real CLI/API/MySQL path and runtime `status` stays unchanged. The public-reader follow-up also passed the integrated status harness; no additional status matrix is claimed here.
- [Same-value CLI update evidence](PROJ-CLI-UPDATE-AUTH-AUDIT-2026-11-30.md): a successful value-preserving project update advances `updated_at`. The status command reaches the same update route.
- [Project update event delivery](PROJ-EVENT-CLIENT-REFRESH-2026-11-30.md): MySQL verifies the ChangeLog/project transaction and ACL-filtered cursor SSE; frontend tests verify list/detail consumers refetch after `project:updated`.

These tests are compositional over the same CLI→PUT route and the route's single event path. No extra combined test was run because the CLI status command has no distinct persistence or notification branch.

## Difference and disposition

AgentFlow deliberately sends only `{project_id}` and applies current project-reader ACL before each event; the client re-reads project data through normal authorization. Mutica publishes the full updated project response to workspace members. This ID-only, re-fetching contract preserves the accepted AgentFlow owner/member/public visibility boundary and avoids extending workspace membership into private-project access. It is an intentional security/data-minimization difference; authorized project readers still receive a refresh hint after a successful update.

The status command's timestamp and refresh behavior are therefore aligned at the user-visible level. This adjudication closes only the status update timestamp/event tuple; it does not close other project update fields, all project CLI actions, a T09 leaf, browser/deployment gates, or T19.

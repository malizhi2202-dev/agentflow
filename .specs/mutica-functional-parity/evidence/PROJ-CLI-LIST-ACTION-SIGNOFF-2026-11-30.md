# `project list` CLI action sign-off — 2026-11-30

## Decision

`project list` is signed off as **4 of 10** AgentFlow project CLI actions. This action-level decision does not promote a T09 leaf or seal T09.

## Fixed-source contract and AgentFlow mapping

Mutica's CLI sends the selected workspace and optional status, prints the returned project array as JSON without the API `total`, and renders `ID / TITLE / STATUS / LEAD / CREATED` in table mode. Its API list operation returns all matching workspace projects in one response.

AgentFlow keeps the complete visible project set from `/api/projects`, maps the five planning lifecycle filters to `planning_status`, and sorts CLI results by `created_at DESC` to match Mutica. It aliases `name` to `title`, maps `planning_status` to the CLI-facing `status`, preserves runtime state as `runtime_status`, and keeps native project fields. Its task-count aggregation is separately paginated.

## Acceptance evidence credited

- [List filters and order](PROJ-CLI-LIST-FILTER-2026-11-30.md): all five statuses and creation-time order through the real CLI/MySQL path.
- [Output shape](PROJ-CLI-LIST-SHAPE-2026-11-30.md): JSON array without `total`, Mutica-facing aliases, runtime-state preservation, resource count, and table columns/type-prefixed lead/date.
- [ACL and redaction](PROJ-CLI-LIST-ACL-2026-11-30.md): owner, project-member, public, private and cross-workspace visibility, with public-row resource/project redaction.
- [Task counts](PROJ-CLI-LIST-TASK-COUNTS-2026-11-30.md) plus [count-scope decision](PROJ-CLI-LIST-TASK-COUNT-SCOPE-2026-11-30.md): paginated `issue_count/done_count`, archived WorkItems, configured terminal categories, and task ACL behavior.
- [Admin PAT scope](PROJ-CLI-LIST-ADMIN-SCOPE-2026-11-30.md): admin session workspace visibility versus non-escalating `project:read` PAT behavior.
- [Empty-state acceptance](PROJ-CLI-LIST-EMPTY-2026-11-30.md): stable empty JSON/table output and no unnecessary task-count request.

All linked results are reused from their recorded versions; only the new empty-state test was run in this sign-off batch.

## Intentional differences

- Mutica uses UUID identifiers and its `status` field; AgentFlow preserves integer IDs and maps lifecycle state to `planning_status` so runtime state remains distinct.
- Mutica issue totals span all workspace issues. AgentFlow counts only tasks the caller may read, so public project metadata readers cannot infer hidden task existence.
- AgentFlow's owner/member/public project ACL is narrower than Mutica workspace-member visibility; public rows redact protected identifiers. An admin session can read private rows, but an attenuated admin PAT cannot inherit that admin bypass.
- CLI list order follows Mutica's creation-time order; the AgentFlow API/UI continues to use its existing update-time order.
- AgentFlow retains native additive fields in JSON.

The list action has no mutation side effects. Its filters, complete row set, identifier mapping, response rendering, empty state, visibility, workspace boundary, and count semantics are evidenced or explicitly adjudicated. Project CLI action sign-off is **4/10** (`project status`, `project resource list`, `project get`, `project list`). No T09 leaf state/count changed.

No broad suite or T19 gate was run for this documentary sign-off.

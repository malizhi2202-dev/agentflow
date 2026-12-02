# `project update` CLI action sign-off — 2026-11-30

## Decision

`project update` is signed off as **7 of 10** AgentFlow project CLI actions. This is an action-level decision only; it does not promote a T09 leaf, seal T09, or close the A–D or T19 gates.

## Fixed-source contract and AgentFlow mapping

The fixed Mutica baseline is `757732a205239357e8893ffbf20b8cb465bc1a83`. Mutica's `runProjectUpdate` resolves a full project UUID or UUID prefix, sends only flags explicitly changed, rejects an empty patch and invalid status locally, and resolves `--lead` from the workspace member/Agent directories. Empty description/icon are retained; empty start/due dates clear those fields. The handler updates the project, returns the project response with issue/done/resource counts, advances its timestamp, and publishes `project:updated`. Table output is `ID / TITLE / STATUS`.

AgentFlow accepts a positive integer ID or a unique exact project name, maps `title` to `name` and planning `status` to `planning_status`, and preserves runtime status separately. Its JSON CLI output now includes Mutica-facing `title/status`, `issue_count/done_count`, and `resource_count` while retaining AgentFlow fields. Counts use the existing paginated `/api/tasks/groups` query with the caller's task visibility. For JSON updates, this read happens before PUT; if the count preflight fails, the CLI does not issue the mutation. Table output matches Mutica's three columns.

## Acceptance evidence credited

- [Project update action matrix](T09-CLI-PROJECT-SIGNOFF-2026-11-29.md#per-action-disposition) composes the planning-field, date, invalid-date atomicity, authorization, lead, output, audit, event and context evidence for this action.
- [Empty-field semantics](PROJ-CLI-UPDATE-EMPTY-SEMANTICS-2026-11-30.md) verifies explicit empty description/icon retention and empty-date clearing through real CLI → Uvicorn/FastAPI → disposable MySQL.
- [Authorization and audit](PROJ-CLI-UPDATE-AUTH-AUDIT-2026-11-30.md), [status/RBAC](PROJ-CLI-STATUS-RBAC-2026-11-30.md), [public-reader denial](PROJ-CLI-STATUS-PUBLIC-DENIAL-2026-11-30.md), and [status action sign-off](PROJ-CLI-STATUS-ACTION-SIGNOFF-2026-11-30.md) cover owner writes, public-read-only denial, scoped `project:write`, attenuated identity-only admin PATs, no-op rejection, same-value timestamp/audit, and the shared update route's lifecycle-status behavior.
- [Lead persistence/context](PROJ-CLI-LEAD-CONTEXT-2026-11-30.md), [lead name resolution](PROJ-CLI-LEAD-NAME-2026-11-30.md), and [lead lookup scope](PROJ-CLI-UPDATE-LEAD-LOOKUP-SCOPE-2026-11-30.md) cover typed IDs, exact member and unique partial Agent names, ambiguity/missing-directory rejection before write, live persistence, execution-context readback, and the privacy/public-sharing lookup decisions.
- [Update event/client refresh](PROJ-EVENT-CLIENT-REFRESH-2026-11-30.md) and [status event contract](PROJ-CLI-STATUS-EVENT-PARITY-2026-11-30.md) verify same-transaction durable event creation, ACL-filtered ID-only SSE, cursor behavior, and list/detail refetch. [Update authorization/audit](PROJ-CLI-UPDATE-AUTH-AUDIT-2026-11-30.md) separately verifies public denial leaves fields, timestamp and audit unchanged, while a same-value owner write advances timestamp and records an audit row.
- [Concurrent updates](PROJ-CLI-UPDATE-CONCURRENCY-2026-11-30.md) and [in-flight description changes](PROJ-CLI-UPDATE-IN-FLIGHT-CONTEXT-2026-11-30.md) cover disjoint patch preservation and local/remote stale-prompt result rejection.
- [Output shape](PROJ-CLI-UPDATE-OUTPUT-SHAPE-2026-11-30.md), [task-count scope](PROJ-CLI-LIST-TASK-COUNT-SCOPE-2026-11-30.md), and the frozen [list/get count acceptance](PROJ-CLI-LIST-TASK-COUNTS-2026-11-30.md) cover Mutica aliases, table fields, caller-visible count semantics, and ACL-safe count calculation.
- This sign-off's focused JSON-output/lead/date CLI cases passed **5/5** in **4.231 s**. A real CLI → Uvicorn/FastAPI → disposable-MySQL task-count integration test passed **1/1** in **23.928 s**, verifying update JSON returns the same owner-visible counts already verified by list/get. A fake-server preflight failure case passed **1/1** in **0.787 s** and confirms no PUT is sent when JSON count collection fails. Previously frozen cases above were reused unless explicitly listed in these focused runs.

## Intentional differences

- Mutica resolves UUIDs/prefixes; AgentFlow retains numeric IDs and exact project-name lookup.
- Mutica allows workspace-member project updates. AgentFlow requires project ownership or explicit `project:write`; public visibility alone does not grant writes, and an identity-only admin PAT does not inherit session-admin authority.
- Mutica lead lookup includes member email aliases and limits Agents to the workspace. AgentFlow avoids exposing email in its workspace member directory and resolves only caller-visible Agents, including public Agents. Typed IDs remain available.
- AgentFlow's `--clear-lead` is an extension. Its native `planning_status` remains separate from runtime `status`.
- Mutica publishes the complete project response to workspace members. AgentFlow publishes an ID-only ChangeLog hint to currently authorized project readers, who refetch through the ACL-protected API.
- AgentFlow rejects an in-flight local or remote result when a project description changed after the run captured it. Mutica leaves the claimed run active. This fail-closed behavior prevents output produced from stale project instructions from being published.
- AgentFlow serializes partial updates and preserves disjoint concurrent edits; Mutica can overwrite a disjoint field from an older full-row read. Same-field writes remain last-writer-wins in AgentFlow.
- Mutica update counts cover workspace issues; AgentFlow counts only caller-readable WorkItems to avoid exposing hidden task totals. The JSON fields are present, but their scopes intentionally follow the accepted project/task ACL model.
- To keep a successful mutation from being reported as a CLI failure due to a later count request, AgentFlow gathers JSON counts before PUT. If that preflight fails, no mutation is sent. This ordering is covered by the focused no-PUT failure test.

These are explicit identifier, permission, privacy, event, execution-context, concurrency, and count-scope decisions. No `project update`-specific input, persistence, role, error, response, event, or execution-context acceptance tuple remains unclassified. The project CLI total is **7/10** (`create`, `status`, `resource list`, `get`, `list`, `delete`, `update`). No T09 leaf state/count changed.

No broad suite, browser run, deployment check, or T19 gate was performed for this bounded action sign-off.

# Project resource remove CLI action sign-off — 2026-11-30

## Decision

`project resource remove` is signed off as the **tenth of ten** AgentFlow project CLI actions. This action-level sign-off does not promote a T09 leaf or seal T09.

The fixed Mutica comparison target is SHA `757732a205239357e8893ffbf20b8cb465bc1a83`, specifically `server/cmd/multica/cmd_project.go::runProjectResourceRemove`, `cmd_id_resolver.go::resolveProjectResourceID`, and `server/internal/handler/project_resource.go::DeleteProjectResource`.

## Remove contract and evidence

- The CLI resolves a project and a resource scoped to it, issues `DELETE`, ignores the response body, and prints a success message to stderr. Mutica accepts `--output` but does not read it in this command; both `table` and `json` therefore leave the success-message behavior unchanged.
- RED reproduced that AgentFlow rejected Mutica's `--output json`. The parser now accepts `--output table|json`, and success is written to stderr while stdout stays empty.
- Focused fake-server verification passed **2/2**: the new flag/204/message-stream contract and existing project resource CRUD scope. A real CLI→Uvicorn/FastAPI→disposable-MySQL test passed **1/1** (**34.957 s**): owner PAT deleted a resource through the CLI, stderr reported success, a fresh database session found the resource row gone, and the project remained.
- The real CLI cross-project denial case passed **1/1** (**30.879 s**) after a focused repair. The first run surfaced a regression from the preceding update batch's new type lookup: a numeric resource hidden by the project ACL was rejected locally instead of reaching the scoped update endpoint. Numeric IDs absent from the visible resource list now retain the ID and defer denial to the API; the endpoint returns HTTP 404. The retry confirmed update/remove denial and unchanged foreign resource ownership. After that repair, typed update mapping and wrong-type preflight fake checks passed **2/2**.
- Reused frozen deletion behavior: [`test_resource_removal_cancels_queued_and_requests_stop_for_running_executor_runs`](../../../backend/tests/test_project_resources.py), profile-bound run removal evidence, [RBAC matrix](PROJ-CLI-RESOURCE-MUTATION-RBAC-2026-11-30.md), [atomic delete rollback](PROJ-CLI-RESOURCE-DELETE-FAILURE-ATOMIC-2026-11-30.md), and [durable resource mutation events](PROJ-CLI-RESOURCE-EVENTS-2026-11-30.md). These cover queued-run cancellation, running-run stop request plus heartbeat, profile-bound runs, member/public/scoped-PAT permissions, event ACL/redaction, and MySQL rollback of the resource/run/event changes on delete failure. They were not rerun in this batch.
- Removal deletes the AgentFlow resource association row. It does not invoke Git, remove a local directory, or delete the parent project. Mutica's handler likewise deletes only the association row and publishes an event; its API returns 204. AgentFlow returns HTTP 200 with a success body, which the CLI intentionally ignores.

## Explicit AgentFlow differences

- Mutica permits workspace members to write project resources. AgentFlow follows the accepted PRO-02 owner or explicit `project:write` rule; project members/public viewers without the grant cannot remove. Frozen RBAC evidence covers owner, member, public viewer, admin session, identity-only admin PAT, and scoped PAT cases.
- Mutica removes the resource row and publishes a `ProjectResourceDeleted` event but does not cancel queued/running task runs in this handler. AgentFlow cancels queued project-resource runs and requests stop for running ones before deleting the row. The stop behavior preserves already returned output; the delete and invalidation are one transaction and roll back together on a MySQL delete failure. This is an intentional fail-closed resource-context boundary.
- Mutica resolves UUID prefixes against resource IDs. AgentFlow keeps numeric IDs and unique exact URL references; an absent/ACL-hidden numeric ID reaches the scoped API and returns HTTP 404, while a nonmatching URL is rejected during lookup. Ambiguous exact URL matches ask the caller to use the numeric ID.
- Mutica's success message is English; AgentFlow keeps the localized Chinese message. `--output` is accepted on both, but neither emits a JSON result for remove.
- AgentFlow's project/resource event is a durable ACL-filtered ID-only `project/update` hint; Mutica emits a resource-deleted event on its workspace event bus. The event shape and scope are recorded in the linked event evidence.

## Boundary

All ten project CLI actions now have action-level sign-off. The T09 ledger remains **80 leaves: 67 partial evidence / 6 unassessed / 5 verified aligned / 2 verified intentional difference**; `PRO-03` remains partial and was not promoted by this CLI command sign-off. A–D collaboration requirements and T19 final backend/frontend/offline-online browser/deployment gates remain open. No broad suite, browser, deployment-health or T19 gate ran.

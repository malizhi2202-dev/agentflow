# `project delete` CLI action sign-off — 2026-11-30

## Decision

`project delete` is signed off as **6 of 10** AgentFlow project CLI actions. This action-level decision does not promote a T09 leaf or seal T09.

## Fixed-source contract and AgentFlow mapping

Mutica resolves a project UUID/name reference, then requires the caller to be a workspace owner or admin. Successful deletion clears task/chat project references, removes project-scoped views and project resources, commits, and publishes `project:deleted`. Its CLI treats an empty HTTP 204 body as success.

AgentFlow resolves positive integer IDs or unique exact names and keeps the selected workspace fence. It detaches durable task/conversation history, removes project-scoped preferences, resources, membership and its required MemorySpace, queues and retries memory-file cleanup, writes a durable ID-only delete event in the delete transaction, then returns a JSON success body. The CLI ignores the response body and prints its localized success message.

## Acceptance evidence credited

- [CLI name resolution and 204 handling](../../../backend/tests/test_agentflow_cli_project.py): `ProjectCliTests.test_delete_resolves_name_and_treats_no_content_as_success` proves unique exact-name resolution and treats Mutica's no-content response as success.
- [History and cleanup](PROJ-CLI-DELETE-HISTORY-LIVE-2026-11-30.md): real CLI/MySQL owner delete retains WorkItem/Conversation history with project IDs cleared; removes Project, ProjectMember, ProjectResource, MemorySpace entries/documents/chunks and normal-path file; member denial leaves linked data intact.
- [Authorization denial status](PROJ-CLI-DELETE-DENIAL-STATUS-2026-11-30.md): same-workspace unauthorized project member/public reader receive 403 with data unchanged; a cross-workspace numeric reference remains 404.
- [Scoped admin authority](PROJ-CLI-DELETE-ADMIN-LIVE-2026-11-30.md): identity-only admin PAT does not inherit admin; an explicit `project:delete` PAT deletes a non-owned target while unrelated project data remains.
- [Public and workspace scope](PROJ-CLI-DELETE-PUBLIC-CROSSWORKSPACE-2026-11-30.md): public visibility allows read but not delete, and another workspace's ID is hidden.
- [File cleanup retry](PROJ-CLI-DELETE-DURABLE-UNLINK-2026-11-30.md): unlink failure leaves a durable cleanup intent for retry.
- [Saved-view scope](PROJ-CLI-DELETE-VIEW-PREF-2026-11-30.md): only the deleted project's preference is removed.
- [Deletion event](PROJ-CLI-DELETE-EVENT-2026-11-30.md): delete event is written with the transaction, uses a pre-cascade ACL snapshot, emits only `{project_id}`, and refreshes clients with cursor/deduplication behavior.

All linked tests are reused from frozen evidence. No test was rerun for this documentary sign-off.

## Intentional differences

- Mutica authorizes workspace owner/admin. AgentFlow authorizes the project owner or a caller with explicit `project:delete`; delegated deletion uses a narrowly named permission, and an admin PAT cannot recover admin bypass without that scope. This follows AgentFlow's explicit project ACL/permission model.
- Mutica uses UUID project IDs and returns HTTP 204. AgentFlow retains integer IDs and returns a JSON body with HTTP 200; the CLI normalizes both successful responses to the same local success message.
- AgentFlow has a project-owned MemorySpace and uses durable retry for its files. Deleting that project removes the associated memory-space graph; task and conversation history remains detached for audit/history continuity.
- Mutica publishes a full workspace event. AgentFlow sends an ID-only event to authorized readers and requires a normal ACL-protected refetch.

The delete action's reference resolution, workspace boundary, owner/member/public/admin/scope authorization, success/error handling, retained history, data/file/view cleanup, event and client-refresh contracts are covered or explicitly adjudicated. No project-delete-specific acceptance tuple remains open. Project CLI action sign-off is **6/10** (`project create`, `project status`, `project resource list`, `project get`, `project list`, `project delete`). No T09 leaf state/count changed.

No browser, deployment or T19 gate was run for this documentary sign-off.

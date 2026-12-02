# `project resource add` CLI action sign-off — 2026-11-30

## Decision

`project resource add` is signed off as **8 of 10** AgentFlow project CLI actions. This action sign-off does not promote a T09 leaf or seal T09.

The comparison is against Mutica SHA `757732a205239357e8893ffbf20b8cb465bc1a83`, specifically `server/cmd/multica/cmd_project.go::runProjectResourceAdd` and `server/internal/handler/project_resource.go::CreateProjectResource`.

## Accepted action contract

- `--ref` accepts typed JSON for the currently supported `github_repo` and `local_directory` resources. Git also supports the scalar checkout-ref shortcut with `--url`; local-directory shortcuts accept `--local-path` and `--daemon-id`.
- CLI validation happens before project lookup. The API validates the resource, stores its metadata, and returns a typed resource response. It does not clone a repository or create the configured local directory.
- Table output is `ID / TYPE / REF`; JSON exposes the typed `resource_type` and `resource_ref` names. Empty Git `ref`/`default_branch_hint` values and default local `execution_mode=in_place` are omitted from Mutica's typed reference JSON.
- A successful add publishes a project-resource change notification. Adding a resource does not cancel queued or running work. Resource context is selected when a task is claimed; a running task continues with the context already handed to its executor.
- Duplicate/invalid resource inputs fail without adding a row. Project/resource permissions are checked before mutation.

## AgentFlow implementation and evidence

- `scripts/agentflow_cli.py::project_resource_add` now validates the resource input before resolving the project, matching Mutica's validation order. JSON keeps AgentFlow's native fields and adds Mutica's `resource_type/resource_ref` aliases; aliases omit Mutica `omitempty` fields while native fields remain available. Table mode now uses exactly `ID / TYPE / REF`.
- Focused fake-server CLI verification passed **8/8** in **10.489 s** after the shared add/list reference mapper was aligned: four resource-add cases and four resource-list shape, redaction, table and empty-state cases. TDD first caught the extra empty Git branch-hint and default `in_place` keys; both are now omitted from the typed alias, matching the fixed Mutica JSON tags.
- Disposable-MySQL real CLI integration passed **2/2** in **24.234 s**: Git add through local Uvicorn/FastAPI while external DNS/socket access and child-process creation were blocked, plus local-directory add with independent-session metadata readback and no path creation. The first guard assertion exposed the stale expected empty branch-hint key; after correcting the expected Mutica shape, both cases passed.
- Disposable-MySQL API test `test_resource_add_preserves_queued_and_running_task_runs` passed **1/1** in **20.528 s**. Add retained the queued run, the running run, both summaries, and their cancellation fields; no execution event was emitted for either run.
- Reused frozen evidence: [fresh-session CLI persistence and local path noncreation](PROJ-CLI-RESOURCE-ADD-PERSISTENCE-2026-11-30.md), [typed refs and `--daemon-id` compatibility](PROJ-CLI-RESOURCE-ADD-REF-COMPAT-2026-11-30.md), [error and rollback matrix](PROJ-CLI-RESOURCE-ADD-ERROR-MATRIX-2026-11-30.md), [write-role matrix](PROJ-CLI-RESOURCE-MUTATION-RBAC-2026-11-30.md), [durable resource events and rollback](PROJ-CLI-RESOURCE-EVENTS-2026-11-30.md), and [executor identity adjudication](PROJ-CLI-RESOURCE-EXECUTOR-ID-DIFF-2026-11-30.md). These records cover local-directory CLI/MySQL readback, creator attribution, duplicate Git 409, foreign-owner executor 404, invalid path/mode 400, unchanged rows on error, member/public denial, admin-session/scoped-PAT success, ID-only change notification, and transactional event rollback.
- The route and executor claim source were reviewed: add records the resource and notification but does not call run invalidation; a not-yet-claimed task receives the current resource set, while an already-running executor keeps its claim payload. This matches Mutica's create handler and claim-time resource selection.

## Intentional differences

- AgentFlow grants writes to the project owner or an explicit `project:write` credential; public readers and project members without that grant are read-only. Mutica's write boundary is workspace membership. This follows the accepted PRO-02 project-ownership model and is exercised by the linked RBAC matrix.
- Mutica names the machine binding `daemon_id`; AgentFlow maps that input to its owner-bound `executor_id`. It cannot bind another owner's executor or translate an ID from a separate installation. The identity and privacy boundary are recorded in the linked executor adjudication.
- Mutica emits the full resource-created event on its workspace event bus. AgentFlow emits a durable ID-only project update hint and has clients re-fetch the resource through the ACL-filtered API. This intentionally avoids publishing repository URLs, local paths, executor IDs, or creator IDs to the watch stream.
- Mutica chooses the default position using resource count; AgentFlow appends using `max(position) + 1`, so a resource follows a manually sparse/reordered list rather than being inserted into a gap. Both implement append semantics; the ordering difference is explicit.
- Mutica's `project resource add` defaults `--output` to JSON; AgentFlow defaults to a human-readable table, consistent with its other CLI commands. Both formats remain explicitly selectable.
- Mutica's Git URL validator accepts URL user-info; AgentFlow rejects password-bearing URLs and usernames other than `git` for SSH, so project metadata cannot retain arbitrary repository credentials. AgentFlow also requires a live, owner-bound executor with local-directory capability even for `in_place`; Mutica's add handler only gates daemon capability for `worktree`. These are documented credential-handling and runtime-readiness boundaries, covered by the existing URL-error and local-executor matrices.
- Mutica carries a local-directory label inside `resource_ref` as well as its response label. AgentFlow maps that input to its generic resource `label` column; the resource remains visibly labeled but the nested raw JSON differs.
- Error wording is localized and the AgentFlow CLI adds its own operation prefix. The tested contract is the same success/error status and no-mutation behavior for the cited cases, not byte-for-byte message equality.
- AgentFlow's project references are numeric IDs or unique exact names; Mutica uses UUIDs/UUID prefixes. This is the already accepted project CLI identifier mapping.

## Boundary

All `project resource add` action conditions are either exercised or listed above as intentional AgentFlow differences. This does not sign off `project resource update`, `project resource remove`, the remaining T09 crosswalk, or any T09 leaf. No whole-project test suite, browser, deployment-health check, or T19 gate was run.

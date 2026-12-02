# `project create` CLI action sign-off — 2026-11-30

## Decision

`project create` is signed off as **5 of 10** AgentFlow project CLI actions. This action-level decision does not promote a T09 leaf or seal T09.

## Fixed-source contract and AgentFlow mapping

Mutica requires a nonempty title and accepts description, lifecycle status, icon, lead, start/due dates, and repeated Git repositories. Project creation is inside the workspace-member route group; the creator is the project's workspace author. JSON returns project response fields and table mode prints `ID / TITLE / STATUS`. Bundled resources and the project are created atomically, and successful creation publishes project/resource events.

AgentFlow's CLI maps those inputs to its native Project model, resolves member/Agent leads using typed IDs or the caller-visible display-name directory, and creates its required project MemorySpace. Repeated Git resources are trimmed and bundled in the same API create request. CLI output maps the Mutica-facing project fields while retaining AgentFlow-native fields.

## Acceptance evidence credited

- [Real ten-action CLI round trip](T09-CLI-PROJECT-SIGNOFF-2026-11-29.md): member identity PAT creates a project and bundled repositories; persisted project data and resources are verified. This frozen success flow was not rerun for this closure.
- [Date round trip](PROJ-CLI-CREATE-DATES-LIVE-2026-11-30.md): valid start/due dates persist through CLI, API response, get and MySQL; an impossible calendar date returns 400 without extra Project/MemorySpace rows.
- [Lead-name resolution](PROJ-CLI-LEAD-NAME-2026-11-30.md) and [live lead persistence](PROJ-CLI-CREATE-LEAD-LIVE-2026-11-30.md): member and Agent names resolve/persist; ambiguous or missing leads fail before writes.
- [Empty title](PROJ-CLI-CREATE-EMPTY-TITLE-2026-11-30.md): explicitly empty title is rejected before HTTP.
- [Invalid bundled resource](PROJ-CLI-CREATE-BUNDLE-ATOMIC-2026-11-30.md): after one valid repository, a bad later repository returns 400 and leaves no Project, MemorySpace or resource rows.
- [Membership authorization](PROJ-CLI-CREATE-AUTH-SCOPE-2026-11-30.md): a workspace member's identity-only PAT can create and becomes owner; a non-member selected into another workspace gets 404 with no project graph. This matches Mutica's membership-only create route.
- [Output mapping and repository normalization](PROJ-CLI-CREATE-OUTPUT-SHAPE-2026-11-30.md): fake-server JSON/table and whitespace behavior plus real MySQL response fields passed; the old response-shape gap was reproduced before implementation.
- [Commit-failure rollback](PROJ-CLI-CREATE-COMMIT-ROLLBACK-2026-11-30.md): injected post-flush commit exception returns 500 and leaves no Project, MemorySpace, bundled resource or project event rows.
- [Create events](PROJ-CLI-CREATE-EVENTS-2026-11-30.md): successful create and bundled-resource ChangeLog rows are atomic; current readers receive ID-only create/update hints and refresh through normal ACL-protected APIs. Event append failure leaves no partial graph.

## Intentional differences

- Mutica returns API HTTP 201 for project creation; AgentFlow's route returns HTTP 200. Both are successful 2xx responses and the CLI normalizes them to the same output contract.
- Mutica project IDs are UUIDs; AgentFlow retains integer IDs. AgentFlow also creates its required private project MemorySpace, and retains requirement, visibility, resource and other native fields in CLI JSON.
- AgentFlow's lead resolver does not expose member email aliases because its workspace member directory omits email. Typed member IDs and display names remain supported. AgentFlow resolves Agents from the caller-visible API; Mutica queries Agents by workspace. These are documented privacy/visibility-scope differences, not a project-create authorization bypass.
- Mutica publishes full project/resource event payloads to workspace members. AgentFlow persists and sends ID-only hints to current project readers, who re-fetch through ACL-filtered APIs; this is the accepted security/data-minimization contract.
- AgentFlow rejects whitespace-only titles locally; the fixed Mutica CLI rejects only an empty string. This stricter check prevents creation of an unnamed project.

The project create input, response, workspace authorization, bundled resource lifecycle, failure atomicity, memory-space side effect, and notification conditions are evidenced or explicitly adjudicated. No project-create-specific acceptance tuple remains open. Project CLI action sign-off is **5/10** (`project create`, `project status`, `project resource list`, `project get`, `project list`). No T09 leaf state/count changed.

No full project suite, Mutica Go suite, browser, deployment or T19 gate was run for this closure.

# `project get` CLI action sign-off — 2026-11-30

## Decision

`project get` is signed off as **3 of 10** AgentFlow project CLI actions. This action-level decision does not promote a T09 leaf or seal T09.

## Fixed-source contract and AgentFlow mapping

The pinned Mutica CLI resolves UUIDs/prefixes, returns the project detail JSON, and renders `ID / TITLE / STATUS / LEAD / DESCRIPTION` in table mode. AgentFlow retains positive integer IDs and exact project-name lookup, maps planning lifecycle status to `status` while preserving execution state as `runtime_status`, and keeps AgentFlow-native detail fields in JSON. Task counts are computed only from WorkItems the caller may read.

## Acceptance evidence credited

- Identifier/error handling: [identifier/error evidence](PROJ-CLI-GET-ERROR-SHAPE-2026-11-30.md) covers local zero rejection, exact-name fallback for non-decimal references, unique/ambiguous name behavior, missing numeric IDs, and a positive ID beyond signed 64-bit range returning 404 rather than 500. The oversized-ID case passed in the real disposable-MySQL CLI integration test; existing cases in that shared method were rerun as part of the harness, but only the new overflow tuple is counted here.
- Detail shape: [JSON/table evidence](PROJ-CLI-GET-RESPONSE-SHAPE-2026-11-30.md) verifies Mutica-facing aliases and counts, runtime-status preservation, exact table columns, typed lead display, and stderr resource breadcrumb while keeping JSON stdout parseable.
- Visibility and workspace scope: [public ACL/redaction evidence](PROJ-CLI-GET-ACL-REDACTION-2026-11-30.md) verifies public-reader detail access with sensitive project/resource/memory fields redacted and cross-workspace numeric IDs returning 404. The frozen ten-action real CLI flow verifies owner lookup by name and ProjectMember lookup by ID. Existing API tests cover workspace scoping and public detail reads.
- Administrative credential boundary: [admin PAT evidence](PROJ-CLI-GET-ADMIN-PAT-2026-11-30.md) verifies admin session access to private/public projects, while an attenuated `project:read` admin PAT cannot read a private project and receives 404; public detail remains redacted.
- Count scope: [task-count decision](PROJ-CLI-LIST-TASK-COUNT-SCOPE-2026-11-30.md) records that only caller-readable WorkItems contribute to detail counts, preventing public project metadata readers from inferring hidden task existence.

## Intentional differences

- Mutica uses UUID/prefix references; AgentFlow uses positive integer IDs and exact project names.
- AgentFlow keeps native detail fields and task/memory/resource metadata as additive JSON fields; raw JSON key-set equality is not claimed.
- Project owner/member/public ACLs and non-escalating PATs are narrower than Mutica workspace-member reads. Public serialization redacts private relationships and resource identifiers.
- Mutica task totals include all workspace issues; AgentFlow totals include only caller-readable tasks, consistent with the accepted public-read-only project boundary.

All `project get` specific identifier, role/visibility, workspace, detail rendering, count-scope, and response-shaping conditions are evidenced or explicitly adjudicated above. No action-specific acceptance tuple remains open. The project CLI action sign-off count is **3/10** (`project status`, `project resource list`, `project get`). No T09 leaf state/count changed; list/create/update/delete and resource mutation actions remain separate gates.

No test suite was run for this documentary sign-off; all links refer to frozen evidence.

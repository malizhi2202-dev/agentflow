# Project resource update CLI action sign-off — 2026-11-30

## Decision

`project resource update` is signed off as **9 of 10** AgentFlow project CLI actions. This is action-level sign-off only; it does not promote a T09 leaf or seal T09.

The fixed comparison target is Mutica SHA `757732a205239357e8893ffbf20b8cb465bc1a83`, principally `server/cmd/multica/cmd_project.go::runProjectResourceUpdate`, `buildResourceRefFromRefFlag`, `buildResourceRefFromFlags`, and `server/internal/handler/project_resource.go::UpdateProjectResource`.

## Accepted update contract

- Resolve the project and resource, determine the resource type, and reject an empty update without issuing a PUT.
- Accept Git scalar `--ref`, typed Git `--ref` JSON, typed local-directory JSON, and type-specific shortcut flags. A typed Git ref is a full replacement; a typed local ref requires `local_path` and `daemon_id`. Local shortcut edits preserve fields omitted from the patch through AgentFlow's native partial-update API.
- Accept `--daemon-id` as the Mutica spelling for local resource binding; retain `--executor-id` as the AgentFlow spelling. Accept `--ref-label` and map it into the AgentFlow resource label field. Top-level `--label` overrides the ref label; `--clear-label` takes precedence.
- Keep universal `--position` edits when `--ref` is typed JSON. Reject Git scalar refs for local resources and reject shortcuts from the wrong resource type before PUT.
- JSON returns the native AgentFlow resource row plus Mutica-facing `resource_type/resource_ref` aliases. Table columns are exactly `ID / TYPE / REF / LABEL`.
- The CLI only updates metadata through the API. The frozen API/MySQL evidence below remains authoritative for validation, authorization, transactions, events and queued/running-run invalidation; the CLI changes only construct the patch and format the API response.

## AgentFlow implementation and verification

- `scripts/agentflow_cli.py` now reads the ACL-filtered resource list before update so it can validate the current resource type, matching Mutica's update resolution step. Numeric IDs and unique exact URLs remain AgentFlow's accepted reference forms.
- Typed Git JSON is mapped to `url/ref/default_branch_hint`; typed local JSON maps `daemon_id` to owner-bound `executor_id` and defaults an omitted execution mode to `in_place`. `--daemon-id` aliases `--executor-id`; `--ref-label` maps to the generic resource label. The shared typed response mapper supplies `resource_type/resource_ref` and preserves `omitempty` behavior.
- RED first reproduced the old `ID / TYPE / LABEL / POSITION / URL` table and missing `--daemon-id`/`--ref-label` flags. A second RED test showed a Git scalar `--ref` was incorrectly accepted for a local directory. The empty-update preflight test passed before the implementation change.
- Focused fake-server CLI checks passed **5/5** (6.846 s): typed JSON/table response, typed Git/local and shortcut payloads (including `--position` beside typed `--ref`), empty patch, wrong-type scalar ref rejection, and existing project/resource CRUD scope.
- Dedicated real CLI→Uvicorn/FastAPI→disposable-MySQL integration passed **1/1** (16.728 s). It updated a Git resource via typed JSON, returned the typed aliases and native fields, and a fresh MySQL session confirmed URL/ref/label/position persisted.
- A later shared-resolver change briefly altered the hidden numeric-resource denial path. The real cross-project CLI test caught local rejection instead of the prior HTTP 404. The resolver now forwards numeric IDs absent from the visible list to the scoped endpoint; the cross-project CLI update/remove test then passed **1/1** (30.879 s), and typed mapping plus wrong-type preflight fake checks passed **2/2**. The preceding 1/1 failure is retained in the resource-remove action record; this correction restores the previously verified denial status.
- A broader existing `test_project_cli_all_ten_actions_round_trip_through_live_api_and_mysql` was also invoked (26.692 s) but is **not counted as passing**: it reached and passed its resource update/clear/remove assertions, then failed later at the project-member write-denial assertion (test line 423 expected HTTP 404, observed HTTP 403). That permission assertion is outside this action batch and remains separately visible; the focused update integration above is the passing live evidence.
- Reused frozen update evidence: [mixed invalid Git patch rollback](PROJ-CLI-RESOURCE-UPDATE-ATOMIC-2026-11-30.md), [local invalid patch rollback](PROJ-CLI-RESOURCE-LOCAL-UPDATE-ATOMIC-2026-11-30.md), [queued/running task behavior](PROJ-CLI-RESOURCE-UPDATE-RUN-STATE-2026-11-30.md), [same-value update](PROJ-CLI-RESOURCE-UPDATE-SAME-VALUE-2026-11-30.md), [commit failure rollback](PROJ-CLI-RESOURCE-UPDATE-COMMIT-FAILURE-2026-11-30.md), [write permissions](PROJ-CLI-RESOURCE-MUTATION-RBAC-2026-11-30.md), [resource events](PROJ-CLI-RESOURCE-EVENTS-2026-11-30.md), and [executor identity boundary](PROJ-CLI-RESOURCE-EXECUTOR-ID-DIFF-2026-11-30.md). These remain API/side-effect evidence; they were not rerun in this batch.

## Explicit AgentFlow differences

- Mutica defaults update output to JSON; AgentFlow defaults to a readable table, with JSON selectable. This follows the established AgentFlow CLI default and matches its other project commands.
- AgentFlow rejects an empty patch before project/resource lookup. Mutica resolves the project/resource first, then rejects before PUT. Both issue no mutation; the earlier AgentFlow preflight avoids unnecessary requests.
- Mutica's local `resource_ref.label` and top-level label are separate. AgentFlow has one resource label column, so `--ref-label` and a typed local `label` map to that column; `--label` overrides them and `--clear-label` clears it.
- Mutica names the local binding `daemon_id`; AgentFlow maps it to an executor owned by the project owner. The existing foreign-owner/capability checks remain in force.
- Mutica uses UUID/full-prefix project/resource identifiers. AgentFlow retains integer IDs and unique exact URL lookup; missing/ambiguous URLs are rejected.
- Resource writes remain owner or explicit `project:write` operations under the accepted AgentFlow project ACL, instead of Mutica workspace-member writes. Public readers and project members without the write grant remain read-only; frozen RBAC evidence covers this boundary.
- AgentFlow localized error text and operation prefixes are not byte-for-byte Mutica CLI messages. Status, failure/no-write behavior and resource-type rejection are the compared contract.

## Boundary

This closes the `project resource update` CLI action, not `project resource remove`, the T09 leaf ledger, A–D requirements, or T19 final backend/frontend/browser/deployment gates. The T09 80-leaf distribution is unchanged. No broad suite, browser, deployment health check or T19 gate ran.

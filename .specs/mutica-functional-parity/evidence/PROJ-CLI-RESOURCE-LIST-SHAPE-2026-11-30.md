# Project resource list CLI shape — 2026-11-30

## Frozen contract

The comparison uses Mutica SHA `757732a205239357e8893ffbf20b8cb465bc1a83`. `project resource list` emits a JSON array without the API `total` envelope. Its table columns are `ID / TYPE / REF / LABEL`; repository refs summarize as URL plus optional ` @ <ref>`, and local-directory refs summarize as the local path. Mutica's resource JSON names the typed fields `resource_type` and `resource_ref`.

## AgentFlow implementation

- `project resource list --output json` still emits an array and drops API `total`; each row now adds `resource_type` and a typed `resource_ref`, while retaining AgentFlow's native fields (`type`, `url`, `ref`, executor, position, and other metadata).
- Git refs carry the URL and non-empty optional ref/default-branch hint; empty optional values are omitted, matching Mutica's Go `omitempty` JSON tags. Local refs carry the path only when the API has made it visible, plus `path_configured` and non-default execution mode. AgentFlow's native row still exposes its relational fields, including an empty ref/default hint or default `in_place` mode. An `executor_id` is never relabeled as Mutica's distinct `daemon_id`.
- Table mode now uses `ID  TYPE  REF  LABEL`; Git refs show URL/ref and local directories show their visible path. A configured but hidden path renders `（本地路径不可见）`. Empty JSON is `[]`; an empty table contains only its header.
- The API's existing redaction rules remain authoritative: ProjectMembers cannot read local paths; public outsiders receive no IDs/executor/creator and no repo URLs or local paths. The CLI projection does not recreate removed fields.

## RED/GREEN and verification

- RED: the three first CLI acceptance cases failed on the missing `resource_type/resource_ref` JSON aliases, old `LABEL/POSITION/URL` columns, and empty-table header. Added a public-redaction CLI projection case afterward.
- GREEN: `PYTHONPATH=backend python3 -m unittest backend.tests.test_agentflow_cli_project -v` — **29/29 passed**. Coverage includes ordered mixed repo/local resources, native-field retention, hidden and visible local paths, public redaction preservation, exact table rows, and empty results.
- After the shared typed-reference mapper was updated to omit Mutica's zero-value fields, the four focused resource-list CLI cases passed again as part of a combined **8/8** resource-add/resource-list run (**10.489 s**). The list fixture now includes a repo with empty ref/default hint and verifies the typed ref is just `{url}`; the native row remains present.
- Disposable-MySQL API matrix: `ProjectResourceApiTests.test_resource_list_acl_shape_order_empty_and_workspace_isolation` — **1/1 passed**. It checks owner, explicit project member, public outsider, admin, an empty list, position order, totals, path/URL/ID redaction, and missing/cross-workspace 404s.
- Python compilation passed for the CLI and both changed test modules. `scripts/check_mutica_acceptance_ledger.py` reports **80 unique leaves: 67 partial, 6 unassessed, 5 aligned, 2 intentional differences**, with the task summary matching.

## Boundary

The list output gap is implemented and its focused contract is evidenced. AgentFlow retains additional native JSON fields and integer IDs; its local-path visibility and public-project access follow its explicit project ACL model. No T09 leaf status or count changed, and project CLI action signoff remains **0/10**. This slice does not sign off resource mutation roles, lifecycle side effects, all project actions, or T19 final gates.

# T09 ISS-01 Source Crosswalk (2026-11-29)

## Purpose and evidence boundary

This is a bounded source reconciliation for `ISS-01` (task list, detail, grouping, child tasks, filters and pagination). It exists to replace the previous open-ended phrase “逐个比较筛选参数” with named comparison points. This pass read the Mutica and AgentFlow source and existing acceptance records; it did not change product code and did not run tests.

Existing evidence is reusable:

- [T08](T08-2026-11-26.md) already records browser coverage for list pagination, filtering, grouping and parent/child paths. It proves those flows were exercised, not same-fixture query parity.
- [T15](T15-ACL-SCALE-2026-11-28.md) already covers MySQL list/group/facet/detail/child reads and access-revocation interleavings. It proves those ACL properties, not filter parity.
- [DEV mapping](../DEV.md#L680) identifies the Mutica handlers and AgentFlow route/page owners.

These records are not being rerun to produce new counts. No full backend, frontend, browser or deployment suite was run for this source audit.

## Source map

| Surface | Mutica | AgentFlow |
|---|---|---|
| List and query contract | `server/internal/handler/issue.go::ListIssues`; `packages/views/issues/surface/use-issue-surface-controller.ts::derivedTableQuerySpec`; `packages/core/types/api.ts::ListIssuesParams` | `backend/routes/tasks_api.py::list_tasks/_filtered_task_query`; `frontend/src/pages/Tasks.tsx::appendTaskFilterParams`; `frontend/src/components/task/BoardFilters.tsx` |
| Group descriptors and grouped query | `server/internal/handler/issue.go::ListGroupedIssues`; `packages/core/types/api.ts::ListGroupedIssuesParams/IssueTableGroupSpec` | `backend/routes/tasks_api.py::list_task_groups/_apply_task_group_filter`; `frontend/src/pages/Tasks.tsx` |
| Detail and children | `GetIssue`, `ListChildIssues`, `ListChildrenByParents` in `server/internal/handler/issue.go` | `/api/tasks/{id}`, child-list routes and `TaskDetail.tsx` / `Tasks.tsx` |

## Concrete differences found in current source

| Contract area | Mutica user-facing contract | AgentFlow current contract | Remaining acceptance decision |
|---|---|---|---|
| Multi-value facets | Statuses and priorities accept multiple values. Assignee, creator, project and label facets accept multiple actors/IDs; assignee/project facets can include unassigned/unprojected tasks. | Implemented and accepted in [ISS-01-DIFF-01A](ISS-01-DIFF-01A-2026-11-29.md): multi-select with OR within a facet, AND across facets, and explicit unassigned/unprojected choices. | Slice frozen. Full leaf remains partial for unrelated search, grouping, parent/child and integrated-browser boundaries. |
| Date and live-execution filters | The list contract accepts a created/updated date interval and a running-agent issue-ID set. | Implemented and accepted in [ISS-01-DIFF-01B](ISS-01-DIFF-01B-2026-11-29.md): local inclusive date ranges become UTC half-open windows; running-only queries the persisted active Agent run relation, and an empty relation returns zero rows. | User-visible list/groups/facets behavior passed. The live source is AgentFlow's MySQL run projection rather than Mutica's in-memory ID array; this is an implementation adaptation. |
| Status filtering | Mutica list API accepts a status set and status-category set. | AgentFlow list route accepts one exact `status`; the board fetches columns separately. | Compare list/table filtering, counts and pagination for multiple/custom statuses; a per-column board request is not proof of table-filter parity. |
| Search | Mutica table search matches all title terms or an issue number. | AgentFlow query searches title, description, creator, assignee and comments, with relevance ordering for the default sort. | Search is not semantically equivalent. Decide and document whether AgentFlow's broader search is an intentional extension or whether a Mutica-compatible mode is required. |
| Sort and page window | For most fields Mutica orders by selected field/direction, then `created_at DESC, id DESC`; `last_activity` uses `id DESC`. Its table protocol uses cursors and defaults to 50 rows (max 100). | [ISS-01-DIFF-01C](ISS-01-DIFF-01C-2026-11-29.md) accepts that tie rule and contiguous offset windows for title, updated_at, priority_level and position. AgentFlow has no `last_activity` field; it uses offset pagination and UI-specific page sizes. | Covered sort tie/page window is frozen. `last_activity`, Mutica's configured custom-status ordering, and default/page-size behavior still need an explicit product decision or implementation. C is source-derived against one AgentFlow MySQL fixture, not a dual-database run. |
| Grouping | Mutica's table contract includes status, assignee, project, parent, property and compound primary+status grouping. | AgentFlow exposes status, priority, priority level, project, assignee, parent, label and property groups; compound grouping is not exposed. | The same visible grouping choices and cards/counts must be compared, or the compound-group difference must be recorded as intentional. |
| Parent/child visibility | Mutica supports child list/detail and table-level inclusion/top-level controls. | Bounded visibility behavior is accepted by reusing T14/T15 evidence: visible rows/counts, hidden-parent title redaction, filtering children before pagination, and in-flight project/team revoke checks. AgentFlow has no separate table `top_level_only` switch; nested children are expanded from parents. | See [ISS-01-DIFF-01D](ISS-01-DIFF-01D-2026-11-29.md). Remaining are child move/delete after row materialization, high-fanout pagination cost, and integrated current-version browser coverage; the leaf remains partial. |

The differences above are source findings, not claims that every lower-level Mutica API flag must be copied. The frozen leaf is a user-visible parity item: only controls used by the Mutica product surface count as required behavior; API-only flags must be classified separately if no product surface consumes them.

## Finite remaining work for ISS-01

1. Keep T08 browser-flow, T15 ACL, and A/B/C evidence frozen; do not rerun them to refresh totals.
2. Reuse [ISS-01-DIFF-01D](ISS-01-DIFF-01D-2026-11-29.md) for the bounded parent/child visibility boundary; do not rerun its frozen T14/T15 cases unless source changes affect them.
3. Record the product disposition for `last_activity`, custom-status sort order, and cursor/page-size behavior. Do not replace `last_activity` with `updated_at` or claim a protocol difference is invisible without an explicit user-facing decision.
4. Keep source-derived tests distinct from a dual-database differential run. Attach any new evidence and status to the T09 ledger; do not rerun the accepted ACL race or generic browser smoke suites absent a relevant change.

Until those finite items are resolved, `ISS-01` remains `partial evidence`. This crosswalk is not an acceptance signoff.

## Post-audit implementation evidence (2026-11-29)

`ISS-01-DIFF-01A` is accepted for the bounded multi-value/null filter slice: MySQL/API 4/4, React `board-variants.test.tsx` 73/73, and priority compatibility 4/4. See [A evidence](ISS-01-DIFF-01A-2026-11-29.md) and [A plan/result](ISS-01-DIFF-01A-PLAN-2026-11-29.md). This resolves status/priority/assignee/creator/project/label multi-selection and explicit no-assignee/no-project choices.

`ISS-01-DIFF-01B` is accepted for created/updated half-open UTC date intervals and running-Agent-only filtering across list, groups and facets: MySQL/API 2/2; React 2/2; typecheck and diff-check passed. The backend derives the current empty/nonempty active set from `WorkItemRun` instead of receiving Mutica's live ID array. See [B acceptance evidence](ISS-01-DIFF-01B-2026-11-29.md) and [B implementation plan/result](ISS-01-DIFF-01B-PLAN-2026-11-29.md). This closes the named date/running source gap for the exposed product flow, but not the whole leaf.

`ISS-01-DIFF-01C` is accepted for source-derived tie ordering and adjacent offset page windows on title, updated_at, priority_level and position: MySQL 1/1. See [C evidence](ISS-01-DIFF-01C-2026-11-29.md) and [C plan/result](ISS-01-DIFF-01C-PLAN-2026-11-29.md). This was not a dual-database run.

Parent/child visibility for the bounded query/read slice is accepted by reusing frozen T14/T15 evidence; see [D evidence](ISS-01-DIFF-01D-2026-11-29.md). This does not cover child move/delete after materialization or high fanout cost.

Still open: disposition for visible `last_activity`, configured custom-status sorting, cursor/page-size behavior; one integrated current-version browser path; and the remaining child mutation/fanout limits. T08/T15 and A/B/C/D stay frozen for their exact recorded paths; do not rerun absent a relevant source or contract change.

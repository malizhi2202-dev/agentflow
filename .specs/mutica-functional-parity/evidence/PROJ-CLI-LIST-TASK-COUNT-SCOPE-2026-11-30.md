# Project CLI task-count visibility scope — 2026-11-30

## Decision

AgentFlow project CLI `issue_count` and `done_count` intentionally count only WorkItems the caller can read under AgentFlow task ACL. This is an intentional security difference from Mutica's workspace-wide project issue counts. A public project grants project metadata read, but does not grant participation in project tasks; publishing totals for hidden tasks would still reveal their existence.

This decision does not alter the count implementation and does not sign off the complete `project list` or `project get` CLI actions.

## Fixed Mutica contract

Baseline: `757732a205239357e8893ffbf20b8cb465bc1a83`.

- `server/pkg/db/queries/project.sql`, `GetProjectIssueStats`, filters by workspace ID and selected project IDs, then aggregates every matching issue. It has no caller identity or per-issue ACL predicate.
- `server/internal/handler/project.go::ListProjects` and the project response builder use that workspace-scoped aggregate for `issue_count`/`done_count`.

## AgentFlow product and implementation contract

- Product decision retained separate project owners and explicit project members. `PRO-02` records that public visibility grants project metadata read only, while task participation/context requires project owner/member or admin authorization. See [PRO-02 access model](PRO-02-ACL-2026-11-29.md) and fixed project/task access code in `backend/services/project_access.py` and `backend/routes/tasks_api.py`.
- `can_read_project` admits public readers; `can_use_project` does not. Task detail `_visible` uses `can_use_project`. Project task aggregation in `/api/tasks/groups?group_by=project_status` uses `_filtered_task_query` and its caller task ACL, so project CLI totals include only independently readable WorkItems.
- The existing real CLI→Uvicorn→disposable MySQL acceptance in [task-count evidence](PROJ-CLI-LIST-TASK-COUNTS-2026-11-30.md) demonstrated Alice's public-project counts `(2,1)` versus Bob's `(1,0)`: Bob sees the individually assigned task, not the hidden task. The same run verified terminal categories and archived-task handling. That frozen evidence is reused; no count matrix was rerun for this adjudication.

## Adjudication and residuals

The visibility difference is an intentional AgentFlow security boundary, not a missing count implementation. The chosen count avoids disclosing task data through a project summary to a public metadata reader. This disposition is supported by the established public-read-only project product rule and the existing real acceptance result.

Still open for the CLI actions: AgentFlow integer project IDs versus Mutica UUIDs, remaining role/error/response conditions, and the complete per-action signoff. This evidence changes no T09 leaf state/count, does not promote project CLI action signoff, and does not claim browser, deployment, full-backend, or T19 acceptance.

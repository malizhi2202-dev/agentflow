# Project CLI task counts — 2026-11-30

## Contract and chosen mapping

The fixed Mutica project-list contract (source SHA `757732a205239357e8893ffbf20b8cb465bc1a83`) returns `issue_count`, `done_count`, and `resource_count` on each project row. `done_count` is based on the workspace's terminal-status catalog.

AgentFlow adds `issue_count` and `done_count` to the project CLI JSON rows using its existing `WorkItem` and task authorization model:

- `issue_count` counts persisted WorkItems linked to that project, including archived rows, that the caller may read under `/api/tasks` ACL rules.
- `done_count` counts those same visible rows whose active workspace status catalog category is `done` or `closed`, including custom statuses such as `resolved` categorized as `closed`.
- The aggregate is scoped to the selected workspace and reuses `_filtered_task_query`; groups without a project ID are ignored.
- The CLI pages `/api/tasks/groups?group_by=project_status&include_archived=true`, validates page offsets/totals, and defaults projects with no visible tasks to zero counts.
- Project-list table output is unchanged; counts are JSON fields only.

The ACL-visible mapping prevents a public-project reader from inferring hidden WorkItems. This is a security-driven mapping choice, not yet a formal Mutica parity disposition: Mutica's counts follow its workspace-scoped issue list. The visibility-axis difference remains for crosswalk adjudication.

## RED/GREEN and acceptance

- RED: fake CLI and live MySQL acceptance first showed the project rows had no `issue_count` or `done_count`.
- GREEN: added grouped `project_status` aggregation through the existing task ACL query, then added paged CLI aggregation and JSON fields.
- Fake CLI acceptance covers multiple aggregate pages, auth/workspace query parameters, stable totals, and zero defaults.
- Real MySQL/CLI acceptance seeds owner, project member, public reader, hidden task, active and archived tasks, built-in and custom terminal categories. Exact results: Alice's base/private/public project rows are `(3,2)`, `(1,1)`, `(2,1)`; Bob's visible base/public rows are `(3,2)`, `(1,0)`. The public count excludes the hidden task and includes only Bob's individually readable public-project task.
- Project CLI suite: `PYTHONPATH=backend python3 -m unittest backend.tests.test_agentflow_cli_project -v` — **21/21 passed**, 17.101 seconds.
- Disposable MySQL CLI→Uvicorn→FastAPI focused cases — **3/3 passed**, 19.909 seconds: `test_project_cli_list_task_counts_follow_terminal_status_and_task_acl`, plus the existing creation-order/status-filter and public-row-redaction cases.

## Boundaries

- No T09 leaf state/count changed. T09 remains 80 leaves: 67 partial, 6 unassessed, 5 verified aligned, 2 verified intentional differences.
- Project CLI action formal signoff remains **0/10**. This does not settle Mutica workspace-wide count scope versus AgentFlow task ACL scope, project integer IDs versus Mutica UUIDs, admin list behavior, or project-member/public visibility policy.
- No browser, deployment-health, full-backend, or T19 gate was run.
- Source implementation: `backend/routes/tasks_api.py` and `scripts/agentflow_cli.py`; focused tests: `backend/tests/test_project_resources.py` and `backend/tests/test_agentflow_cli_project.py`.

# CORE-ASSIGN-BROWSER-01 result

Date: 2026-11-29
Plan: [bounded acceptance plan](CORE-ASSIGN-BROWSER-01-PLAN-2026-11-29.md)

## Result

The focused Project task and assignment flow passed in both isolated-browser modes using disposable MySQL, real FastAPI/Uvicorn, Vite/React, and Chromium:

| Mode | UI path | Readback |
|---|---|---|
| Offline | Create Project → create task from Project Tasks → open detail → inspect status choices → assign to Alice | Project ID retained, assignee `member:alice` persisted, zero Agent runs, no browser errors |
| Online | Same Project/task UI path → assign to seeded DSh Agent | Project ID retained, assignee `agent:1` persisted, assignment response admitted exactly one `queued` run for Agent 1, one run present in task readback and one run event rendered in the execution timeline; no browser errors |

Both screenshots were manually inspected:

- Offline: `/tmp/agentflow-project-task-assign-offline.png`
- Online: `/tmp/agentflow-project-task-assign-online.png`

Both show the created task in its Project, the Project link in task properties, and the persisted assignee. The online UI run is a deterministic local DSh fixture, not a real model/provider acceptance.

## Commands and execution history

Offline:

```bash
AGENTFLOW_TEST_DATABASE_URL='mysql+pymysql://root@127.0.0.1:3307/mysql' \
PROJECT_TASK_ASSIGN_UI_ONLY=1 BROWSER_ACCEPTANCE_MODE=offline \
python3 -u scripts/e2e/run_browser_acceptance.py
```

Output: `passed=true`, `mode=offline`, `runCount=0`, `errors=[]`, checks for Project UI creation, Project task UI creation, opening detail, Project relationship, seven status options, and human assignment without an Agent run.

Online:

```bash
AGENTFLOW_TEST_DATABASE_URL='mysql+pymysql://root@127.0.0.1:3307/mysql' \
PROJECT_TASK_ASSIGN_UI_ONLY=1 BROWSER_ACCEPTANCE_MODE=online \
python3 -u scripts/e2e/run_browser_acceptance.py
```

The first online attempt reached successful assignment and one-run readback, then the harness timed out because it clicked the execution-log disclosure that is open by default, closing it before asserting the timeline. The flow was debugged against `TaskDetail` state: the focused harness now checks `aria-expanded` and opens the log only when collapsed. The same online command then passed with `passed=true`, `runCount=1`, Agent `1`, and `errors=[]`. A final online run added an explicit assertion that the assignment response itself reports `run.status == queued` and `run.agent_id == 1`; it passed again.

## Checks

- `node --check scripts/e2e/browser_flow.cjs` — passed.
- `python3 -m py_compile scripts/e2e/run_browser_acceptance.py` — passed.
- Scoped `git diff --check` for the two browser harness files — passed.
- No product implementation changed in this batch; only the focused browser acceptance path and its evidence records changed.

## Boundary

This closes the integrated browser gap for Project task creation/detail and human/Agent assignment, including one queued Agent run and the rendered timeline. It does not test Team Leader assignment in the same browser flow; that remains covered by the separate `TEAM-CORE-01` API/React slice. The deterministic fixture is not real CLI/model behavior. Comments and parent/child detail were verified in targeted API/React evidence, not this focused browser flow. T09, A–D, full suites, and T19 remain open.

# CORE-TEAM-ASSIGN-BROWSER-01 result

Date: 2026-11-29
Plan: [bounded plan](CORE-TEAM-ASSIGN-BROWSER-01-PLAN-2026-11-29.md)

## Result

The focused online Chromium flow passed through current Project and Task Detail UI against disposable MySQL, Uvicorn/FastAPI, Vite/React, and the deterministic local DSh executor fixture:

1. Created a Project and a task in the Project Tasks tab.
2. Opened task detail and selected the seeded private Team in the right-side assignee editor.
3. Verified the parent task persisted `assignee_kind=team`, `assignee_id=1`.
4. Verified the assignment response reported exactly one queued run for Leader Agent 1.
5. Verified one Leader child task retained the Project ID and had exactly one run for Agent 1.
6. Opened the Leader child and verified its execution timeline showed exactly one run event.
7. Chromium reported `errors=[]`; the screenshot was manually reviewed.

Captured output:

```json
{"passed":true,"mode":"online","projectId":1,"taskId":1,"assigneeKind":"team","assigneeId":"1","runCount":0,"teamLeaderRunCount":1,"screenshot":"/tmp/agentflow-project-task-assign-online.png","errors":[],"checks":["project-create-ui","project-task-create-ui","open-project-task-detail","project-relationship-readback","seven-task-status-options","team-assignment-leader-child-project-run-and-log"]}
```

The parent has no direct run (`runCount=0`) by design; the single run is attached to the Leader child (`teamLeaderRunCount=1`). Screenshot: `/tmp/agentflow-project-task-assign-online.png`.

## Command

```bash
AGENTFLOW_TEST_DATABASE_URL='mysql+pymysql://root@127.0.0.1:3307/mysql' \
PROJECT_TASK_ASSIGN_TEAM_UI_ONLY=1 BROWSER_ACCEPTANCE_MODE=online \
python3 -u scripts/e2e/run_browser_acceptance.py
```

`node --check scripts/e2e/browser_flow.cjs` and `python3 -m py_compile scripts/e2e/run_browser_acceptance.py` passed before the browser run.

## Boundary

This closes one current-version browser Team-assignment path for the Team owner and deterministic local Agent. It does not test a real model/provider, non-owner Team member assignment, failure/revoke behavior, or the broader Team and task-action matrices. The earlier CORE-ASSIGN-BROWSER-01 offline human and online Agent paths were reused, not rerun. T09 and T19 remain open.

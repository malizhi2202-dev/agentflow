# CORE-TASK-FILTER-NULL-BROWSER-01 result (2026-11-29)

## Scope

Current-version offline Chromium acceptance for the explicit unset filters `未指派` AND `无项目`, combined with a status and priority filter. This is a new bounded slice; the passing multi-status OR + priority AND browser record `CORE-TASK-FILTER-BROWSER-01` was reused and not rerun.

## Command and environment

```bash
AGENTFLOW_TEST_DATABASE_URL='mysql+pymysql://root@127.0.0.1:3307/mysql' \
TASK_FILTER_NULL_UI_ONLY=1 BROWSER_ACCEPTANCE_MODE=offline \
python3 scripts/e2e/run_browser_acceptance.py
```

The runner created a disposable MySQL schema, started the current FastAPI backend and Vite frontend, and used its installed Playwright/Chromium stack at desktop width 1440. The Browser plugin was not available, so the repository's Playwright acceptance runner was used. The screenshot was manually reviewed at `/tmp/agentflow-task-filter-null-offline.png`.

## Result

The browser created three otherwise matching `todo`/`high` tasks: one unassigned and without a Project, one assigned to Alice, and one attached to a Project. From the task list UI it selected status `todo`, priority `high`, `未指派`, and `无项目`.

Observed result:

- The `/api/tasks` request included `statuses=todo`, `priorities=high`, `include_no_assignee=true`, and `include_no_project=true`.
- Fixture task IDs were `[1,2,3]`; expected and returned IDs were `[1]`; `total=1`.
- The rendered task list contained only `空值筛选目标任务` and pagination showed `共 1 条 · 每页 25 条`.
- Browser errors: `[]`.

**Passed** for this UI/API intersection and pagination boundary. No product code changed; this batch added only a dedicated branch to `scripts/e2e/browser_flow.cjs` and its flag wiring in `scripts/e2e/run_browser_acceptance.py`.

## Residuals

This does not cover browser date ranges, running-only, multi-assignee/creator/project/label combinations, saved/grouped views, custom properties, sort differences, online mode, or T19. Keep the broader `ISS-01` leaf partial until its remaining contracts are accepted.

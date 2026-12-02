# CORE-ASSIGN-BROWSER-01 bounded acceptance plan

Date: 2026-11-29
Timebox: 19:25–21:25 Asia/Shanghai (maximum two active hours)

## Acceptance slice

Use the existing isolated MySQL + Uvicorn + Vite + Chromium harness to exercise one task entirely through the product UI:

1. Create a Project in Web, open its Tasks tab, create a task there, and open that task from the project list.
2. Confirm the task detail still identifies the Project and exposes the seven status values.
3. In offline mode, assign the task to the current human user and verify the assignee persists without creating an Agent run.
4. In online mode, assign the task to the seeded DSh Agent; verify the Project ID and assignee persist and exactly one attributed task run is recorded in the detail/timeline. The online executor is the existing deterministic local fixture, not a real model/provider claim.
5. Verify no browser console/page errors and retain screenshots.

## Reused evidence

- Reuse `CORE-BROWSER-01` for current-version Project creation, task creation/open, Project relationship, seven status choices, offline/online harness, and the local DSh fixture.
- Reuse `CORE-PRIMARY-01` for API/MySQL assignment, run identity, task detail, and Team dispatch behavior; do not rerun its selected backend or React suites.
- Run only the new focused browser mode, once offline and once online. Do not run the full `browser_flow.cjs` suite.

## Verification and stop condition

- Add a focused switch to `scripts/e2e/run_browser_acceptance.py` / `browser_flow.cjs`.
- Commands: `PROJECT_TASK_ASSIGN_UI_ONLY=1 BROWSER_ACCEPTANCE_MODE=offline|online AGENTFLOW_TEST_DATABASE_URL='mysql+pymysql://root@127.0.0.1:3307/mysql' python3 scripts/e2e/run_browser_acceptance.py`.
- If either mode exposes a product defect, reproduce it, make the smallest necessary correction, then rerun only the affected mode plus its direct regression.
- At 21:25, freeze the exact result and residuals; no expansion into the full Mutica task matrix or T19 gates.

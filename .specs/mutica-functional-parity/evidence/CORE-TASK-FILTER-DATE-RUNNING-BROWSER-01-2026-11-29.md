# CORE-TASK-FILTER-DATE-RUNNING-BROWSER-01 result (2026-11-29)

## Scope and command

One offline Chromium path for the UI's created-date range and running-only filter, with three current/older and running/idle fixtures. Command:

```bash
AGENTFLOW_TEST_DATABASE_URL='mysql+pymysql://root@127.0.0.1:3307/mysql' \
TASK_FILTER_DATE_RUNNING_UI_ONLY=1 BROWSER_ACCEPTANCE_MODE=offline \
python3 scripts/e2e/run_browser_acceptance.py
```

The runner used its disposable MySQL schema plus the current isolated FastAPI/Vite/Playwright stack. The Browser plugin is not available; Playwright is the repository's recorded fallback.

## Attempts and outcome

1. First attempt stopped during MySQL fixture setup, before the browser launched: `work_items.number` is required. The harness was corrected to seed unique task numbers 1–3.
2. After that single fixture repair, the browser opened the task list, entered today's created-date range, and received `GET /api/tasks` HTTP 200. The API returned `tasks=[]`, `total=0`; the two fixtures expected for today were IDs `[1,2]`. The acceptance stopped at that mismatch, before the running-only assertion, screenshot, or final browser-error check.

**Not accepted.** No product code changed. The observed mismatch does not yet prove a product date-filter defect; this run did not retain enough data to distinguish a UTC interval, workspace fixture, or timestamp setup mismatch.

## Next action and stop rule

Do not rerun this browser path immediately. A new bounded diagnostic must first record the exact `date_start`/`date_end`, the seeded rows' `workspace_id`/`created_at`, and the authenticated user's workspace ID from the same disposable schema, then compare the half-open interval. Only after that discrepancy is explained should there be one browser rerun. The running-only browser boundary remains untested.

## Bounded diagnosis and corrected rerun (22:29–22:35 Asia/Shanghai)

Source diagnosis found a test-fixture workspace mismatch. Migration 121 creates the `default` workspace with ID 1 and adds memberships only for rows already in `app_users`; this browser harness creates Alice later through its temporary `users.json`. The date fixture had hardcoded `workspace_id=1`, while the browser flow created a different workspace for Alice because she had no membership in the default workspace. Task queries are workspace-scoped, so the date request correctly returned no rows from Alice's selected workspace.

The fixture now resolves the workspace by `slug='default'`, adds Alice as a member if needed, and seeds the tasks in that resolved workspace. The browser flow asserts that `/api/workspaces` selected that exact default workspace, captures the UTC interval and fixture timestamps, then checks date and running intersections. No product code changed.

The one corrected offline Chromium run passed:

- Selected workspace: ID `1`, slug `default`; this matched the seeded workspace ID.
- Inclusive local date `2026-11-29` produced the expected UTC half-open interval `[2026-11-28T16:00:00.000Z, 2026-11-29T16:00:00.000Z)`. Both today's fixtures fell inside; the 2026-11-26 fixture fell outside.
- Date filter: exact API IDs `[1,2]`, total `2`.
- Date + running-only: exact API/rendered ID `[1]`, total `1`; pagination text `共 1 条 · 每页 25 条`; `errors=[]`.
- Screenshot manually reviewed: `/tmp/agentflow-task-filter-date-running-offline.png`.
- Harness checks: Python `py_compile` and Node `--check` both exited 0 before the browser run.

**Accepted for the created-date + non-empty running intersection browser boundary only.** Updated-date UI, empty running set, remaining facets/views/sorts and T19 remain open.

# CORE-TASK-FILTER-BROWSER-01 result

Date: 2026-11-29
Plan: [bounded plan](CORE-TASK-FILTER-BROWSER-01-PLAN-2026-11-29.md)

## Result

The focused offline Chromium flow passed using disposable MySQL, current FastAPI/Vite, and the browser UI. Four authenticated task fixtures were created. The user selected `todo` + `in_progress` in the Status facet and `high` in Priority.

- Observed UI request included exactly the two selected status values and the high priority value.
- API returned exactly fixture IDs `[1, 3]`, matching OR within Status and AND across Status/Priority.
- Task list rendered exactly the two matching titles, excluded the low-priority Todo and blocked High task, and showed total 2 in its pagination bar (`每页 25 条`).
- Browser reported `errors=[]`; screenshot manually reviewed at `/tmp/agentflow-task-filter-offline.png`.

Output:

```json
{"passed":true,"mode":"offline","fixtureIds":[1,2,3,4],"expectedIds":[1,3],"returnedIds":[1,3],"total":2,"paginationText":"共 2 条 · 每页 25 条\n上一页\n第 1 / 1 页\n下一页","screenshot":"/tmp/agentflow-task-filter-offline.png","errors":[],"checks":["multi-status-or","status-and-priority-across-facets","query-contract","exact-rendered-rows"]}
```

## Command and harness correction

```bash
AGENTFLOW_TEST_DATABASE_URL='mysql+pymysql://root@127.0.0.1:3307/mysql' \
TASK_FILTER_UI_ONLY=1 BROWSER_ACCEPTANCE_MODE=offline \
python3 -u scripts/e2e/run_browser_acceptance.py
```

The first attempt passed request, API-ID, and rendered-row assertions but timed out on the harness's hard-coded `每页 20 条` label. The actual UI page size is 25. The harness now reads the pagination text and asserts the result total rather than assuming a page-size preference. The same focused flow was rerun and passed; no product code changed.

`node --check scripts/e2e/browser_flow.cjs` and `python3 -m py_compile scripts/e2e/run_browser_acceptance.py` passed before the successful run.

## Boundary

This verifies one current browser multi-filter composition. It does not close ISS-01: other facets, dates/running, no-assignee/no-project, saved/grouped views, custom properties, `last_activity`/custom-status sort disposition, pagination protocol differences, parent/child race limits, and full Mutica differential remain outside this slice. Frozen API/React filter evidence was reused, not rerun.

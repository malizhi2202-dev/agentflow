# CORE-TASK-FILTER-UPDATED-EMPTY-BROWSER-01 result (2026-11-29)

## Scope and command

One isolated browser flow with a discriminating updated-date fixture and an empty running-only intersection:

```bash
AGENTFLOW_TEST_DATABASE_URL='mysql+pymysql://root@127.0.0.1:3307/mysql' \
TASK_FILTER_UPDATED_EMPTY_UI_ONLY=1 BROWSER_ACCEPTANCE_MODE=offline \
python3 scripts/e2e/run_browser_acceptance.py
```

The test seeded four tasks in Alice's selected `default` workspace (ID 1): two created and updated today; one created three days ago but updated today with an active run; and one created three days ago but updated yesterday with no run. The runner's offline parent also launched its normal separate online child because this new branch was not yet in its focused-run stop list. That child used a separate disposable MySQL schema and the deterministic local DSh fixture. The stop-list omission was corrected after both browser runs so future focused invocations stay bounded. The shared fixture helper was then split by an explicit option: the already-accepted created-date branch keeps its original three-row fixture, while this branch retains the exact four-row fixture tested here. No browser rerun was needed for that helper separation; static checks passed.

Python `py_compile` and Node `--check` passed before the browser runs. Both isolated Chromium modes passed with `errors=[]`:

| Check | Offline | Online |
|---|---|---|
| Local dates | today `2026-11-29`; yesterday `2026-11-28` | same |
| Updated today interval | `[2026-11-28T16:00:00Z, 2026-11-29T16:00:00Z)` | same |
| Updated today IDs | `[1,2,3]` including the row created three days earlier | `[1,2,3]` including the row created three days earlier |
| Updated yesterday interval | `[2026-11-27T16:00:00Z, 2026-11-28T16:00:00Z)` | same |
| Updated yesterday IDs | `[4]` | `[4]` |
| Updated yesterday + running-only | `[]`, total `0` | `[]`, total `0` |
| Pagination | `共 0 条 · 每页 25 条` | same |

Screenshots manually reviewed: `/tmp/agentflow-task-filter-updated-empty-offline.png` and `/tmp/agentflow-task-filter-updated-empty-online.png`.

**Accepted for updated-date selection, distinction between creation/update time, empty running intersection, API/UI IDs, total, pagination, and offline/online browser behavior.** No product code changed. Remaining task-filter parity gaps include other facets, saved/grouped/custom-property views, sort/page protocol differences and T19.

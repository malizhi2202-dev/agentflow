# CORE-BROWSER-01 plan (2026-11-29)

## Flow under test

The flow under test is: log in to the isolated current build → create/open a Project and its task in the rendered UI → associate and invoke a Scene from the Project → select an Agent in chat and explicitly mention the Scene → verify the same caller sees the result or durable offline queue state and that no task was created by chat.

## Bounded acceptance

- Run once in `online` mode and once in `offline` mode, each on a separate disposable MySQL schema with temporary Uvicorn/Vite/Chromium processes.
- Use the existing isolated browser runner's DSh fixture; no real model provider or developer data.
- Verify page identity, meaningful rendered content, no framework overlay, no relevant console/runtime errors, screenshots, and the interactions above.
- Verify the Project has no Agent/workflow requirement; create its task from the Project detail and open the same task in its detail UI.
- Online: project Scene and chat `@SCENE` return the fixture output and run history; offline: both invocations persist as queued and show the queue state.
- Snapshot task count before/after explicit chat Scene invocation and verify it does not change.

## Browser path and exact harness

Browser plugin is not available in this session, so use the repository's existing temporary Playwright setup. A short wrapper will import `scripts/e2e/run_browser_acceptance.py`, replace its `FLOW` with a temporary focused Playwright flow under `/tmp`, and call its `main()`. The runner supplies the disposable schema, auth users, deterministic DSh fixture, isolated Uvicorn, and Vite. Invoke it separately for `BROWSER_ACCEPTANCE_MODE=offline` and `online`, with `QUEUE_UI_ONLY=1` to prevent an implicit second mode run.

## Out of scope / freeze condition

No broad existing browser suite, task-filter matrix, real CLI/model calls, mobile layout, or deployment gate. Freeze only the exact online/offline behavior above. Reopen only on relevant source/contract change, reproduced regression, or T19 finding. T19 remains responsible for full offline/online suites and deployment health.

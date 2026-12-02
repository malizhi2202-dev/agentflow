# CORE-TEAM-ASSIGN-BROWSER-01 bounded plan

Date: 2026-11-29
Timebox: 20:15–21:15 Asia/Shanghai (maximum one active hour)

## Acceptance slice

Use the existing disposable MySQL + real FastAPI/Vite + Chromium harness in online fixture mode. Create a Project and task in the UI, open task detail, assign it to a seeded authorized Team from the right-side property editor, then verify:

1. The detail editor shows only an assignable Team and persists its canonical Team ID.
2. The response admits exactly one queued run for the Team Leader.
3. The task readback shows exactly one Leader child retaining the parent Project ID, with exactly one matching run.
4. Browser reports no console or failed HTTP errors.

Reuse `CORE-ASSIGN-BROWSER-01` for Project/task UI and runtime fixture behavior, `TEAM-CORE-01` for Team dispatch semantics, and `CORE-TASK-TEAM-ASSIGN-UI-01` for the Team picker and authorization filter. Do not rerun offline human or online Agent assignment paths.

## Stop condition

Run this single online browser path once. If it exposes a product defect, make one minimal correction and rerun only the affected path; otherwise freeze result and residuals by 21:15. This does not cover real model execution, the complete Team role matrix, or T19.

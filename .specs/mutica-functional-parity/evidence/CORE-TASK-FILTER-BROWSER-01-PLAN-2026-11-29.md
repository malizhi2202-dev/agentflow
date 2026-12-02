# CORE-TASK-FILTER-BROWSER-01 bounded plan

Date: 2026-11-29
Timebox: 20:25–21:10 Asia/Shanghai (maximum 45 minutes)

## Acceptance slice

On the existing isolated disposable-MySQL browser stack, create four tasks through the authenticated API fixture, open the current Task list UI, and apply two statuses plus one priority:

- Status selections are OR: `todo` or `in_progress`.
- Priority is AND with the status facet: `high`.
- The UI request carries both status values and the priority value.
- Exactly the matching two task rows and total are rendered; mismatched priority/status rows are absent.
- No browser console or failed HTTP errors; keep a screenshot.

Run offline once. Reuse the frozen ISS-01 A/B React/API evidence. Do not rerun those suites or the prior Project/Team browser flows.

## Stop condition

Make no product changes in this batch. If the isolated UI cannot provide a deterministic fixture/result in the timebox, record the blocker and stop at 21:10. This slice does not close the full ISS-01 filter/sort/pagination matrix or T19.

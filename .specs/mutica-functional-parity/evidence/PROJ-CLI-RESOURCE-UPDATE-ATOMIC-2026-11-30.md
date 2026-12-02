# Project repository resource update atomicity — 2026-11-30

## Scope

Check that a single invalid field rejects a mixed `project resource update` without persisting earlier valid fields or invalidating work already queued against the project's repository. The update handler applies validated repository fields before finishing the field loop, so transaction rollback must restore both the resource and the run/event state.

## RED/GREEN and verification

- Added MySQL/API `ProjectResourceApiTests.test_invalid_mixed_repo_resource_update_rolls_back_resource_and_run_state`.
- The request sets a valid new ref, label and position, then supplies an invalid non-text `default_branch_hint`. It returns HTTP 400. A fresh session read confirms URL/ref/default-branch/label/position are unchanged; the related run stays queued with no cancellation, finish timestamp, summary change, or execution event.
- Disposable-MySQL focused run: **1/1 passed** (11.754 seconds). The production handler already rolls back on request-session close; no product code change was needed.

## Boundary

This closes the mixed invalid repository-update/no-partial-write tuple only. Local-directory invalid patch behavior, database commit failure, same-value updates, and running-run behavior for valid execution changes remain open. No T09 leaf status changed; project CLI action signoff remains **0/10**. T19 and deployment gates were not run.

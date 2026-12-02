# Local-directory resource update atomicity — 2026-11-30

## Scope

Reject a local-directory patch that contains valid path/label/position changes plus an invalid execution mode, without persisting any part of the patch or invalidating queued work.

## Verification

- Added MySQL/API `ProjectResourceApiTests.test_invalid_mixed_local_resource_update_rolls_back_resource_and_run_state`.
- The request returns HTTP 400. A fresh session read confirms local path, executor, execution mode, label, and position are unchanged. The linked run remains queued with no cancellation/finish marker, summary mutation, or execution event.
- Disposable-MySQL focused run: **1/1 passed** (11.826 seconds). No production code change was needed.

## Boundary

This covers invalid-mode rejection for a mixed local-directory update. It does not cover database commit failure, same-value updates, or every local executor/path capability error. No T09 leaf status changed; project CLI action signoff remains **0/10**. T19 and deployment gates were not run.

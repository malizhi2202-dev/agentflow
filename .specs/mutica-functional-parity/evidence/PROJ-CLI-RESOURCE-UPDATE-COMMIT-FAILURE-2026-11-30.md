# Project repository update commit failure — 2026-11-30

## Failure injection and verification

Added `ProjectResourceApiTests.test_resource_update_commit_failure_rolls_back_config_and_run_invalidation` with a queued and a running remote run.

- A valid Git ref change invokes resource-run invalidation; the helper flushes the resource, run-state, and event changes before the route calls `Session.commit()`.
- The test injects an exception at that commit call. The API returns HTTP 500; independent MySQL reads show the original URL/ref/default-branch/label/position, queued/running statuses, cancellation/finish markers and summaries are unchanged, and no invalidation events remain.
- Disposable-MySQL/API focused run: **1/1 passed** (10.390 seconds). No production code changed.

## Boundary

This proves rollback when `Session.commit()` raises after changes have been flushed into the open MySQL transaction. It does not simulate a network failure with an ambiguous outcome after MySQL may already have committed. No T09 leaf status changed; project CLI action signoff remains **0/10**.

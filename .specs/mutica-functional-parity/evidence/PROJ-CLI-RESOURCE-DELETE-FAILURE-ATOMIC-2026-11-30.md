# Project resource delete transaction failure — 2026-11-30

## Failure injection

The test creates a disposable-MySQL `BEFORE DELETE` trigger on `project_resources` that signals SQLSTATE `45000`. The delete route first stages run invalidation and flushes its run/event updates, then stages resource deletion; the trigger rejects that delete statement before the transaction can commit.

## Verification

- Added `ProjectResourceApiTests.test_resource_delete_commit_failure_rolls_back_resource_and_run_invalidation` with one queued run and one running run.
- The API returns HTTP 500. Fresh database reads prove the resource row and its URL/ref/label/position remain present; queued/running statuses, cancellation/finish markers and summaries remain unchanged; no cancellation or warning events were persisted.
- Disposable-MySQL/API run: **1/1 passed** (10.876 seconds). This exercises a real MySQL statement failure after run invalidation was flushed, then confirms transaction rollback. No production code changed.
- The first trigger attempt blocked on a metadata lock because the test accessed expired ORM values after commit, opening a read transaction. The test now caches IDs/fields before commit; the bounded test completed normally.

## Boundary

This proves rollback when MySQL rejects the resource delete statement within the transaction. It does not prove behavior for an ambiguous network failure after the server has committed. Successful remove behavior is covered separately by queued cancellation, running stop request/heartbeat, and profile-bound run tests. No T09 leaf status changed; project CLI action signoff remains **0/10**.

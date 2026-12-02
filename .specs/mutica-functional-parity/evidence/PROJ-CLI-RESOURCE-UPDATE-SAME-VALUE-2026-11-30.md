# Same-value project repository update — 2026-11-30

## AgentFlow behavior

Added `ProjectResourceApiTests.test_same_value_repo_resource_update_preserves_queued_and_running_runs`. The request sends the exact current Git URL, ref, branch hint, label, and position while both a queued and a running remote run reference the project.

- The API returns 200 and the resource fields remain the same.
- The queued run remains queued; the running run remains running. Neither receives a cancel/finish marker or summary change, and no execution event is added.
- Disposable-MySQL/API focused run: **1/1 passed** (11.632 seconds). No production code changed.

## Mutica comparison boundary

The pinned CLI inventory records that an update with no supplied fields is rejected client-side and that resource updates persist/publish an update event. A same-value request is non-empty, but its exact event/run effect is not isolated in the currently available source evidence; the Mutica checkout is unavailable in this workspace. Therefore this test proves AgentFlow's same-value behavior only and does not classify parity or intentional difference.

No T09 leaf status changed; project CLI action signoff remains **0/10**. Exact Mutica same-value event semantics remain open.

# AUTO-02 schedule catch-up parity (2026-11-29)

## Contract and implementation

Fixed Mutica `757732a205239357e8893ffbf20b8cb465bc1a83` configures its autopilot schedule job with `CatchUpLatestOnly` and a 24-hour `CatchUpWindow` in `server/internal/scheduler/jobs_autopilot.go:104–119`. On each dispatch it collapses missed occurrences to the latest eligible plan time (`:302–325`).

AgentFlow previously used a 45-minute catch-up window in `backend/services/automation_executor.py`, which discarded due schedule slots that Mutica would still catch up. The window is now 24 hours; each dispatch chooses the newest eligible UTC minute in the trigger's IANA timezone, and the unique `(trigger_id, schedule_slot)` key prevents multiple workers from enqueuing the same occurrence. Implementation: [`automation_executor.py`](../../../backend/services/automation_executor.py#L21) and [`enqueue_due_schedules`](../../../backend/services/automation_executor.py#L76).

## Verification

Command, run against disposable MySQL by `scripts/run_backend_mysql_tests.py`:

```sh
AGENTFLOW_TEST_DATABASE_URL='mysql+pymysql://root@127.0.0.1:3307/agentflow' \
  python scripts/run_backend_mysql_tests.py -m unittest \
  tests.test_automation_executor tests.test_automations_v2 -v
```

Captured test output: **83 tests, 136.777 seconds, `OK`**. The MySQL wrapper creates a random `af_test_*` database and drops it afterward. The schedule-specific cases in this run verified that multiple missed hourly slots collapse to the latest, a 23h59m-old slot is accepted, a slot older than 24 hours is rejected, and concurrent workers create one canonical occurrence. The output file from this run was `/tmp/agentflow-auto02-regression-2026-11-29.log`.

Two added disposable-MySQL characterization cases then passed (**2/2, 8.017 seconds**): the `America/New_York` spring-forward 02:30 wall time is skipped when it does not exist, while the fall-back repeated 01:30 wall time produces distinct UTC slots `05:30Z` and `06:30Z` when the scheduler runs across both. Command:

```sh
AGENTFLOW_TEST_DATABASE_URL='mysql+pymysql://root@127.0.0.1:3307/agentflow' \
  python scripts/run_backend_mysql_tests.py -m unittest \
  tests.test_automation_executor.TestAutomationExecutor.test_schedule_skips_nonexistent_spring_forward_wall_time \
  tests.test_automation_executor.TestAutomationExecutor.test_schedule_treats_fall_back_repeated_wall_time_as_distinct_utc_slots -v
```

Captured output: `/tmp/agentflow-auto02-dst-2026-11-29.log`.

## Still open for AUTO-02

These runs do not establish full AUTO-02 parity. The New York spring/fall DST boundary is covered, but other timezone rule cases, scheduler stop/start and process restart recovery, multi-instance lease behavior, and offline assignee dispatch still need evidence. Manual and webhook admission are separate cases and are not proven by this schedule regression. Keep AUTO-02 partial until those remaining acceptance conditions are met.

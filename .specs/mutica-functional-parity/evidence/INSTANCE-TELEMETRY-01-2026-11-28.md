# INSTANCE-TELEMETRY-01 self-host daily snapshot

## Fixed source contract

Pinned Mutica SHA `757732a205239357e8893ffbf20b8cb465bc1a83` was inspected directly. Self-host telemetry is default-on; only trimmed `DO_NOT_TRACK=1` or case-insensitive `true` disables it. Disabled construction performs no database/DNS/HTTP work. A persistent deployment UUID and pending snapshot are stored in the database. A deployment-wide leader collects once per UTC day with deterministic 0–6h jitter, persists before sending to the fixed first-party endpoint, retries transient failures with bounded exponential backoff, and discards a pending body after its UTC day expires. Success requires HTTP 202; 429/5xx/network errors retry. Redirects are never followed. Logs omit payload, response body and identity.

Wire allowlist: event name/schema, deployment UUID, UTC event time, normalized server version, workspace/member/active Agent/active daemon count buckets, and 24h started/completed/failed/cancelled task-run counts. No workspace ID, user identity, task content, runtime identifier or credential is sent.

## AgentFlow implementation

- `backend/models/instance_telemetry.py` and migrations 175–176 persist one UUID, successful day, pending day/body, retry time/count in MySQL only.
- `backend/services/instance_telemetry.py` applies the opt-out before constructing dependencies; uses the existing MySQL cluster lease with a process-unique lease owner; aggregates in the previous 24h window; clamps task counts and buckets deployment counts; persists the strict 16 KiB-bounded event before sending.
- Sender targets only the compiled-in HTTPS endpoint, has a five-second timeout and does not follow redirects. Migration 176 adds the `started_at` and `(status, finished_at)` indexes used by the 24-hour run aggregates. Transient errors retry; a permanent rejection pauses until the next UTC day. Pending snapshots have no workspace identifier and are dropped on success or day rollover.
- FastAPI lifespan supervises the worker. Startup states whether the feature is enabled; `docs/self-host-telemetry.md` documents default-on behavior, exact fields, receiver, and opt-out.

## Verification

- Disposable MySQL worker contract tests: **8/8 passed** for environment parsing, disabled zero-construction, strict event allowlist and privacy, aggregate time window/count bucketing, retrying the identical durable body, one successful report/day, day rollover, fixed endpoint/no redirects, and two real worker instances contending for the same MySQL lease. The concurrency case blocks replica A inside delivery while replica B attempts the same day’s work; B sends nothing, then after A reports success and releases the lease, B acquires leadership but the durable daily-success marker still prevents a duplicate. A separate recovery case leaves a persisted pending body and an expired owner lease in MySQL, then verifies another worker takes over and sends the exact same bytes.
- `tests.test_migrations_discipline`: **9/9 passed**, including repeat application of migrations 175–176 and repairing both aggregate indexes on an existing `work_item_runs` table.
- Combined disposable MySQL run of these modules: **17/17 passed**.
- Python compile passed.
- Local mock HTTP transport was used; no real telemetry payload was sent as part of this acceptance run. Concurrent lease contention and simulated process-crash recovery after lease expiry were verified across independent MySQL sessions. Real deployment online delivery, deployment artifact health, and final T19 remain to verify; status is `partial`.

# Memory API result bounds — 2026-11-27

## Change

- `GET /api/agents/{id}/memory` and `POST /api/agents/{id}/memory/search` now accept only integer `limit` values from 1 through 200. Invalid, negative, zero, and oversized values return HTTP 422 before querying result rows.
- Expired-memory cleanup remains independently bounded to 500 rows per request and scoped to the current owner and Agent.
- `GET /api/agents/{id}/memory/channels` now aggregates `channel × memory_type` counts in MySQL. It no longer materializes every matching memory record or reads each memory body just to calculate totals.
- Updated the revocation regression to explicitly enable the optional decision model. Its former setup depended on implicit enablement, so after the default changed to opt-in the injected revocation callback no longer ran.

## Evidence

- RED: the two oversized-limit API regressions returned HTTP 200 before the validation change.
- RED: SQL capture for the channel-statistics endpoint confirmed the old implementation selected `agent_memories.value` and fetched full rows.
- GREEN: `tests.test_agent_execution_context` on a disposable MySQL schema: **68/68 OK** (134.431s). This includes both API bounds, SQL aggregation without message-body reads, TTL batch scoping, cross-domain memory checks, and execution-context revocation cases.
- The channel-statistics regression verifies returned counts exclude expired entries, other owners, and a different domain, while SQL contains `COUNT` and does not select the body column.
- The disposable test runner created and dropped a random schema; no application schema was used.

## Scope

This bounds list/search result requests and makes channel statistics aggregate in SQL. It does not close T09, the wider memory/knowledge caller and lifecycle matrix, or T19 final verification.

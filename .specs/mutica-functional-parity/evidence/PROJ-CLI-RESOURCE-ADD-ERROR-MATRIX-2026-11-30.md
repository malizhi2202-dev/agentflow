# Project resource add CLI error and rollback matrix — 2026-11-30

## Real CLI → API → MySQL cases

One focused test invokes `agentflow_cli.py` against a local Uvicorn app and disposable MySQL. After each request, a separate SQLAlchemy session confirms the original single repository row is unchanged:

- Duplicate Git repository: CLI reports HTTP **409**; no second resource row.
- A local-directory JSON ref naming Bob's executor for Alice's project: CLI reports HTTP **404**; no local resource row.
- Relative local path with Alice's executor: CLI reports HTTP **400**; no resource row.
- Unsupported execution mode in typed JSON and in shortcut flags: each reaches API validation and reports HTTP **400**; no resource row.
- All configured absolute paths remain absent after the requests.

The first run exposed a CLI/server boundary mismatch: typed-ref mode validation failed locally, and the shortcut parser rejected an unsupported mode before the API. The CLI now forwards the mode for API validation, matching the Mutica route's 400 contract and keeping server validation authoritative.

## Verification

- Focused disposable-MySQL CLI error-matrix test: **1/1 passed** (11.591 seconds).
- The same disposable-MySQL run with the typed-ref successful add regression: **2/2 passed** (16.587 seconds).
- AgentFlow project CLI unit suite: **30/30 passed** (24.054 seconds).
- No schema change. No T09 leaf/count promotion; project CLI formal signoff remains **0/10**.

## Boundary

This verifies the named error statuses and no-row side effects. It does not compare exact error-message wording, resource event delivery, or every role/error tuple for all ten project CLI actions.

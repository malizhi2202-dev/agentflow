# RT-05 Runtime Local Skill Discovery and Import

## Goal

Implement the Mutica `POST /runtimes/{id}/local-skills` and `/local-skills/import` behavior in AgentFlow's MySQL-backed runtime architecture. The operation must execute on the selected runtime host, return only that host's discovered skill inventory, and import a validated bundle into the current user's Skill library without granting runtime or workspace privileges.

## Acceptance slices

1. **Durable API protocol and ACL**: owner-only list/import/poll; exact executor claim/report; MySQL persistence, timeout, request retention, stale-report fencing, bounds and cross-runtime isolation.
2. **Runtime daemon filesystem work**: discover supported local skill roots for Codex/DSh, expose metadata without file contents on list, import by opaque key, reject symlinks/path traversal/oversized bundles, report bounded file bundles with retry.
3. **Skill library write semantics**: create a private Skill owned by the requesting user; same-name collision reports structured conflict; explicit overwrite is allowed only for a Skill owned by that user and rechecked at report time; duplicate/late reports do not duplicate or overwrite.
4. **UI**: from runtime details, list skills on that runtime, show loading/unsupported/error states, select a skill, import it, handle conflict and poll to terminal state.
5. **Evidence and ledger**: MySQL/API/daemon filesystem tests, UI interaction tests, browser path where available; update RT-05 evidence and crosswalk without upgrading it to pass until all applicable gates run.

## Invariants

- Local paths, files and skill names are untrusted input. Server persistence never accepts a daemon-selected absolute destination path.
- Only the registered executor for the exact runtime may claim/report. Only the runtime owner may initiate, read or import local inventory, even if the runtime is public.
- Every imported Skill has the initiating user as owner. A runtime/Agent identity never elevates this user's permission.
- Requests are durable across API process restart; timeout and terminal reports are deterministic; duplicate terminal reports are idempotent.
- No executor shell command or arbitrary destination is accepted from the caller.

## Verification order

Write failing MySQL/API tests first. Implement the smallest server slice and run only `tests.test_runtime_local_skills` plus migration discipline. Then add daemon filesystem tests and run the focused daemon tests. Finally add UI tests and run the focused frontend target, typecheck/build only if touched. Record exact commands and outputs; broad final gates remain deferred until the delivery version is frozen.

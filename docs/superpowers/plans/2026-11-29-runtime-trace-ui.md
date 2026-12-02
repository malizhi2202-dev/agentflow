# Conversation runtime trace UI

- Batch: `CORE-RUNTIME-TRACE-UI-01`
- Timebox: 2026-11-29 23:47–24:00 Asia/Shanghai.
- Contract source: `.specs/conversation-agent-collaboration/DESIGN.md` A3 requires requested and actual runtime to be visible in run details.
- Frozen evidence reused: `CORE-RUNTIME-TRACE-01` proves the history API returns persisted `{requested, actual, fallback_from, fallback_reason}` and enforces owner isolation. Do not rerun its MySQL acceptance unless the backend contract changes.
- Missing behavior: ChatWindow ignores `runtime_trace`, so users cannot see which runtime handled a reply.
- Steps: add a failing ChatWindow test for fallback and normal runtime chips; extend the shared message type; render a compact chip for completed assistant messages with an actual runtime, including requested→actual and a human-readable stable fallback reason in accessible detail.
- Acceptance: Hermes→Codex is visible as a fallback with the reason; Hermes→Hermes is visible as the actual runtime; messages without runtime metadata render unchanged. Run only the named ChatWindow test, targeted typecheck if time allows, and `git diff --check`.
- Out of scope: provider calls, API/store behavior (the existing poll refreshes processing messages), other chat surfaces, broad UI suites, and T19.
- Next batch: select one remaining finite A–D/T09 contract from the authoritative ledger and write a bounded plan before implementation.

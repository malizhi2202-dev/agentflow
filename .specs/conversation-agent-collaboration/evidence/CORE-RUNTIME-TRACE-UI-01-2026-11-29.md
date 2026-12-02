# CORE-RUNTIME-TRACE-UI-01 — runtime source in chat replies

Date: 2026-11-29, Asia/Shanghai 23:47–23:54  
Plan: [runtime trace UI](../../../docs/superpowers/plans/2026-11-29-runtime-trace-ui.md)  
API/MySQL evidence reused: [CORE-RUNTIME-TRACE-01](CORE-RUNTIME-TRACE-01-2026-11-29.md)

## Scope and result

ChatWindow now consumes the persisted history `runtime_trace` and shows runtime provenance on assistant replies. A fallback displays `Hermes → Codex · 已回退`; its title exposes the requested runtime, actual runtime, and a localized stable fallback reason. A normal Hermes response displays `运行时 · Hermes`. Replies without actual runtime metadata remain unchanged. The shared `Message` type includes the optional trace contract.

The existing chat store refreshes unfinished messages from the earliest pending/processing message ID, so the API-enriched row replaces the queued placeholder when the run completes. This behavior was inspected and its existing refresh regression is frozen; this batch did not modify the store.

## Verification

- RED: `npx vitest run src/__tests__/ChatWindow.test.tsx -t 'shows requested and actual runtime'` failed because the runtime chip was absent.
- GREEN: the same named test passed (**1 passed, 23 skipped**) after implementation. It checks both Hermes→Codex plus reason and Hermes→Hermes.
- `npm run typecheck` — exit 0.
- `git diff --check` — exit 0.

## Residuals

The A3 runtime trace is now visible in ChatWindow and persisted in conversation history. ProjectDetail and AgentDetail reuse ChatWindow and receive message history from the same API, but their browser refresh paths were not independently verified in this batch. Live Hermes/DSh first-stage calls, DSh-specific real fallback, Codex→Claude Code→DSh→Codex fact handoff, full T09, and T19 remain open. No provider canary was repeated.

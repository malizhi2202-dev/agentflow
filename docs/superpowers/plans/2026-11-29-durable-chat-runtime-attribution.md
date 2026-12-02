# Durable chat runtime attribution

## Batch

- ID: `CORE-RUNTIME-TRACE-01`
- Timebox: 2026-11-29 23:23–24:00 Asia/Shanghai (hard stop at the checkpoint boundary).
- Goal: persist the requested runtime, actual runtime, and a safe stable fallback reason on `ChatRun`; expose that trace on assistant messages returned by conversation history.

## Existing evidence to reuse

- Reuse `CORE-CODEX-CLI-REAL-01`: queued local Codex completed after a deterministic Hermes execution error; run/message persisted and the harness captured `codex` from `hermes` in memory.
- Reuse the approved Codex→Codex quota substitute. Do not repeat upstream Hermes/DSh canaries or provider calls.

## Implementation steps

1. Add a focused MySQL integration regression proving fallback attribution survives in `chat_runs` and appears in owner-scoped message history; also pin a normal requested=actual response.
2. Run the named regression and confirm RED before implementation.
3. Add nullable `actual_runtime_name`, `runtime_fallback_from`, and `runtime_fallback_reason` columns with an idempotent MySQL migration; keep existing `runtime_name` as requested runtime.
4. Capture fallback metadata at the model invocation boundary, persist it to the matching `ChatRun` when the assistant result is committed, and enrich history responses with a `runtime_trace` object. Persist stable codes only; never store raw provider exceptions or stderr.
5. Run only the new focused MySQL regression(s), migration discipline for the new migration if feasible, Python compilation, and `git diff --check`. If the focused run finds one defect, allow one focused repair and rerun only the failed check.

## Acceptance and boundaries

- A Hermes-requested turn that falls back to Codex stores `{requested: hermes, actual: codex, fallback_from: hermes, fallback_reason: <stable code>}` and returns the same trace from owner-scoped history after reload.
- A successful no-fallback Hermes turn stores `{requested: hermes, actual: hermes}` with null fallback fields.
- Existing messages/runs remain readable with null actual-runtime fields; other owners receive no message/history data.
- Out of scope: frontend badges, live Hermes/DSh provider canaries, DSh-specific live fallback, cross-CLI A3 handoff, full T09, and T19.

## Next batch

After this bounded slice, return to the next finite open item from the full goal; do not rerun the accepted Codex CLI or browser slices.

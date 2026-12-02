# Scene Offline Queue Implementation Plan

> **For agentic workers:** Implement in this session under the user's existing full-alignment authorization. Work test-first; do not delegate.

**Goal:** Preserve scene calls when a required runtime is offline and resume them after it returns, without repeating completed scene nodes.

**Architecture:** Persist scene invocation snapshots in `SceneRun` with queued/running/terminal states. The HTTP and Agent tool paths execute online scenes synchronously as today; when a runtime is offline they return a queued receipt with the caller-private run ID. A background dispatcher claims queued runs atomically, rechecks caller/scene/Agent authorization, and resumes from persisted node outputs. Any node whose chat was itself queued is linked by message ID so resume consumes that result instead of invoking the node twice.

**Tech Stack:** FastAPI, SQLAlchemy, existing `SceneRun`, `chat_queue.runtime_is_offline`, asyncio dispatcher, unittest + SQLite.

**Spec:** `docs/multica-functional-alignment.md` — Scene run lifecycle; preserve END output and caller isolation; offline execution must queue and recover.

## Global Constraints

- Scene history and outputs remain visible only to the caller, even for public scenes.
- Online invocation continues returning END output synchronously.
- Offline invocation returns `{queued: true, run_id, status}`; the final output is available from caller-scoped scene run history.
- Never silently convert a failed node into success or replay a completed node.
- Recheck current caller, scene visibility, Agent visibility/status, and runtime availability before resuming.
- Do not create a task as a side effect of scene invocation.

## Review Focus

- Offline before the first node: run remains queued without failure; verify.
- Runtime goes offline between preflight and node send: preserve the chat message ID and do not duplicate the node; verify.
- Runtime returns after application restart: queued run is claimed and finishes; verify.
- Scene visibility is revoked or Agent disabled before resume: fail closed and retain run history; verify.
- Two dispatcher ticks claim the same run: only one worker executes it; verify.

## Approaches

- Inline retry in the request: rejected because it occupies HTTP/Agent worker capacity while offline and is lost on process restart.
- Durable queue plus atomic claim and per-node checkpoints: chosen because it matches existing chat/automation dispatch patterns and supports recovery without rerunning completed nodes.
- Re-run the entire scene after recovery: rejected because earlier nodes may have side effects.

## Files and Interfaces

- Modify `backend/models/orchestration.py`: add pending-node checkpoint fields to `SceneRun` serialization.
- Modify `backend/migrations.py`: add migration 080 for pending node and pending agent-message ID.
- Modify `backend/services/orchestration_executor.py`: offline receipt, resumable node execution, atomic claim, pending run selection, and safe failure handling.
- Modify `backend/main.py`: start/stop a scene dispatch loop alongside existing durable dispatchers.
- Modify `backend/routes/orchestration_api.py` and `backend/services/agent_chat_tools.py` only if response metadata needs explicit queued status.
- Test `backend/tests/test_orchestration_executor_chat_context.py` plus a new dispatcher/recovery test file if a distinct fixture is needed.

## Tasks

1. Add failing tests for offline enqueue, returned run ID/status, completed-node checkpoint reuse, pending chat-message reuse, restart-style queued-run dispatch, visibility/Agent revocation, and duplicate claim.
2. Add migration/model fields and serialization.
3. Implement run creation/claim/dispatch and resumable execution; keep online sync behavior unchanged.
4. Wire the persistent dispatcher into application lifespan and shutdown.
5. Run focused backend tests, full backend suite, compileall, `git diff --check`, and an isolated HTTP+SQLite dispatcher acceptance with an offline → online runtime transition.
6. Record exact behavior and remaining crash-window limits in the alignment document.

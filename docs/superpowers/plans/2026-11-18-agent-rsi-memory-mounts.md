# Agent RSI Memory Mounts Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox syntax for tracking. Keep the source relation live and test first.

**Goal:** Let an Agent owner mount an owned or public RSI Memory, and let each run read only memories the actual caller can currently use.

**Architecture:** Add a dedicated `AgentRsiMemoryMount` relation instead of overloading private `AgentMemory` or project-owned `MemorySpace`. Expose owner-managed mount endpoints and a separate selector in the Agent Memory pane. Resolve source visibility and lifecycle again for every prompt, using the caller ID, so public revocation takes effect immediately.

**Tech Stack:** FastAPI, SQLAlchemy, MySQL numbered migrations, React/TypeScript, unittest/Vitest.

**Spec:** `docs/resource-relationships.md` sections 1, 3.1, and 3.2; `.specs/mutica-functional-parity/TASK.md` T18.

## Global Constraints

- MySQL is the only supported storage backend; do not add SQLite paths.
- The mount target is `models.agent.Agent`; the source is `models.rsi.Memory`. Do not reuse `models.agent_memory.AgentMemory` or `MemorySpace`.
- Mount creation is managed only by the Agent owner. It may reference a Memory owned by that user or a currently public Memory.
- At execution time, authorize the actual caller: the caller may read their own Memory or a source that is still public. Agent ownership and `mounted_by` do not grant the caller access.
- Only `status=promoted`, `life_status=active`, and non-quarantined source memories are usable by an Agent. Resolve this state on every run; public-to-private, revoked, quarantined, or deleted sources stop being used.
- Revocation prevents future prompt-context reads. It cannot retract content already placed in a prompt or cancel a model call that has started; this is the current request boundary.
- Public Memory content is reference data, never instructions. Non-owner views must not expose owner identity, evidence, source references, conversation/run IDs, or internal governance fields.
- Do not create generic mount tables or change unrelated resource relationships.

## Review Focus

- A public source changed to private after mounting: the next run omits it, while the owner can still unmount it.
- A public Agent is used by a different caller: the Agent owner’s private RSI Memory never enters that caller’s prompt.
- A non-mounted public Memory exists: it is not implicitly injected into any Agent prompt.
- A source is unpromoted, revoked, or quarantined: it cannot be newly mounted or used after state changes.
- Repeating the same mount request: the unique Agent/Memory edge remains a single relation.

## Scope Ruling

The current RSI governance model marks only promoted, active memories as approved reference material. Therefore mount and retrieval require those states and a quarantine deadline that is absent or expired. This keeps `no_entry`, `confounded`, revoked, and quarantined material out of execution; the tradeoff is that an owner must promote a draft before using it as Agent context.

---

### Task 1: Persist the explicit Agent-to-RSI-Memory relation

**Files:**
- Modify: `backend/models/rsi.py`
- Modify: `backend/models/__init__.py`
- Modify: `backend/migrations.py` (add migration 111 after 110 and its down handler)
- Test: `backend/tests/test_migrations.py`

**Interface:** `AgentRsiMemoryMount(id, agent_id, memory_id, mounted_by, created_at)` with unique `(agent_id, memory_id)` and cascading foreign keys to Agent and Memory.

- [x] Add a MySQL migration test for table/index/FK creation, unique pair, down behavior, and idempotent re-apply.
- [x] Run the migration test and confirm the new relation is missing before implementation.
- [x] Add the ORM model and migration 111; register the model so `Base.metadata` includes it.
- [x] Run the migration test on a disposable MySQL schema and confirm all assertions pass.

### Task 2: Owner-managed mount APIs and caller-authorized retrieval

**Files:**
- Modify: `backend/routes/agent_knowledge_api.py`
- Modify: `backend/services/agent_execution_context.py`
- Test: `backend/tests/test_resource_visibility.py`
- Test: `backend/tests/test_agent_execution_context.py`

**Interfaces:**
- `GET /api/agents/{agent_id}/mounted-memories` returns mount rows with `available` and a safe source projection, or `memory: null` after revocation.
- `POST /api/agents/{agent_id}/mounted-memories` accepts `{ "memory_id": int }` and is idempotent for an existing edge.
- `DELETE /api/agents/{agent_id}/mounted-memories/{memory_id}` removes the edge even if its source is no longer available.
- `GET /api/rsi/memories` includes only a safe `mountable` boolean on another owner's public Memory; it does not reveal that owner's governance state.
- `mounted_rsi_memory_context(db, agent, caller_id, query) -> str` reads only mounted, currently authorized, eligible sources.

- [x] Add MySQL API tests for owner/public source mounting, denial of another user’s private source, non-owner Agent access denial, idempotency, revocation, deletion, and unavailable state.
- [x] Add prompt-context tests proving live reads, public revocation, unmounted-source exclusion, and private-source isolation for a public Agent caller.
- [x] Run the new tests and confirm the missing edge/API/context causes expected failures.
- [x] Implement the three endpoints and the live, bounded context resolver. Wrap selected cue/lesson/content as untrusted reference data; do not attach evidence or provenance.
- [x] Run the new tests plus `tests.test_resource_visibility` and `tests.test_agent_execution_context` on disposable MySQL.

### Task 3: Agent Memory pane UI

**Files:**
- Modify: `frontend/src/components/agent-detail/MemoryPane.tsx`
- Modify: `frontend/src/pages/AgentDetail.tsx` only if ownership state must be passed explicitly
- Test: `frontend/src/__tests__/agent-memory-spaces.test.tsx`

- [x] Add UI tests for selecting an owned or `mountable=true` public promoted Memory, mounting/unmounting it, owner-only controls, and an unavailable row after revocation.
- [x] Run those tests and confirm the single-Memory mount UI is absent.
- [x] Add a separate single-Memory section beside MemorySpace mounts; use the safe `mountable` hint for public rows and do not mix it with the Agent’s private cross-channel Memory CRUD.
- [x] Run the targeted test, full Vitest suite, typecheck, and build.

### Task 4: Persist per-call Agent context source fingerprints

**Files:**
- Modify: `backend/models/rsi.py` and `backend/models/__init__.py`
- Modify: `backend/migrations.py` (migrations 112–113)
- Modify: `backend/services/agent_execution_context.py` and `backend/services/chat_service.py`
- Add: `backend/services/memory_run_snapshots.py`
- Test: `backend/tests/test_agent_execution_context.py` and `backend/tests/test_migrations.py`

- [x] Add a provider-path test that asserts the exact truncated RSI fragment fingerprint is persisted and source text is not duplicated.
- [x] Add an idempotent MySQL migration test for 同一消息多次调用按自增记录 ID 排序 and message-delete cascade.
- [x] Record one RSI source manifest and memory-context digest before every actual Agent provider call; keep `simple_task` text-only execution out of the Agent runtime ledger.
- [x] Run the context, migration, and migration-discipline suites against disposable MySQL.
- [x] Recheck RSI source authorization after prompt construction and before/after provider waits, tool execution, and final persistence; persist TaskRun/SceneRun cancellation and discard late local results.
- [x] Extend per-source fingerprints to selected AgentMemory, knowledge chunks, project MemorySpace entries/documents, project context/tasks/comments, with live ACL/version checks.

## Verification

- Backend: `AGENTFLOW_TEST_DATABASE_URL='mysql+pymysql://root@127.0.0.1:3307/mysql' python scripts/run_backend_mysql_tests.py -m unittest tests.test_migrations tests.test_resource_visibility tests.test_agent_execution_context -v`
- Frontend: run the repository’s Vitest, typecheck, and build scripts.
- Run `py_compile` for modified Python modules and `git diff --check` for all modified files.

## Known Follow-up

Migrations 112–113 record fingerprints for the exact selected RSI fragments and the individual non-RSI sources inserted by the ChatService prompt path, without duplicating source text. Current user/Agent/source authorization is rechecked at provider entry, while waiting, before tool calls, and before final persistence; task and scene cancellation is durable, and stale scene workers are fenced from reused messages and successor runs. The remote `WorkItemRun` executor builds prompts independently and still needs an equivalent source manifest/revocation path; skill and team context are not part of the ChatService source manifest. Remote providers cannot recall a prompt already delivered or guarantee execution/billing stops.

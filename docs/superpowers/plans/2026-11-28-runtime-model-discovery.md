# Runtime Model Discovery Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Deliver RT-04 on-demand runtime model discovery from an authorized user request through the exact daemon/runtime to a safe, selectable model catalog.

**Architecture:** Store request lifecycle and catalog snapshots in MySQL so API and daemon survive process restart. User endpoints enforce current runtime visibility; executor endpoints claim/report only their own runtime. The daemon probes the pinned runtime profile, returns rich model metadata and errors, and the UI polls pending requests while keeping unavailable IDs out of selectable values.

**Tech Stack:** FastAPI, SQLAlchemy, MySQL migrations, Python runtime daemon, React/TypeScript, unittest, Vitest, isolated Chromium.

**Spec:** `.specs/mutica-functional-parity/evidence/RT-04-SOURCE-CONTRACT-2026-11-28.md`

## Global Constraints

- Mutica reference is commit `757732a205239357e8893ffbf20b8cb465bc1a83`; deployment scope is AgentFlow self-host single instance.
- Use MySQL exclusively for durable state. Keep owner/public runtime read ACL and executor identity checks current at every operation.
- A static fallback catalog must never be represented as a successful fresh discovery or replace last-known-good.
- T09 remains open until every leaf has final scope and evidence; RT-04 is missing until the full user-to-daemon-to-UI path passes.

## Review Focus

- A private runtime becomes public or private while a request is pending: poll must apply current visibility, not request-time visibility.
- A profile changes command or fixed args after a request is queued: daemon must use the exact current authorized profile or fail clearly.
- A claimant dies after taking a request: running timeout must remain readable and no late result may overwrite it.
- One machine reports multiple runtime IDs: a result from one must not update another catalog.
- A provider returns nonempty static fallback or unavailable IDs: neither may enter the selectable catalog.

---

### Task 1: Durable request lifecycle and user API

**Files:** Add models in `backend/models/runtime_registry.py` or a dedicated runtime model module; add a MySQL migration in `backend/migrations.py`; implement `POST /api/runtimes/{id}/models` and `GET /api/runtimes/{id}/models/{request_id}` in `backend/routes/runtimes_api.py`; test in `backend/tests/test_runtime_api_isolation.py` and a focused RT-04 module.

**Interfaces:** Request representation exposes `id`, `runtime_id`, `status`, `models`, `unavailable_models`, `supported`, `error`, `created_at`, `updated_at`, `cached`, `cached_at`. POST accepts `force=true`; GET is scoped by runtime ID.

- [ ] Write failing disposable MySQL tests for owner/public/unrelated admin, offline, cross-runtime request ID, 30/60-second timeouts, 2-minute retention, force and cache decisions.
- [ ] Run focused tests and confirm failure due to absent request API or state.
- [ ] Add MySQL request and snapshot schema, row-lock claim transitions, current runtime ACL, cache hit/background refresh and force handling.
- [ ] Rerun focused tests and migration discipline; record exact counts.

### Task 2: Executor claim, discovery and report

**Files:** Add executor-scoped claim/report routes to `backend/routes/runtimes_api.py` or the existing executor route module; extend `scripts/runtime-daemon.py`; add focused daemon and real FastAPI/MySQL integration tests under `backend/tests/` and `scripts/e2e/`.

**Interfaces:** Claim returns a pending request only for a runtime registered under that executor; report accepts completed/failed, `models`, `unavailable_models`, `supported`, `fallback`, `error`, and an exact request/runtime pair.

- [ ] Write failing tests for two executors racing, wrong executor/runtime/profile, duplicate terminal report, late report after timeout, and durable report retry on server failure.
- [ ] Run them to confirm the current passive heartbeat path cannot satisfy them.
- [ ] Implement exact-runtime claim and report; invoke the pinned CLI/profile with bounded timeout, no credential exposure, and explicit unsupported/discovery failure result.
- [ ] Run unit and isolated service+daemon tests, including process restart between claim and poll.

### Task 3: Selectable catalog and browser flow

**Files:** Extend runtime/Agent model picker state in `frontend/src/` at the current creation/edit entrypoints; add component tests and focused browser flow in `scripts/e2e/`.

**Interfaces:** Only `models` IDs may be selected. `unavailable_models` are advisory rows. `supported=false` disables selection; pending/running poll, completed/failed/timeout end polling.

- [ ] Write failing component tests for default, thinking/service tier metadata, unavailable IDs, unsupported runtime, force refresh and status errors.
- [ ] Implement UI using the request API and preserve a clear loading/error state without silently selecting a fallback ID.
- [ ] Run component tests, typecheck and build; run isolated offline/online Chromium against MySQL and the actual daemon protocol.

### Task 4: Real CLI matrix and merged acceptance

**Files:** Update `.specs/mutica-functional-parity/evidence/RT-04-SOURCE-CONTRACT-2026-11-28.md`, `INVENTORY.md`, `TASK.md`, and T19 evidence when the corresponding gates run.

- [ ] Record exact installed CLI versions and actual Codex, Claude Code, DSh and Hermes discovery results; mark unsupported dynamic catalog behavior as explicit difference only after scope review.
- [ ] Run focused ACL/restart/timeout matrix and the full T19 MySQL, frontend, offline/online browser and deployment gates on the same code version.
- [ ] Set RT-04 to aligned or documented intentional difference only with links to reproducible evidence; otherwise leave partial/missing and keep T09/T19 open.

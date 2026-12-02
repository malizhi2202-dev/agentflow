# Personal Access Token Renewal Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Match Mutica's current-PAT in-place renewal lifecycle in AgentFlow, including an actual daemon consumer.

**Architecture:** The authenticated HTTP route accepts only an identity resolved from a Bearer PAT. A session service looks up that exact hashed token for the same user, checks its live expiry, and extends the row under a database lock only inside the renewal window. The runtime daemon optionally sends a separately configured user PAT only to this endpoint at startup and every three days; executor APIs continue to use their machine credential, and CLI/runtime child processes never inherit the PAT.

**Tech Stack:** FastAPI, SQLAlchemy, MySQL, unittest/TestClient.

**Spec:** `docs/superpowers/specs/2026-11-20-personal-access-token-renewal-design.md`

## Global Constraints

- Store only the SHA-256 hash; never persist or return PAT plaintext after creation.
- Never renew by ID alone or another user's token.
- Do not change PAT scopes, token formats, or default lifetime.
- Use a disposable MySQL schema for API/integration tests.

## Review Focus

- Cookie plus Bearer requests resolve by cookie precedence; renewal must reject them unless the selected auth source is PAT.
- A PAT exactly at the seven-day boundary must renew.
- A PAT renewed concurrently must not be shortened or receive duplicate extensions.
- Expired/revoked tokens and cross-user hashes must fail closed.
- Repeated requests must not expose the raw token or mutate scopes.
- An optional user PAT must never be treated as executor identity or exposed to local runtime processes.

---

### Task 1: Service renewal contract

**Files:**
- Modify: `backend/services/session_service.py`
- Test: `backend/tests/test_auth_sessions.py`

**Interfaces:**
- Add `renew_pat(token: str, user_id: str, db: Session | None = None, now: datetime.datetime | None = None) -> dict | None`.
- Return `None` when the exact token is missing, expired, revoked, or owned by a different user; otherwise return `{"expires_at": datetime, "renewed": bool}`.

- [x] Add tests for inside/outside threshold, exact boundary, expired/revoked tokens, and scope preservation.
- [x] Run targeted tests to confirm they fail because the endpoint is absent (`POST` returned 404).
- [x] Implement the row-locked in-place extension with seven-day threshold and 90-day expiry.
- [x] Run targeted disposable-MySQL PAT integration tests: 9/9 pass, including owner isolation, concurrency, and MySQL second-precision boundary.

### Task 2: Authenticated HTTP endpoint

**Files:**
- Modify: `backend/routes/auth_api.py`
- Test: `backend/tests/test_auth_sessions.py`

**Interfaces:**
- Add `POST /api/auth/tokens/current/renew`; use `request.state.user`, `request.state.auth_source`, and the Authorization Bearer value.
- Return `{"expires_at": <ISO timestamp>, "renewed": <bool>}` on HTTP 200.

- [x] Add API tests for PAT auth success, cookie session rejection, expired/revoked auth rejection, and no secret in the response.
- [x] Run the focused route test to confirm it fails because the route is absent.
- [x] Implement route validation, service call, and response serialization.
- [x] Run the PAT identity test class in a disposable MySQL schema (9/9).

### Task 3: Verify and record

**Files:**
- Modify: `.specs/mutica-functional-parity/DEV.md`
- Modify: `.specs/mutica-functional-parity/TASK.md`

- [ ] Run current full backend suite after all renewal consumer changes; session `30413` predates daemon consumer changes and is not sufficient.
- [x] Run focused backend suite in disposable MySQL: `TestPat` 9/9.
- [x] Record evidence; leave T09/T19 open while other parity gaps remain.

### Task 4: Runtime daemon consumes the optional PAT safely

**Files:**
- Modify: `scripts/runtime-daemon.py`
- Test: `backend/tests/test_runtime_daemon.py`

**Interface:**
- Add `_renew_pat(api: str, token: str) -> None`; POST `{}` with Bearer auth to `/api/auth/tokens/current/renew`, log success/no-op without secret, warn on 401, and log retryable errors without raising.
- Read `AF_PAT_TOKEN` from environment only; do not add a CLI argument that exposes the secret in process listings.
- Run renewal once before first report and in an independent daemon thread every `3 * 24 * 60 * 60` seconds; no configured PAT means no call; dry-run never calls.

- [x] Add tests for request method/path/body/header, startup-before-report ordering, no-token/dry-run, 401 warning, and transient error handling.
- [x] Run the focused startup/probe tests and confirm they fail for missing startup renewal and PAT secret filtering.
- [x] Implement the optional PAT renewal helper and independent three-day cadence.
- [x] Run daemon and executor environment module tests: **72/72 pass**.

### Task 5: Prevent PAT inheritance by local commands

**Files:**
- Modify: `scripts/runtime-daemon.py`, `scripts/runtime_executor.py`
- Test: `backend/tests/test_runtime_daemon.py`, `backend/tests/test_runtime_executor_client.py`

- [x] Add failing assertions that `AF_PAT_TOKEN` is removed from CLI probe and runtime child environments and cannot be set through task custom env.
- [x] Run the environment tests and confirm they fail before the filter change.
- [x] Add `AF_PAT_TOKEN` to the explicit protected-secret filters.
- [x] Run focused environment tests; included in the **72/72** daemon/executor module pass.

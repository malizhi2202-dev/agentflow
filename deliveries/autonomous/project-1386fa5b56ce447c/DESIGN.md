# DESIGN.md

## 0. Constraints
New project only. FastAPI backend, React/Vite frontend. Runtime inference is `AF_PROJECT_INFERENCE_URL` with Bearer `AF_PROJECT_INFERENCE_TOKEN`, POST `{"prompt":"..."}`, response `{"answer":"..."}`. Credentials are runtime-injected only. Two distinct analyses run independently (parallel where safe); synthesis is a separate third call. No mock inference.

## 1. Interface contract
`POST /api/ask` request: `{"question":"string"}`; trim and require 1..4000 characters.
Success 200: `{"question":"...", "agents":[{"role":"...", "analysis":"..."},{"role":"...", "analysis":"..."}], "answer":"..."}`. Roles must be distinct and all text non-empty. Failure uses FastAPI error JSON `{"detail":"..."}` with 422 for invalid request, 503 for unavailable/misconfigured inference, 502 for invalid upstream response, 504 for timeout. `/health` returns `{"status":"ok"}` without calling inference.

## 4. Implementation and risks
Backend owns `backend/**`; frontend owns `frontend/**`; tests own `tests/**` and test documentation. Shared API contract is frozen here, so frontend may proceed without backend completion. CLI shared-directory protection remains in force; scopes are disjoint by top-level paths. Tests wait for both actual implementation task IDs. History is browser-local, capped to recent 50 entries, and survives reload. Upstream calls have finite timeout; failures never become synthetic answers. No persistent server-side question storage.

Deployment: build frontend, start via project_runtime with `backend.main:app`, probe both services, then issue a real question and verify two analyses plus synthesis. Browser E2E uses isolated profile and loopback only.

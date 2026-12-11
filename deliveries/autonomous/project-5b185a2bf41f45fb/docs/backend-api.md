# 4A 后端 API

Base path: `/api`. JSON errors use `{ "detail": "...", "code": "..." }`. Mutating requests from a browser must have a same-origin `Origin` header. Responses are marked `Cache-Control: no-store`; each response carries `X-Request-ID`.

## Authentication and authorization

`GET /health` and `GET /api/health` return `{ "status": "ok" }` without exposing configuration.

`POST /auth/login` accepts `{ "username": string, "password": string }`. A successful response is `{ "user": User }` and sets the HttpOnly `af_4a9_session` cookie. The cookie contains a random opaque token; only its SHA-256 digest is stored. Set `AF_COOKIE_SECURE=1` behind HTTPS. `POST /auth/logout` requires a session, revokes it and returns 204. `GET /auth/me` returns the current `User` or 401.

Sessions last `AF_SESSION_HOURS` (default 8). Passwords use Argon2id hashes. Login failures share one response for unknown, inactive, and incorrect-password accounts. Permissions are checked in the backend from role assignments, never trusted from request data. The initial `admin` role has `users:read`, `users:write`, and `audit:read`; `analyst` has `users:read`.

## Accounts and audit

`GET /users?limit=50&offset=0` requires `users:read` and returns `{ items, total, limit, offset }`.

`POST /users` requires `users:write`; body: `{ username, password, active?, role_ids? }`. Password length is 12–256 characters. Returns 201 and a `User` without password or session secrets.

`PATCH /users/{id}` requires `users:write`; body has `active` and/or `role_ids`. It revokes sessions when deactivating an account and rejects changes that would leave no active administrator (409 `last_admin`).

`GET /audit?limit=50&offset=0` requires `audit:read`. Audit rows include actor, action, target, outcome, request id, and timestamp. Passwords, cookie values, and inference tokens are never recorded.

## Multi-role inference

`POST /ask` requires authentication and accepts `{ "question": string }`. The service reads each enabled database role's name and analysis instruction, then invokes the configured platform inference endpoint once per role. It makes one additional inference call to synthesize those analyses and returns `{ "agents": [{"name", "analysis"}], "answer" }`. It does not have canned answers or a local fallback.

Configure `AF_PROJECT_INFERENCE_URL` and `AF_PROJECT_INFERENCE_TOKEN`; each call is `POST` JSON `{ "prompt": "..." }` with `Authorization: Bearer ...`, and must return a non-empty string `answer`. `AF_PROJECT_INFERENCE_TIMEOUT` defaults to 90 seconds. Missing configuration, timeout, invalid response, or upstream failure returns 503 `inference_unavailable`; the failure and success are audited.

## Error statuses

| Status | Meaning |
| --- | --- |
| 401 | Missing/invalid session or invalid credentials |
| 403 | Authenticated user lacks the required permission, or request origin is not same-origin |
| 404 | Account not found |
| 409 | Duplicate username or last-administrator invariant |
| 422 | Invalid input or pagination |
| 503 | No configured inference role or inference service failure |

## First administrator, configuration, and migration

`AF_DATABASE_PATH` selects the SQLite file (default `backend/data/4a.sqlite3`). Startup applies numbered `backend/migrations/*_up.sql` migrations and seeds the default roles and permissions. In a fresh database, run `python -m backend.bootstrap_admin` from the project root to create the first `admin` account. The command refuses to run if any user already exists, generates a random password, writes a bootstrap audit event, and prints the credentials once to its terminal output. Store the password securely; it is not persisted in plaintext or logged by the API. Alternatively, set `AF_BOOTSTRAP_ADMIN_USERNAME` and `AF_BOOTSTRAP_ADMIN_PASSWORD` before first startup when a deployment supplies its own secret values. `001_core_down.sql` reverses the core schema; take a database backup before applying it. Do not run the down migration against a database whose data must be retained.

Run with `uvicorn backend.main:app --host 127.0.0.1 --port 8209` from the project root. The hosted runtime also binds the service to loopback.

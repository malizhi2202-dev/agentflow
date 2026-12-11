# API Contract v1 (冻结)

Base `/api`; JSON; cookie session; credentials never returned.

| Method/path | Auth/permission | Request | Success |
|---|---|---|---|
| POST `/auth/login` | public | `{username,password}` | 200 `{user:{id,username,roles,permissions}}`; sets HttpOnly session cookie |
| POST `/auth/logout` | authenticated | empty | 204; revokes cookie/session |
| GET `/auth/me` | authenticated | — | 200 user object |
| GET `/users?limit&offset` | `users:read` | — | 200 `{items:[user],total,limit,offset}` |
| POST `/users` | `users:write` | `{username,password,active?,role_ids[]}` | 201 user object |
| PATCH `/users/{id}` | `users:write` | partial `{active?,role_ids[]}` | 200 user object |
| GET `/audit?limit&offset` | `audit:read` | — | 200 `{items:[event],total,limit,offset}` |
| POST `/ask` | authenticated | `{question}` | 200 `{agents:[{name,analysis}],answer}` |

User: `{id,username,active,roles:[string],permissions:[string]}`. Audit event: `{id,actor_id,action,target,outcome,request_id,created_at}`. No password or hash in any response. Errors: `{detail,code}`; 401 unauthenticated, 403 forbidden, 404 absent resource, 409 uniqueness/invariant conflict, 422 validation, 503 inference unavailable. Login failures use same status/body for unknown, inactive, or wrong password. Every protected route enforces permission server-side. `/ask` must invoke each configured role once and a separate summarizer once via AF_PROJECT_INFERENCE_URL with Bearer AF_PROJECT_INFERENCE_TOKEN; no mock/fallback answer.

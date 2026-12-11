# WS-29 Frontend Write Boundary

Task 29 may create or modify only:
- `frontend/**` (React/Vite source, config, package manifest and generated frontend build output)
- `.specs/UI-DESIGN.md`
- `.specs/frontend-29-SUMMARY.md`

Explicitly read-only: `backend/**`, `requirements.txt`, and all other project files. API dependency is limited to `POST /api/ask` and `GET /api/history` through same-origin `/api`.

# Backend API

FastAPI module: `backend.main:app`. The project runtime serves it on port **8206**; the Vite development proxy and hosted frontend route `/api` to this service.

## Endpoints

- `GET /api/health` returns `{"status":"healthy","service":"multi-agent-qa"}`.
- `POST /api/ask` accepts `{"question":"..."}` (trimmed, 1–10,000 characters; unknown fields rejected). On success it returns `{"status":"completed","agents":[{"role":"分析师","analysis":"..."},{"role":"批判性审阅者","analysis":"..."}],"answer":"..."}`.

The two role prompts are sent as separate requests to `AF_PROJECT_INFERENCE_URL` concurrently, each with `Authorization: Bearer $AF_PROJECT_INFERENCE_TOKEN`. Once both complete, a third independent request synthesizes the answer. No analysis or answer is mocked. Missing runtime credentials return HTTP 503; inference transport, upstream status, timeout, or response-shape failures return HTTP 502 with a clear `detail.status` and `detail.error`. Invalid input receives FastAPI HTTP 422 validation feedback. The synchronous request reports `completed` only after all three inferences finish; failures report `failed`.

## Local run

From the project root, with the platform runtime variables available:

```powershell
D:\ai\agentflow\backend\data\toolchains\python\python.exe -m uvicorn backend.main:app --host 0.0.0.0 --port 8206
```

For hosted delivery use `project_runtime(action="start", project_id=6, backend_module="backend.main:app")` after the frontend build is ready. The platform injects project-scoped inference credentials into that managed runtime.

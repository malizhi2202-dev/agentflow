# CORE-BROWSER-01 result (2026-11-29)

## Result

The focused current-version browser flow passed in both modes on separate disposable MySQL schemas:

| Mode | Project Scene | Chat `@Scene` | Task count before/after chat | Browser result |
|---|---|---|---:|---|
| Offline | Durable `queued` run | Queued state returned in the same private conversation | 1 / 1 | `passed=true`, `errors=[]` |
| Online | `succeeded`, returned `PROJECT_SCENE_ONLINE_RESULT` | Same output returned in the same private conversation | 1 / 1 | `passed=true`, `errors=[]` |

Both runs verified Project creation without an Agent/workflow association, task creation from Project detail, opening that task, the Project relationship in task detail, seven status options, Project→Scene association and run history, selecting the caller's Agent in chat, direct `@Scene` invocation, no task creation from chat, meaningful rendered content, no framework overlay, and no relevant console/HTTP errors. The online runtime used the runner's deterministic local DSh fixture; it is not a real model/provider success claim.

## Browser environment

- Browser plugin was unavailable; used regular Playwright as required by the frontend-testing-debugging skill.
- Existing `scripts/e2e/run_browser_acceptance.py` supplied isolated MySQL, temporary Uvicorn/Vite, Chromium, users, and a deterministic DSh fixture. A temporary focused Playwright flow and wrapper were kept under `/tmp`, not in the repository.
- Page title was `AgentFlow`; each run ended on the private chat page with its corresponding Scene result/queued state.
- The initial run stopped at the harness's first-workspace onboarding; after applying the runner's existing workspace-creation step, the focused flow passed. One intervening harness attempt treated the expected pre-login `/api/auth/me` 401 console entry as an app error; the filter was corrected, then offline and online flows each passed.

## Reproduction commands

```bash
BROWSER_ACCEPTANCE_MODE=offline QUEUE_UI_ONLY=1 \
AGENTFLOW_TEST_DATABASE_URL='mysql+pymysql://root@127.0.0.1:3307/mysql' \
PYTHONPATH=backend:scripts/e2e python3 /tmp/run_agentflow_core_browser.py

BROWSER_ACCEPTANCE_MODE=online QUEUE_UI_ONLY=1 \
AGENTFLOW_TEST_DATABASE_URL='mysql+pymysql://root@127.0.0.1:3307/mysql' \
PYTHONPATH=backend:scripts/e2e python3 /tmp/run_agentflow_core_browser.py
```

The temporary wrapper points the existing runner at `/tmp/agentflow_core_browser.cjs`; each invocation creates and drops its own random `af_test_*` schema. Exact scope and freeze rule: [CORE-BROWSER-01 plan](CORE-BROWSER-01-PLAN-2026-11-29.md).

## Screenshot evidence

- Offline task detail: `/tmp/agentflow-core-browser-offline-project-task.png`
- Offline chat result/queue: `/tmp/agentflow-core-browser-offline-chat-scene.png`
- Online task detail: `/tmp/agentflow-core-browser-online-project-task.png`
- Online chat result: `/tmp/agentflow-core-browser-online-chat-scene.png`

## Boundary

Freeze this Project/task/Scene/chat browser slice. This does not sign off real model execution, live Hermes/DSh→Codex fallback, cross-runtime fact fidelity, mobile layout, the complete task filter matrix, T09, or T19 deployment and full-suite gates.
